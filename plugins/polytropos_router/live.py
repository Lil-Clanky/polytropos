"""What the router does while a turn runs, for the dashboard and the Desktop app (docs/dev/live.md).

Each turn is one small JSON file in the live folder next to the traces, replaced atomically, and the same object goes
to the session's Desktop viewers as the session event ``plugin.polytropos.route``. It holds no message text and no
keys, as the traces. Nothing here may fail or slow a request: every write and emit is guarded, and a turn is written
at most every 100 ms, except at the steps after which the router waits and at the end."""

import contextlib
import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from ._shared import bridge, livefiles

COALESCE_S = 0.1
MAX_STEPS = 200  # a long tool loop keeps its newest steps
PRUNE_S = 10.0  # one process clears old files at most this often
MUTE_S = 60.0  # an emitter that raised is left alone this long, so a failing emit stays off the hot path
WAITS = frozenset({"classifying", "decided", "trying", "routed", "waiting", "thinking", "answering"})  # written at once
CURRENT = frozenset({"trying", "thinking", "answering"})  # the steps that name the model at work
logger = logging.getLogger("hermes_plugins.polytropos_router")

_turns: dict[str, "_Turn"] = {}  # file name -> the turn, in every process that routes requests of it
_lock = threading.Lock()
_pruned = [0.0]
_mute: dict[int, float] = {}  # emitter -> until when it is left alone (monotonic), for good without a gateway


class _Turn:
    def __init__(self, folder: Path | None, name: str, data: dict):
        self.folder, self.name, self.data = folder, name, data
        self.t0 = time.monotonic()
        self.inflight = 0
        self.written = -COALESCE_S
        self.seq = self.saved = 0
        self.io = threading.Lock()  # one write or emit of this turn at a time, newest state last


class Request:
    """One router request of a turn. Its methods never raise."""

    def __init__(self, turn: _Turn | None):
        self._turn, self.started, self._ended = turn, time.monotonic(), False

    def route(self, tier: str, reason: str, model: str = "auto") -> None:
        """The turn's decision and the model Hermes asked for, also when a request reuses the decision and adds no
        step."""
        if self._turn is not None:
            with _lock:
                self._turn.data.update(tier=tier, reason=reason, model=model)

    def step(self, kind: str, slot: str | None = None, local: bool | None = None, why: str | None = None,
             detail: dict | None = None) -> None:
        if self._turn is not None:
            _add(self._turn, kind, slot, local, why, detail)

    def end(self, kind: str, slot: str | None = None, local: bool | None = None, why: str | None = None,
            usage: dict | None = None, ttft_ms: int | None = None, thinking_ms: int | None = None, **extra) -> None:
        """The request's last step: done, cut, stopped or failed, with its own numbers; the turn adds them up."""
        turn = self._turn
        if turn is None or self._ended:
            return
        self._ended = True
        try:
            now = time.monotonic()
            detail = {"end": True, "duration_ms": int((now - self.started) * 1000), "usage": usage,
                      "ttft_ms": ttft_ms, "thinking_ms": thinking_ms, **extra}
            with _lock:
                turn.inflight -= 1
                data = turn.data
                fields = {"running": turn.inflight > 0, "duration_ms": int((now - turn.t0) * 1000)}
                if usage:
                    fields["usage"] = {k: (data.get("usage") or {}).get(k, 0) + usage[k] for k in ("in", "out")}
                if thinking_ms is not None:
                    fields["thinking_ms"] = (data.get("thinking_ms") or 0) + thinking_ms
            _add(turn, kind, slot, local, why, {k: v for k, v in detail.items() if v is not None}, end=True,
                 fields=fields)
            _prune(turn.folder)
        except Exception as problem:
            logger.debug("polytropos-router: live end not recorded: %s", type(problem).__name__)


def begin(folder: Path | None, profile: str | None, turn: Any) -> Request:
    """Open the request's turn, or the turn it continues, and add its 'started' step. ``turn`` is the TurnInfo of the
    request, exact or guessed, or None: then the request is a turn of its own. ``folder`` None writes no file."""
    try:
        session = getattr(turn, "session_id", "") or None
        # an older copy of bridge.py in the other plugin makes turns without turn_id
        key = (getattr(turn, "turn_id", "") or f"m{int(turn.created * 1000)}") if turn else f"r{uuid.uuid4().hex[:12]}"
        name = livefiles.name(profile, session, key)
        now = time.time()
        with _lock:
            state = _turns.get(name)
            if state is None or state.folder != folder:
                state = _turns[name] = _Turn(folder, name, {
                    "turn": key, "session": session, "platform": getattr(turn, "platform", "") or None,
                    "profile": profile, "started": now, "updated": now, "phase": "started", "running": True,
                    "tier": None, "reason": None, "model": None, "slot": None, "local": None, "via": None,
                    "steps": [], "usage": None, "duration_ms": None, "ttft_ms": None, "thinking_ms": None})
            state.inflight += 1
            state.data["running"] = True
    except Exception as problem:
        logger.debug("polytropos-router: live turn not opened: %s", type(problem).__name__)
        return Request(None)
    request = Request(state)
    request.step("started")
    return request


def _add(turn: _Turn, kind: str, slot: str | None, local: bool | None, why: str | None, detail: dict | None, *,
         end: bool = False, fields: dict | None = None) -> None:
    try:
        now = time.monotonic()
        with _lock:
            data = turn.data
            t_ms = int((now - turn.t0) * 1000)
            data["steps"].append({"t_ms": t_ms, "kind": kind, "slot": slot, "local": local, "why": why,
                                  "detail": detail})
            del data["steps"][:-MAX_STEPS]
            data.update(fields or {}, phase=kind, updated=time.time())
            if kind in CURRENT:
                data["slot"], data["local"] = slot, local
            if kind in ("trying", "routed"):  # the model behind FreeLLMAPI's auto, once it says
                data["via"] = (detail or {}).get("via") if kind == "routed" else None
            if kind == "answering" and data["ttft_ms"] is None:
                data["ttft_ms"] = t_ms  # the turn's first answer: what the user waited for
            if not (end or kind in WAITS or now - turn.written >= COALESCE_S):
                return  # a step that the next one follows within moments goes out with it
            turn.written, turn.seq = now, turn.seq + 1
            seq, text = turn.seq, json.dumps(data)
        _flush(turn, seq, text)
    except Exception as problem:
        logger.debug("polytropos-router: live step not recorded: %s", type(problem).__name__)


def _flush(turn: _Turn, seq: int, text: str) -> None:
    with turn.io:
        if seq <= turn.saved:
            return  # a newer state went out already
        turn.saved = seq
        if turn.folder is not None:
            try:
                _replace(turn.folder / turn.name, text)
            except OSError as problem:
                logger.debug("polytropos-router: live file not written: %s", type(problem).__name__)
        _emit(turn.data.get("session"), turn.data.get("profile"), text)


def _emit(session: str | None, profile: str | None, text: str) -> None:
    emit = bridge.emitter(profile) if session else None
    if emit is None or _mute.get(id(emit), 0.0) > time.monotonic():
        return
    try:
        emit(session, "route", json.loads(text))
    except Exception as problem:  # a busy gateway or host channel: try again later; no gateway in this process: never
        _mute[id(emit)] = float("inf") if isinstance(problem, ImportError) else time.monotonic() + MUTE_S
        logger.debug("polytropos-router: session event not sent: %s", type(problem).__name__)


def _replace(path: Path, text: str, durable: bool = False) -> None:
    """Write ``path`` whole or not at all, so that a reader never sees half a turn. ``durable``: on disk before it takes
    the old file's place, so that a crash leaves one of the two whole (NTFS journals names, not data)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
        if durable:
            handle.flush()
            os.fsync(handle.fileno())
    for attempt in range(3):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: a reader has the file open for a moment
            if attempt == 2:
                with contextlib.suppress(OSError):
                    tmp.unlink()
                raise
            time.sleep(0.01)


def _prune(folder: Path | None) -> None:
    """Forget turns that no longer count, and remove the files that no longer count, of every profile, and the
    oldest beyond MAX_FILES. At most every PRUNE_S per process, at the end of a request."""
    now = time.time()
    with _lock:
        if now - _pruned[0] < PRUNE_S:
            return
        _pruned[0] = now
        for name, turn in list(_turns.items()):
            if not livefiles.kept(turn.data, now):
                del _turns[name]
    if folder is None:
        return
    alive = []
    for path in [*folder.glob("*.json"), *folder.glob(".*.tmp")]:
        try:
            mtime = path.stat().st_mtime
            if now - mtime >= livefiles.KEEP_S and (
                    path.suffix == ".tmp" or not livefiles.kept(livefiles.read(path), now)):
                path.unlink()
            elif path.suffix == ".json":
                alive.append((mtime, path))
        except OSError:
            continue  # gone already, or open in a reader on Windows: a later prune takes it
    for _, path in sorted(alive)[:-livefiles.MAX_FILES]:
        with contextlib.suppress(OSError):
            path.unlink()
