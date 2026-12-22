"""p2-polymetis-ui: the Polymetis view's actions. Install it, turn it on and off through Hermes's own commands for
this profile, start an experiment now through Hermes's gateway reload, and clear its decision log. docs/dev/
polymetis-ui.md lists them; docs/dev/actions.md says how actions run."""

import shlex
import shutil
import subprocess
from pathlib import Path

from . import actions, board, jobs
from . import polymetis_panel as panel


def _hermes(job: jobs.Job, argv: list[str]) -> int:
    """`hermes <argv>` for the job's profile, as job.cli runs `hermes polytropos`: no input, standard error in the
    output, no console window on Windows. A non-zero exit fails the job."""
    job.say("$ hermes " + shlex.join(argv))
    try:
        child = subprocess.Popen(
            jobs.hermes_command(argv), env=jobs.child_env(job.home), stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as error:
        raise jobs.JobError(f"hermes {argv[0]} could not start: {type(error).__name__}") from error
    for line in child.stdout:
        job.say(line)
    job.code = child.wait()
    if job.code:
        raise jobs.JobError(f"hermes {shlex.join(argv)} ended with exit code {job.code}. The lines above say why")
    return job.code


def _installed(home: Path) -> bool:
    return panel.folder(home) is not None


def _can_install(home: Path) -> str | None:
    if _installed(home):
        return "Polymetis is installed in this profile already"
    return None if shutil.which("git") else "This needs git, which is not on PATH"


def _can_enable(home: Path) -> str | None:
    if not _installed(home):
        return "Polymetis is not installed in this profile"
    return "Polymetis is on already" if panel.is_enabled(board.config(home)) else None


def _can_disable(home: Path) -> str | None:
    if not _installed(home):
        return "Polymetis is not installed in this profile"
    return None if panel.is_enabled(board.config(home)) else "Polymetis is off already"


def _reloader():
    try:
        from hermes_cli.plugins_activation import reload_running_gateway
    except ImportError:
        return None
    return reload_running_gateway


def _can_reload(home: Path) -> str | None:
    if not _installed(home) or not panel.is_enabled(board.config(home)):
        return "Polymetis is not on in this profile"
    return None if _reloader() else "This Hermes cannot ask its gateway to load plugins again. Restart the gateway"


def _can_clear(home: Path) -> str | None:
    data = panel.data_dir(home)
    names = ("decisions.jsonl", "decisions.jsonl.1", "live.json")
    return None if data and any((data / n).exists() for n in names) else "Polymetis has no decision log here"


@actions.action("polymetis.install", "Install Polymetis", "polymetis",
                "This downloads Polymetis from GitHub (Lil-Clanky/polymetis) into this profile and turns it on. It "
                "starts in watch mode: it decides and logs each turn, and changes nothing a model gets.",
                available=_can_install)
def _install(args: dict, job: jobs.Job) -> dict:
    _hermes(job, ["plugins", "install", panel.REPO, "--enable"])
    return {"installed": _installed(job.home)}


@actions.action("polymetis.enable", "Turn on Polymetis", "polymetis", available=_can_enable)
def _enable(args: dict, job: jobs.Job) -> dict:
    _hermes(job, ["plugins", "enable", panel.PLUGIN])
    return {"enabled": panel.is_enabled(board.config(job.home))}


@actions.action("polymetis.disable", "Turn off Polymetis", "polymetis",
                "Hermes unloads Polymetis from this profile's running gateway at once. Chats open in a terminal (CLI or "
                "TUI) keep it until they end. Its settings and its log stay.", available=_can_disable)
def _disable(args: dict, job: jobs.Job) -> dict:
    _hermes(job, ["plugins", "disable", panel.PLUGIN])
    return {"enabled": panel.is_enabled(board.config(job.home))}


@actions.action("polymetis.reload", "Start now", "polymetis",
                "The gateway of this profile loads its plugins again, so the experiment starts there for new sessions. "
                "Running sessions keep their group. Chats open in a terminal (CLI or TUI) start it at their next start.",
                available=_can_reload)
def _reload(args: dict, job: jobs.Job) -> dict:
    job.say("Asking the gateway of this profile to load its plugins again")
    answer = _reloader()()  # Hermes's own reload, for the request's profile: its context came along to this thread
    if answer and answer.get("reloaded"):
        job.say("The gateway loaded its plugins again.")
        return {"reloaded": True}
    if answer is not None:
        raise jobs.JobError(f"The gateway refused to load its plugins again: {answer.get('error') or 'no reason given'}. "
                            "Restart it: hermes gateway restart")
    raise jobs.JobError("No gateway of this profile answered, so none runs Polymetis now. The experiment starts when "
                        "the gateway starts")


@actions.action("polymetis.clear_decisions", "Clear the decision log", "polymetis",
                "This deletes Polymetis's decision log and running turns in this profile, which this view and hermes "
                "polymetis report count. It cannot be undone. Polymetis logs new turns again while log is on.",
                available=_can_clear)
def _clear(args: dict, job: jobs.Job) -> dict:
    found = panel.clear_decisions(job.home)
    job.say(f"Deleted: {', '.join(found['deleted']) or 'nothing'}")
    if found["failed"]:
        raise jobs.JobError(f"{', '.join(found['failed'])} could not be deleted: a process holds it. Try again in a "
                            "moment")
    return found
