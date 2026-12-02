"""The router's live turns for the dashboard (docs/dev/live.md), read from the turn files it writes next to its
traces. A profile sees only its own turns."""

import time
from pathlib import Path

from ._shared import livefiles

MAX_TURNS = 50  # the newest; a client polls every second while a turn runs


def turns(profile: str, folder: Path | None = None, now: float | None = None) -> dict:
    """{"turns": [...], "now": epoch seconds}: the turns of ``profile`` that still count, running ones first, then
    the newest first."""
    now = time.time() if now is None else now
    try:
        paths = list((folder or livefiles.folder()).glob(f"{livefiles.prefix(profile)}-*.json"))
    except OSError:
        paths = []
    found = [t for t in map(livefiles.read, paths) if t.get("profile") == profile and livefiles.kept(t, now)]
    found.sort(key=lambda t: (t.get("running") is not True, -_number(t.get("started"))))
    return {"turns": found[:MAX_TURNS], "now": now}


def _number(value) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0
