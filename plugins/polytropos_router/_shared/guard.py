"""Memory guard: host signals, a verdict, Ollama helpers and a watchdog."""

import dataclasses
import functools
import http.client
import json
import logging
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

GB = 1024**3
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Signals:
    pressure: str  # "normal" | "warning" | "critical" | "unknown"
    swap_bytes: int | None
    free_disk_bytes: int | None


@dataclass(frozen=True)
class Limits:
    max_swap_bytes: int = 4 * 1024**3
    min_free_disk_bytes: int = 5 * 1024**3
    # Untuned starting value for Linux PSI.
    psi_some_avg10: float = 10.0
    # Untuned starting values for Windows: the percentage of RAM in use (MEMORYSTATUSEX.dwMemoryLoad).
    load_warning_pct: int = 90
    load_critical_pct: int = 95


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""


def _read_file(path: str) -> str:
    return Path(path).read_text()


def _sysctl(run, key: str) -> str | None:
    try:
        done = run(["/usr/sbin/sysctl", "-n", key], capture_output=True, text=True, timeout=2, check=True)
        return done.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _mac_pressure(run) -> str:
    try:
        level = int(_sysctl(run, "kern.memorystatus_vm_pressure_level") or "")
    except ValueError:
        return "unknown"
    # same threshold as stack-canary: 2 and 3 are warning, 4 and above critical
    return "normal" if level <= 1 else "warning" if level < 4 else "critical"


def _mac_swap(run) -> int | None:
    match = re.search(r"\bused\s*=\s*(\d+(?:\.\d+)?)\s*([BKMGT])", _sysctl(run, "vm.swapusage") or "")
    return int(float(match[1]) * 1024 ** "BKMGT".index(match[2])) if match else None


def _linux_pressure(read_text, limits: Limits) -> str:
    try:
        text = read_text("/proc/pressure/memory")
    except OSError:
        return "unknown"
    avg = {m[1]: float(m[2]) for m in re.finditer(r"^(some|full) avg10=([\d.]+)", text, re.M)}
    if not avg:
        return "unknown"
    if avg.get("full", 0.0) >= limits.psi_some_avg10:
        return "critical"
    return "warning" if avg.get("some", 0.0) >= limits.psi_some_avg10 else "normal"


def _meminfo_kb(read_text, key: str) -> int | None:
    try:
        match = re.search(rf"^{key}:\s+(\d+)\s*kB", read_text("/proc/meminfo"), re.M)
    except OSError:
        return None
    return int(match[1]) if match else None


def _linux_swap(read_text) -> int | None:
    total, free = _meminfo_kb(read_text, "SwapTotal"), _meminfo_kb(read_text, "SwapFree")
    return (total - free) * 1024 if total is not None and free is not None else None


def _memory_status() -> tuple[int, int] | None:
    """Windows: the percentage of RAM in use and the total RAM in bytes, from GlobalMemoryStatusEx."""
    import ctypes

    class MemoryStatusEx(ctypes.Structure):  # MEMORYSTATUSEX; the six fields after ullTotalPhys are not read
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64), ("rest", ctypes.c_uint64 * 6)]

    status = MemoryStatusEx(dwLength=ctypes.sizeof(MemoryStatusEx))
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    except (AttributeError, OSError):  # not Windows
        return None
    return (status.dwMemoryLoad, status.ullTotalPhys) if ok else None


def _windows_pressure(memory_status, limits: Limits) -> str:
    status = memory_status()
    if status is None:
        return "unknown"
    load = status[0]
    return "critical" if load >= limits.load_critical_pct else "warning" if load >= limits.load_warning_pct else "normal"


def _free_disk(disk_path: Path | None) -> int | None:
    if disk_path is None:
        models = Path.home() / ".ollama" / "models"
        disk_path = models if models.exists() else Path.home()
    try:
        return shutil.disk_usage(disk_path).free
    except OSError:
        return None


# --- p2-local-models: the Windows limits from the profile's settings [137]
GUARD_KEYS = {"guard_load_warning_pct": "load_warning_pct", "guard_load_critical_pct": "load_critical_pct"}
_limits_read: dict[Path, tuple[int, Limits]] = {}


def _profile_home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # the profile Hermes bound to this request or process
        return Path(get_hermes_home())
    except Exception:  # outside Hermes
        from . import paths
        return paths.hermes_home()


def _whole(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 50 <= value <= 99


def configured_limits(home: Path | None = None) -> Limits:
    """The limits with the profile's own Windows thresholds (Settings, This machine), read again when config.yaml
    changes. The defaults when it sets none, or a pair that the settings would refuse."""
    path = (home or _profile_home()) / "config.yaml"
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return Limits()
    if (seen := _limits_read.get(path)) and seen[0] == stamp:
        return seen[1]
    limits = Limits()
    try:
        try:
            from hermes_yaml import safe_load  # Hermes reads YAML through ruamel; PyYAML is not one of its core dependencies
        except ImportError:
            from yaml import safe_load
        own = safe_load(path.read_text(encoding="utf-8")) or {}
        for key in ("plugins", "entries", "polytropos", "settings"):
            own = own.get(key) if isinstance(own, dict) else None
        values = {field: own[key] for key, field in GUARD_KEYS.items() if isinstance(own, dict) and _whole(own.get(key))}
        candidate = dataclasses.replace(limits, **values)
        if candidate.load_warning_pct < candidate.load_critical_pct:
            limits = candidate
    except Exception:  # no YAML reader here, or a broken file: the defaults
        pass
    _limits_read[path] = (stamp, limits)
    return limits
# --- end p2-local-models


def read_signals(*, platform: str = sys.platform, run=subprocess.run, read_text=_read_file,
                 memory_status=_memory_status, disk_path: Path | None = None, limits: Limits | None = None) -> Signals:
    if platform == "darwin":
        pressure, swap = _mac_pressure(run), _mac_swap(run)
    elif platform.startswith("linux"):
        pressure, swap = _linux_pressure(read_text, limits or Limits()), _linux_swap(read_text)
    elif platform == "win32":  # p2-local-models: without limits given, the profile's own [137]
        pressure, swap = _windows_pressure(memory_status, limits or configured_limits()), None  # no swap use here
    else:
        pressure, swap = "unknown", None
    return Signals(pressure, swap, _free_disk(disk_path))


def _gb(value: int) -> str:
    return f"{value / GB:.1f} GB"


def _problem(signals: Signals, limits: Limits, pressure_bad: tuple[str, ...]) -> str:
    if signals.pressure in pressure_bad:
        return f"memory pressure is {signals.pressure}"
    if signals.swap_bytes is not None and signals.swap_bytes > limits.max_swap_bytes:
        return f"swap use is {_gb(signals.swap_bytes)}"
    if signals.free_disk_bytes is not None and signals.free_disk_bytes < limits.min_free_disk_bytes:
        return f"free disk is {_gb(signals.free_disk_bytes)}"
    return ""


def judge(signals: Signals, limits: Limits = Limits()) -> Verdict:
    reason = _problem(signals, limits, ("warning", "critical"))
    return Verdict(not reason, reason)


def ollama_root(base_url: str) -> str:
    root = base_url.rstrip("/")
    return root[:-3] if root.endswith("/v1") else root


def _call(url: str, body: dict | None, timeout: float):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read() or b"{}")


_LOOKUP_ERRORS = (OSError, ValueError, AttributeError, KeyError, TypeError, http.client.HTTPException)


def _models(payload: dict) -> list[dict]:
    return [m for m in payload.get("models") or [] if isinstance(m, dict)]


def _size(model: dict) -> int | None:
    size = model.get("size")
    return size if isinstance(size, int) and not isinstance(size, bool) else None


def ollama_loaded(base_url: str, *, timeout: float = 2.0) -> list[dict]:
    try:
        return _models(_call(f"{ollama_root(base_url)}/api/ps", None, timeout))
    except _LOOKUP_ERRORS:
        return []


def ollama_unload(base_url: str, model: str, *, timeout: float = 5.0) -> bool:
    try:
        _call(f"{ollama_root(base_url)}/api/generate", {"model": model, "keep_alive": 0}, timeout)
    except _LOOKUP_ERRORS:
        return False
    return True


def kv_cache_bytes(model_info: dict, context: int) -> int | None:
    def find(suffix: str):
        return next((v for k, v in model_info.items() if k.endswith(suffix) and isinstance(v, int) and v > 0), None)

    layers, kv_heads = find(".block_count"), find(".attention.head_count_kv")
    embedding, heads = find(".embedding_length"), find(".attention.head_count")
    if None in (layers, kv_heads, embedding, heads):
        return None
    return 2 * layers * kv_heads * (embedding // heads) * context * 2


def fits(model_bytes: int, kv_bytes: int, total_ram_bytes: int, loaded_bytes: int, reserve_bytes: int = 4 * 1024**3) -> bool:
    # shortcut: rough estimate, the watchdog is the safety net; replace when coffee-vram or measurements say so
    return model_bytes + kv_bytes + loaded_bytes + reserve_bytes <= total_ram_bytes


def total_ram_bytes(*, platform: str = sys.platform, run=subprocess.run, read_text=_read_file,
                    memory_status=_memory_status) -> int | None:
    if platform == "darwin":
        try:
            return int(_sysctl(run, "hw.memsize") or "")
        except ValueError:
            return None
    if platform == "win32":
        status = memory_status()
        return status[1] if status else None
    kb = _meminfo_kb(read_text, "MemTotal")
    return kb * 1024 if kb is not None else None


def _tagged(name) -> str | None:
    """Ollama reads a name without a tag as <name>:latest. Case is ignored, so other capitals in a route still match."""
    if not isinstance(name, str):
        return None
    name = name.lower()
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def _listed(model: str, models: list[dict]) -> dict | None:
    return next((m for m in models if _tagged(model) in (_tagged(m.get("name")), _tagged(m.get("model")))), None)


@functools.cache  # once per process and model, the fit check runs on every request
def _warn_not_pulled(model: str) -> None:
    logger.warning("polytropos: the Ollama model %s is not pulled; the fit check refuses it", model)


def ollama_fit(base_url: str, model: str, context: int, *, total_ram: int | None, timeout: float = 2.0) -> bool | None:
    if total_ram is None:
        return None
    root = ollama_root(base_url)
    try:
        loaded = _models(_call(f"{root}/api/ps", None, timeout))
        if _listed(model, loaded):
            return True
        listed = _listed(model, _models(_call(f"{root}/api/tags", None, timeout)))
        if listed is None:
            _warn_not_pulled(model)
            return False
        size = _size(listed)
        info = _call(f"{root}/api/show", {"model": model}, timeout).get("model_info", {})
        kv = kv_cache_bytes(info, context)
        if size is None or kv is None:
            return None
        return fits(size, kv, total_ram, sum(_size(m) or 0 for m in loaded))
    except _LOOKUP_ERRORS:
        return None


class Watchdog:
    """Polls signals on a daemon thread and calls on_trip(reason) once on critical pressure or swap over the limit."""

    def __init__(self, limits: Limits = Limits(), *, interval_s: float = 2.0,
                 read: Callable[[], Signals] = read_signals, on_trip: Callable[[str], None]):
        self.limits, self.interval_s, self._read, self._on_trip = limits, interval_s, read, on_trip
        self.tripped: str | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            reason = _problem(self._read(), self.limits, ("critical",))
            if reason.startswith(("memory", "swap")):
                self.tripped = reason
                self._on_trip(reason)
                return

    def __enter__(self) -> "Watchdog":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
