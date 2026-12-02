"""Background jobs for the dashboard: `hermes polytropos <command> --yes` in its own process, or a function in this
one. One job per profile and action at a time, and of the jobs started alone, one for all profiles: those change
what the machine shares. A job's output goes to plugin-data/polytropos/jobs/<id>.log and its
state to <id>.json next to it, so a finished job still shows after the dashboard restarts; both go after a day.

The child of a profile gets that profile's environment and secrets only, never those of the profile that launched the
dashboard: Hermes serves every profile from one process, and its environment is the launch profile's."""

import collections
import contextvars
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from .programs import child_env as _program_env

LINES = 200  # the lines a job serves, its newest
MAX_LINE = 2000  # characters
MAX_LOG = 2 * 1024 * 1024  # bytes a log keeps before it skips to its last lines
KEEP_S = 24 * 3600
_ID = re.compile(r"^[0-9a-f]{32}$")
_lock = threading.Lock()
_jobs: dict[str, "Job"] = {}  # id -> every job this process started, until it is a day old
_running: dict[tuple[str, str], str] = {}  # (profile, action) -> id of the job that runs it
ALONE = ("", "")  # in _running: the job that runs alone, for every profile


class Busy(Exception):
    """The same action already runs for this profile (running is None), or the job that runs alone runs: running is
    its action."""

    def __init__(self, running: str | None = None):
        super().__init__(running or "")
        self.running = running


class JobError(Exception):
    """A job's failure, in words the dashboard shows as they are."""


def folder(home: Path) -> Path:
    return home / "plugin-data" / "polytropos" / "jobs"


def hermes_command(argv: list[str]) -> list[str]:
    """`hermes <argv>` with the Hermes that runs this dashboard, started as Hermes starts its own."""
    try:
        import hermes_cli
        from hermes_cli._launchers import runtime_command
        return runtime_command(Path(hermes_cli.__file__).resolve().parent.parent, argv)
    except Exception:  # a Hermes without it: its own interpreter and module
        return [sys.executable, "-m", "hermes_cli.main", *argv]


def child_env(home: Path) -> dict[str, str]:
    """The environment of a command for this profile: what a standalone `hermes -p <profile>` would have, through
    Hermes's own helper for processes that act for a served profile. Outside Hermes, the plain environment of the
    programs Polytropos runs, which holds no keys."""
    try:
        from tools.environments.local import served_profile_child_env
    except ImportError:
        env = _program_env()
    else:
        env = served_profile_child_env(target_home=str(home), inherit_credentials=True)
    # unbuffered, so lines arrive as they are printed; UTF-8 whatever the Windows code page
    env.update(HERMES_HOME=str(home), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", NO_COLOR="1")
    return env


class Job:
    def __init__(self, home: Path, action: str):
        self.home, self.action, self.id = home, action, secrets.token_hex(16)
        self.started, self.ended = time.time(), None
        self.state, self.result, self.error = "running", None, None
        self.code: int | None = None  # the exit code of its last command
        self.tail: collections.deque = collections.deque(maxlen=LINES)
        self.size = self.skipped = 0
        self._lines = threading.Lock()
        self.log = folder(home) / f"{self.id}.log"

    def say(self, line: str) -> None:
        """Add a line of output. The log stops growing at MAX_LOG; the last lines still show."""
        line = line.rstrip("\r\n")[:MAX_LINE]
        with self._lines:
            self.tail.append(line)
            if self.size >= MAX_LOG:
                self.skipped += 1
                return
            data = (line + "\n").encode("utf-8")
            with open(self.log, "ab") as log:  # opened per line, so Windows can still remove it
                log.write(data)
            self.size += len(data)

    def cli(self, argv: list[str]) -> int:
        """Run `hermes polytropos <argv> --yes` for this job's profile, its output as the job's lines, without input.
        Returns its exit code."""
        argv = [*argv, "--yes"]
        self.say("$ hermes polytropos " + shlex.join(argv))
        try:
            child = subprocess.Popen(
                hermes_command(["polytropos", *argv]), env=child_env(self.home), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console window on Windows
        except OSError as error:
            raise JobError(f"hermes polytropos {argv[0]} could not start: {type(error).__name__}") from error
        for line in child.stdout:
            self.say(line)
        self.code = child.wait()
        return self.code

    def view(self) -> dict:
        with self._lines:
            lines = list(self.tail)
        return {"id": self.id, "action": self.action, "state": self.state, "started": self.started,
                "ended": self.ended, "lines": lines, "result": self.result, "error": self.error}

    def save(self) -> None:
        data = {k: v for k, v in self.view().items() if k != "lines"} | {"code": self.code}
        path = folder(self.home) / f"{self.id}.json"
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)

    def finish(self) -> None:
        if self.skipped:  # the log ends with the lines that still show, so it reads the same after a restart
            with self._lines, open(self.log, "ab") as log:
                unwritten = list(self.tail)[-min(self.skipped, LINES):]
                gap = self.skipped - len(unwritten)
                lines = ([f"[{gap} lines left out]"] if gap else []) + unwritten
                log.write("".join(f"{line}\n" for line in lines).encode("utf-8"))
        self.save()


def start(home: Path, action: str, work: Callable[[Job], dict | None], *, alone: bool = False) -> str:
    """Run work(job) on a thread of its own and return the job's id. Busy while this action runs for this profile,
    and with alone, while another job that runs alone runs for any profile. The thread keeps the request's context,
    which holds the profile that Hermes bound to it."""
    key = (str(home), action)
    with _lock:
        if key in _running:
            raise Busy()
        if alone and ALONE in _running:
            raise Busy(_jobs[_running[ALONE]].action)
        _clean(home)
        folder(home).mkdir(parents=True, exist_ok=True)
        job = Job(home, action)
        job.save()
        _jobs[job.id], _running[key] = job, job.id
        if alone:
            _running[ALONE] = job.id
    thread = threading.Thread(target=contextvars.copy_context().run, args=(_run, job, work, key), daemon=True,
                              name=f"polytropos-{action}")
    thread.start()
    return job.id


def _run(job: Job, work: Callable[[Job], dict | None], key: tuple[str, str]) -> None:
    try:
        job.result, job.state = work(job), "done"
    except Exception as error:  # the job fails, and says why; never the dashboard
        job.state = "failed"
        job.error = str(error) if isinstance(error, JobError) else f"{type(error).__name__}: {error}"
        job.say(job.error)
    finally:
        job.ended = time.time()
        try:
            job.finish()
        except OSError:  # the profile's folder went away; the job still shows from memory
            pass
        with _lock:
            _running.pop(key, None)
            if _running.get(ALONE) == job.id:
                del _running[ALONE]


def get(home: Path, job_id: str) -> dict | None:
    """A job of this profile: its state, its last lines, its result or error. None when this profile has no such job.
    ValueError when the id is not one that start() makes."""
    if not isinstance(job_id, str) or not _ID.match(job_id):
        raise ValueError("not a job id")
    with _lock:
        job = _jobs.get(job_id)
    if job is not None:
        return job.view() if str(job.home) == str(home) else None
    try:  # a job from before the dashboard restarted
        data = json.loads((folder(home) / f"{job_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    view = {k: data.get(k) for k in ("id", "action", "state", "started", "ended", "result", "error")}
    if view["state"] == "running":  # no thread runs it any more
        view.update(state="failed", error="The dashboard stopped while this job ran")
    return {**view, "lines": _tail(folder(home) / f"{job_id}.log")}


def latest(home: Path, action: str) -> Job | None:
    """The newest job of this action for this profile that this process started."""
    with _lock:
        mine = [j for j in _jobs.values() if j.action == action and str(j.home) == str(home)]
    return max(mine, key=lambda j: j.started, default=None)


def _tail(path: Path) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as log:
            return list(collections.deque((line.rstrip("\n") for line in log), maxlen=LINES))
    except OSError:
        return []


def _clean(home: Path) -> None:
    """Forget the jobs that ended more than a day ago, and remove their files."""
    cutoff = time.time() - KEEP_S
    for job_id in [i for i, j in _jobs.items() if j.ended is not None and j.ended < cutoff]:
        del _jobs[job_id]
    running = set(_running.values())
    try:
        files = list(folder(home).iterdir())
    except OSError:
        return
    for path in files:
        try:
            if path.name.split(".")[0] not in running and path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:  # gone meanwhile, or held open on Windows: the next start tries again
            continue
