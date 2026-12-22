"""Hand turn details from the plugin hooks to the router provider.

Both plugins carry their own copy of this module, so the store lives in sys.modules.
"""

import sys
import threading
import time
import types
from dataclasses import dataclass

MAX_ENTRIES = 512
MAX_AGE = 3600.0
# The polytropos plugin names each router request's session and turn in these headers (docs/dev/live.md); the router
# takes every X-Polytropos-* header out before it forwards a request.
SESSION_HEADER, TURN_HEADER, PLATFORM_HEADER = "X-Polytropos-Session", "X-Polytropos-Turn", "X-Polytropos-Platform"


@dataclass(frozen=True)
class TurnInfo:
    session_id: str
    platform: str
    user_text: str
    created: float
    turn_id: str = ""  # last and with a default: the other plugin's copy of this module may be older


def _store() -> types.ModuleType:
    store = sys.modules.setdefault("polytropos_bridge_store", types.ModuleType("polytropos_bridge_store"))
    if not hasattr(store, "lock"):
        # entries first: a reader that sees `lock` must also see `entries`
        store.__dict__.setdefault("entries", [])
        store.__dict__.setdefault("lock", threading.Lock())
    return store


_store()  # create the shared store at import time, before any threads use it


def _clear() -> None:
    store = _store()
    with store.lock:
        store.entries.clear()


def message_text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(
        part.get("text") or ""
        for part in content
        if isinstance(part, dict) and part.get("type") == "text"
    )


def remember_turn(info: TurnInfo) -> None:
    store = _store()
    with store.lock:
        store.entries.append(info)
        del store.entries[:-MAX_ENTRIES]


def set_emitter(profile: str, emit) -> None:
    """The polytropos plugin's ``ctx.emit_to_session`` for its profile: the router has no ctx of its own."""
    store = _store()
    with store.lock:
        store.__dict__.setdefault("emitters", {})[profile] = emit


def emitter(profile: str | None):
    """What sends a session event for ``profile``, or None when the polytropos plugin gave none."""
    emitters = getattr(_store(), "emitters", None)
    return emitters.get(profile) if isinstance(emitters, dict) and profile else None


def lookup_turn(last_user_text: str, *, now: float | None = None) -> TurnInfo | None:
    now = time.time() if now is None else now
    store = _store()
    with store.lock:
        candidates = [
            e for e in store.entries
            if now - e.created <= MAX_AGE
            and last_user_text.startswith(e.user_text)
            and (e.user_text or not last_user_text)
        ]
    return max(candidates, key=lambda e: e.created, default=None)
