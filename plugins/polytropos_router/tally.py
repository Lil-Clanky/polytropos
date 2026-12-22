"""The daily tally (docs/dev/tally.md): what the router did per profile and local day, kept for 400 days, so lasting
numbers such as achievements and savings outlive the traces, which rotate within days.

One JSON file per profile, rewritten whole under a lock that holds across processes, by a thread of the router's
process about FLUSH_DELAY_S after a burst of requests, so no request waits for the disk. A count that cannot get the
lock within moments waits in memory for the next write, or for the process's exit."""

import atexit
import contextlib
import datetime as _dt
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

from ._shared import tallyfile
from .decisions import SAME_ROUTES
from .live import _replace

LOCK_WAIT_S = 0.05  # a write waits at most this long for another process's write
EXIT_WAIT_S = 2.0
FLUSH_DELAY_S = 2.0  # the requests of a tool loop go out in one write
logger = logging.getLogger("hermes_plugins.polytropos_router")

_pending: dict[Path, tuple[str | None, list[dict]]] = {}  # file -> (profile, trace records not counted yet)
_cache: dict[Path, tuple[tuple, dict]] = {}  # file -> (its stat after this process wrote it, its data)
_lock = threading.Lock()  # guards _pending
_writing = threading.Lock()  # one write per process at a time: a file lock does not order a process's own threads
_wakeup = threading.Event()  # counts wait for the writer thread
_writer: threading.Thread | None = None

if sys.platform == "win32":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:  # another process holds it
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # another process holds it
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def count(folder: Path, profile: str | None, record: dict) -> None:
    """Count one request, from its trace record, in the tally of ``profile`` in ``folder``. Never raises."""
    try:
        path = tallyfile.path(profile, folder)
        with _lock:
            _pending.setdefault(path, (profile, []))[1].append(record)
        _wake()
    except Exception as problem:
        logger.debug("polytropos-router: tally not written yet: %s", type(problem).__name__)


def _wake() -> None:
    global _writer
    _wakeup.set()
    with _lock:
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(target=_write_loop, name="polytropos-tally", daemon=True)
            _writer.start()


def _write_loop() -> None:
    while True:
        _wakeup.wait()
        _wakeup.clear()
        time.sleep(FLUSH_DELAY_S)
        try:
            drain()
        except Exception as problem:  # busy, or the disk refused: the counts wait for the next round
            logger.debug("polytropos-router: tally not written yet: %s", type(problem).__name__)
            _wakeup.set()


def drain(wait: float = LOCK_WAIT_S) -> None:
    """Write every count that waits, now."""
    for path in list(_pending):
        flush(path, wait)


def flush(path: Path, wait: float) -> None:
    """Write the counts that wait for ``path``. When the file is busy longer than ``wait`` seconds they keep waiting,
    and the error says why."""
    if not _writing.acquire(timeout=wait):
        raise TimeoutError("another thread writes the tally")
    try:
        with _lock:
            profile, records = _pending.pop(path, (None, []))
        if not records:
            return
        try:
            with _locked(path.with_suffix(".lock"), wait):
                data = _load(path, profile)
                for record in records:
                    _add(data, record)
                _prune(data)
                _replace(path, json.dumps(data, separators=(",", ":")), durable=True)  # 400 days hang on this file
                try:  # written: from here on nothing may count these records again
                    _cache[path] = (_stat(path), data)
                except OSError:
                    _cache.pop(path, None)
        except BaseException:
            _cache.pop(path, None)  # it can hold counts that never reached the file
            with _lock:
                newer = _pending.pop(path, (profile, []))[1]
                _pending[path] = (profile, records + newer)
            raise
    finally:
        _writing.release()


@atexit.register
def _at_exit() -> None:
    if _writing.acquire(timeout=EXIT_WAIT_S):  # the writer thread's write in flight ends first
        _writing.release()
    for path in list(_pending):
        with contextlib.suppress(Exception):
            flush(path, EXIT_WAIT_S)


def _forked() -> None:
    """A forked child writes only its own counts, with a thread of its own: those waiting are the parent's to write."""
    global _lock, _writing, _wakeup, _writer
    _pending.clear()
    _lock, _writing, _wakeup, _writer = threading.Lock(), threading.Lock(), threading.Event(), None


if hasattr(os, "register_at_fork"):  # Windows never forks
    os.register_at_fork(after_in_child=_forked)


@contextlib.contextmanager
def _locked(path: Path, wait: float):
    """An exclusive lock on ``path`` that holds across processes; TimeoutError when another holds it longer than
    ``wait`` seconds. The lock file stays: the tally itself is replaced on every write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + wait
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise TimeoutError("the tally is locked")
            time.sleep(0.005)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):  # closing the file releases the lock too
                _unlock(fd)
    finally:
        os.close(fd)


def _stat(path: Path) -> tuple:
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns, stat.st_size  # a replace makes a new file: another inode


def _load(path: Path, profile: str | None) -> dict:
    """The tally as the file holds it, from memory when this process wrote it last. A broken or foreign file is moved
    aside, never counted over."""
    try:
        stat = _stat(path)
    except FileNotFoundError:
        return _fresh(profile)
    hit = _cache.get(path)
    if hit and hit[0] == stat:
        return hit[1]
    with open(path, "rb") as handle:  # read and closed at once, so a reader on Windows never blocks a replace
        raw = handle.read()
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if isinstance(data, dict) and data.get("v") == tallyfile.VERSION and data.get("profile") == profile \
            and isinstance(data.get("days"), dict):
        return data
    os.replace(path, path.with_name(f"{path.name}.broken-{int(time.time())}"))
    return _fresh(profile)


def _fresh(profile: str | None) -> dict:
    return {"v": tallyfile.VERSION, "profile": profile, "streak": 0, "days": {}}


def _add(data: dict, record: dict) -> None:
    when = record.get("time")
    if isinstance(when, bool) or not isinstance(when, (int, float)):
        return
    stamp = _dt.datetime.fromtimestamp(when).astimezone()  # the local day, and its offset for first and last
    day = data["days"].get(key := stamp.date().isoformat())
    if not isinstance(day, dict):
        day = data["days"][key] = tallyfile.new_day()
    tallyfile.merge(day, _delta(record, stamp.isoformat(timespec="seconds")))
    if record.get("slot"):  # a model took it: a cloud model ends the run of local ones, a failure does not
        streak = data["streak"] = (_number(data.get("streak")) + 1) if record.get("local") is True else 0
        day["local_streak"] = max(_number(day.get("local_streak")), streak)


def _delta(record: dict, at: str) -> dict:
    """What one request adds to its day."""
    delta = {"requests": 1, "first": at, "last": at}
    if record.get("ended") in ("failed", "cut", "stopped"):
        delta[record["ended"]] = 1
    model = record.get("model")
    delta["models"] = {model if isinstance(model, str) and model else "auto": 1}
    slot = record.get("slot")
    if isinstance(slot, str) and slot:
        where = "local" if record.get("local") is True else "cloud"
        via = record.get("served_by")
        served = via if isinstance(via, str) and "/" in via else slot  # FreeLLMAPI names the model behind auto
        delta.update({where: 1, "served_by": {served: 1}, "providers": {served.partition("/")[0]: 1}})
        usage = record.get("usage")
        if isinstance(usage, dict) and all(_number(usage.get(k), None) is not None for k in ("in", "out")):
            delta["tokens"] = {where: {"in": usage["in"], "out": usage["out"]}}
            if where == "cloud" and slot.startswith("freellmapi/"):  # Free Lunch: FreeLLMAPI's own counts
                delta["free_tokens"] = usage["in"] + usage["out"]
        else:  # the upstream sent no counts: the router's estimate of what went in
            delta["tokens"] = {where: {"unknown": 1, "est_in": _number(record.get("tokens_est"))}}
        if tallyfile.rescued(record):
            delta["rescued"] = 1
        session = record.get("session")
        if where == "local" and isinstance(session, str) and session:  # Open Weights Pilgrim counts each chat once
            delta["local_chats"] = {tallyfile.chat_key(session): 1}
    why = record.get("classifier_why")
    if why == SAME_ROUTES:
        delta["classifier"] = {"skipped": 1}
    elif "classifier_ms" in record and why not in ("guard", "fit"):  # guard and fit: no call went out
        delta["classifier"] = {"calls": 1, "failed": int(record.get("reason") == "classifier_error")}
    if record.get("memory") in ("stripped", "dropped"):
        delta["memory"] = {record["memory"]: 1}
    if record.get("ponytail") == "stripped":
        delta["ponytail_stripped"] = 1
    return delta


def _prune(data: dict) -> None:
    oldest = (_dt.date.today() - _dt.timedelta(days=tallyfile.KEEP_DAYS - 1)).isoformat()
    for key in [k for k in data["days"] if k < oldest]:
        del data["days"][key]


def _number(value, default=0):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else default
