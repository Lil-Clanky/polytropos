"""Local models for the dashboard (docs/dev/local-models.md): the runtimes on this machine, Ollama and Hermes's own
llama.cpp server, with their models, fit and tool check; FreeLLMAPI's catalog with what it says about each model; RAM
advice for a download; and the router settings that add a local upstream. The routes and actions call these
functions, and the tests give them fakes. A runtime's key stays in this process: no answer carries it."""

import contextlib
import copy
import http.client
import importlib
import json
import re
import shutil
import struct
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlsplit

from . import board, settings, state
from ._shared import canary, guard, hermes_runtime, paths

GB = 1024**3
RESERVE = 4 * GB  # what guard.fits keeps for the system
OLLAMA = "http://127.0.0.1:11434"
WINDOWS = (8192, 16384, 32768, 65536, 131072)  # the window presets the actions take
WINDOW = 32768
SMALL = "llama3.2:3b"  # a small chat model that passes every tool check of the public matrix [124]
FLOOR = 64_000  # Hermes refuses a model with a smaller window (the router's config.FLOOR)
ROUTERS = ("auto", "auto:fast", "auto:smart", "fusion")  # FreeLLMAPI picks the model for these per request
ALIASES = ("claude-opus-4-5", "claude-sonnet-4-5", "claude-haiku-4-5")  # FreeLLMAPI's Claude-shaped slots
DEFAULT_ROUTES = {"simple": ["freellmapi/auto:fast"], "complex": ["freellmapi/auto:smart"]}
DEFAULT_CLASSIFIER = "freellmapi/auto:fast"
BUSY = ("Polytropos is installing, updating or changing settings in another command right now. "
        "Try again when it ends.")
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,150}(?::[A-Za-z0-9._-]{1,80})?")
_SLOT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}/[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,200}")
_own_lock = threading.RLock()


class Refused(Exception):
    """A change that cannot be made, with the sentence to show."""


class Matching:
    """Argument values an action allows by a check instead of a list: actions.check_args asks `value in allowed`, and
    a refusal names the description."""

    def __init__(self, check: Callable[[str], bool], description: str):
        self.check, self.description = check, description

    def __contains__(self, value) -> bool:
        return isinstance(value, str) and bool(self.check(value))

    def __iter__(self):
        return iter((self.description,))


def model_name(value: str) -> bool:
    """An Ollama model name, such as qwen3:8b or hf.co/user/repo:Q4_K_M; never an option or a path upwards."""
    return bool(_MODEL.fullmatch(value)) and ".." not in value


def slot_name(value: str) -> bool:
    return bool(_SLOT.fullmatch(value)) and ".." not in value


def local_root(url: str) -> str | None:
    """The root of an Ollama on this machine: http on a loopback address, nothing in the URL but a port and /v1."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname
    if parts.scheme != "http" or host not in ("127.0.0.1", "localhost", "::1") or parts.username or parts.password \
            or parts.query or parts.fragment or parts.path.rstrip("/") not in ("", "/v1"):
        return None
    return f"http://{'[::1]' if host == '::1' else host}:{port or 11434}"


def _gb(value: int | None) -> str:
    """Decimal gigabytes, as the page writes them, so one sentence never holds two sizes of the same file."""
    return "unknown" if value is None else f"{value / 1e9:.1f} GB"


# --- this machine's memory

def _windows_memory() -> tuple[int, int] | None:
    """Total and available RAM in bytes, from GlobalMemoryStatusEx."""
    import ctypes

    class MemoryStatusEx(ctypes.Structure):  # MEMORYSTATUSEX; the five fields after ullAvailPhys are not read
        _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32), ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64), ("rest", ctypes.c_uint64 * 5)]

    status = MemoryStatusEx(dwLength=ctypes.sizeof(MemoryStatusEx))
    try:
        ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    except (AttributeError, OSError):  # not Windows
        return None
    return (status.ullTotalPhys, status.ullAvailPhys) if ok else None


def _mac_available(run) -> int | None:
    try:
        out = run(["/usr/bin/vm_stat"], capture_output=True, text=True, timeout=2, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    page = re.search(r"page size of (\d+) bytes", out)
    pages = [int(m[1]) for m in re.finditer(r"^Pages (?:free|inactive|speculative):\s+(\d+)", out, re.M)]
    return sum(pages) * int(page[1]) if page and pages else None


def ram(*, platform: str = sys.platform, run=subprocess.run, read_text=guard._read_file,
        windows: Callable[[], tuple[int, int] | None] = _windows_memory) -> dict:
    """{"total", "available"} in bytes; None for what this machine does not tell."""
    if platform == "win32":
        found = windows()
        return {"total": found[0], "available": found[1]} if found else {"total": None, "available": None}
    if platform == "darwin":
        return {"total": guard.total_ram_bytes(platform=platform, run=run), "available": _mac_available(run)}
    kb = guard._meminfo_kb(read_text, "MemAvailable")
    return {"total": guard.total_ram_bytes(platform=platform, read_text=read_text),
            "available": kb * 1024 if kb is not None else None}


def advice(size: int | None, kv: int | None, *, total: int | None, available: int | None, loaded: int = 0,
           platform: str = sys.platform, limits: guard.Limits | None = None, window: int | None = None) -> dict:
    """Whether a model fits this machine: "fits", "tight", "no" or "unknown", with a sentence. kv is its context
    memory at `window`, None when its layer numbers are not known. On Windows the guard's limit counts, a share of
    RAM in use."""
    if size is None or total is None:
        return {"verdict": "unknown", "need": None,
                "text": "Polytropos cannot tell whether it fits: it does not know " +
                        ("the model's size." if size is None else "this machine's RAM.")}
    need = size + (kv or 0)
    context = (f" with its context at {window:,} tokens" if window else " with its context") if kv else ""
    needs = f"It needs about {_gb(need)}{context}"
    later = "" if kv else " Its context memory adds to that; Polytropos knows how much after the download."
    if need + RESERVE > total:
        verdict, text = "no", (f"{needs}, and this machine has {_gb(total)} in all, of which Polytropos keeps "
                               f"{_gb(RESERVE)} for the system: it will not fit.")
    elif need + loaded + RESERVE > total:
        verdict, text = "tight", (f"{needs}. It fits only once the models loaded now ({_gb(loaded)}) are unloaded; "
                                  "Ollama unloads an idle model after 5 minutes.")
    elif available is not None and need > available:
        verdict, text = "tight", (f"{needs}, and {_gb(available)} is free now. Close other programs first, or the "
                                  "machine starts to swap and the memory guard pauses local turns.")
    elif platform == "win32" and limits and available is not None and \
            (use := round((total - available + need) * 100 / total)) >= limits.load_warning_pct:
        verdict, text = "tight", (f"{needs}. Loaded, it takes RAM use to about {use}%, and from "
                                  f"{limits.load_warning_pct}% the memory guard pauses local turns. The limit is under "
                                  "Settings, This machine.")
    elif available is None:
        verdict, text = "fits", f"{needs}, and this machine has {_gb(total)} in all: it fits."
    else:
        verdict, text = "fits", f"{needs}, and {_gb(available)} is free: it fits."
    return {"verdict": verdict, "need": need, "text": text + later}


def max_window(size: int | None, per_token: int | None, total: int | None, loaded: int = 0) -> int | None:
    """The largest window preset whose context still fits next to the model, or None."""
    if None in (size, per_token, total) or not per_token:
        return None
    room = total - RESERVE - loaded - size
    return max((w for w in WINDOWS if w * per_token <= room), default=None)


# --- Ollama

def cached_matrix(cache: Path | None = None) -> canary.Matrix | None:
    """The public stack-canary matrix as last downloaded, or None before the first download."""
    try:
        return canary.parse_matrix(json.loads((cache or paths.cache_dir() / "canary-matrix.json").read_text()))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def tool_check(slot: str | None, version: str | None, model: str, matrix: canary.Matrix | None,
               results: dict) -> tuple[str | None, str]:
    """(pass, fail or None, where it comes from): a test on this machine wins over the public matrix."""
    if slot and results.get(slot) in ("pass", "fail"):
        return results[slot], "here"
    if version is None:
        return None, "down"
    if matrix is None:
        return None, "no matrix"
    verdict = matrix.verdict(version, model)
    return (verdict, "matrix") if verdict in ("pass", "fail") else (None, "not in matrix")


def _slot(upstream: str | None, name: str, places: dict) -> str | None:
    if not upstream:
        return None
    return next((f"{upstream}/{n}" for n in (name, name.removesuffix(":latest")) if f"{upstream}/{n}" in places),
                f"{upstream}/{name.removesuffix(':latest')}")


def _ints(model: dict, key: str) -> int | None:
    value = model.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def ollama(upstream: str | None, root: str, window: int, *, get: board.Get, post, total: int | None,
           places: dict, matrix, results: dict) -> tuple[dict, list[dict]]:
    """One Ollama: its runtime entry and its models. upstream is None for an Ollama the router does not use yet."""
    status, version = get(f"{root}/api/version", None, 2.0)
    running = status == 200 and isinstance(version, dict)
    number = version.get("version") if running else None
    runtime = {"kind": "ollama", "upstream": upstream, "url": root, "running": running, "version": number,
               "window": window, "loaded": []}
    if not running:
        return runtime, []
    _, tags = get(f"{root}/api/tags", None, 2.0)
    _, ps = get(f"{root}/api/ps", None, 2.0)
    loaded = [m for m in (ps or {}).get("models") or [] if isinstance(m, dict)] if isinstance(ps, dict) else []
    names = {board._tag(m.get("name") or m.get("model")) for m in loaded}
    loaded_bytes = sum(_ints(m, "size") or 0 for m in loaded)
    runtime["loaded"] = sorted(str(m.get("name") or m.get("model")) for m in loaded)
    rows = []
    for model in (tags or {}).get("models") or [] if isinstance(tags, dict) else []:
        if not isinstance(model, dict) or not (name := str(model.get("name") or model.get("model") or "")):
            continue
        size, info = _ints(model, "size"), post(f"{root}/api/show", {"model": name}) or {}
        per_token = guard.kv_cache_bytes(info.get("model_info") or {}, 1) if isinstance(info, dict) else None
        caps = info.get("capabilities") if isinstance(info, dict) and isinstance(info.get("capabilities"), list) else None
        kv = per_token * window if per_token and window else None
        is_loaded, slot = board._tag(name) in names, _slot(upstream, name, places)
        tools, source = tool_check(slot, number, name, matrix, results)
        details = model.get("details") if isinstance(model.get("details"), dict) else {}
        rows.append({
            "runtime": "ollama", "upstream": upstream, "slot": slot, "name": name, "size": size, "kv": kv,
            "window": window, "loaded": is_loaded,
            "fits": None if None in (size, kv, total) else is_loaded or guard.fits(size, kv, total, loaded_bytes),
            "max_window": max_window(size, per_token, total, 0 if is_loaded else loaded_bytes),
            "params": details.get("parameter_size"), "quantization": details.get("quantization_level"),
            "family": details.get("family"), "cloud": bool(board._CLOUD_TAG.search(name)),
            "embedding": ("embedding" in caps and "completion" not in caps) if caps else "embed" in name.lower(),
            "tool_calls": ("tools" in caps) if caps else None, "routes": places.get(slot, []) if slot else [],
            "tools": tools, "tools_source": source, "ollama": number})
    return runtime, rows


def best(rows: list[dict]) -> dict | None:
    """The pulled chat model to put first on the simple route: one that fits, calls tools and passed a tool check,
    then the largest."""
    usable = [r for r in rows if not r["cloud"] and not r["embedding"] and r["fits"] is not False]
    return max(usable, key=lambda r: (r["tools"] == "pass", r["tool_calls"] is not False, r["fits"] is True,
                                      r["size"] or 0), default=None)


def suggest(rows: list[dict], version: str | None, matrix) -> dict | None:
    """A small chat model to download while the running Ollama holds none [124]: SMALL, unless the public matrix says
    it fails its tool check on this Ollama version."""
    if version is None or any(not r["cloud"] and not r["embedding"] for r in rows):
        return None
    tools, source = tool_check(None, version, SMALL, matrix, {})
    return None if tools == "fail" else {"model": SMALL, "tools": tools, "tools_source": source}


def _same(a: Any, b: Any) -> bool:
    """One Ollama model: Ollama reads a name in any case, and without a tag as :latest."""
    return board._tag(a) == board._tag(b)


def placed(cfg: Any, name: str) -> list[str]:
    """The places the routes hold an Ollama model at, as "<route> #<place>", on any Ollama upstream."""
    ups = {up.name for up in board._ollama_upstreams(cfg)}
    return sorted({p for slot, found in board._routes_of(cfg).items() for p in found
                   if slot.partition("/")[0] in ups and _same(slot.partition("/")[2], name)})


def held_by(cfg: Any, config: dict | None, name: str) -> list[str]:
    """Besides the routes, what uses an Ollama model, which its deletion would quietly switch off: "classifier" when
    the router classifies with it, "memory" when memory recall searches by meaning with it."""
    out, classifier = [], cfg.classifier if cfg else None
    if classifier and classifier.upstream in {up.name for up in board._ollama_upstreams(cfg)} and \
            _same(classifier.model, name):
        out.append("classifier")
    store = board.dig(config or {}, "plugins.hermes-memory-store", {})
    if isinstance(store, dict) and str(store.get("embeddings", "off")).strip().lower() in ("on", "true", "yes", "1") \
            and _same(store.get("embedding_model"), name):
        out.append("memory")
    return out


# --- Hermes's own llama.cpp server

def _planned_windows() -> dict[str, int]:
    """The window Hermes's server gives each model when it loads it, from the presets file Hermes starts it with
    (0.23 and later). A model Hermes refuses has none."""
    try:
        from hermes_cli.local_runtime.presets import read_preset_decisions
        return {name: entry.window for name, entry in read_preset_decisions().items()
                if isinstance(entry.window, int) and not isinstance(entry.window, bool) and entry.window > 0}
    except Exception:  # an older Hermes, or outside Hermes
        return {}


def hermes_server(*, managed: Callable[[], tuple[str, str] | None] | None = None, get: board.Get = board.http_get,
                  planned: Callable[[], dict[str, int]] = _planned_windows) -> dict | None:
    """Hermes's own llama.cpp server while it runs: {"url", "answers", "models": [{"id", "state", "window"}]}. The
    window is the one the server granted a loaded model, else the one Hermes plans to give it, else None."""
    found = (managed or hermes_runtime.managed)()
    if not found:
        return None
    base, key = found
    status, body = get(f"{base}/models", key or None, 2.0)
    out = {"url": base, "answers": status == 200, "models": []}
    for m in (body or {}).get("data") or [] if status == 200 and isinstance(body, dict) else []:
        if isinstance(m, dict) and isinstance(m.get("id"), str):
            st = m.get("status") if isinstance(m.get("status"), dict) else {}
            out["models"].append({"id": m["id"], "state": str(st.get("value") or "unknown")})
    plans = planned() if out["models"] else {}
    for m in out["models"]:
        n_ctx = None
        if m["state"] in ("loaded", "ready"):  # the window it granted; autoload=false keeps an idle model unloaded
            _, props = get(f"{base}/props?model={quote(m['id'])}&autoload=false", key or None, 2.0)
            n_ctx = ((props or {}).get("default_generation_settings") or {}).get("n_ctx") \
                if isinstance(props, dict) else None
        m["window"] = n_ctx if isinstance(n_ctx, int) and n_ctx > 0 else plans.get(m["id"])
    return out


def _llamacpp_rows(server: dict | None, upstream, places: dict, results: dict) -> list[dict]:
    rows = []
    for m in (server or {}).get("models", []):
        slot = f"{upstream.name}/{m['id']}" if upstream else None
        tools, source = tool_check(slot, None, m["id"], None, results)
        rows.append({"runtime": "llamacpp", "upstream": upstream.name if upstream else None, "slot": slot,
                     "name": m["id"], "size": None, "kv": None, "window": upstream.context_window if upstream else
                     m.get("window"), "loaded": m["state"] in ("loaded", "ready"), "state": m["state"], "fits": None,
                     "max_window": None, "params": None, "quantization": None, "family": None, "cloud": False,
                     "embedding": False, "tool_calls": None, "routes": places.get(slot, []) if slot else [],
                     "tools": tools, "tools_source": "here" if source == "here" else "not tested"})
    return rows


# --- the boards the dashboard shows

def window_zero(cfg: Any) -> list[dict]:
    """Local upstreams with window 0 that a route uses: the router sends them nothing."""
    out = []
    for up in cfg.upstreams.values() if cfg else []:
        slots = sorted({f"{s.upstream}/{s.model}" for route in cfg.routes.values() for s in route
                        if s.upstream == up.name})
        if up.local and not up.context_window and slots:
            out.append({"upstream": up.name, "slots": slots, "window": WINDOW})
    return out


def local_board(cfg: Any, *, config: dict | None = None, get: board.Get = board.http_get, post=board.http_post,
                memory: Callable[[], dict] = ram, server: Callable[[], dict | None] = hermes_server,
                matrix: Callable[[], Any] = cached_matrix, results: Callable[[], dict] = canary.load_local_results,
                which=shutil.which, platform: str = sys.platform) -> dict:
    """The runtimes on this machine and their models, with what the router and memory recall do with them. config
    is the profile's config.yaml, for memory recall's model."""
    places, facts, verdicts, tested = board._routes_of(cfg), memory(), matrix(), results()
    runtimes, models = [], []
    ups = board._ollama_upstreams(cfg)
    for up in ups or [None]:  # without an Ollama upstream: the Ollama that may run on its usual port
        runtime, rows = ollama(up.name if up else None, guard.ollama_root(up.base_url) if up else OLLAMA,
                               up.context_window if up else 0, get=get, post=post, total=facts["total"],
                               places=places, matrix=verdicts, results=tested)
        runtime["installed"] = runtime["running"] or bool(which("ollama"))
        runtimes.append(runtime)
        models += rows
    llama = next((u for u in (cfg.upstreams.values() if cfg else []) if u.local and u.runtime == "llamacpp"), None)
    found = server()
    if found or llama:
        runtimes.append({"kind": "llamacpp", "upstream": llama.name if llama else None,
                         "url": (found or {}).get("url") or (guard.ollama_root(llama.base_url) if llama else None),
                         "running": bool(found and found["answers"]), "version": None,
                         "window": llama.context_window if llama else None,
                         "loaded": [m["id"] for m in (found or {}).get("models", []) if m["state"] in ("loaded", "ready")],
                         "installed": True})
        models += _llamacpp_rows(found, llama, places, tested)
    for row in models:
        row["held_by"] = held_by(cfg, config, row["name"]) if row["runtime"] == "ollama" else []
    running = next((rt for rt in runtimes if rt["kind"] == "ollama" and rt["running"]), None)
    return {"router": cfg is not None, "routes": list(cfg.routes) if cfg else [], "runtimes": runtimes,
            "models": models, "problems": window_zero(cfg), "ram": facts, "platform": platform,
            "install": _install_command(platform),
            "suggest": suggest([m for m in models if m["runtime"] == "ollama"], running["version"], verdicts)
            if running else None}


def _install_command(platform: str) -> str:
    from . import programs
    if platform == "darwin":
        return "hermes polytropos install --only ollama"
    return programs.WINDOWS_OLLAMA if platform == "win32" else programs.LINUX_OLLAMA


def _kind(model_id: str, name: str) -> str:
    if model_id in ROUTERS or model_id.startswith("auto:"):
        return "router"
    return "alias" if model_id in ALIASES or "slot (" in name else "model"


def cloud_board(cfg: Any, key: str | None, *, everything: bool = False, get: board.Get = board.http_get,
                results: Callable[[], dict] = canary.load_local_results, root: str | None = None) -> dict:
    """FreeLLMAPI's catalog with its details: name, window, owner, tool support and readiness, and the routes each
    model is in. Without everything: the models a request can use now, and those a route holds anyway. root is
    FreeLLMAPI's root as board.freellmapi_base reads it now; cfg's default upstream keeps the port of its import."""
    status, body = get(f"{root or board.freellmapi_url(cfg)}/v1/models", key, 3.0)
    if status != 200 or not isinstance(body, dict):
        return {"available": False, "reason": board._reason(status, key), "models": [], "counts": {}, "total": 0}
    places, tested, rows = board._routes_of(cfg), results(), []
    for m in body.get("data") or []:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str):
            continue
        name, window = str(m.get("name") or ""), _ints(m, "context_window") or _ints(m, "context_length")
        kind, reason = _kind(m["id"], name), m.get("unavailable_reason")
        # FreeLLMAPI says needsKey of a model it has turned off too: only its reason tells them apart
        status_word = "disabled" if reason == "disabled" else m.get("execution_status") or (
            "ready" if m.get("available") else reason or "unavailable")
        params = m.get("supported_parameters")
        slot = f"freellmapi/{m['id']}"
        rows.append({"id": m["id"], "slot": slot, "name": name, "owner": m.get("owned_by"), "kind": kind,
                     "status": str(status_word), "ready": status_word == "ready" or kind != "model" and
                     bool(m.get("available")), "window": window, "small": window is not None and window < FLOOR,
                     "tools": ("tools" in params) if isinstance(params, list) else None,
                     "tested": tested.get(slot), "routes": places.get(slot, [])})
    auto = next((i for i, r in enumerate(rows) if r["id"] == "auto"), None)
    if auto is not None:  # FreeLLMAPI's sort aliases: it takes them, but does not list them
        rows[auto + 1:auto + 1] = [{**rows[auto], "id": a, "slot": f"freellmapi/{a}", "name": "",
                                    "tested": tested.get(f"freellmapi/{a}"), "routes": places.get(f"freellmapi/{a}", [])}
                                   for a in ("auto:fast", "auto:smart") if not any(r["id"] == a for r in rows)]
    counts: dict[str, int] = {}
    for r in rows:
        if r["kind"] == "model":
            counts[r["status"]] = counts.get(r["status"], 0) + 1
    shown = rows if everything else [r for r in rows if r["ready"] or r["routes"]]
    return {"available": True, "models": shown, "counts": counts, "total": len(rows)}


def hermes_pressure(home: Path) -> dict | None:
    """Hermes's own verdict on memory, from its gateway's heartbeat: ok, elevated, critical or unknown."""
    try:
        from gateway.memory_status import collect_memory_status  # Hermes 0.23 and later
        found = collect_memory_status(home)
    except Exception:
        return None
    return {key: found.get(key) for key in ("pressure", "system_available_mb", "system_total_mb", "sampled_at")}


def machine(home: Path, *, platform: str = sys.platform, memory: Callable[[], dict] = ram,
            signals: Callable[[], guard.Signals] = guard.read_signals,
            hermes: Callable[[Path], dict | None] = hermes_pressure, which=shutil.which) -> dict:
    """This machine for the guard's settings: RAM, the guard's verdict and limits, Hermes's own verdict, the last
    doctor's sleep check, and whether the hold that keeps it awake can start here."""
    facts, sig = memory(), signals()
    verdict, limits = guard.judge(sig), guard.configured_limits(home) if platform == "win32" else None
    total, free = facts["total"], facts["available"]
    sleep = next((r for r in (board.last_doctor(home) or {}).get("results", [])
                  if isinstance(r, dict) and str(r.get("id", "")).split(".")[0] == "sleep"), None)
    tool = {"darwin": "caffeinate", "win32": None}.get(platform, "systemd-inhibit")
    return {"platform": platform, "ram": facts,
            "load_pct": round((total - free) * 100 / total) if total and free is not None else None,
            "guard": {"pressure": sig.pressure, "allowed": verdict.allowed, "reason": verdict.reason,
                      "limits": {"warning_pct": limits.load_warning_pct, "critical_pct": limits.load_critical_pct}
                      if limits else None},
            "hermes": hermes(home), "sleep": sleep,
            "awake": {"works": tool is None or bool(which(tool)), "needs": tool}}


# --- writing the router's settings

def _config_lock():
    """The lock Hermes's own dashboard holds while it changes config.yaml, else one of this module."""
    try:
        lock = getattr(importlib.import_module("hermes_cli.config_backend"), "CONFIG_MUTATION_LOCK", None)
    except Exception:  # not in this Hermes
        lock = None
    return lock or _own_lock


def plan(raw: Any, *, name: str, entry: dict, slot: str | None, freellmapi: str) -> dict:
    """The router section with the local upstream `name` added or updated, and `slot` first on the simple route.
    Setting upstreams replaces the router's defaults, so a section without them gets FreeLLMAPI's upstream, its
    routes and its classifier written out."""
    section = copy.deepcopy(raw) if isinstance(raw, dict) else {}
    ups = section.get("upstreams")
    if not isinstance(ups, dict):
        ups = {"freellmapi": {"base_url": f"{freellmapi}/v1", "api_key_env": "FREELLMAPI_API_KEY"}}
        section.setdefault("routes", copy.deepcopy(DEFAULT_ROUTES))
        section.setdefault("classifier", DEFAULT_CLASSIFIER)
    old = ups.get(name)
    if isinstance(old, dict) and (old.get("api_key_env") or not old.get("local") or
                                  old.get("runtime", entry["runtime"]) != entry["runtime"]):
        raise Refused(f"The router has an upstream named {name} that is something else. Change it in config.yaml.")
    ups[name] = {**(old if isinstance(old, dict) else {}), **entry}
    section["upstreams"] = ups
    if slot:
        routes = section.setdefault("routes", copy.deepcopy(DEFAULT_ROUTES))
        simple = [s for s in routes.get("simple") or [] if s != slot]
        routes["simple"] = [slot] + simple
    return section


def check(section: dict) -> None:
    """The router's own check, so a save never turns the router back to its defaults."""
    try:
        from polytropos_router.config import ConfigError, parse_config
    except ImportError:
        raise Refused("The polytropos-router plugin is not installed in this profile") from None
    try:
        parse_config(section)
    except ConfigError as error:
        raise Refused(f"The router would refuse these settings: {error}") from None


def save_router(home: Path, section: dict) -> list[str]:
    """Write the section's upstreams, routes and classifier into the profile's config.yaml, as Settings saves, and
    record the old values so uninstall puts them back. The keys that changed."""
    try:
        from hermes_cli.config import load_config, save_config
    except ImportError:
        raise Refused("This runs in Hermes's dashboard, which writes config.yaml") from None
    with contextlib.suppress(ImportError):
        from hermes_cli.config import format_managed_message, is_managed
        if is_managed():  # save_config would write nothing and say so on stderr only
            raise Refused(" ".join(format_managed_message("save settings").split()))
    with _config_lock():
        try:
            with state.lock():
                raw, config = board.config(home), load_config()
                old = settings.dig(raw, settings.ROUTER, {})
                old = old if isinstance(old, dict) else {}
                changed = [k for k in ("upstreams", "routes", "classifier") if k in section and section[k] != old.get(k)]
                for key in changed:
                    settings.put(config, f"{settings.ROUTER}.{key}", section[key])
                if changed:
                    save_config(config)
                    saved = state.load_state()
                    for key in changed:
                        state.record_config_change(saved, str(home), f"{settings.ROUTER}.{key}", old.get(key),
                                                   section[key])
                    state.save_state(saved)
        except state.Busy:
            raise Refused(BUSY) from None
    return changed


def forget(home: Path) -> None:
    """Drop the cached boards a change of models makes stale."""
    board.forget(("lm-local", str(home)), ("lm-cloud", str(home), False), ("lm-cloud", str(home), True),
                 ("lm-machine", str(home)), ("models", str(home)), ("status", str(home)))


_seen: dict[tuple, tuple[int, int] | None] = {}


def _stamp(home: Path) -> tuple[int, int] | None:
    try:
        found = (home / "config.yaml").stat()
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


def cached(home: Path, key: tuple, make: Callable[[], Any], ttl: float) -> Any:
    """board.cached, made anew once the profile's config.yaml changes: a route, a window or a limit saved in
    Settings shows in the Models view at once."""
    stamp = _stamp(home)
    if _seen.get(key, stamp) != stamp:
        board.forget(key)
    _seen[key] = stamp
    return board.cached(key, make, ttl=ttl)


# --- download and delete

def _fetch_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


REGISTRY = "https://registry.ollama.ai/v2"
WEIGHTS = "application/vnd.ollama.image.model"
HEAD = 1 << 19  # a GGUF file's layer numbers sit in its first few kB, before the tokenizer's long lists
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_GGUF_NUMBERS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


def gguf_metadata(head: bytes) -> dict:
    """The metadata at the head of a GGUF file (version 2 or later), as far as `head` reaches: its numbers, flags and
    strings by key, the keys Ollama's /api/show calls model_info. Arrays, such as the tokenizer's, are skipped."""
    if head[:4] != b"GGUF" or len(head) < 24 or struct.unpack_from("<I", head, 4)[0] < 2:
        return {}
    out, at = {}, 24

    def take(fmt: str):
        nonlocal at
        value = struct.unpack_from(fmt, head, at)[0]  # struct.error once the head ends
        at += struct.calcsize(fmt)
        return value

    def text() -> str:
        nonlocal at
        size = take("<Q")
        if at + size > len(head):
            raise struct.error("the head ends in this string")
        at += size
        return head[at - size:at].decode("utf-8", "replace")

    try:
        for _ in range(struct.unpack_from("<Q", head, 16)[0]):
            key, kind = text(), take("<I")
            if kind != 9:
                out[key] = text() if kind == 8 else take(_GGUF_NUMBERS[kind])
                continue
            item, count = take("<I"), take("<Q")  # an array: the type of its items, their number, the items
            if item == 8:
                for _ in range(count):
                    text()
            else:  # an array of arrays is a KeyError: nothing after it is read
                at += count * struct.calcsize(_GGUF_NUMBERS[item])
    except (struct.error, KeyError):
        pass  # the head ends here, or holds a type this does not read
    return out


def _read_head(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"Range": f"bytes=0-{HEAD - 1}"})
    with urllib.request.urlopen(request, timeout=10) as response:  # the registry redirects to its file store
        return response.read(HEAD)


def registry_model(name: str, *, fetch: Callable[[str], Any] = _fetch_json,
                   read: Callable[[str], bytes] = _read_head) -> dict:
    """What ollama.com's registry tells of a model before its download: {"size", "info"}. size is the download, info
    the metadata at the head of its weights, whose layer numbers give the memory its context takes. None and {} for
    a model from another registry, such as hf.co, or when the registry does not say."""
    model, _, tag = name.partition(":")
    if "/" in model and "." in model.split("/")[0]:
        return {"size": None, "info": {}}
    repo = model if "/" in model else f"library/{model}"
    try:
        layers = [layer for layer in fetch(f"{REGISTRY}/{repo}/manifests/{tag or 'latest'}")["layers"]
                  if isinstance(layer, dict)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
        return {"size": None, "info": {}}
    size = sum(layer["size"] for layer in layers if isinstance(layer.get("size"), int)) or None
    weights = next((layer["digest"] for layer in layers if layer.get("mediaType") == WEIGHTS
                    and _DIGEST.fullmatch(str(layer.get("digest")))), None)
    try:
        info = gguf_metadata(read(f"{REGISTRY}/{repo}/blobs/{weights}")) if weights else {}
    except (OSError, ValueError, http.client.HTTPException):
        info = {}
    return {"size": size, "info": info}


def ollama_root(cfg: Any) -> str:
    """The Ollama the router uses, else the one on Ollama's usual port."""
    up = next(iter(board._ollama_upstreams(cfg)), None)
    return guard.ollama_root(up.base_url) if up else OLLAMA


def ollama_window(cfg: Any) -> int:
    """The window the router gives Ollama's models, else the one ollama.add_local writes."""
    up = next(iter(board._ollama_upstreams(cfg)), None)
    return (up.context_window if up else 0) or WINDOW


def download_advice(home: Path, model: str, *, root: str = OLLAMA, window: int = WINDOW,
                    lookup: Callable[[str], dict] | None = None, memory: Callable[[], dict] | None = None,
                    loaded: Callable[[str], list] | None = None, platform: str = sys.platform) -> dict:
    """Before a download: the model's size and its context memory at `window`, from ollama.com's registry, against
    this machine's RAM, what is loaded and, on Windows, the guard's limit. When it will not fit at `window`, the
    largest window preset at which it does. The lookups default to this module's own, found when it runs."""
    found, facts = (lookup or registry_model)(model), (memory or ram)()
    size, per_token = found["size"], guard.kv_cache_bytes(found["info"], 1)
    kv = per_token * window if per_token else None
    busy = sum(m["size"] for m in (loaded or guard.ollama_loaded)(root) if isinstance(m.get("size"), int))
    limits = guard.configured_limits(home) if platform == "win32" else None
    out = advice(size, kv, total=facts["total"], available=facts["available"], loaded=busy, platform=platform,
                 limits=limits, window=window)
    smaller = max_window(size, per_token, facts["total"]) if out["verdict"] == "no" else None
    if smaller:
        out["text"] += f" With a window of {smaller:,} tokens it fits."
    return {"model": model, "size": size, "kv": kv, "window": window, "loaded": busy, "max_window": smaller, **out}


STAGES = {"pulling manifest": "Reading the model's manifest", "verifying sha256 digest": "Checking the download",
          "writing manifest": "Writing the manifest", "removing any unused layers": "Removing unused files",
          "success": "Downloaded"}


def _open(request, timeout: float):
    return board._opener().open(request, timeout=timeout)


def pull(root: str, name: str, say: Callable[[str], None], *, open_=_open) -> None:
    """Ollama's /api/pull, streamed: a line per stage and per tenth of a large file. RuntimeError with Ollama's
    words when it fails."""
    request = urllib.request.Request(f"{root}/api/pull", data=json.dumps({"model": name, "stream": True}).encode(),
                                     headers={"Content-Type": "application/json"})
    said, tenths = set(), {}
    try:
        with open_(request, 60) as response:
            for raw in response:
                try:
                    line = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(line, dict):
                    continue
                if line.get("error"):
                    raise RuntimeError(str(line["error"])[:300])
                status, total, done = str(line.get("status") or ""), _ints(line, "total"), _ints(line, "completed")
                if total and total >= 10 * 1024**2 and done is not None:
                    tenth = min(done * 10 // total, 10)
                    if tenths.get(status) != tenth:
                        tenths[status] = tenth
                        say(f"Downloading: {tenth * 10}% of {_gb(total)}")
                elif status and not re.fullmatch(r"pulling [0-9a-f]{6,}", status) and status not in said:
                    said.add(status)
                    say(STAGES.get(status, status[:200]))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Ollama answered HTTP {error.code}") from None
    except (OSError, http.client.HTTPException) as error:
        raise RuntimeError(f"Ollama stopped answering: {type(error).__name__}") from None


def delete(root: str, name: str, *, open_=_open) -> bool:
    """Ollama's /api/delete: True when it deleted the model, False when Ollama did not have it."""
    request = urllib.request.Request(f"{root}/api/delete", data=json.dumps({"model": name}).encode(),
                                     headers={"Content-Type": "application/json"}, method="DELETE")
    try:
        with open_(request, 30):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise RuntimeError(f"Ollama answered HTTP {error.code}") from None
    except (OSError, http.client.HTTPException) as error:
        raise RuntimeError(f"Ollama does not answer: {type(error).__name__}") from None
