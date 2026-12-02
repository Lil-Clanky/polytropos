"""The actions of the rtk and graphify panels (docs/dev/rtk-graphify.md). They change rtk's config.toml, the profile's
.env and a project's instructions file (AGENTS.md, or the one Hermes reads instead) through the file-change records, so
uninstall puts them back; graphify's git hooks are graphify's own to add and remove. Instant actions find the profile
themselves; the slow ones run as jobs."""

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
RESTART = "Restart the gateway, so the agent's terminal gets the change."
HOOK_RAN = ["graphify", "hook", "install"]  # the integration record of Keep fresh on commit; cli.py undoes it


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

def _complete(path: Path, also: tuple[str, ...] = ()) -> list[str]:
    """Under the lock: read config.toml, then write rtk's defaults where a table that rtk reads whole lacks them, and
    into the tables of `also` when they are not there. The values change nothing rtk does, so they get no record: an
    undo would leave the table broken. The keys it added; JobError for a file that is not TOML or that sets a table
    to another value, which Polytropos does not guess at."""
    data, problem = rtk_panel.read_config(path)
    values = rtk_panel.missing_defaults(data)
    if problem and not values:
        raise JobError(problem)
    for table in also:
        if table not in data:
            values.update({f"{table}.{key}": value for key, value in rtk_panel.REQUIRED[table].items()})
    filechanges.fill(path, values)
    return sorted(values)


def _rtk_change(key: str, value, also: tuple[str, ...] = ()) -> dict:
    """Set one key of config.toml, recorded, after _complete. `value` may be a function of rtk's settings as they are
    then, read under the lock, so two changes at once cannot lose one."""
    home, path = _home(), rtk_panel.config_path()
    done = {}

    def change(st):
        done["value"] = value(rtk_panel.settings(rtk_panel.read_config(path)[0])) if callable(value) else value
        _complete(path, also)
        filechanges.change(st, str(home), path, done["value"], key=key)
    _record(change)
    rtk_panel.forget(home)
    return {"path": str(path), "key": key, "value": done["value"]}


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
    return _rtk_change("hooks.exclude_commands",
                       lambda conf: conf["exclude"] if command in conf["exclude"] else [*conf["exclude"], command])


@actions.action("rtk.exclude.remove", "Stop excluding", "rtk", slow=False, available=_has_rtk, args={"command": COMMAND})
def _exclude_remove(args, job):
    def without(conf):
        if args.get("command") not in conf["exclude"]:
            raise JobError("rtk does not exclude that command")
        return [c for c in conf["exclude"] if c != args["command"]]
    return _rtk_change("hooks.exclude_commands", without)


@actions.action("rtk.telemetry.off", "Turn off rtk's telemetry", "rtk", slow=False, available=_has_rtk)
def _telemetry_off(args, job):
    data, _ = rtk_panel.read_config(rtk_panel.config_path())
    if not rtk_panel.settings(data)["telemetry"]:
        return {"telemetry": False}
    return _rtk_change("telemetry.enabled", False)


@actions.action("rtk.repair", "Complete rtk's settings", "rtk", slow=False, available=_has_rtk,
                confirm="rtk ignores its whole config.toml while one of its [tracking], [display], [filters], "
                        "[telemetry] or [limits] tables lacks a value. Polytropos adds rtk's own defaults for the "
                        "missing ones, so your other settings count again.")
def _repair(args, job):
    done = {}
    _record(lambda st: done.update(repaired=_complete(rtk_panel.config_path())))  # under the lock, as every write
    rtk_panel.forget(_home())
    return done


# --- graphify, per project

def _root(home: Path, args: dict) -> Path:
    """The project an action names, or else the profile's working folder (terminal.cwd), never the home folder."""
    pid = args.get("project")
    if pid:
        root = graphify_panel.find(home, pid)
        if root is None:
            raise JobError("That is not a project Hermes knows in this profile")
        if root == Path.home().resolve():
            raise JobError("The home folder is no project: choose the project's own folder")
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
    """The project of an action, which must lie in a git repository: at its top or deeper, as in a monorepo."""
    root = _root(job.home, args)
    if not graphify_panel._git(root):
        raise JobError(f"{root} is not in a git repository, so there is no commit to rebuild on")
    return root


@actions.action("graphify.hook.on", "Keep fresh on commit", "graphify", available=_needs("graphify"),
                args={"project": PROJECT},
                confirm="graphify adds hooks to this repository's hooks folder (post-commit, post-checkout, post-merge "
                        "and post-rewrite) that rebuild the graph in the background after each commit, without a "
                        "model, and registers a merge driver for graph.json in .git/config and .gitattributes. Your own "
                        "hook lines stay. Turning it off takes all of that out again.")
def _hook_on(args, job):
    root = _git_root(job, args)
    git = graphify_panel._git(root)
    had = graphify_panel._hook_on(git)
    _graphify(job, root, "hook", "install")
    if had is not True:  # recorded, so uninstall takes the hooks out; a hook the user had before stays theirs
        item = {"ran": HOOK_RAN, "added": str(git["top"])}

        def add(st):
            items = st.profiles.setdefault(str(job.home), {}).setdefault("integrations", [])
            if item not in items:
                items.append(item)
        _record(add)
    return {"hook": True}


@actions.action("graphify.hook.off", "Stop rebuilding on commit", "graphify", available=_needs("graphify"),
                args={"project": PROJECT})
def _hook_off(args, job):
    root = _git_root(job, args)
    _graphify(job, root, "hook", "uninstall")
    item = {"ran": HOOK_RAN, "added": str(graphify_panel._git(root).get("top"))}

    def drop(st):
        items = st.profiles.get(str(job.home), {}).get("integrations", [])
        if item in items:
            items.remove(item)
    _record(drop)
    return {"hook": False}


@actions.action("graphify.hint.on", "Add the hint for Hermes", "graphify", slow=False, available=_needs("graphify"),
                args={"project": PROJECT},
                confirm="Polytropos adds a short marked section to the project's instructions for the agent that tells "
                        "it to ask the graph before it searches files: to AGENTS.md, or to the CLAUDE.md, .hermes.md or "
                        ".cursorrules that Hermes reads there instead. Turning it off, or uninstall, takes out only that "
                        "section.")
def _hint_on(args, job):
    home = _home()
    root = _root(home, args)
    found = graphify_panel.hint_where(root)
    path = root / found if found else graphify_panel.hint_file(root)
    _record(lambda st: filechanges.add_section(st, str(home), path, graphify_panel.HINT_START, graphify_panel.HINT_END,
                                               graphify_panel.HINT))
    graphify_panel.forget(home)
    return {"hint": True, "path": str(path)}


@actions.action("graphify.hint.off", "Remove the hint", "graphify", slow=False, args={"project": PROJECT})
def _hint_off(args, job):
    """Undo the section's record, or take out a section that has none (one added by hand); never an empty file left."""
    home = _home()
    root = _root(home, args)
    files = [str((root / name).absolute()) for names in graphify_panel.CONTEXT_FILES for name in names]

    def change(st):
        mine = [c for c in st.profiles.get(str(home), {}).get("file_changes", [])
                if c.get("section") and c["section"][0] == graphify_panel.HINT_START and c["path"] in files]
        for record in mine:
            note = filechanges.undo(record)
            if note:
                raise JobError(note)
            _drop(st, home, record)
        found = graphify_panel.hint_where(root)
        if found:
            note = filechanges.cut_section(root / found, graphify_panel.HINT_START, graphify_panel.HINT_END)
            if note:
                raise JobError(note)
    _record(change)
    graphify_panel.forget(home)
    return {"hint": False}
