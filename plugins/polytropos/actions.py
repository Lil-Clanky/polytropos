"""What the dashboard may run for a profile: a registry of actions. An action is a function `run(args, job)` with
allow-listed arguments. A slow one runs as a job (jobs.py) and the dashboard polls it; an instant one answers at once.

To add actions from another module, decorate its functions with `@actions.action(...)` and add the module to MODULES
at the end of this file. docs/dev/actions.md shows one."""

import importlib
import platform as _platform
import shlex
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import board, jobs, programs, purge
from ._shared import paths
from .jobs import JobError
from .state import load_state

PLATFORMS = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    part: str  # a part id of parts.py
    run: Callable  # run(args, job) -> dict or None; job is None for an instant action
    confirm: str | None = None  # what the dashboard shows and asks about before it runs the action
    platforms: tuple[str, ...] | None = None  # the sys.platform values it runs on, None for all
    slow: bool = True
    args: dict = field(default_factory=dict)  # argument -> the values it may take; every argument is optional
    available: Callable[[Path], str | None] | None = None  # why it cannot run for this profile now, or None
    command: tuple[str, ...] = ()  # the `hermes polytropos` arguments it stands for, as doctor fixes name them
    alone: bool = False  # its job runs while no other such job runs, for any profile


REGISTRY: dict[str, Action] = {}


class BadArgs(ValueError):
    """The arguments are not ones the action allows."""


class Unavailable(Exception):
    """The action cannot run for this profile now; the message says why."""


def action(id: str, label: str, part: str, confirm: str | None = None, platforms=None, slow: bool = True, *,
           args: dict | None = None, available: Callable[[Path], str | None] | None = None,
           command: tuple[str, ...] = (), alone: bool = False) -> Callable:
    """Register `run(args, job)` as an action."""
    def register(run: Callable) -> Callable:
        if id in REGISTRY:
            raise ValueError(f"the action {id} is registered twice")
        REGISTRY[id] = Action(id, label, part, run, confirm, tuple(platforms) if platforms else None, slow,
                              dict(args or {}), available, tuple(command), alone)
        return run
    return register


def check_args(a: Action, args) -> dict:
    """The arguments, when every one is a key and a value that the action allows."""
    if not isinstance(args, dict):
        raise BadArgs("args must be an object")
    for key, value in args.items():
        allowed = a.args.get(key)
        if allowed is None:
            raise BadArgs(f"{a.id} takes no argument {key[:40]!r}")
        if type(value) not in (str, int) or value not in allowed:  # bool is no int here: True == 1
            raise BadArgs(f"{key} must be one of: {', '.join(str(v) for v in allowed)}")
    return dict(args)


def why_not(a: Action, home: Path) -> str | None:
    """Why the action cannot run for this profile now, or None when it can."""
    if a.platforms and sys.platform not in a.platforms:
        return f"This runs on {' and '.join(PLATFORMS.get(p, p) for p in a.platforms)} only"
    try:
        return a.available(home) if a.available else None
    except Exception as error:  # one broken check must not break the list
        return f"Polytropos could not check whether this can run: {type(error).__name__}"


def listing(home: Path) -> dict:
    out = []
    for a in REGISTRY.values():
        why = why_not(a, home)
        out.append({"id": a.id, "label": a.label, "part": a.part, "confirm": a.confirm, "available": why is None,
                    "why": why})
    return {"actions": out}


def start(action_id: str, args, home: Path) -> dict:
    """Run an action for this profile: {"job": id} for a slow one, {"result": ...} for an instant one. LookupError for
    an unknown action, BadArgs, Unavailable, or jobs.Busy while it runs already."""
    a = REGISTRY.get(action_id)
    if a is None:
        raise LookupError(action_id)
    args = check_args(a, args)
    why = why_not(a, home)
    if why:
        raise Unavailable(why)
    if not a.slow:
        try:
            return {"result": a.run(args, None)}
        finally:
            changed(home)

    def work(job: jobs.Job):
        try:
            return a.run(args, job)
        finally:
            changed(home)
    return {"job": jobs.start(home, a.id, work, alone=a.alone)}


def busy_text(busy: jobs.Busy) -> str:
    """Why an action cannot start while a job runs, in words to show."""
    if busy.running is None:
        return "This action is already running for this profile"
    other = REGISTRY.get(busy.running)
    return (f"{other.label if other else busy.running} is running. Polytropos runs its commands one at a time, so "
            "start this one when it ends")


def changed(home: Path) -> None:
    """Drop the cached views an action may have changed, so the dashboard shows the change at once."""
    board.forget(("status", str(home)), ("attention", str(home)), ("program-versions",), ("ponytail-card", str(home)))


# --- doctor results

def fix_of(fix: str, home: Path) -> dict | None:
    """A doctor fix as the dashboard offers it: the action that runs it here, or else the command to run by hand."""
    if not fix:
        return None
    try:
        words = shlex.split(fix)
    except ValueError:  # an unbalanced quote: a command all the same
        words = []
    if words[:2] == ["hermes", "polytropos"]:
        for a in REGISTRY.values():
            if a.command and tuple(words[2:]) == a.command and why_not(a, home) is None:
                return {"action": a.id, "label": a.label}
    return {"command": fix}


def structured(result: dict, home: Path) -> dict:
    """A doctor result as `doctor --json` prints it and the dashboard gets it: its fix as an action or a command."""
    return {"id": result.get("id") or "", "part": result.get("part") or "polytropos", "status": result.get("status"),
            "label": result.get("label") or "", "detail": result.get("detail") or "",
            "fix": fix_of(result.get("fix") or "", home)}


def report(home: Path, results: list[dict], when: float | None = None) -> dict:
    """A doctor run: when it ran, how many results of each status, and the results."""
    return {"time": when or time.time(), "counts": dict(Counter(r.get("status") for r in results)),
            "results": [structured(r, home) for r in results]}


# --- the actions that run Polytropos's own commands

def _cli(*argv: str) -> Callable:
    """An action that runs `hermes polytropos <argv> --yes` as a job. Register it with alone=True: such a command
    changes what the profiles share, the record in state.json, the programs or the FreeLLMAPI service."""
    def run(args: dict, job: jobs.Job) -> dict:
        code = job.cli(list(argv))
        if code:
            raise JobError(f"hermes polytropos {shlex.join(argv)} ended with exit code {code}. The lines above say why")
        return {"exit_code": code}
    return run


def _needs(tool: str) -> Callable[[Path], str | None]:
    return lambda home: None if shutil.which(tool) else f"This needs {tool}, which is not on PATH"


def _rtk_here(home: Path) -> str | None:
    return None if (sys.platform, _platform.machine()) in programs._ASSET_KEYS else "rtk has no release for this machine"


def _ollama_here(home: Path) -> str | None:
    if sys.platform == "darwin":
        return None
    command = programs.WINDOWS_OLLAMA if sys.platform == "win32" else programs.LINUX_OLLAMA
    return f"Polytropos installs Ollama on macOS only. Install it with: {command}"


def _freellmapi_here(home: Path) -> str | None:
    if sys.platform == "win32":
        return ("On Windows FreeLLMAPI runs as its own desktop app. Get it from the Microsoft Store or its GitHub "
                "releases, and open it")
    return None


def _managed(home: Path) -> str | None:
    """Only the FreeLLMAPI that Polytropos runs as its service: one the user runs is theirs to update."""
    if sys.platform == "win32":
        return "On Windows FreeLLMAPI runs as its own desktop app, which updates itself"
    mode = load_state().shared.get("freellmapi", {}).get("mode")
    if mode == "external":
        return "FreeLLMAPI runs outside Polytropos, so Polytropos leaves its updates to you"
    return None if mode == "managed" else "FreeLLMAPI is not installed"


_INSTALLS = (  # (name for install --only, part, label, confirm, available)
    ("freellmapi", "freellmapi", "Install FreeLLMAPI", "This builds FreeLLMAPI at its pinned release and runs it as "
     "a service on this machine. It takes a few minutes.", _freellmapi_here),
    ("rtk", "rtk", "Install rtk", None, _rtk_here),
    ("graphify", "graphify", "Install graphify", None, _needs("uv")),
    ("ast-grep", "ast-grep", "Install ast-grep", None, _needs("uv")),
    ("stack-canary", "stack-canary", "Install stack-canary", None, _needs("uv")),
    ("opencode", "opencode", "Install OpenCode", "This also adds FreeLLMAPI to OpenCode's own config and makes a "
     "FreeLLMAPI model OpenCode's default.", _needs("npm")),
    ("qmd", "qmd", "Install qmd", None, _needs("npm")),
    ("context7", "context7", "Install context7", None, _needs("npm")),
    ("ollama", "ollama", "Install Ollama", "This downloads Ollama's macOS release into ~/.local.", _ollama_here),
    ("memory", "holographic", "Set up memory", "This installs Holographic with its Python packages, makes it this "
     "profile's memory provider and pulls its embedding model (about 274 MB) into the local Ollama. Restart the gateway "
     "afterwards.", None),
)
for _name, _part, _label, _confirm, _available in _INSTALLS:
    action(f"install.{_name}", _label, _part, _confirm, available=_available,
           command=("install", "--only", _name), alone=True)(_cli("install", "--only", _name))

action("ponytail.install", "Install ponytail", "ponytail",
       "This clones ponytail at the commit Polytropos pins into this profile's plugins folder and enables it, or moves "
       "the clone Polytropos made to that commit. Restart the gateway afterwards.", available=_needs("git"),
       command=("install", "--only", "ponytail"), alone=True)(_cli("install", "--only", "ponytail"))
action("update.programs", "Update the programs", "polytropos",
       "This moves the programs that Polytropos installed to the versions it pins. Other programs stay as they are.",
       command=("update", "programs"), alone=True)(_cli("update", "programs"))
action("update.freellmapi", "Update FreeLLMAPI", "freellmapi",
       "This backs up FreeLLMAPI's database and keys, then moves it to the pinned release. When the new release fails "
       "its checks, it goes back by itself.", available=_managed, command=("update", "freellmapi"), alone=True)(
    _cli("update", "freellmapi"))
action("rollback.freellmapi", "Restore FreeLLMAPI's backup", "freellmapi",
       "FreeLLMAPI's database and keys go back to the backup from its last update. What changed since then is lost.",
       available=_managed, command=("rollback", "freellmapi"), alone=True)(
    _cli("rollback", "freellmapi", "--discard-changes"))


def _router_not_default(home: Path) -> str | None:
    if board._plugin_folder(home, "polytropos-router") is None:
        return "The polytropos-router plugin is not installed in this profile"
    if board.dig(board.config(home), "model.provider") == "polytropos-router":
        return "The router is the default model already"
    return None


action("router.make_default", "Make the router the default model", "polytropos-router",
       "This makes the Polytropos router this profile's default model: provider polytropos-router, model auto. "
       "Uninstall puts the model you have now back.", available=_router_not_default, command=("default",),
       alone=True)(_cli("default"))


@action("traces.clear", "Clear the routing log", "polytropos-router",
        "This deletes this profile's lines from the routing log and its running turns. The lines of other profiles "
        "stay. hermes polytropos purge also deletes the doctor's results, the job logs and the daily tally.")
def _clear_traces(args: dict, job: jobs.Job) -> dict:
    """[187] The routing log's part of purge. Not purge itself, which would delete the log of the job that runs it."""
    state = paths.state_dir()
    found = {"lines": purge.traces(str(job.home), state), "turns": purge.live(str(job.home), state)}
    job.say(f"Lines deleted from the routing log: {found['lines']}. Running turns deleted: {found['turns']}.")
    return found


def _canary(args: dict, job: jobs.Job) -> dict:
    """p2-local-models [7]: with a model, only that one is tested, a local one too, in a route or not."""
    from . import localmodels
    argv = ["canary", "run"] + (["--model", args["model"]] if args.get("model") else [])
    try:
        return _cli(*argv)(args, job)
    finally:
        localmodels.forget(job.home)


def _slot(value: str) -> bool:
    from .localmodels import slot_name
    return slot_name(value)


class _Slot:  # an upstream/model label; check_args asks `in`, and a refusal names the description
    def __contains__(self, value) -> bool:
        return isinstance(value, str) and _slot(value)

    def __iter__(self):
        return iter(("a model as upstream/model, such as ollama/qwen3:8b",))


action("canary.run", "Test the cloud models", "stack-canary",
       "This sends a few test requests to each model it tests. A cloud model spends some of its free quota on them.",
       args={"model": _Slot()}, available=lambda home: None if shutil.which("canary") else "stack-canary is not installed",
       command=("canary", "run"), alone=True)(_canary)


# --- p2-parts: a full run waits while doctor.part merges a part's results into the last run (docs/dev/parts.md)
def _no_part_check(home: Path) -> str | None:
    job = jobs.latest(home, "doctor.part")
    return ("A part is being checked again for this profile. Run the doctor when it ends"
            if job is not None and job.state == "running" else None)
# --- end p2-parts


@action("doctor.run", "Run the doctor", "polytropos", command=("doctor",), available=_no_part_check)  # p2-parts
def _doctor(args: dict, job: jobs.Job) -> dict:
    before = time.time()
    code = job.cli(["doctor"])  # with --yes the doctor changes nothing
    last = board.last_doctor(job.home)
    if not last or not isinstance(last.get("time"), (int, float)) or last["time"] < before:
        raise JobError(f"The doctor stopped before it saved results (exit code {code})")
    return {**report(job.home, last["results"], last["time"]), "exit_code": code}


MODULES = ("parts", "freellmapi_api")  # modules whose actions join the registry, imported once this has loaded
# A package adds plugins/polytropos/actions_<name>.py and its actions join too, with no edit here.
EXTRA = tuple(sorted(p.stem for p in Path(__file__).resolve().parent.glob("actions_*.py")))
for _module in MODULES + EXTRA:
    importlib.import_module(f"{__package__}.{_module}")
