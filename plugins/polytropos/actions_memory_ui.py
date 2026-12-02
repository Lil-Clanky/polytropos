"""Actions of the Memory view (P2-memory-ui). memory.reindex: qmd indexes the notes folder again, its output the job's
log, so a failed index shows why. One run per profile at a time (jobs.py)."""

import shutil
import subprocess
from pathlib import Path

from . import actions, board, programs


def _index(home: Path) -> str | None:
    return board.dig(board.config(home), "plugins.entries.polytropos.settings.vault_index") or None


def _why_not(home: Path) -> str | None:
    if not _index(home):
        return "This profile has no notes folder"
    if not shutil.which("qmd"):
        return "qmd is not installed"
    return None


@actions.action("memory.reindex", "Index the notes again", "qmd", available=_why_not)
def reindex(args: dict, job) -> dict:
    index, qmd = _index(job.home), shutil.which("qmd")
    if not index or not qmd:
        raise actions.JobError(_why_not(job.home) or "qmd cannot run")
    job.say(f"$ qmd --index {index} update")
    try:
        child = subprocess.Popen([qmd, "--index", str(index), "update"], env=programs.child_env(),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as error:
        raise actions.JobError(f"qmd could not start: {type(error).__name__}") from error
    for line in child.stdout:
        job.say(line)
    job.code = child.wait()
    if job.code:
        raise actions.JobError(f"qmd ended with exit code {job.code}. The lines above say why.")
    return {"index": index}
