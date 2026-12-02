"""p2-polymetis-ui: what the Polymetis view, its cards, the doctor and `hermes polytropos status` read from Polymetis.

Polymetis's own code decides: its settings parser, report, search and explain(), imported from the profile's plugin
folder as its panel contract describes (docs/poly-panel.md in Polymetis), so the tab and `hermes polymetis report`
give the same numbers. Its files (decisions.jsonl, status.json, live.json, index-<platform>.json) hold names, scores,
counts and hashes, never message text. Everything here reads, except clear_decisions(). No FastAPI, so the tests
need no web server. The dashboard's contract for these routes: docs/dev/polymetis-ui.md."""

import datetime
import hashlib
import importlib
import importlib.util
import json
import math
import os
import re
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from . import board
from .settings import NAME, POLYMETIS, POLYMETIS_DEFAULTS

PLUGIN = "polymetis"
REPO = "Lil-Clanky/polymetis"
INSTALL = f"hermes plugins install {REPO} --enable"
UPDATE = "hermes plugins update polymetis"
PACK_NOTE = ("The pack install pins Polymetis, and Hermes's update leaves a pinned plugin as it is. Run the pack install "
             "again with the hermes-pack.yaml of this Polytropos release.")
REINSTALL = f"hermes plugins install {REPO} --force"  # Hermes keeps a pack pin on it, and re-clones an unpinned install
ENABLE = "hermes plugins enable polymetis"
DISABLE = "hermes plugins disable polymetis"
PACK_UPDATE = "hermes plugins pack install --force polytropos/hermes-pack.yaml"  # the README's pack install
DAY = 86400.0
MESSAGE_MAX = 4000  # characters of a message to try
LOG_PAGE = 50  # the routing log's first page: 51-view-log.js asks /traces?limit=50
MODULES = ("config", "search", "decide", "catalog", "log", "report")
LEVELS = ("none", "lean", "full")
# the fields of a log line the page may show: names, scores, counts and hashes, as Polymetis's README lists them
LOG_FIELDS = ("time", "session", "chat", "turn", "turn_id", "platform", "provider", "model", "answered_by", "level",
              "level_reason", "arm", "apply", "min_score", "max_tips", "pin", "offered_skills", "offered_tools",
              "candidates", "tip", "tip_given", "local", "chosen", "used_skills", "used_tools", "tool_errors",
              "api_calls", "tokens_in", "tokens_out", "duration_ms", "outcome", "correction", "repeat")
EXTRA_PLATFORMS = {"subagent": "Subagent (delegate_task)", "tui": "TUI", "desktop": "Desktop"}
RUNTIME = "no request of this process"  # status.json's local_tools problem, found while the process ran
UNQUOTED = ("ablation.until: put the date in quotes, as \"YYYY-MM-DD\". Hermes copies its config through JSON for "
            "every new session, and a YAML date makes every new session fail")


class Unavailable(Exception):
    """What the page asked for cannot be answered for this profile now; the message says why, in words to show."""


# --- small readers for values another program wrote

def _s(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _n(value: Any) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _names(value: Any) -> list[str]:
    return [v for v in value if _s(v)] if isinstance(value, list) else []


def _read_json(path: Path) -> Any:
    try:  # read and close at once: Polymetis renames over these files, which fails on Windows while one is open
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


# --- Polymetis's own code, from this profile's plugin folder

_imports: dict[str, tuple[tuple, dict | None]] = {}
_imports_lock = threading.Lock()


def folder(home: Path) -> Path | None:
    return board._plugin_folder(home, PLUGIN)


def _signature(root: Path) -> tuple:
    out = []
    for path in sorted(root.glob("*.py")) + [root / "plugin.yaml"]:
        try:
            stat = path.stat()
        except OSError:
            continue
        out.append((path.name, stat.st_size, stat.st_mtime_ns))
    return tuple(out)


def _import(root: Path) -> dict:
    """The contract's recipe: Polymetis imported afresh under a package name of this folder's own, so an update
    is picked up and two profiles never share a module. An import registers no hooks and writes nothing."""
    package = "polymetis_panel_" + hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:12]
    for key in [k for k in sys.modules if k == package or k.startswith(package + ".")]:
        del sys.modules[key]
    spec = importlib.util.spec_from_file_location(package, root / "__init__.py",
                                                  submodule_search_locations=[str(root)])
    sys.modules[package] = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(sys.modules[package])
    except BaseException:
        sys.modules.pop(package, None)
        raise
    found = {}
    for name in MODULES:
        try:
            found[name] = importlib.import_module(f"{package}.{name}")
        except Exception:  # a module this Polymetis does not have: the features that need it say so
            continue
    return found


def modules(home: Path) -> dict | None:
    """Polymetis's modules by name, from the profile's plugin folder, imported again when a file there changed. None
    when it is not installed or does not import."""
    root = folder(home)
    if root is None:
        return None
    signature = _signature(root)
    with _imports_lock:
        hit = _imports.get(str(root))
        if hit and hit[0] == signature:
            return hit[1]
        try:
            loaded = _import(root)
        except Exception:  # a broken or half-written install: the view says it cannot read Polymetis
            loaded = None
        _imports[str(root)] = (signature, loaded)
        return loaded


def features(mods: dict | None) -> dict:
    """What this Polymetis offers a panel, by presence, as its contract asks."""
    mods = mods or {}

    def has(module: str, name: str) -> bool:
        return module in mods and hasattr(mods[module], name)
    return {"explain": has("decide", "explain"), "summary": has("report", "summary"),
            "parse_mapping": has("config", "parse_mapping"), "scale": has("search", "scale"),
            "turn_id": has("decide", "turn_key"), "rank": has("search", "rank") and has("decide", "tip")
            and has("decide", "session_level") and has("catalog", "Skill") and has("config", "parse_settings")}


# --- settings, as Polymetis reads them

def saved(home: Path, cfg: dict | None = None) -> dict | None:
    """The mapping under plugins.entries.polymetis.settings, {} when there is none, None when it is not a mapping."""
    own = board.dig(board.config(home) if cfg is None else cfg, POLYMETIS)
    return {} if own is None else own if isinstance(own, dict) else None


def _getter(values: dict) -> Callable:
    def get(key: str, default: Any = None) -> Any:  # as Hermes's ctx.get_config, with a dotted key
        node: Any = values
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node
    return get


def _unquoted(values: dict) -> str | None:
    """The day of an ablation.until that YAML read as a date, which breaks every new session, else None."""
    until = values.get("ablation", {}).get("until") if isinstance(values.get("ablation"), dict) else None
    return until.isoformat() if isinstance(until, datetime.date) else None


def parse(mods: dict | None, values: dict) -> tuple[Any, list[str]]:
    """(Settings, problems) for `values` as Polymetis reads them; (None, []) without its config module."""
    config = (mods or {}).get("config")
    if config is None:
        return None, []
    if hasattr(config, "parse_mapping"):
        return config.parse_mapping(values)
    found, problems = config.parse_settings(_getter(values))  # a Polymetis before parse_mapping
    problems = list(problems)
    problems += [f"{key}: not a Polymetis setting" for key in values if key not in POLYMETIS_DEFAULTS]
    if _unquoted(values):
        problems.append(UNQUOTED)
    return found, problems


def as_mapping(found: Any) -> dict | None:
    """Settings as config.yaml holds them, in JSON types."""
    if found is None:
        return None
    if hasattr(found, "to_mapping"):
        return _plain(found.to_mapping())
    listed = lambda v: sorted(v) if isinstance(v, (set, frozenset)) else list(v or ())  # noqa: E731
    until = getattr(found, "ablation_until", None)
    return _plain({"apply": listed(found.apply), "log": found.log, "min_score": found.min_score,
                   "max_tips": found.max_tips, "pin": listed(found.pin), "block": listed(found.block),
                   "platform_levels": dict(found.platform_levels or {}), "local_tools": listed(found.local_tools),
                   "ablation": {"share": getattr(found, "ablation_share", 0),
                                "until": until.isoformat() if isinstance(until, datetime.date) else until}})


def _plain(value: Any) -> Any:
    """JSON types only: a YAML date becomes its day, sets become sorted lists."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_plain(v) for v in value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value if value is None or isinstance(value, (str, int, float, bool)) else str(value)


def mode(enabled: bool, apply: list) -> str:
    if not enabled:
        return "off"
    tips, local = "tips" in apply, "local_tools" in apply
    return "both" if tips and local else "tips" if tips else "local" if local else "watch"


# --- the files

def data_dir(home: Path) -> Path | None:
    return board.polymetis_dir(home)


def processes(data: Path | None) -> list[dict]:
    """status.json's entries, or [] without a file of format 1."""
    found = _read_json(data / "status.json") if data else None
    if not isinstance(found, dict) or found.get("format") != 1:
        return []
    return [p for p in found.get("processes") or [] if isinstance(p, dict)]


def gateway_pids(home: Path) -> set[int]:
    """The pids of the gateway that serves this profile, as Hermes reports them. Never tested with os.kill, which
    ends a process on Windows."""
    try:
        from gateway import status as gs
    except Exception:  # outside Hermes: the files the gateway writes
        return _pid_files(home)
    pids = set()
    for ask in (lambda: gs.get_running_pid(home / "gateway.pid", cleanup_stale=False),
                lambda: (gs.multiplexer_liveness_for_profile(home) or (None,))[0]):
        try:
            pid = ask()
        except Exception:
            continue
        if isinstance(pid, int) and pid > 0:
            pids.add(pid)
    return pids


def _pid_files(home: Path) -> set[int]:
    pids = set()
    for name in ("gateway.pid", "gateway_state.json"):
        try:
            text = (home / name).read_text(encoding="utf-8").strip()
        except OSError:
            continue
        try:
            value = json.loads(text)
        except ValueError:
            continue
        pid = value.get("pid") if isinstance(value, dict) else value
        if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
            pids.add(pid)
    return pids


def gateway_entry(entries: list[dict], pids: set[int]) -> dict | None:
    """The gateway's own entry: its pid, or its parent's when plugins run in a host process."""
    if not pids:
        return None
    return next((p for p in entries if p.get("pid") in pids), None) or \
        next((p for p in entries if p.get("ppid") in pids), None)


def platforms(home: Path, data: Path | None, seen: list[str] = ()) -> list[dict]:
    """[96] Every platform Hermes knows, with its labels, then subagent, tui and desktop, then any that Polymetis's
    log or index files name."""
    found: dict[str, str] = {}
    try:
        from hermes_cli.platforms import get_all_platforms
        for name, info in get_all_platforms().items():
            found[name] = re.sub(r"^[^\w(]+", "", str(getattr(info, "label", "") or "")).strip() or name
    except Exception:  # outside Hermes, or an older one: Polytropos's own list
        from .settings import PLATFORMS
        found.update((p, p) for p in PLATFORMS)
    for name, label in EXTRA_PLATFORMS.items():
        found.setdefault(name, label)
    stems = [p.stem[len("index-"):] for p in data.glob("index-*.json")] if data else []
    for name in [*seen, *stems]:
        if isinstance(name, str) and NAME.fullmatch(name) and name.lower() == name:
            found.setdefault(name, name)
    return [{"name": k, "label": v} for k, v in found.items()]


def index(data: Path | None) -> dict[str, list[dict]]:
    """The skill index per platform, as index-<platform>.json holds it: rows of a name, a description and a category."""
    out = {}
    for path in sorted(data.glob("index-*.json")) if data else []:
        rows = _read_json(path)
        if isinstance(rows, list):
            out[path.stem[len("index-"):]] = [
                {"name": r["name"], "description": _s(r.get("description")) or "", "category": _s(r.get("category")) or ""}
                for r in rows if isinstance(r, dict) and _s(r.get("name"))]
    return out


def error_lines(home: Path, now: float, days: float = 3, limit: int = 8) -> list[str]:
    """Polymetis's warnings in Hermes's errors.log of the last days, newest last. Polymetis names the key of a
    setting and never its value, which may hold a secret."""
    try:
        with open(home / "logs" / "errors.log", "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 262144))
            text = handle.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        if "polymetis: " not in line:
            continue
        stamp = re.match(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})", line)
        if stamp:
            try:
                if datetime.datetime.fromisoformat(stamp.group(1).replace("T", " ")).timestamp() < now - days * DAY:
                    continue
            except ValueError:
                pass
        out.append(line.strip()[:300])
    return out[-limit:]


# --- the log

_records_cache: dict[str, tuple[tuple, list[dict]]] = {}
_records_lock = threading.Lock()


def _stat(path: Path) -> tuple:
    try:
        stat = path.stat()
    except OSError:
        return (None,)
    return (stat.st_size, stat.st_mtime_ns)


def records(home: Path, mods: dict | None = None, data: Path | None = None) -> list[dict]:
    """Every line of the log, oldest first, read with Polymetis's own reader when it has one, and kept until a file
    changes. OSError when the log exists but cannot be read."""
    data = data or data_dir(home)
    if data is None:
        return []
    log_path = data / "decisions.jsonl"
    signature = (_stat(log_path), _stat(data / "decisions.jsonl.1"))
    with _records_lock:
        hit = _records_cache.get(str(data))
        if hit and hit[0] == signature:
            return hit[1]
    reader = getattr((mods or {}).get("log"), "read", None)
    if reader is not None:
        found = [r for r in reader(log_path) if isinstance(r, dict)]
    else:
        found = board.read_jsonl(log_path.with_name("decisions.jsonl.1")) + board.read_jsonl(log_path)
    with _records_lock:
        _records_cache[str(data)] = (signature, found)
    return found


def _within(rows: list[dict], days: int, now: float) -> list[dict]:
    return [r for r in rows if _n(r.get("time")) >= now - days * DAY]


def live(home: Path, data: Path | None, entries: list[dict]) -> list[dict]:
    """The decisions of turns that run now, newest first: from live.json, of the processes whose status entry has
    log on, as the contract asks."""
    found = _read_json(data / "live.json") if data else None
    if not isinstance(found, dict) or found.get("format") != 1:
        return []
    logging = {p.get("pid") for p in entries if isinstance(p.get("settings"), dict) and p["settings"].get("log")}
    out = []
    for proc in found.get("processes") or []:
        if isinstance(proc, dict) and proc.get("pid") in logging:
            out += [d for d in proc.get("decisions") or [] if isinstance(d, dict)]
    return sorted(out, key=lambda d: _n(d.get("time")), reverse=True)


def open_sessions(data: Path | None, entries: list[dict]) -> list[dict]:
    found = _read_json(data / "live.json") if data else None
    if not isinstance(found, dict) or found.get("format") != 1:
        return []
    logging = {p.get("pid") for p in entries if isinstance(p.get("settings"), dict) and p["settings"].get("log")}
    return [s for proc in found.get("processes") or [] if isinstance(proc, dict) and proc.get("pid") in logging
            for s in proc.get("sessions") or [] if isinstance(s, dict)]


def _key(r: dict) -> str:
    return _s(r.get("turn_id")) or f"{r.get('chat') or r.get('session')}:{r.get('turn')}:{_n(r.get('time'))}"


def _turn_hash(turn: str) -> str:
    return hashlib.sha256(turn.encode("utf-8")).hexdigest()[:16]


_requests_cache: dict[str, tuple[tuple, dict]] = {}


def requests_by_turn(home: Path) -> dict[str, list[dict]]:
    """[99] The router's trace lines of this profile by the hash Polymetis logs as turn_id, kept until the routing
    log or the router's config changes. `on_first_page`: among the newest LOG_PAGE lines, which the routing log opens with, so it can open
    that row."""
    from ._shared import paths
    path = paths.state_dir() / board.TRACES
    # the router's config too: each request's local mark follows its upstreams and models
    signature = (_stat(path), _stat(path.with_name(path.name + ".1")), _stat(Path(home) / "config.yaml"))
    with _records_lock:
        hit = _requests_cache.get(str(home))
        if hit and hit[0] == signature:
            return hit[1]
    cfg = board.router_config(home)
    out: dict[str, list[dict]] = {}
    found = board.traces(str(home))
    for i, trace in enumerate(found):
        turn = _s(trace.get("turn"))
        if turn:
            out.setdefault(_turn_hash(turn), []).append({**trace, "local": board.is_local(cfg, trace.get("slot")),
                                                         "on_first_page": i >= len(found) - LOG_PAGE})
    with _records_lock:
        _requests_cache[str(home)] = (signature, out)
    return out


def _live_routes(home: Path) -> dict[str, dict]:
    """The router's running turns (docs/dev/live.md) by the hash Polymetis logs as turn_id: where a turn that runs now
    is in its route."""
    try:
        from . import live as router_live
        found = router_live.turns(str(home))["turns"]
    except Exception:  # no turn files, or a router before them: the row shows no route
        return {}
    return {_turn_hash(t["turn"]): {k: t.get(k) for k in ("phase", "running", "tier", "slot", "local", "via", "updated")}
            for t in found if isinstance(t, dict) and _s(t.get("turn"))}


def _served(reqs: list[dict]) -> list[str]:
    """Up to 3 models that answered a turn's requests, in order: FreeLLMAPI's served_by when it names a model (the
    one behind auto, from X-Routed-Via), else the router's slot; as the tally counts them."""
    names = [q["served_by"] if isinstance(q.get("served_by"), str) and "/" in q["served_by"] else q.get("slot")
             for q in reqs]
    return list(dict.fromkeys(n for n in names if _s(n)))[:3]


def _matches(r: dict, f: dict) -> bool:
    level = _s(r.get("level")) or "undecided"
    tip = "sent" if _names(r.get("tip")) and r.get("tip_given") else "not_sent" if _names(r.get("tip")) else "none"
    outcome = "running" if r.get("live") else _s(r.get("outcome")) or "unknown"
    arm = _s(r.get("arm")) or "none"
    skill = f.get("skill")
    named = {c[0] for c in r.get("candidates") or [] if isinstance(c, list) and c and _s(c[0])}
    return ((not f.get("platform") or r.get("platform") == f["platform"])
            and (not f.get("level") or level == f["level"]) and (not f.get("tip") or tip == f["tip"])
            and (not f.get("loaded") or bool(_names(r.get("used_skills"))) == (f["loaded"] == "yes"))
            and (not f.get("outcome") or outcome == f["outcome"]) and (not f.get("arm") or arm == f["arm"])
            and (not skill or skill in named | set(_names(r.get("tip"))) | set(_names(r.get("used_skills")))))


def decisions(home: Path, filters: dict | None = None, *, days: int = 7, skip: int = 0, limit: int = 50,
              now: float | None = None) -> dict:
    """The decisions of the last `days` days, newest first: turns that run now (live.json), then the log. Filtered,
    a page of `limit` after `skip`, each with the router's requests of its turn."""
    now = time.time() if now is None else now
    filters = {k: v for k, v in (filters or {}).items() if v}
    data, mods = data_dir(home), modules(home)
    entries = processes(data)
    logged = _within(records(home, mods, data), days, now)
    ids = {r["turn_id"] for r in logged if _s(r.get("turn_id"))}
    pairs = {(r.get("chat"), r.get("turn")) for r in logged}
    running = [{**d, "live": True} for d in live(home, data, entries)
               if not (d.get("turn_id") in ids if _s(d.get("turn_id")) else (d.get("chat"), d.get("turn")) in pairs)]
    rows = running + list(reversed(logged))
    facets = {"platforms": sorted({r["platform"] for r in rows if _s(r.get("platform"))}),
              "outcomes": sorted({_s(r.get("outcome")) or "unknown" for r in logged}),
              "arms": sorted({r["arm"] for r in rows if _s(r.get("arm"))})}
    picked = [r for r in rows if _matches(r, filters)]
    page = picked[skip:skip + limit]
    joined = requests_by_turn(home) if any(_s(r.get("turn_id")) for r in page) else {}
    routes = _live_routes(home) if any(r.get("live") and _s(r.get("turn_id")) for r in page) else {}
    out = []
    for r in page:
        row = {k: r.get(k) for k in LOG_FIELDS if k in r}
        row["live"], row["key"] = bool(r.get("live")), _key(r)
        reqs = joined.get(r.get("turn_id"), []) if _s(r.get("turn_id")) else None
        row["requests"] = reqs[:10] if reqs is not None else None
        served = _served(reqs or [])
        if served and not row["live"]:  # Polymetis logs the response's model: `auto` for every router turn
            row["answered_by"] = served
        if r.get("live"):
            row["route"] = routes.get(r.get("turn_id"))
        out.append(_plain(row))
    return {"rows": out, "more": len(picked) > skip + limit, "total": len(picked), "running": len(running),
            "days": days, "facets": facets}


# --- the report

def catalogs(data: Path | None) -> dict[str, list[str]]:
    return {platform: [r["name"] for r in rows] for platform, rows in index(data).items()}


def _unused(rows: list[dict], used: Counter, names: dict[str, list[str]]) -> dict | None:
    """[87] The report's rule: the index's skills that no turn of the window loaded, once the window's log covers 14
    days."""
    every = sorted({n for found in names.values() for n in found})
    if not every:
        return None
    times = [_n(r.get("time")) for r in rows]
    span = (max(times) - min(times)) / DAY if times else 0.0
    return {"log_days": span, "needs_days": 14, "skills": [n for n in every if n not in used] if span >= 14 else None}


def _fallback_summary(rows: list[dict], days: int, names: dict[str, list[str]] | None = None) -> dict:
    """The report's simple counts, for a Polymetis before report.summary: the same rules, without its comparison
    and proposal."""
    chats = {}
    for r in rows:
        chats[r.get("chat") or r.get("session")] = r
    tipped = [r for r in rows if _names(r.get("tip"))]
    sent = [r for r in tipped if r.get("tip_given")]
    quiet = [r for r in tipped if not r.get("tip_given")]
    hits = lambda rs: sum(bool(set(_names(r.get("tip"))) & set(_names(r.get("used_skills")))) for r in rs)  # noqa: E731
    loaded = [r for r in rows if _names(r.get("used_skills"))]
    used = Counter(n for r in rows for n in _names(r.get("used_skills")))
    return {"days": days, "sessions": len(chats), "turns": len(rows),
            "levels": dict(sorted(Counter(_s(r.get("level")) or "undecided" for r in chats.values()).items())),
            "platforms": dict(Counter(_s(r.get("platform")) or "unknown" for r in rows).most_common()),
            "tips": {"matched": len(tipped), "sent": len(sent), "loaded_with_tip": hits(sent),
                     "not_sent": len(quiet), "loaded_without_tip": hits(quiet)},
            "loaded": {"turns": len(loaded), "without_matching_tip": sum(
                not set(_names(r.get("used_skills"))) & set(_names(r.get("tip"))) for r in loaded)},
            "most_loaded": dict(used.most_common(10)),
            "local": dict(Counter(_s(r.get("local")) for r in rows if _s(r.get("local"))).most_common()),
            "local_misses": None,
            "outcomes": dict(sorted(Counter(_s(r.get("outcome")) or "unknown" for r in rows).items())),
            "tool_errors": sum(_n(r.get("tool_errors")) for r in rows),
            "corrections": sum(bool(r.get("correction")) for r in rows),
            "repeats": sum(bool(r.get("repeat")) for r in rows),
            "unused": _unused(rows, used, names or {}), "comparison": None, "ablation_proposal": None}


def _histogram(best: list[float]) -> dict:
    """Each turn's best score in bins, so min_score can be set against what turns really score."""
    if not best:
        return {"width": 1, "bins": []}
    top = sorted(best)[max(0, math.ceil(len(best) * 0.95) - 1)]
    width = next(w for w in (0.5, 1, 2, 5, 10, 20, 50, 100, 1000) if top / w <= 16)
    count = max(1, math.ceil(top / width))
    bins = [0] * count
    for score in best:
        bins[min(count - 1, int(score // width))] += 1
    return {"width": width, "bins": [{"from": i * width, "to": None if i == count - 1 else (i + 1) * width, "turns": n}
                                     for i, n in enumerate(bins)]}


def extras(rows: list[dict], days: int, now: float) -> dict:
    """[93] Numbers from the log that the report does not print: level reasons per chat, tokens per turn by level
    and by local variant, turns per day, and the best scores."""
    chats = {}
    for r in rows:
        chats[r.get("chat") or r.get("session")] = r

    def per_turn(key: Callable) -> dict:
        groups: dict[str, list[dict]] = {}
        for r in rows:
            if _n(r.get("api_calls")) and key(r):
                groups.setdefault(key(r), []).append(r)
        return {k: {"turns": len(v), "tokens": round(sum(_n(r.get("tokens_in")) + _n(r.get("tokens_out"))
                                                          for r in v) / len(v))} for k, v in sorted(groups.items())}
    first = datetime.date.fromtimestamp(now) - datetime.timedelta(days=days - 1)
    per_day = {(first + datetime.timedelta(days=i)).isoformat(): {"turns": 0, "tips": 0, "loaded": 0}
               for i in range(days)}
    for r in rows:
        day = per_day.get(datetime.date.fromtimestamp(_n(r.get("time"))).isoformat())
        if day is not None:
            day["turns"] += 1
            day["tips"] += bool(_names(r.get("tip")) and r.get("tip_given"))
            day["loaded"] += bool(_names(r.get("used_skills")))
    best = [max((_n(c[1]) for c in r.get("candidates") or [] if isinstance(c, list) and len(c) > 1), default=0.0)
            for r in rows if r.get("candidates") is not None]
    return {"level_reasons": dict(Counter(_s(r.get("level_reason")) or "unknown" for r in chats.values()).most_common()),
            "tokens_by_level": per_turn(lambda r: _s(r.get("level"))),
            "tokens_by_variant": per_turn(lambda r: _s(r.get("local"))),
            "per_day": [{"day": k, **v} for k, v in per_day.items()],
            "best_scores": _histogram(best)}


def report(home: Path, days: int = 30, now: float | None = None) -> dict:
    """[100] The numbers of `hermes polymetis report`, from Polymetis's own report.summary, and the extras."""
    now = time.time() if now is None else now
    data, mods = data_dir(home), modules(home)
    rows = records(home, mods, data)
    summary = getattr((mods or {}).get("report"), "summary", None)
    if summary is not None:
        found = _plain(summary(rows, days=days, catalogs=catalogs(data) or None, now=now))
    else:
        found = _fallback_summary(_within(rows, days, now), days, catalogs(data))
    return {"days": days, "source": "polymetis" if summary else "polytropos", "summary": found,
            "extras": extras(_within(rows, days, now), days, now), "log_lines": len(rows)}


# --- the skills

def disabled_in_hermes(cfg: dict) -> dict[str, list[str]]:
    """Skills that Hermes leaves out of its index: everywhere ("*"), or per platform."""
    out: dict[str, list[str]] = {}
    for name in _names(board.dig(cfg, "skills.disabled")):
        out.setdefault(name, []).append("*")
    per = board.dig(cfg, "skills.platform_disabled")
    for platform, names in (per.items() if isinstance(per, dict) else []):
        for name in _names(names):
            out.setdefault(name, []).append(str(platform))
    return out


def skills_table(home: Path, days: int = 30, now: float | None = None) -> dict:
    """[94] One row per skill of the index, and per pin or block that is not in it: what it is, how often it was a
    candidate, tipped and loaded, its recent best scores, and its state in Polymetis and Hermes."""
    now = time.time() if now is None else now
    cfg = board.config(home)
    data, mods = data_dir(home), modules(home)
    values = saved(home, cfg) or {}
    pins, blocks = _names(values.get("pin")), _names(values.get("block"))
    found: dict[str, dict] = {}
    for platform, rows in index(data).items():
        for r in rows:
            row = found.setdefault(r["name"], {"name": r["name"], "category": r["category"],
                                               "description": r["description"], "platforms": []})
            row["platforms"].append(platform)
    rows = _within(records(home, mods, data), days, now)
    count = {k: Counter() for k in ("candidate", "sent", "not_sent", "loaded")}
    last_loaded: dict[str, float] = {}
    scores: dict[str, list] = {}
    for r in rows:
        for c in r.get("candidates") or []:
            if isinstance(c, list) and len(c) > 1 and _s(c[0]):
                count["candidate"][c[0]] += 1
                scores.setdefault(c[0], []).append(round(_n(c[1]), 2))
        for name in _names(r.get("tip")):
            count["sent" if r.get("tip_given") else "not_sent"][name] += 1
        for name in _names(r.get("used_skills")):
            count["loaded"][name] += 1
            last_loaded[name] = max(last_loaded.get(name, 0), _n(r.get("time")))
    hermes_off = disabled_in_hermes(cfg)
    for name in [*pins, *blocks]:
        found.setdefault(name, {"name": name, "category": "", "description": "", "platforms": []})
    out = []
    for name, row in sorted(found.items()):
        in_index = bool(row["platforms"])
        out.append({**row, "in_index": in_index, "pinned": name in pins, "blocked": name in blocks,
                    "pin_without_effect": name in pins and (name in blocks or not in_index),
                    "disabled_in_hermes": hermes_off.get(name, []),
                    "candidate": count["candidate"][name], "tipped": count["sent"][name],
                    "would_tip": count["not_sent"][name], "loaded": count["loaded"][name],
                    "last_loaded": last_loaded.get(name), "scores": scores.get(name, [])[-20:]})
    return {"days": days, "skills": out, "index_files": sorted(index(data)), "installed": folder(home) is not None,
            "features": features(mods)}


# --- try a message

def explain(home: Path, message: str, platform: str = "", overrides: dict | None = None) -> dict:
    """[95] What Polymetis decides for `message` as the first turn of a new session, with this profile's index and
    settings (and `overrides` of min_score and max_tips, to tune them). The message stays in this process: it is not
    logged, stored or sent anywhere."""
    mods = modules(home)
    if not mods:
        raise Unavailable("Polymetis is not installed in this profile, or its code cannot be read")
    feats = features(mods)
    if not feats["explain"] and not feats["rank"]:
        raise Unavailable("This Polymetis cannot rank a message for a panel. Update it: "
                          + update_command(home)["command"])
    data = data_dir(home)
    by_platform = index(data)
    rows = by_platform.get(platform) if platform else None
    used_index = platform if rows is not None else "all"
    if rows is None:
        merged: dict[str, dict] = {}
        for platform_rows in by_platform.values():
            for r in platform_rows:
                merged.setdefault(r["name"], r)
        rows = list(merged.values())
    values = {**(saved(home) or {}), **(overrides or {})}
    found, problems = parse(mods, values)
    decide = mods["decide"]
    if feats["explain"]:
        result = decide.explain(message, rows, found, platform=platform)
    else:
        result = _explain_by_hand(mods, message, rows, found, platform)
    return {**_plain(result), "index": used_index, "index_skills": len(rows), "problems": problems,
            "can_explain": feats["explain"]}


def _explain_by_hand(mods: dict, message: str, rows: list[dict], found: Any, platform: str) -> dict:
    """explain() for a Polymetis before it: the same rule, from rank, tip and session_level."""
    skill = mods["catalog"].Skill
    skills = tuple(skill(name=r["name"], description=r["description"], category=r["category"]) for r in rows)
    candidates = mods["search"].rank(message, skills, pin=found.pin, block=found.block)
    top = max((score for _, score in candidates), default=float("-inf"))
    level, reason = mods["decide"].session_level(found, platform=platform, top=top)
    named = list(mods["decide"].tip(found, candidates)) if level != "none" else []
    ranked = [{"name": name, "score": score, "pinned": name in found.pin,
               "why": "tip" if name in named else "level_none" if level == "none" else
               "below_min_score" if score < found.min_score else
               "below_half_of_best" if score < 0.5 * top else "over_max_tips"} for name, score in candidates]
    scale = getattr(mods["search"], "scale", None)
    return {"skills": ranked, "level": level, "level_reason": reason, "level_why": None, "tip": named,
            "tip_given": "tips" in found.apply and bool(named), "min_score": found.min_score,
            "max_tips": found.max_tips, "scale": scale(len(skills)) if scale else None}


# --- the whole state, for the view's top, the cards and the doctor

def is_enabled(cfg: dict) -> bool:
    """Hermes loads Polymetis when plugins.enabled lists it and plugins.disabled does not."""
    def listed(key: str) -> bool:
        value = board.dig(cfg, f"plugins.{key}")
        return isinstance(value, list) and PLUGIN in value
    return listed("enabled") and not listed("disabled")


def _ablation(values: dict, effective: dict | None, problems: list, gateway: dict | None, running: bool,
              now: float) -> dict:
    """The experiment: config.yaml's share and day, which fill the form, and its state. Polymetis's own reading of them
    (`effective`) decides whether it can run: it runs none while an ablation setting has a problem, other than the
    quotes ("refused"). The gateway's entry lags: it reads a new setting at its next turn, and starts an experiment only
    at its next load of the plugin, so it decides only whether a set experiment runs."""
    raw = values.get("ablation") if isinstance(values.get("ablation"), dict) else {}
    value, until = raw.get("share"), raw.get("until")
    share = value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0
    day = until.isoformat() if isinstance(until, datetime.date) else until if isinstance(until, str) else None
    ended = bool(day) and day < datetime.date.fromtimestamp(now).isoformat()
    configured = value not in (None, 0)  # config.yaml sets one, also a share Polymetis refuses
    read = (effective or {}).get("ablation")
    runs = _n(read.get("share")) > 0 if isinstance(read, dict) else share > 0  # without its code: config.yaml's
    refused = [str(p) for p in problems if str(p).startswith("ablation") and "quotes" not in str(p)]
    seen = (gateway or {}).get("ablation") if gateway else None
    if not configured:
        state = "off"
    elif refused or not runs:
        state = "refused"
    elif ended:
        state = "ended"
    elif seen == "running":
        state = "running"
    else:  # set; it starts at the gateway's next load of the plugin, or when a gateway starts
        state = "waiting" if running else "set"
    return {"share": share, "until": day, "configured": configured, "unquoted": isinstance(until, datetime.date),
            "state": state, "problem": ("; ".join(refused) or None) if state == "refused" else None,
            "gateway": seen, "ready": (gateway or {}).get("ablation_ready")}


def _problems(found: list[str], entries: list[dict], gateway: dict | None, values: dict) -> list[dict]:
    out, seen = [], set()

    def add(key: str, message: str, source: str):
        if (key, message) in seen:
            return
        seen.add((key, message))
        fix = None
        if key == "ablation.until" and "quotes" in message and _unquoted(values):
            fix = {"quote_until": _unquoted(values)}
        elif message.startswith("not a Polymetis setting"):
            fix = {"command": "hermes config edit", "note": f"remove {key} under {POLYMETIS}"}
        elif key == "local_tools" and source != "settings":
            fix = {"action": "router.make_default", "label": "Make the router the default model",
                   "command": "hermes polytropos default"}
        elif key.split(".")[0] == "ablation":  # set in the view's experiment card, which Settings does not hold
            fix = {"place": "experiment"}
        elif key in POLYMETIS_DEFAULTS or key.split(".")[0] in POLYMETIS_DEFAULTS:
            fix = {"view": "settings"}
        out.append({"key": key, "message": message, "source": source, "fix": fix})
    for text in found:
        key, _, message = str(text).partition(": ")
        add(key, message or key, "settings")
    # a process's settings problems are those of its last read, which the config above may have fixed since; only
    # what it found while it ran counts from there
    for entry in ([gateway] if gateway else []) + [p for p in entries if p is not gateway and p.get("serving")]:
        for p in entry.get("problems") or []:
            if isinstance(p, dict) and _s(p.get("key")) and _s(p.get("message")) and (
                    p["message"].startswith(RUNTIME) or p["key"].split(".")[0] not in POLYMETIS_DEFAULTS):
                add(p["key"], p["message"], "gateway" if entry is gateway else "process")
    return out


def update_command(home: Path) -> dict:
    """How Polymetis moves to a newer commit, from Hermes's install record: a pinned pack install moves only with the
    pack of a newer release, as parts._followed says."""
    from . import doctor  # doctor imports this module
    try:
        rec = doctor.install_records(home).get((REPO, None))
    except (OSError, ValueError):
        rec = None
    record = rec[1] if rec else {}
    if record.get("pinned") is True and not (record.get("catalog") or record.get("catalog_name")):
        return {"command": PACK_UPDATE, "note": PACK_NOTE}
    return {"command": UPDATE, "note": ""}


def state(home: Path, now: float | None = None) -> dict:
    """Everything the top of the view, the Overview card, the Skills page card and the doctor show."""
    now = time.time() if now is None else now
    cfg = board.config(home)
    root, data = folder(home), data_dir(home)
    values = saved(home, cfg)
    shown = {**POLYMETIS_DEFAULTS, **(values or {})}
    base = {"time": now, "installed": root is not None, "install": {"command": INSTALL, "enable": ENABLE,
                                                                     "disable": DISABLE, "reinstall": REINSTALL,
                                                                     "update": update_command(home)},
            "platforms": platforms(home, data), "levels": list(LEVELS), "defaults": _plain(POLYMETIS_DEFAULTS)}
    if root is None:
        return {**base, "enabled": False, "mode": "off"}
    mods = modules(home)
    found, problems = parse(mods, values or {})
    if values is None:
        problems = [f"settings: expected a mapping under {POLYMETIS}"] + problems
    effective = as_mapping(found)
    entries = processes(data)
    pids = gateway_pids(home)
    gateway = gateway_entry(entries, pids)
    enabled = is_enabled(cfg)
    apply = _names((effective or shown).get("apply"))
    log_path = data / "decisions.jsonl" if data else None
    stat = _stat(log_path) if log_path else (None,)
    files = index(data)
    version = board.plugin_version(root)
    return {**base, "enabled": enabled, "version": version, "importable": mods is not None,
            "features": features(mods),
            "settings": _plain(shown), "effective": effective, "mode": mode(enabled, apply),
            "problems": _problems(problems, entries, gateway, values or {}),
            "ablation": _ablation(values or {}, effective, problems, gateway, bool(pids), now),
            "gateway": {"running": bool(pids), "loaded": gateway is not None,
                        "version": gateway.get("version") if gateway else None,
                        "loaded_at": gateway.get("loaded_at") if gateway else None,
                        "serving": gateway.get("serving") if gateway else None,
                        "log": bool((gateway.get("settings") or {}).get("log")) if gateway else None,
                        "stale": bool(gateway and version and gateway.get("version") and gateway["version"] != version)},
            "status_file": bool(entries) or (data is not None and (data / "status.json").is_file()),
            "processes": len(entries),
            "log": {"on": bool((effective or shown).get("log")), "folder": str(data) if data else None,
                    "last": stat[1] / 1e9 if stat[0] is not None else None, "bytes": stat[0]},
            "open_sessions": _arms(open_sessions(data, entries)),
            "router": {"installed": board._plugin_folder(home, "polytropos-router") is not None,
                       "default": board.dig(cfg, "model.provider") == "polytropos-router"},
            "index": {"platforms": sorted(files), "skills": len({r["name"] for rows in files.values() for r in rows})},
            "errors": error_lines(home, now)}


def _arms(sessions: list[dict]) -> dict:
    return {"total": len(sessions), "busy": sum(bool(s.get("busy")) for s in sessions),
            "arms": dict(Counter(_s(s.get("arm")) or "none" for s in sessions)),
            "levels": dict(Counter(_s(s.get("level")) or "undecided" for s in sessions))}


# --- Polymetis's own files

def files(home: Path) -> dict:
    """[104] Where Polymetis keeps its data, and how big each file is."""
    data = data_dir(home)
    out = []
    for path in sorted(data.iterdir()) if data and data.is_dir() else []:
        if path.is_file() and not path.name.endswith(".tmp"):
            stat = _stat(path)
            out.append({"name": path.name, "bytes": stat[0], "modified": stat[1] / 1e9 if stat[0] is not None else None,
                        "kind": "log" if path.name.startswith("decisions.jsonl") else "index" if path.name.startswith(
                            "index-") else "status" if path.name in ("status.json", "live.json") else "other"})
    return {"folder": str(data) if data else None, "files": out}


def clear_decisions(home: Path) -> dict:
    """[104] Delete the decision log and the running turns. Polymetis writes them again from the next turn while log
    is on. The index and status files stay: Polymetis needs them."""
    data = data_dir(home)
    deleted, failed = [], []
    for name in ("decisions.jsonl.1", "decisions.jsonl", "live.json"):
        path = data / name if data else None
        if path is None or not path.exists():
            continue
        try:
            path.unlink()
            deleted.append(name)
        except OSError:  # Windows, while Polymetis writes it: the page says to try again
            failed.append(name)
    with _records_lock:
        _records_cache.pop(str(data), None)
    return {"deleted": deleted, "failed": failed}


# --- one line for `hermes polytropos status`, and the doctor

def status_line(home: Path, now: float | None = None) -> str:
    """[103] Polymetis in one line."""
    s = state(home, now)
    if not s["installed"]:
        return "Polymetis: not installed in this profile"
    if not s["enabled"]:
        return "Polymetis: installed, but off in this profile"
    words = {"watch": "watching only, it changes no request", "tips": "tips", "local": "smaller local requests",
             "both": "tips and smaller local requests"}[s["mode"]]
    last = s["log"]["last"]
    parts = [f"Polymetis {s['version'] or ''}".rstrip() + f": on, {words}"]
    if s["ablation"]["configured"]:
        parts.append(f"experiment {s['ablation']['state']}")
    if not s["log"]["on"]:
        parts.append("log off")
    elif last:
        minutes = max(0, int(((time.time() if now is None else now) - last) // 60))
        parts.append("last decision " + (f"{minutes} min ago" if minutes < 120 else f"{minutes // 1440} d ago"
                                         if minutes >= 2880 else f"{minutes // 60} h ago"))
    if s["problems"]:
        parts.append(f"{len(s['problems'])} setting problem{'s' if len(s['problems']) != 1 else ''}")
    return ", ".join(parts)


def check_polymetis(ctx) -> list:
    """[103] The doctor's checks of Polymetis: on, settings, its log folder, smaller local requests without the
    router, an experiment that waits for a plugin load, and a gateway that runs other code."""
    from .doctor import CheckResult
    s = state(ctx.hermes_home)
    if not s["installed"]:
        return []  # it is optional; the Polymetis view offers the install
    if not s["enabled"]:
        return [CheckResult("info", "Polymetis is installed but off in this profile",
                            "Hermes does not load it, so its settings change nothing", ENABLE, id="off")]
    out = []
    if not s["importable"]:
        out.append(CheckResult("warn", "Polymetis's code cannot be read by Polytropos",
                               "The Polymetis view cannot check its settings or try a message. Reinstall it",
                               REINSTALL, id="code"))
    for p in s["problems"]:
        if p["key"] == "ablation.until" and "quotes" in p["message"]:
            out.append(CheckResult("fail", "Polymetis's experiment end date is not in quotes",
                                   "Every new session fails until it is. Fix it in the Polymetis view, or quote it in "
                                   "config.yaml", id="until"))
        elif p["source"] == "settings" and p["key"].split(".")[0] == "ablation":
            out.append(CheckResult("warn", f"Polymetis setting {p['key']}: {p['message']}",
                                   "No experiment runs until it is fixed. Fix it in the Polymetis view, under "
                                   "Experiment", id=p["key"]))
        elif p["source"] == "settings":
            out.append(CheckResult("warn", f"Polymetis setting {p['key']}: {p['message']}",
                                   "Polymetis uses its default instead. Fix it under Settings, Polymetis", id=p["key"]))
    data = data_dir(ctx.hermes_home)
    if s["log"]["on"] and data is not None and not os.access(data, os.W_OK):
        out.append(CheckResult("warn", "Polymetis cannot write its log folder", str(data), id="folder"))
    if "local_tools" in _names((s["effective"] or s["settings"]).get("apply")) and not s["router"]["default"]:
        out.append(CheckResult("warn", "Smaller local requests are on, but the router is not the default model",
                               "Polymetis shapes only requests to polytropos-router, so this changes nothing",
                               "hermes polytropos default", id="local_tools"))
    elif any(p["key"] == "local_tools" and p["source"] != "settings" for p in s["problems"]):
        out.append(CheckResult("warn", "Smaller local requests changed no request yet",
                               "No request of this process went to polytropos-router", id="local_tools"))
    if s["ablation"]["state"] == "waiting":
        out.append(CheckResult("info", "Polymetis's experiment waits for the gateway to load the plugin again",
                               "Start it in the Polymetis view, or restart the gateway", "hermes gateway restart",
                               id="ablation"))
    if s["gateway"]["stale"]:
        out.append(CheckResult("warn", f"The gateway runs Polymetis {s['gateway']['version']}, and {s['version']} is "
                               "installed", "A restart interrupts the chats that are running",
                               "hermes gateway restart", id="gateway"))
    return out or [CheckResult("ok", f"Polymetis {s['version'] or ''} is on".replace("  ", " "), id="on")]
