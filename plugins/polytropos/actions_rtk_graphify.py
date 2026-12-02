"""The actions of the rtk and graphify panels (docs/dev/rtk-graphify.md). They change rtk's config.toml, the profile's
.env and a project's AGENTS.md through the file-change records, so uninstall puts them back; graphify's git hooks are
graphify's own to add and remove. Instant actions find the profile themselves; the slow ones run as jobs."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from . import actions, filechanges, graphify_panel, programs, rtk_panel
from . import state as _state
from .jobs import JobError


class Pattern:
    """An argument that takes any text matching `regex`: check_args asks `in`, and names it by iterating."""

    def __init__(self, regex: str, text: str):
        self.regex, self.text = re.compile(regex), text

    def __contains__(self, value) -> bool:
        return isinstance(value, str) and self.regex.fullmatch(value) is not None

    def __iter__(self):
        return iter([self.text])


PROJECT = Pattern(r"[0-9a-f]{12}", "a project id from GET /graphify")
COMMAND = Pattern(r"[A-Za-z0-9_.+/-]{1,40}(?: [A-Za-z0-9_.+/=:-]{1,40}){0,3}",
                  "a command or its first words, such as git log")
# rtk reads a [tracking] or [telemetry] table whole or not at all; these are its own defaults
DEFAULTS = {"tracking": {"enabled": True, "history_days": rtk_panel.DEFAULT_HISTORY}, "telemetry": {"enabled": False}}
RESTART = "Restart the gateway, so the agent's terminal gets the change."


def _home() -> Path:
    """The request's profile, for an instant action, which gets no job to ask."""
    try:
        from hermes_constants import get_hermes_home
        return Path(get_hermes_home())
    except Exception:  # outside Hermes, as in the tests
        from ._shared import paths
        return Path(paths.hermes_home())


def _record(change) -> None:
    """Run change(state) under state.json's lock, then save. JobError when another command holds the lock or a file
    cannot be written: nothing is saved then."""
    try:
        with _state.lock():
            st = _state.load_state()
            change(st)
            _state.save_state(st)
    except _state.Busy:
        raise JobError("Another Polytropos command is changing its records. Try again when it ends") from None
    except (OSError, ValueError) as error:
        raise JobError(f"Polytropos could not make this change: {error}") from None


def _records(st, home: Path, path: Path, key: str | None) -> list:
    changes = st.profiles.get(str(home), {}).get("file_changes", [])
    return [c for c in changes if c["path"] == str(Path(path).absolute()) and c.get("key") == key]


def _drop(st, home: Path, record: dict) -> None:
    st.profiles.get(str(home), {}).get("file_changes", []).remove(record)


def _needs(tool: str):
    return lambda home: None if shutil.which(tool) else f"{tool} is not installed"


def _has_rtk(home: Path) -> str | None:
    return None if rtk_panel.find_rtk() else "rtk is not installed"


# --- a variable in the profile's .env: the rtk ledger and graphify's query log

def _env_on(home: Path, key: str, value: Path) -> dict:
    value.parent.mkdir(parents=True, exist_ok=True)
    _record(lambda st: filechanges.change(st, str(home), home / ".env", str(value), key=key))
    return {"on": True, "note": RESTART}


def _env_off(home: Path, key: str, value: Path) -> dict:
    env = home / ".env"

    def change(st):
        for record in _records(st, home, env, key):
            note = filechanges.undo(record)
            if note:
                raise JobError(note)
            _drop(st, home, record)
    _record(change)
    if filechanges.read(env, key) == str(value):
        raise JobError(f"{key} in {env} was not set by Polytropos, so it stays. Remove it there")
    return {"on": False, "note": RESTART}


@actions.action("rtk.ledger.on", "Count this profile apart", "rtk", slow=False, available=_has_rtk,
                confirm="Polytropos sets RTK_DB_PATH in this profile's .env, so rtk counts the agent's commands in a "
                        "file of this profile's own. It counts from the gateway's next restart; uninstall takes it out.")
def _ledger_on(args, job):
    home = _home()
    result = _env_on(home, rtk_panel.LEDGER_KEY, rtk_panel.ledger_path(home))
    rtk_panel.forget(home)
    return result


@actions.action("rtk.ledger.off", "Count with the whole machine", "rtk", slow=False)
def _ledger_off(args, job):
    home = _home()
    result = _env_off(home, rtk_panel.LEDGER_KEY, rtk_panel.ledger_path(home))
    rtk_panel.forget(home)
    return result


@actions.action("graphify.log.on", "Turn on the query log", "graphify", slow=False, available=_needs("graphify"),
                confirm="Polytropos sets GRAPHIFY_QUERY_LOG in this profile's .env, so graphify writes each query of "
                        "the agent, with its question, to a file in this profile. It stays on this machine; the panel "
                        "shows counts only. It starts at the gateway's next restart.")
def _log_on(args, job):
    home = _home()
    result = _env_on(home, graphify_panel.LOG_KEY, graphify_panel.log_path(home))
    graphify_panel.forget(home)
    return result


@actions.action("graphify.log.off", "Turn off the query log", "graphify", slow=False)
def _log_off(args, job):
    home = _home()
    result = _env_off(home, graphify_panel.LOG_KEY, graphify_panel.log_path(home))
    graphify_panel.forget(home)
    return result


# --- rtk's config.toml, one per machine

def _complete(path: Path, data: dict, also: tuple[str, ...] = ()) -> None:
    """Write rtk's defaults where a table that rtk reads whole lacks them, and into the tables of `also` when they are
    not there. The values change nothing rtk does, so they get no record: an undo would leave the table broken."""
    text = filechanges.read(path)
    text = text if isinstance(text, str) else ""
    new = text
    for table, defaults in DEFAULTS.items():
        have = data.get(table)
        if not isinstance(have, dict) and table not in also:
            continue
        for key, value in defaults.items():
            if not isinstance(have, dict) or key not in have:
                new = filechanges._put("toml", new, f"{table}.{key}", value)
    if new != text:
        filechanges._write(path, new)


def _rtk_change(key: str, value, also: tuple[str, ...] = ()) -> dict:
    home, path = _home(), rtk_panel.config_path()
    data, problem = rtk_panel.read_config(path)
    if problem and not rtk_panel.missing_defaults(data):  # not TOML at all: Polytropos does not guess
        raise JobError(problem)

    def change(st):
        _complete(path, data, also)
        filechanges.change(st, str(home), path, value, key=key)
    _record(change)
    rtk_panel.forget(home)
    return {"path": str(path), "key": key, "value": value}


def _exclusions() -> list[str]:
    data, _ = rtk_panel.read_config(rtk_panel.config_path())
    return rtk_panel.settings(data)["exclude"]


@actions.action("rtk.history", "Keep rtk's history", "rtk", slow=False, available=_has_rtk,
                args={"days": rtk_panel.HISTORY_DAYS})
def _history(args, job):
    if "days" not in args:
        raise JobError("Say how many days rtk keeps")
    return _rtk_change("tracking.history_days", args["days"], also=("tracking",))


@actions.action("rtk.exclude.add", "Exclude from rtk", "rtk", slow=False, available=_has_rtk, args={"command": COMMAND})
def _exclude_add(args, job):
    command = args.get("command")
    if not command:
        raise JobError("Say which command rtk leaves alone")
    now = _exclusions()
    return _rtk_change("hooks.exclude_commands", now if command in now else [*now, command])


@actions.action("rtk.exclude.remove", "Stop excluding", "rtk", slow=False, available=_has_rtk, args={"command": COMMAND})
def _exclude_remove(args, job):
    now = _exclusions()
    if args.get("command") not in now:
        raise JobError("rtk does not exclude that command")
    return _rtk_change("hooks.exclude_commands", [c for c in now if c != args["command"]])


@actions.action("rtk.telemetry.off", "Turn off rtk's telemetry", "rtk", slow=False, available=_has_rtk)
def _telemetry_off(args, job):
    data, _ = rtk_panel.read_config(rtk_panel.config_path())
    if not rtk_panel.settings(data)["telemetry"]:
        return {"telemetry": False}
    return _rtk_change("telemetry.enabled", False)


@actions.action("rtk.repair", "Complete rtk's settings", "rtk", slow=False, available=_has_rtk,
                confirm="rtk ignores its whole config.toml while a [tracking] or [telemetry] table lacks a value. "
                        "Polytropos adds rtk's own defaults for the missing ones, so your other settings count again.")
def _repair(args, job):
    path = rtk_panel.config_path()
    data, problem = rtk_panel.read_config(path)
    if not rtk_panel.missing_defaults(data):
        if problem:
            raise JobError(problem)
        return {"repaired": []}
    try:
        _complete(path, data)
    except (OSError, ValueError) as error:
        raise JobError(f"Polytropos could not change {path}: {error}") from None
    rtk_panel.forget(_home())
    return {"repaired": sorted(rtk_panel.missing_defaults(data))}


# --- graphify, per project

def _root(home: Path, args: dict) -> Path:
    """The project an action names, or else the profile's working folder (terminal.cwd), never the home folder."""
    pid = args.get("project")
    if pid:
        root = graphify_panel.find(home, pid)
        if root is None:
            raise JobError("That is not a project Hermes knows in this profile")
        return root
    from . import board
    cfg = board.config(home)
    terminal = cfg.get("terminal") if isinstance(cfg, dict) and isinstance(cfg.get("terminal"), dict) else {}
    cwd = terminal.get("cwd")
    folder = Path(cwd).expanduser() if isinstance(cwd, str) and cwd else None
    if folder is None or not folder.is_absolute() or not folder.is_dir() or folder.resolve() == Path.home().resolve():
        raise JobError("Choose a project: this profile's terminal has no working folder of its own")
    return folder.resolve()


def _graphify(job, root: Path, *argv: str) -> None:
    """Run graphify in the project, its output as the job's lines, with no key in its environment: it uses no model."""
    exe = shutil.which("graphify")
    if not exe:
        raise JobError("graphify is not installed. Install it from the Parts view")
    job.say(f"$ graphify {shlex.join(argv)}    (in {root})")
    env = programs.child_env()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "PATH"):  # where graphify keeps its files
        if name in os.environ:
            env.setdefault(name, os.environ[name])
    # unbuffered lines, UTF-8 whatever the Windows code page, and the same clusters on every run, as its own hook does
    env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", NO_COLOR="1", PYTHONHASHSEED="0")
    try:
        child = subprocess.Popen([exe, *argv], cwd=str(root), env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                 errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as error:
        raise JobError(f"graphify could not start: {type(error).__name__}") from error
    for line in child.stdout:
        job.say(line)
    code = child.wait()
    graphify_panel.forget(job.home)
    if code:
        raise JobError(f"graphify {argv[0]} ended with exit code {code}. The lines above say why")


@actions.action("graphify.build", "Build the graph", "graphify", available=_needs("graphify"), args={"project": PROJECT})
def _build(args, job):
    root = _root(job.home, args)
    _graphify(job, root, "update", ".")
    return {"project": graphify_panel.project_id(root), "root": str(root)}


def _git_root(job, args) -> Path:
    root = _root(job.home, args)
    if not (root / ".git").exists():
        raise JobError(f"{root} is not a git repository, so there is no commit to rebuild on")
    return root


@actions.action("graphify.hook.on", "Keep fresh on commit", "graphify", available=_needs("graphify"),
                args={"project": PROJECT},
                confirm="graphify adds hooks to this repository's .git/hooks (post-commit, post-checkout, post-merge "
                        "and post-rewrite) that rebuild the graph in the background after each commit, without a "
                        "model, and registers a merge driver for graph.json in .git/config and .gitattributes. Your own "
                        "hook lines stay. Turning it off takes all of that out again.")
def _hook_on(args, job):
    _graphify(job, _git_root(job, args), "hook", "install")
    return {"hook": True}


@actions.action("graphify.hook.off", "Stop rebuilding on commit", "graphify", available=_needs("graphify"),
                args={"project": PROJECT})
def _hook_off(args, job):
    _graphify(job, _git_root(job, args), "hook", "uninstall")
    return {"hook": False}


@actions.action("graphify.hint.on", "Add the hint for Hermes", "graphify", slow=False, available=_needs("graphify"),
                args={"project": PROJECT},
                confirm="Polytropos adds a short marked section to the project's AGENTS.md that tells the agent to ask "
                        "the graph before it searches files. Turning it off, or uninstall, takes out only that section.")
def _hint_on(args, job):
    home = _home()
    root = _root(home, args)
    path = root / "AGENTS.md"

    def change(st):
        text = filechanges.read(path)
        text = text if isinstance(text, str) else ""
        if graphify_panel.HINT_START in text:
            return
        gap = "" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
        filechanges.change(st, str(home), path, text + gap + graphify_panel.HINT)
    _record(change)
    graphify_panel.forget(home)
    return {"hint": True, "path": str(path)}


@actions.action("graphify.hint.off", "Remove the hint", "graphify", slow=False, args={"project": PROJECT})
def _hint_off(args, job):
    home = _home()
    root = _root(home, args)
    path = root / "AGENTS.md"

    def change(st):
        text = filechanges.read(path)
        records = _records(st, home, path, None)
        if isinstance(text, str) and graphify_panel.HINT_START in text:
            start = text.index(graphify_panel.HINT_START)
            end = text.find(graphify_panel.HINT_END, start)
            if end < 0:
                raise JobError(f"The hint in {path} has lost its end mark, so Polytropos leaves it. Remove it there")
            rest = (text[:start].rstrip("\n") + "\n\n" + text[end + len(graphify_panel.HINT_END):].lstrip("\n")).strip("\n")
            created = any(r.get("created") or "old" not in r for r in records)
            if not rest and created:
                path.unlink()
            else:
                filechanges._write(path, rest + "\n" if rest else "")
        for record in records:  # what is left is the user's: uninstall has nothing to put back
            _drop(st, home, record)
    _record(change)
    graphify_panel.forget(home)
    return {"hint": False, "path": str(path)}
