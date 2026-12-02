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
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlsplit

from . import board, settings, state
from ._shared import canary, guard, paths

GB = 1024**3
RESERVE = 4 * GB  # what guard.fits keeps for the system
OLLAMA = "http://127.0.0.1:11434"
WINDOWS = (8192, 16384, 32768, 65536, 131072)  # the window presets the actions take
WINDOW = 32768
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
    return "unknown" if value is None else f"{value / GB:.1f} GB"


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
           platform: str = sys.platform, limits: guard.Limits | None = None) -> dict:
    """Whether a model fits this machine: "fits", "tight", "no" or "unknown", with a sentence. kv is None before a
    download, while its context memory is not known. On Windows the guard's limit counts, a share of RAM in use."""
    if size is None or total is None:
        return {"verdict": "unknown", "need": None,
                "text": "Polytropos cannot tell whether it fits: it does not know " +
                        ("the model's size." if size is None else "this machine's RAM.")}
    need = size + (kv or 0)
    needs = f"It needs about {_gb(need)}" + (" with its context" if kv else "")
    later = "" if kv else " Its context memory adds to that; Polytropos knows how much after the download."
    if need + RESERVE > total:
        verdict, text = "no", (f"{needs}, and this machine has {_gb(total)} in all, of which Polytropos keeps 4 GB for "
                               "the system: it will not fit.")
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


# --- Hermes's own llama.cpp server

def _managed() -> tuple[str, str] | None:
    try:
        from hermes_cli.local_runtime.endpoint import managed_root  # Hermes 0.23 and later
    except Exception:  # an older Hermes, or outside Hermes
        return None
    return managed_root()


def managed_key() -> str | None:
    """The key of Hermes's own llama.cpp server, for a request from this process."""
    found = _managed()
    return (found[1] or None) if found else None


def hermes_server(*, managed: Callable[[], tuple[str, str] | None] = _managed, get: board.Get = board.http_get) -> \
        dict | None:
    """Hermes's own llama.cpp server while it runs: {"url", "answers", "models": [{"id", "state", "window"}]}."""
    found = managed()
    if not found:
        return None
    base, key = found
    status, body = get(f"{base}/models", key or None, 2.0)
    out = {"url": base, "answers": status == 200, "models": []}
    for m in (body or {}).get("data") or [] if status == 200 and isinstance(body, dict) else []:
        if isinstance(m, dict) and isinstance(m.get("id"), str):
            st = m.get("status") if isinstance(m.get("status"), dict) else {}
            out["models"].append({"id": m["id"], "state": str(st.get("value") or "unknown")})
    for m in out["models"]:
        if m["state"] in ("loaded", "ready"):  # the window it granted; autoload=false keeps an idle model unloaded
            _, props = get(f"{base}/props?model={quote(m['id'])}&autoload=false", key or None, 2.0)
            n_ctx = ((props or {}).get("default_generation_settings") or {}).get("n_ctx") \
                if isinstance(props, dict) else None
            m["window"] = n_ctx if isinstance(n_ctx, int) and n_ctx > 0 else None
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


def local_board(cfg: Any, *, get: board.Get = board.http_get, post=board.http_post, memory: Callable[[], dict] = ram,
                server: Callable[[], dict | None] = hermes_server, matrix: Callable[[], Any] = cached_matrix,
                results: Callable[[], dict] = canary.load_local_results, which=shutil.which,
                platform: str = sys.platform) -> dict:
    """The runtimes on this machine and their models, with what the router does with them."""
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
    return {"router": cfg is not None, "routes": list(cfg.routes) if cfg else [], "runtimes": runtimes,
            "models": models, "problems": window_zero(cfg), "ram": facts, "platform": platform,
            "install": _install_command(platform)}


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
                results: Callable[[], dict] = canary.load_local_results) -> dict:
    """FreeLLMAPI's catalog with its details: name, window, owner, tool support and readiness, and the routes each
    model is in. Without everything: the models a request can use now, and those a route holds anyway."""
    status, body = get(f"{board.freellmapi_url(cfg)}/v1/models", key, 3.0)
    if status != 200 or not isinstance(body, dict):
        return {"available": False, "reason": board._reason(status, key), "models": [], "counts": {}, "total": 0}
    places, tested, rows = board._routes_of(cfg), results(), []
    for m in body.get("data") or []:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str):
            continue
        name, window = str(m.get("name") or ""), _ints(m, "context_window") or _ints(m, "context_length")
        kind = _kind(m["id"], name)
        status_word = m.get("execution_status") or ("ready" if m.get("available") else
                                                    m.get("unavailable_reason") or "unavailable")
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
    """Drop the cached boards a change of models or settings makes stale."""
    board.forget(("lm-local", str(home)), ("lm-cloud", str(home), False), ("lm-cloud", str(home), True),
                 ("lm-machine", str(home)), ("models", str(home)), ("status", str(home)))


# --- download and delete

def _fetch_json(url: str) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())


def registry_size(name: str, *, fetch: Callable[[str], Any] = _fetch_json) -> int | None:
    """A model's download size from ollama.com's registry, read before the download. None for a model from another
    registry, such as hf.co, or when the registry does not say."""
    model, _, tag = name.partition(":")
    first = model.split("/")[0]
    if "/" in model and "." in first:
        return None
    url = f"https://registry.ollama.ai/v2/{model if '/' in model else 'library/' + model}/manifests/{tag or 'latest'}"
    try:
        layers = fetch(url)["layers"]
        return sum(layer["size"] for layer in layers if isinstance(layer.get("size"), int)) or None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException):
        return None


def ollama_root(cfg: Any) -> str:
    """The Ollama the router uses, else the one on Ollama's usual port."""
    up = next(iter(board._ollama_upstreams(cfg)), None)
    return guard.ollama_root(up.base_url) if up else OLLAMA


def download_advice(home: Path, model: str, *, root: str = OLLAMA, size_of: Callable[[str], int | None] = None,
                    memory: Callable[[], dict] = ram, loaded: Callable[[str], list] = guard.ollama_loaded,
                    platform: str = sys.platform) -> dict:
    """Before a download: the model's size from the registry against this machine's RAM, what is loaded and, on
    Windows, the guard's limit."""
    size, facts = (size_of or registry_size)(model), memory()
    busy = sum(m["size"] for m in loaded(root) if isinstance(m.get("size"), int))
    limits = guard.configured_limits(home) if platform == "win32" else None
    return {"model": model, "size": size, "loaded": busy, **advice(
        size, None, total=facts["total"], available=facts["available"], loaded=busy, platform=platform, limits=limits)}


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
