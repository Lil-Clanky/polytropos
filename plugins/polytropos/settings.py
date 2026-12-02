"""The settings that the dashboard tab edits, per section: what it shows, how it checks a change, and which config keys
a save writes. The writing itself happens in the dashboard's process with Hermes's own config functions
(dashboard/plugin_api.py); this module decides what to write, so the tests need no Hermes."""

import copy
import datetime
import re
from typing import Any

ROUTER = "plugins.entries.polytropos-router"
POLYTROPOS = "plugins.entries.polytropos.settings"
POLYMETIS = "plugins.entries.polymetis.settings"
MEMORY_STORE = "plugins.hermes-memory-store"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,79}")  # skill, tool and platform names
PLATFORMS = ("cli", "desktop", "tui", "whatsapp", "telegram", "discord", "signal", "slack", "email", "sms", "matrix",
             "mattermost", "homeassistant", "webhook", "api_server", "cron")
LEVELS = ("none", "lean", "full")
APPLY = ("tips", "local_tools")
ROUTER_KEYS = ("routes", "default_route", "channel_hints", "classifier", "show_steps", "save_traces",
               "cloud_window_default", "memory_to_cloud")
# --- p2-ponytail: the Ponytail view's card saves the router's ponytail_local [49]; the router's own parser checks it
ROUTER_KEYS += ("ponytail_local",)
# --- end p2-ponytail
POLYMETIS_DEFAULTS = {"apply": [], "log": True, "min_score": 5.0, "max_tips": 2, "pin": [], "block": [],
                      "platform_levels": {}, "local_tools": ["clarify", "memory", "read_file", "search_files",
                                                             "terminal", "web_search", "write_file"],
                      "ablation": {"share": 0, "until": None}}


class Invalid(ValueError):
    """A change that is refused, with the setting it is about. The message never repeats the value."""

    def __init__(self, field: str, problem: str):
        super().__init__(f"{field}: {problem}")
        self.field = field


def dig(data: Any, dotted: str, default: Any = None) -> Any:
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            return default
        data = data[part]
    return data


def put(data: dict, dotted: str, value: Any) -> None:
    """Set a dotted key, making the mappings on the way. None is written as null: for the classifier that is "off"."""
    *path, last = dotted.split(".")
    for part in path:
        child = data.get(part)
        if not isinstance(child, dict):
            child = data[part] = {}
        data = child
    data[last] = copy.deepcopy(value)


# --- what the tab shows

NO_ROUTER = "The Polytropos router is not installed in this profile."


def _parser():
    """The router's own config parser, through its stub; None when the profile has no router."""
    try:
        from polytropos_router.config import ConfigError, parse_config
    except ImportError:
        return None
    return ConfigError, parse_config


def view(config: dict, *, models: list[str], polymetis_skills: list[str], polymetis_installed: bool,
         memory_provider: str | None, platforms: list[dict] | None = None) -> dict:
    """Every section's values as the plugins use them, defaults filled in, with what the form needs. ``platforms``:
    Hermes's platforms as ``[{name, label}]``, the same list for every per-platform picker; PLATFORMS without it."""
    known = platforms or [{"name": p, "label": p} for p in PLATFORMS]
    raw = dig(config, ROUTER, {}) or {}
    own = dig(config, POLYMETIS, {})
    polymetis = {**POLYMETIS_DEFAULTS, **(own if isinstance(own, dict) else {})}
    for key, default in POLYMETIS_DEFAULTS.items():
        if isinstance(default, (list, dict)) and not isinstance(polymetis[key], type(default)):
            polymetis[key] = copy.deepcopy(default)  # the form edits these as lists and mappings only
    sections = {
        "polytropos": {"values": {"guard_hook": bool(dig(config, POLYTROPOS + ".guard_hook", True)),
                                  "awake": bool(dig(config, POLYTROPOS + ".awake", True))}},
        "polymetis": {"installed": polymetis_installed, "values": polymetis, "skills": polymetis_skills,
                      "platforms": known, "levels": list(LEVELS)},
        "memory": {"provider": memory_provider, "values": {
            "memory_to_cloud": raw.get("memory_to_cloud", "strip") if isinstance(raw, dict) else "strip",
            "prefetch_max_tokens": dig(config, MEMORY_STORE + ".prefetch_max_tokens", 0),
            "graph_expansion": _truthy(dig(config, MEMORY_STORE + ".graph_expansion", False))}}}
    sections["polytropos"]["limits"] = _guard_values(config)  # p2-local-models: the guard's Windows limits [137]
    if (parser := _parser()) is None:
        return {"router": {"values": None, "problem": NO_ROUTER, "upstreams": [], "slots": [],
                           "platforms": known}, **sections}
    ConfigError, parse_config = parser
    try:
        cfg, problem = parse_config(raw), None
    except ConfigError as error:
        cfg, problem = parse_config({}), str(error)
    classifier = cfg.classifier and {"model": f"{cfg.classifier.upstream}/{cfg.classifier.model}",
                                     "max_tokens": cfg.classifier_max_tokens, "timeout_s": cfg.classifier_timeout_s}
    upstreams = [{"name": u.name, "base_url": shown_url(u.base_url), "api_key_env": u.api_key_env, "local": u.local,
                  "runtime": u.runtime, "context_window": u.context_window} for u in cfg.upstreams.values()]
    slots = sorted({f"{s.upstream}/{s.model}" for route in cfg.routes.values() for s in route} | set(models))
    sections["memory"]["values"]["memory_to_cloud"] = cfg.memory_to_cloud
    return {
        "router": {"values": {"routes": {t: [f"{s.upstream}/{s.model}" for s in route] for t, route in cfg.routes.items()},
                              "default_route": cfg.default_route, "channel_hints": dict(cfg.channel_hints),
                              "classifier": classifier, "show_steps": cfg.show_steps, "save_traces": cfg.save_traces,
                              "cloud_window_default": cfg.cloud_window_default, "memory_to_cloud": cfg.memory_to_cloud,
                              "ponytail_local": getattr(cfg, "ponytail_local", "strip"),  # p2-desktop
                              "context_windows": {u["name"]: u["context_window"] for u in upstreams}},
                   "upstreams": upstreams, "custom_upstreams": isinstance(raw, dict) and "upstreams" in raw,
                   "problem": problem,
                   "slots": slots, "platforms": known},
        **sections,
    }


def shown_url(url: str) -> str:
    """A URL without its user, password, query and fragment, which can hold a key."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    return parts._replace(netloc=parts.netloc.rpartition("@")[2], query="", fragment="").geturl()


# --- what a save writes

def changes(section: str, config: dict, values: dict) -> list[tuple[str, Any, Any]]:
    """The (dotted key, old, new) writes for a save of one section, after checking every value. Unknown keys and
    wrong types raise Invalid; a value equal to what config.yaml holds is not written."""
    if not isinstance(values, dict):
        raise Invalid(section, "expected a mapping")
    plan = {"router": _router, "polytropos": _polytropos, "polymetis": _polymetis, "memory": _memory}.get(section)
    if plan is None:
        raise Invalid("section", "unknown section")
    return [(key, old, new) for key, new in plan(config, values) if (old := dig(config, key)) != new]


def _known(values: dict, allowed: tuple) -> None:
    for key in values:
        if key not in allowed:
            raise Invalid(str(key)[:40], "not a setting the tab can change")


def _bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise Invalid(field, "expected true or false")
    return value


def _int(value: Any, field: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise Invalid(field, f"expected a whole number from {lo} to {hi}")
    return value


def _number(value: Any, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
        raise Invalid(field, f"expected a number from {lo:g} to {hi:g}")
    return value


def _names(value: Any, field: str, limit: int = 200) -> list[str]:
    if not isinstance(value, list) or len(value) > limit:
        raise Invalid(field, "expected a list of names")
    for item in value:
        if not isinstance(item, str) or not NAME.fullmatch(item):
            raise Invalid(field, "a name may hold letters, digits and . _ : / - only")
    return list(dict.fromkeys(value))


def _router(config: dict, values: dict) -> list[tuple[str, Any]]:
    """The router's section. Only `context_window` of an upstream can change here: a base_url or a key variable
    would decide where the profile's keys go."""
    if (parser := _parser()) is None:
        raise Invalid("router", NO_ROUTER)
    ConfigError, parse_config = parser
    _known(values, ROUTER_KEYS + ("context_windows",))
    current = dig(config, ROUTER, {}) or {}
    proposed = copy.deepcopy(current) if isinstance(current, dict) else {}
    for key in ROUTER_KEYS:
        if key in values:
            proposed[key] = values[key]
    windows = values.get("context_windows") or {}
    if not isinstance(windows, dict):
        raise Invalid("context_windows", "expected a mapping")
    changed = {}
    for name, size in windows.items():
        _int(size, f"upstreams.{name}.context_window", 0, 10_000_000)
        upstream = dig(proposed, f"upstreams.{name}")
        if not isinstance(upstream, dict):
            if size:  # the router's default FreeLLMAPI: its section does not exist to put a window in
                raise Invalid(f"upstreams.{name}.context_window",
                              "this upstream comes from the router's defaults; set upstreams in config.yaml first")
            continue
        if size != (upstream.get("context_window") or 0):  # the form sends every window; only a changed one goes
            upstream["context_window"] = changed[name] = size
    if "cloud_window_default" in values:  # Hermes refuses a model with a smaller window
        _int(values["cloud_window_default"], "cloud_window_default", 64_000, 10_000_000)
    classifier = values.get("classifier")
    if isinstance(classifier, dict):
        if set(classifier) - {"model", "max_tokens", "timeout_s"}:
            raise Invalid("classifier", "expected model, max_tokens and timeout_s")
        _int(classifier.get("max_tokens", 16), "classifier.max_tokens", 1, 256)
        _number(classifier.get("timeout_s", 8.0), "classifier.timeout_s", 0.5, 120)
    elif classifier not in (None, False, "") and not isinstance(classifier, str):
        raise Invalid("classifier", "expected a model, a mapping or off")
    for field in ("routes", "channel_hints"):
        if isinstance(values.get(field), dict) and not all(NAME.fullmatch(str(k)) for k in values[field]):
            raise Invalid(field, "a name may hold letters, digits and . _ : / - only")
    if "memory_to_cloud" in values and values["memory_to_cloud"] not in ("strip", "allow"):
        raise Invalid("memory_to_cloud", "expected strip or allow")
    try:
        parse_config(proposed)
    except ConfigError as error:  # the router's own check, so a save never turns the router back to its defaults
        raise Invalid(str(error).split(":")[0], str(error).partition(": ")[2] or "not valid") from None
    out = [(f"{ROUTER}.{key}", proposed.get(key)) for key in ROUTER_KEYS if key in values]
    return out + [(f"{ROUTER}.upstreams.{name}.context_window", size) for name, size in changed.items()]


def _polytropos(config: dict, values: dict) -> list[tuple[str, Any]]:
    _known(values, ("guard_hook", "awake") + tuple(GUARD_LIMITS))  # p2-local-models: and the guard's limits
    limits = _guard_limits(config, values)  # p2-local-models
    return [(f"{POLYTROPOS}.{k}", _bool(v, k)) for k, v in values.items() if k not in GUARD_LIMITS] + limits


# --- p2-local-models: the memory guard's limits on Windows, a share of RAM in use [137]
GUARD_LIMITS = {"guard_load_warning_pct": 90, "guard_load_critical_pct": 95}


def _guard_values(config: dict) -> dict:
    own = {key: dig(config, f"{POLYTROPOS}.{key}") for key in GUARD_LIMITS}
    return {key: value if isinstance(value, int) and not isinstance(value, bool) and 50 <= value <= 99
            else GUARD_LIMITS[key] for key, value in own.items()}


def _guard_limits(config: dict, values: dict) -> list[tuple[str, Any]]:
    """Each limit a whole percent from 50 to 99, and local turns pause before a running one stops."""
    sent = {key: _int(value, key, 50, 99) for key, value in values.items() if key in GUARD_LIMITS}
    new = {**_guard_values(config), **sent}
    if new["guard_load_warning_pct"] >= new["guard_load_critical_pct"]:
        raise Invalid("guard_load_warning_pct", "must be below the limit that stops a running turn")
    return [(f"{POLYTROPOS}.{key}", value) for key, value in sent.items()]
# --- end p2-local-models


def _polymetis(config: dict, values: dict) -> list[tuple[str, Any]]:
    """Polymetis's settings, checked as Polymetis checks them (its config.py), so it never drops one to a default."""
    _known(values, tuple(POLYMETIS_DEFAULTS))
    out = []
    for key, value in values.items():
        if key == "apply":
            value = _names(value, key)
            if any(v not in APPLY for v in value):
                raise Invalid(key, "expected tips and local_tools only")
        elif key == "log":
            value = _bool(value, key)
        elif key == "min_score":
            value = _number(value, key, 0, 1000)
        elif key == "max_tips":
            value = _int(value, key, 0, 5)
        elif key in ("pin", "block", "local_tools"):
            value = _names(value, key)
            # --- p2-polymetis-ui [97]: without tools a local model at lean or none can only answer in text
            if key == "local_tools" and not value:
                raise Invalid(key, "keep at least one tool for local models")
            # --- end p2-polymetis-ui
        elif key == "platform_levels":
            if not isinstance(value, dict):
                raise Invalid(key, "expected a mapping of platform to level")
            for platform, level in value.items():
                if not NAME.fullmatch(str(platform)) or level not in LEVELS:
                    raise Invalid(key, "expected a platform name and none, lean or full")
            value = {str(p).lower(): lvl for p, lvl in value.items()}
        elif key == "ablation":
            if not isinstance(value, dict) or set(value) - {"share", "until"}:
                raise Invalid(key, "expected share and until")
            share = _number(value.get("share", 0), "ablation.share", 0, 1)
            until = value.get("until")
            if until is not None and not (isinstance(until, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", until)
                                          and _date(until)):
                raise Invalid("ablation.until", "expected a date as YYYY-MM-DD")
            value = {"share": share, "until": until}
        out.append((f"{POLYMETIS}.{key}", value))
    return out


def _date(text: str) -> bool:
    try:  # as Polymetis reads it, so it never drops a date such as 2026-02-30
        return bool(datetime.date.fromisoformat(text))
    except ValueError:
        return False


def _memory(config: dict, values: dict) -> list[tuple[str, Any]]:
    _known(values, ("memory_to_cloud", "prefetch_max_tokens", "graph_expansion"))
    out = []
    if "memory_to_cloud" in values:
        out += _router(config, {"memory_to_cloud": values["memory_to_cloud"]})
    if "prefetch_max_tokens" in values:
        out.append((f"{MEMORY_STORE}.prefetch_max_tokens",
                    _int(values["prefetch_max_tokens"], "prefetch_max_tokens", 0, 20_000)))
    if "graph_expansion" in values:  # Holographic's recall along shared entities, off unless asked for
        out.append((f"{MEMORY_STORE}.graph_expansion", _bool(values["graph_expansion"], "graph_expansion")))
    return out


def _truthy(value: Any) -> bool:
    """A switch as Holographic reads it (Hermes's is_truthy_value): "on", "yes", "true" and "1" are on."""
    return value.strip().lower() in ("1", "true", "yes", "on") if isinstance(value, str) else bool(value)


def recorded(key: str) -> bool:
    """Whether uninstall should put a key back: Polytropos's own settings and the memory settings it writes, not
    Polymetis's, which stays installed after Polytropos goes."""
    return key.startswith((ROUTER + ".", POLYTROPOS + ".", MEMORY_STORE + "."))


# --- p2-desktop: the Desktop's settings page switches ponytail's rules for local models (router setting ponytail_local).
# Last in the module and once only, since p2-ponytail adds the key near the top too; the functions read it when called.
ROUTER_KEYS = tuple(dict.fromkeys(ROUTER_KEYS + ("ponytail_local",)))
# --- end p2-desktop
