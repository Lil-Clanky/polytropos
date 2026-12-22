"""The data behind the Polytropos tab in Hermes's web dashboard: the router's traces, the models, FreeLLMAPI's quota,
Polymetis's choices and the doctor's last run. Read-only, and without FastAPI, so the tests need no web server.

Everything here runs in the dashboard's process, not in the gateway: it sees files and local HTTP APIs, never the
router's memory. Each request opens a file, reads it and closes it, so Windows can still rotate it."""

import datetime as _dt
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from ._shared import canary, guard, paths
from .settings import shown_url

TRACES = "router-traces.jsonl"
DOCTOR_FILE = "doctor-last.json"
KINDS = ("all", "local", "cloud", "fallbacks", "errors")
HEALTH_TTL_S = 10.0
_CLOUD_TAG = re.compile(r"(?:^|[:-])cloud$")  # Ollama's cloud models run elsewhere, as in the router

Get = Callable[[str, str | None, float], tuple[int | None, Any]]


# --- HTTP and files

class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect ends as its HTTP error: the key goes to the configured address only


def _opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)


def http_get(url: str, key: str | None = None, timeout: float = 3.0) -> tuple[int | None, Any]:
    """GET a local JSON API: (status, body), (status, None) for an HTTP error, (None, None) when nothing answers.
    No proxy: these are services on this machine."""
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    opener = _opener()
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None
    except (OSError, ValueError, http.client.HTTPException):
        return None, None


def http_post(url: str, body: dict, timeout: float = 3.0) -> Any:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    opener = _opener()
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read() or b"null")
    except (OSError, ValueError, http.client.HTTPException):
        return None


_files: dict[str, tuple[tuple[int, int], list[dict]]] = {}  # path -> ((size, mtime), parsed lines)
_files_lock = threading.Lock()


def read_jsonl(path: Path) -> list[dict]:
    """The JSON objects of a JSON Lines file, oldest first. A cut-off or broken line is skipped. Parsed once per size
    and modification time."""
    try:
        stat = path.stat()
    except OSError:
        return []
    key = (stat.st_size, stat.st_mtime_ns)
    with _files_lock:
        hit = _files.get(str(path))
    if hit and hit[0] == key:
        return hit[1]
    try:
        with open(path, "rb") as handle:  # read and close at once: a writer on Windows can then move the file
            data = handle.read()
    except OSError:
        return []
    records = []
    for line in data.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    with _files_lock:
        _files[str(path)] = (key, records)
    return records


def _rotated(path: Path) -> list[dict]:
    return read_jsonl(path.with_name(path.name + ".1")) + read_jsonl(path)


def _yaml(path: Path) -> dict:
    try:
        from hermes_yaml import safe_load
    except ImportError:  # outside Hermes
        from yaml import safe_load
    try:
        data = safe_load(path.read_text(encoding="utf-8"))
    except Exception:  # missing or unreadable: an empty config
        return {}
    return data if isinstance(data, dict) else {}


def config(home: Path) -> dict:
    return _yaml(home / "config.yaml")


def dig(data: Any, dotted: str, default: Any = None) -> Any:
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            return default
        data = data[part]
    return data


def plugin_version(folder: Path) -> str | None:
    found = re.search(r"^version:\s*['\"]?([^'\"\s]+)", _text(folder / "plugin.yaml"), re.M)
    return found.group(1) if found else None


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


# --- the router's traces

def router_config(home: Path):
    """The router's settings as the router reads them, or None without the router plugin."""
    try:
        import importlib
        return importlib.import_module("polytropos_router.config").load_config(home)[0]
    except ImportError:
        return None


def is_local(cfg: Any, slot: str | None) -> bool:
    if not slot or cfg is None:
        return False
    upstream, _, model = slot.partition("/")
    up = cfg.upstreams.get(upstream)
    return bool(up and up.local and not _CLOUD_TAG.search(model))


def was_local(cfg: Any, record: dict) -> bool:
    """What the router wrote when the line has it; older lines are judged against today's config."""
    local = record.get("local")
    return local if isinstance(local, bool) else is_local(cfg, record.get("slot"))


def traces(profile: str, state: Path | None = None) -> list[dict]:
    """The trace lines of this profile, oldest first. Lines from before 0.4.0 name no profile; they count, marked."""
    path = (state or paths.state_dir()) / TRACES
    return [r for r in _rotated(path) if r.get("profile") in (None, profile)]


def _midnight(now: float, days_back: int = 0) -> float:
    day = _dt.datetime.fromtimestamp(now).date() - _dt.timedelta(days=days_back)
    return _dt.datetime.combine(day, _dt.time()).timestamp()


def _answered_by(record: dict) -> str:
    """The model that answered: FreeLLMAPI's model behind auto when it named one (not its cache), else the slot."""
    via = record.get("served_by")
    return via if isinstance(via, str) and "/" in via else record["slot"]


def summary(records: list[dict], cfg: Any, now: float, days: int = 7) -> dict:
    """Today's numbers, the reasons a local model was passed over, and a count per day for the last ``days`` days."""
    start = _midnight(now)
    today = [r for r in records if _num(r.get("time")) >= start]
    local = sum(1 for r in today if was_local(cfg, r))
    failed = sum(1 for r in today if r.get("error"))
    skips = Counter(_str(s.get("why")) for r in today for s in _list(r.get("skipped")) if isinstance(s, dict))
    classifier = [r["classifier_ms"] for r in today if isinstance(r.get("classifier_ms"), int)]
    tokens = Counter()
    for r in today:
        if isinstance(r.get("usage"), dict):
            tokens.update({k: v for k, v in r["usage"].items() if isinstance(v, int)})
    series = []
    for back in range(days - 1, -1, -1):
        lo, hi = _midnight(now, back), _midnight(now, back - 1)
        day = [r for r in records if lo <= _num(r.get("time")) < hi]
        series.append({"day": _dt.date.fromtimestamp(lo).isoformat(),
                       "local": sum(1 for r in day if was_local(cfg, r)),
                       "cloud": sum(1 for r in day if r.get("slot") and not was_local(cfg, r)),
                       "failed": sum(1 for r in day if r.get("error"))})
    turns = {(_str(r.get("session")), _str(r.get("turn"))) for r in today if _str(r.get("turn"))}
    return {
        "requests": len(today), "turns": len(turns), "local": local,
        "cloud": sum(1 for r in today if r.get("slot") and not was_local(cfg, r)),
        "failed": failed, "fallbacks": sum(1 for r in today if r.get("fell_back_from")),
        "retried": sum(1 for r in today if r.get("retried")),
        "skipped": dict(skips.most_common()),
        "memory": dict(Counter(r["memory"] for r in today if _str(r.get("memory")))),
        "classifier_ms": round(sum(classifier) / len(classifier)) if classifier else None,
        "tokens": {"in": tokens.get("in", 0), "out": tokens.get("out", 0)},
        "served_by": [{"name": n, "count": c} for n, c in Counter(
            _answered_by(r) for r in today if _str(r.get("slot"))).most_common(5)],
        "series": series,
    }


def log(records: list[dict], cfg: Any, kind: str = "all", skip: int = 0, limit: int = 50) -> dict:
    """The trace lines last written first, filtered by kind, each with whether its model was local. The tab pages with
    ``skip``, the number of rows it shows already, never by time: two requests can write their lines out of order,
    two lines can have the same time, and a clock can step back."""
    rows, more = [], False
    for record in reversed(records):
        local = was_local(cfg, record)
        keep = {"all": True, "local": local, "cloud": bool(record.get("slot")) and not local,
                "fallbacks": bool(record.get("fell_back_from") or record.get("failed")),
                "errors": bool(record.get("error"))}.get(kind, True)
        if not keep:
            continue
        if skip > 0:
            skip -= 1
            continue
        if len(rows) == limit:
            more = True
            break
        rows.append({**record, "local": local})
    return {"rows": rows, "more": more}


def _num(value: Any) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _strings(value: Any) -> list[str]:
    """The names in a list another program wrote, anything else left out."""
    return [item for item in _list(value) if _str(item)]


# --- models

def _ollama_upstreams(cfg: Any) -> list:
    return [up for up in (cfg.upstreams.values() if cfg else []) if up.local and up.runtime == "ollama"]


def _routes_of(cfg: Any) -> dict[str, list[str]]:
    """Each slot label, and the routes it is on with its place: {"ollama/llama3.2:3b": ["simple #1"]}."""
    places: dict[str, list[str]] = {}
    for route, slots in (cfg.routes.items() if cfg else []):
        for i, slot in enumerate(slots, 1):
            places.setdefault(f"{slot.upstream}/{slot.model}", []).append(f"{route} #{i}")
    return places


def _tag(name: Any) -> str:
    name = str(name or "").lower()
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


def local_models(cfg: Any, *, get: Get = http_get, post: Callable[[str, dict], Any] = http_post,
                 total_ram: Callable[[], int | None] = guard.total_ram_bytes,
                 verdicts: Callable[[str, str], str | None] | None = None) -> list[dict]:
    """The models of each local Ollama upstream: size, KV cache at the upstream's window, whether it fits next to
    what is loaded, whether it is loaded, its tool check and its places in the routes."""
    places, out, ram = _routes_of(cfg), [], total_ram()
    for up in _ollama_upstreams(cfg):
        root = guard.ollama_root(up.base_url)
        _, tags = get(f"{root}/api/tags", None, 2.0)
        _, ps = get(f"{root}/api/ps", None, 2.0)
        _, version = get(f"{root}/api/version", None, 2.0)
        loaded = [m for m in (ps or {}).get("models") or [] if isinstance(m, dict)] if isinstance(ps, dict) else []
        loaded_names = {_tag(m.get("name") or m.get("model")) for m in loaded}
        loaded_bytes = sum(m.get("size") or 0 for m in loaded if isinstance(m.get("size"), int))
        ollama_version = (version or {}).get("version") if isinstance(version, dict) else None
        for model in (tags or {}).get("models") or [] if isinstance(tags, dict) else []:
            if not isinstance(model, dict):
                continue
            name = str(model.get("name") or model.get("model") or "")
            size = model.get("size") if isinstance(model.get("size"), int) else None
            info = post(f"{root}/api/show", {"model": name}) or {}
            kv = guard.kv_cache_bytes(info.get("model_info") or {}, up.context_window) if up.context_window else None
            is_loaded = _tag(name) in loaded_names
            fits = None if None in (size, kv, ram) else (
                is_loaded or guard.fits(size, kv, ram, loaded_bytes))
            details = model.get("details") if isinstance(model.get("details"), dict) else {}
            label = next((f"{up.name}/{n}" for n in (name, name.removesuffix(":latest"))
                          if f"{up.name}/{n}" in places), f"{up.name}/{name}")
            out.append({"upstream": up.name, "name": name, "size": size, "kv": kv, "window": up.context_window,
                        "fits": fits, "loaded": is_loaded, "params": details.get("parameter_size"),
                        "quantization": details.get("quantization_level"), "family": details.get("family"),
                        "cloud": bool(_CLOUD_TAG.search(name)), "routes": places.get(label, []),
                        "tools": verdicts(ollama_version, name) if verdicts and ollama_version else None,
                        "ollama": ollama_version})
    return out


def matrix_verdicts(cache: Path | None = None) -> Callable[[str, str], str | None]:
    """The tool check of an Ollama model from the cached stack-canary matrix, without fetching it: pass or fail."""
    try:
        matrix = canary.parse_matrix(json.loads((cache or paths.cache_dir() / "canary-matrix.json").read_text()))
    except (OSError, ValueError, KeyError, TypeError):
        return lambda version, model: None
    return lambda version, model: matrix.verdict(version, model)


def cloud_models(base: str, key: str | None, *, get: Get = http_get) -> dict:
    """FreeLLMAPI's catalog, as its /v1/models lists it for the unified key."""
    status, body = get(f"{base}/v1/models", key, 3.0)
    if status != 200 or not isinstance(body, dict):
        return {"available": False, "reason": _reason(status, key), "models": []}
    rows = [m for m in body.get("data") or [] if isinstance(m, dict)]
    results = canary.load_local_results()
    return {"available": True, "models": [
        {"id": m.get("id"), "ready": m.get("available", m.get("execution_status", "ready") == "ready"),
         "status": m.get("execution_status") or ("ready" if m.get("available") else m.get("unavailable_reason")),
         "tools": results.get(f"freellmapi/{m.get('id')}")} for m in rows]}


def freellmapi_url(cfg: Any) -> str:
    """FreeLLMAPI's root on this machine: the router's freellmapi upstream, else its default port, read now."""
    up = cfg.upstreams.get("freellmapi") if cfg else None
    if up and up.base_url:
        root = up.base_url.rstrip("/")
        return root[:-3] if root.endswith("/v1") else root
    return f"http://127.0.0.1:{paths.freellmapi_port()}"


FREELLMAPI_ADDRESS = "plugins.entries.polytropos-router.upstreams.freellmapi.base_url"


def freellmapi_base(home: Path) -> str:
    """FreeLLMAPI's root for this profile in the dashboard: the address config.yaml sets, as the router reads it, else
    the port FreeLLMAPI uses now. The router's own default keeps the port of the moment it was imported, and the
    dashboard's process runs for days."""
    explicit = isinstance(dig(config(home), FREELLMAPI_ADDRESS), str)
    return freellmapi_url(router_config(home) if explicit else None)


def _reason(status: int | None, key: str | None) -> str:
    if status is None:
        return "FreeLLMAPI is not running"
    if status in (401, 403):
        return "FreeLLMAPI refused the key" if key else "No FREELLMAPI_API_KEY in this profile"
    if status == 404:
        return "This FreeLLMAPI version has no such endpoint"
    return f"FreeLLMAPI answered HTTP {status}"


# --- quota

def quota(base: str, key: str | None, *, get: Get = http_get) -> dict:
    """FreeLLMAPI's quota per pool and its providers. The key stays here: the browser gets the numbers only."""
    add_key = f"{shown_url(base)}/keys" if base.lower().startswith(("http://", "https://")) else None  # a tab link
    status, forecast = get(f"{base}/v1/quota-forecast", key, 3.0)
    if status != 200 or not isinstance(forecast, dict):
        return {"available": False, "reason": _reason(status, key), "add_key": add_key}
    _, providers = get(f"{base}/v1/providers", key, 3.0)
    pools = [p for p in forecast.get("pools") or [] if isinstance(p, dict)]
    return {"available": True, "generated_at": forecast.get("generated_at"),
            "threshold": forecast.get("low_balance_threshold"), "pools": pools,
            "providers": [p for p in (providers or {}).get("providers") or [] if isinstance(p, dict)]
            if isinstance(providers, dict) else [],
            "counts": (providers or {}).get("counts") if isinstance(providers, dict) else None,
            "add_key": add_key}


# --- Polymetis

def polymetis_dir(home: Path) -> Path | None:
    """Polymetis's data folder: Hermes names it after the plugin's key, so the hash is not fixed. The newest one."""
    return max(home.glob("plugin-data/agent-plugin-polymetis-*"), key=_mtime, default=None)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def skills(home: Path, now: float, days: int = 30) -> dict:
    """What Polymetis chose and what was used: level mix, tip hits, offered against used, unused skills."""
    folder = home / "plugins" / "polymetis"
    settings = dig(config(home), "plugins.entries.polymetis.settings", {})
    settings = settings if isinstance(settings, dict) else {}
    data = polymetis_dir(home)
    base = {"installed": folder.is_dir(), "version": plugin_version(folder),
            "apply": _strings(settings.get("apply")), "pin": _strings(settings.get("pin")),
            "block": _strings(settings.get("block"))}
    if data is None:
        return {**base, "records": 0, "recent": []}
    records = [r for r in _rotated(data / "decisions.jsonl") if _num(r.get("time")) >= now - days * 86400]
    last_per_chat: dict = {}
    for r in records:
        last_per_chat[_str(r.get("chat"))] = r
    tipped = [r for r in records if _strings(r.get("tip"))]
    # --- p2-polymetis-ui [84]: a tip held back (apply off, the ablation group) is no tip; "tips" counts sent ones only
    sent = [r for r in tipped if r.get("tip_given")]
    quiet = [r for r in tipped if not r.get("tip_given")]

    def hits(rows: list[dict]) -> int:
        return sum(1 for r in rows if set(_strings(r.get("tip"))) & set(_strings(r.get("used_skills"))))
    tips = {"tips": {"turns": len(sent), "hits": hits(sent)}, "would_tip": {"turns": len(quiet), "hits": hits(quiet)}}
    # --- end p2-polymetis-ui
    used = Counter(s for r in records for s in _strings(r.get("used_skills")))
    candidates = Counter(c[0] for r in records for c in _list(r.get("candidates"))
                         if isinstance(c, list) and c and _str(c[0]))
    index = index_names(data)
    span_days = (now - min(_num(r.get("time")) for r in records)) / 86400 if records else 0
    unused = [s for s in index if not used[s] and not candidates[s]] if span_days >= 14 else []
    return {**base, "records": len(records), "span_days": round(span_days, 1),
            "levels": dict(Counter(r["level"] for r in last_per_chat.values() if _str(r.get("level")))),
            "platforms": dict(Counter(r["platform"] for r in records if _str(r.get("platform")))),
            **tips,  # p2-polymetis-ui [84]
            "offered": sum(r.get("offered_skills") or 0 for r in records if isinstance(r.get("offered_skills"), int)),
            "used": sum(used.values()), "top_used": [{"name": n, "count": c} for n, c in used.most_common(8)],
            "index": len(index), "unused": unused[:20],
            "recent": [{**{k: r.get(k) for k in ("time", "platform", "level", "level_reason", "tip_given", "chosen",
                                                 "local", "outcome", "answered_by")},
                        "candidates": [c for c in _list(r.get("candidates")) if isinstance(c, list) and len(c) > 1],
                        "tip": _strings(r.get("tip")), "used_skills": _strings(r.get("used_skills"))}
                       for r in reversed(records[-30:])]}


def index_names(data: Path | None) -> list[str]:
    """The skill names in Polymetis's index files, sorted."""
    return sorted({s["name"] for f in (data.glob("index-*.json") if data else []) for s in _json_list(f)
                   if isinstance(s, dict) and _str(s.get("name"))})


def _json_list(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


# --- the doctor

def doctor_file(home: Path) -> Path:
    return home / "plugin-data" / "polytropos" / DOCTOR_FILE


def save_doctor(home: Path, results: list[dict], now: float | None = None) -> None:
    """Keep the last doctor run of a profile for the dashboard. Labels and details only, as the doctor prints them.
    A profile that does not exist yet gets no folder from this."""
    if not home.is_dir():
        return
    path = doctor_file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"time": now or time.time(), "results": results}), encoding="utf-8")
    os.replace(tmp, path)


def last_doctor(home: Path) -> dict | None:
    try:
        data = json.loads(doctor_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        return None
    counts = Counter(r.get("status") for r in data["results"] if isinstance(r, dict))
    return {**data, "counts": dict(counts)}


# --- status

_health: dict[tuple, tuple[float, Any]] = {}
_health_lock = threading.Lock()
_making: dict[tuple, threading.Lock] = {}
_dropped: dict[tuple, int] = {}  # key -> how often forget() dropped it


def cached(key: tuple, make: Callable[[], Any], ttl: float = HEALTH_TTL_S, now: Callable[[], float] = time.monotonic):
    """``make()``, kept for ``ttl`` seconds: each page polls, and a probe can take seconds. Requests that come
    together wait for one ``make()``."""
    with _health_lock:
        hit = _health.get(key)
        if hit and now() - hit[0] < ttl:
            return hit[1]
        making = _making.setdefault(key, threading.Lock())
    with making:
        with _health_lock:
            hit = _health.get(key)
            if hit and now() - hit[0] < ttl:
                return hit[1]
            dropped = _dropped.get(key, 0)
        value = make()
        with _health_lock:
            if _dropped.get(key, 0) == dropped:  # a forget() during make(): the change may be missing from value
                _health[key] = (now(), value)
    return value


def forget(*keys: tuple) -> None:
    """Drop cached values, so the next request makes them anew."""
    with _health_lock:
        for key in keys:
            _health.pop(key, None)
            _dropped[key] = _dropped.get(key, 0) + 1


def status(home: Path, key: str | None, *, get: Get = http_get, now: float | None = None,
           signals: Callable[[], guard.Signals] = guard.read_signals, hermes_version: str | None = None) -> dict:
    """The health cards: FreeLLMAPI, Ollama, the memory guard, memory, the versions and the doctor's last run."""
    now = time.time() if now is None else now
    cfg, data = router_config(home), config(home)
    base = freellmapi_base(home)
    code, live = get(f"{base}/livez", None, 2.0)
    _, ready = get(f"{base}/readyz", None, 2.0)
    freellmapi = {"url": shown_url(base), "running": code is not None, "healthy": code == 200,
                  "version": (live or {}).get("version") if isinstance(live, dict) else None,
                  "ready": (ready or {}).get("ready_upstreams") if isinstance(ready, dict) else None,
                  "reason": None if code == 200 else (ready or {}).get("reason") if isinstance(ready, dict) else
                  ("not running" if code is None else f"HTTP {code}"),
                  "key": bool(key)}
    ollama = []
    for up in _ollama_upstreams(cfg):
        root = guard.ollama_root(up.base_url)
        code, version = get(f"{root}/api/version", None, 2.0)
        _, ps = get(f"{root}/api/ps", None, 2.0)
        ollama.append({"upstream": up.name, "url": shown_url(root), "running": code == 200,
                       "version": (version or {}).get("version") if isinstance(version, dict) else None,
                       "loaded": [m.get("name") for m in (ps or {}).get("models") or [] if isinstance(m, dict)]
                       if isinstance(ps, dict) else []})
    try:
        verdict = guard.judge(sig := signals())
        guard_card = {"allowed": verdict.allowed, "reason": verdict.reason, "pressure": sig.pressure}
    except Exception as error:  # the guard's readings failed: say so, never crash the page
        guard_card = {"allowed": None, "reason": type(error).__name__, "pressure": None}
    records = traces(str(home))
    last = records[-1] if records else None
    router_folder = _plugin_folder(home, "polytropos-router")
    return {
        "time": now, "profile": str(home),
        "freellmapi": freellmapi, "ollama": ollama, "guard": guard_card,
        "router": {"default": dig(data, "model.provider") == "polytropos-router",
                   "installed": router_folder is not None,
                   "version": plugin_version(router_folder) if router_folder else None,
                   "traces": bool(cfg and cfg.save_traces), "last_trace": last and last.get("time"),
                   "trace_version": last and last.get("v"), "memory_mode": cfg.memory_to_cloud if cfg else None,
                   "trace_memory_mode": last and last.get("memory_mode")},
        "memory": {"provider": dig(data, "memory.provider") or None,
                   "vault": bool(dig(data, "plugins.entries.polytropos.settings.vault_index"))},
        "versions": {"polytropos": plugin_version(Path(__file__).parent), "hermes": hermes_version,
                     "polymetis": plugin_version(home / "plugins" / "polymetis")},
        "doctor": last_doctor(home),
    }


def _plugin_folder(home: Path, name: str) -> Path | None:
    """A plugin's folder in the profile by its manifest name; the pack installs the router as polytropos-router."""
    for base in (home / "plugins", home / "plugins" / "model-providers"):
        for folder in (base / name, base / name.replace("-", "_")):
            if (folder / "plugin.yaml").is_file():
                return folder
    return None
