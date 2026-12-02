"""The router's daily tally (docs/dev/tally.md): one JSON file per profile in the ``tally`` folder next to the traces,
with what the router did per local day. The router writes it, the dashboard reads it. A file is named by a hash of
its profile, like the live turn files, so every profile can share the folder."""

import datetime as _dt
import hashlib
from pathlib import Path

from . import livefiles, paths

VERSION = 1
KEEP_DAYS = 400


def path(profile: str | None, state: Path | None = None) -> Path:
    return (state or paths.state_dir()) / "tally" / f"{livefiles.prefix(profile)}.json"


def read(file: Path) -> dict:
    """The file's object, or {} when it is missing or broken."""
    return livefiles.read(file)


def new_day() -> dict:
    """A day with nothing counted yet: the shape of every day in the file."""
    def tokens() -> dict:
        return {"in": 0, "out": 0, "est_in": 0, "unknown": 0}
    return {"requests": 0, "local": 0, "cloud": 0, "failed": 0, "cut": 0, "stopped": 0,
            "tokens": {"local": tokens(), "cloud": tokens()}, "served_by": {}, "providers": {}, "models": {},
            "classifier": {"calls": 0, "skipped": 0, "failed": 0}, "memory": {"stripped": 0, "dropped": 0},
            "ponytail_stripped": 0, "free_tokens": 0, "rescued": 0, "local_chats": {}, "local_streak": 0,
            "first": None, "last": None}


def chat_key(session: str) -> str:
    """A chat as the tally and the achievements keep it: a short hash of its session id, never the id itself."""
    return hashlib.sha256(session.encode("utf-8")).hexdigest()[:16]


def went_on(record: dict) -> bool:
    """FreeLLMAPI went on to another model: a failed hop names a model other than the one that answered."""
    via, hops = record.get("served_by"), record.get("hops")
    if not isinstance(via, str) or not via or not isinstance(hops, list):
        return False
    return any(isinstance(hop, dict) and isinstance(hop.get("model"), str) and hop["model"].lower() != via.lower()
               for hop in hops)


def rescued(record: dict) -> bool:
    """Another model answered after one failed, and the answer was not cut: the router went on to the next model (the
    answering slot is not among those it fell back from, else it kept a broken first answer), or FreeLLMAPI did."""
    slot, fell = record.get("slot"), record.get("fell_back_from")
    router = isinstance(fell, list) and bool(fell) and slot not in fell
    return record.get("ended") != "cut" and (router or went_on(record))


def merge(into: dict, day: dict, top: bool = True) -> dict:
    """Add ``day`` to ``into`` and return ``into``: counts add up, and of a day's own ``local_streak``, ``first`` and
    ``last`` the longest, the earliest and the latest win. A value of the wrong type is skipped, so a hand-edited file
    cannot break a reader."""
    for key, value in day.items():
        have = into.get(key)
        if top and key in ("first", "last"):
            new, old = _when(value), _when(have)
            if new is not None and (old is None or (new < old if key == "first" else new > old)):
                into[key] = value
        elif isinstance(value, dict):
            if not isinstance(have, dict):
                have = into[key] = {}
            merge(have, value, top=False)
        elif _count(value):
            have = have if _count(have) else 0
            into[key] = max(have, value) if top and key == "local_streak" else have + value
    return into


def _count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _when(value) -> _dt.datetime | None:
    """An ISO time with its offset, else None: a time without one cannot be compared with the others."""
    try:
        when = _dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else None
