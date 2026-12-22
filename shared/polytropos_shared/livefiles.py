"""The router's live turn files (docs/dev/live.md): one JSON file per turn in the ``live`` folder next to the traces.
The router writes them, the dashboard reads them. A name starts with a hash of the profile, so a reader opens only
the files of its own profile; the folder is shared by every profile, like the trace file."""

import hashlib
import json
from pathlib import Path

from . import paths

KEEP_S = 600.0  # a finished turn counts for 10 minutes after its last step
STALE_S = 1800.0  # a running turn without a step for 30 minutes died with its process
MAX_FILES = 200


def folder(state: Path | None = None) -> Path:
    return (state or paths.state_dir()) / "live"


def prefix(profile: str | None) -> str:
    return hashlib.sha256((profile or "").encode()).hexdigest()[:12]


def name(profile: str | None, session: str | None, turn: str) -> str:
    """The file of one turn: no session id or path in it, so it is safe as a file name on every system."""
    key = hashlib.sha256("\0".join((session or "", turn)).encode()).hexdigest()[:20]
    return f"{prefix(profile)}-{key}.json"


def read(path: Path) -> dict:
    """A turn file's object, or {} when it is gone or broken. Read and closed at once, so that on Windows the router
    can replace it."""
    try:
        with open(path, "rb") as handle:
            data = json.loads(handle.read())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def kept(turn: dict, now: float) -> bool:
    """Whether a turn still counts: a finished one for KEEP_S after its last step, a running one for STALE_S."""
    updated = turn.get("updated")
    if isinstance(updated, bool) or not isinstance(updated, (int, float)):
        return False
    return now - updated < (STALE_S if turn.get("running") is True else KEEP_S)
