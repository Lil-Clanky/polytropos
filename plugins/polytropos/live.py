"""The router's live turns for the dashboard (docs/dev/live.md), read from the turn files it writes next to its
traces, and which models answered each chat, from its traces. A profile sees only its own turns and traces."""

import re
import time
from pathlib import Path
from typing import Any

from . import board
from ._shared import livefiles

MAX_TURNS = 50  # the newest; a client polls every second while a turn runs
MAX_SESSIONS = 100
SESSION_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")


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


def session_ids(text: str) -> list[str]:
    """The session ids of a comma-separated list; ValueError for none, more than MAX_SESSIONS, or a malformed one."""
    ids = list(dict.fromkeys(part.strip() for part in text.split(",") if part.strip()))
    if not 1 <= len(ids) <= MAX_SESSIONS:
        raise ValueError(f"ids: give 1 to {MAX_SESSIONS} session ids, separated by commas")
    if not all(SESSION_ID.fullmatch(i) for i in ids):
        raise ValueError("ids: a session id has 1 to 128 letters, digits, '_', '.', ':' or '-'")
    return ids


def session_models(records: list[dict], ids: list[str], cfg: Any = None) -> dict:
    """{"sessions": {id: {"models": [{"model", "local", "requests"}], "last", "local_share"}}}: the models that
    answered the requests of each session, most requests first; ``last`` answered the newest one. A session without
    an answered request is left out. ``cfg`` tells older trace lines, which lack ``local``, where a model ran."""
    wanted, found = set(ids), {}
    for record in records:
        session, slot = record.get("session"), record.get("slot")
        if session not in wanted or not isinstance(slot, str) or not slot:
            continue
        via = record.get("served_by")
        model = via if isinstance(via, str) and "/" in via else slot  # FreeLLMAPI names the model behind auto
        local = record["local"] if isinstance(record.get("local"), bool) else board.is_local(cfg, slot)
        entry = found.setdefault(session, {"models": {}, "last": None, "at": float("-inf")})
        entry["models"].setdefault(model, {"model": model, "local": local, "requests": 0})["requests"] += 1
        if _number(record.get("time")) >= entry["at"]:
            entry["at"], entry["last"] = _number(record.get("time")), model
    sessions = {}
    for session, entry in found.items():
        rows = sorted(entry["models"].values(), key=lambda m: (-m["requests"], m["model"]))
        total = sum(m["requests"] for m in rows)
        sessions[session] = {"models": rows, "last": entry["last"],
                             "local_share": round(sum(m["requests"] for m in rows if m["local"]) / total, 3)}
    return {"sessions": sessions}


def _number(value) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0
