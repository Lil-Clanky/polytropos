from dataclasses import dataclass, field
from pathlib import Path

from ._shared.paths import freellmapi_port

try:
    from hermes_yaml import safe_load
except ImportError:  # outside Hermes
    from yaml import safe_load

FLOOR = 64_000
SECTION = "polytropos-router"


@dataclass(frozen=True)
class Upstream:
    name: str
    base_url: str
    api_key_env: str = ""
    local: bool = False
    runtime: str = ""
    context_window: int = 0


@dataclass(frozen=True)
class Slot:
    upstream: str
    model: str


@dataclass(frozen=True)
class RouterConfig:
    upstreams: dict[str, Upstream]
    routes: dict[str, tuple[Slot, ...]]
    classifier: Slot | None
    classifier_max_tokens: int = 16
    classifier_timeout_s: float = 8.0
    default_route: str = "complex"
    channel_hints: dict[str, str] = field(default_factory=dict)
    save_traces: bool = True
    cloud_window_default: int = 128_000
    show_steps: bool = True
    memory_to_cloud: str = "strip"  # "strip": stored memories stay out of requests to cloud models; "allow"


MEMORY_MODES = ("strip", "allow")


_AUTO = Slot("freellmapi", "auto")
# FreeLLMAPI as Polytropos runs it, or on Windows its desktop app at the port it saved
_FREELLMAPI_URL = f"http://127.0.0.1:{freellmapi_port()}/v1"
DEFAULT_CONFIG = RouterConfig(
    upstreams={"freellmapi": Upstream("freellmapi", _FREELLMAPI_URL, api_key_env="FREELLMAPI_API_KEY")},
    routes={"simple": (_AUTO,), "complex": (_AUTO,)},
    classifier=_AUTO,
)


class ConfigError(ValueError):
    pass


def parse_slot(text: str) -> Slot:
    upstream, sep, model = str(text).partition("/")
    if not (sep and upstream and model):
        raise ValueError("expected 'upstream/model'")
    return Slot(upstream, model)


def _slot(text, path: str, upstreams: dict) -> Slot:
    if not isinstance(text, str):
        raise ConfigError(f"{path}: expected a string")  # never echo the value, it may hold a secret
    try:
        slot = parse_slot(text)
    except ValueError as e:
        raise ConfigError(f"{path}: {e}") from None
    if slot.upstream not in upstreams:
        raise ConfigError(f"{path}: unknown upstream")
    return slot


def _mapping(value, path: str) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: expected a mapping")
    return value


def _typed(value, kind: type, path: str):
    ok = isinstance(value, (int, float)) if kind is float else isinstance(value, kind)
    if not ok or isinstance(value, bool) and kind is not bool:
        raise ConfigError(f"{path}: expected {kind.__name__}")
    return value


_ABSENT = object()


def _classifier(raw, upstreams: dict, use_defaults: bool) -> tuple[Slot | None, int, float]:
    if raw is _ABSENT:
        return (DEFAULT_CONFIG.classifier if use_defaults else None), 16, 8.0
    if raw is None or raw is False or raw == "":  # explicitly off
        return None, 16, 8.0
    if isinstance(raw, dict):
        slot = _slot(_typed(raw.get("model"), str, "classifier.model"), "classifier.model", upstreams)
        return (slot,
                _typed(raw.get("max_tokens", 16), int, "classifier.max_tokens"),
                float(_typed(raw.get("timeout_s", 8.0), float, "classifier.timeout_s")))
    return _slot(_typed(raw, str, "classifier"), "classifier", upstreams), 16, 8.0


def parse_config(raw: dict) -> RouterConfig:
    raw = _mapping(raw, "config")
    raw_upstreams = raw.get("upstreams")
    use_defaults = raw_upstreams is None  # defaults for routes and classifier only go with the default upstreams
    upstreams = dict(DEFAULT_CONFIG.upstreams) if use_defaults else {}
    for name, body in ({} if raw_upstreams is None else _mapping(raw_upstreams, "upstreams")).items():
        path = f"upstreams.{name}"
        body = _mapping(body, path)
        if not body.get("base_url"):
            raise ConfigError(f"{path}.base_url: required")
        window = _typed(body.get("context_window", 0), int, f"{path}.context_window")
        if window < 0:
            raise ConfigError(f"{path}.context_window: must not be negative")
        upstreams[name] = Upstream(
            name, str(body["base_url"]), str(body.get("api_key_env", "")),
            _typed(body.get("local", False), bool, f"{path}.local"),
            str(body.get("runtime", "")), window,
        )
    raw_routes = raw.get("routes")
    if raw_routes is None and not use_defaults:
        raise ConfigError("routes: required when upstreams is set")
    routes = {}
    for tier, slots in (DEFAULT_CONFIG.routes if raw_routes is None else _mapping(raw_routes, "routes")).items():
        if raw_routes is None:
            slots = [f"{s.upstream}/{s.model}" for s in slots]
        if not isinstance(slots, list) or not slots:
            raise ConfigError(f"routes.{tier}: expected a non-empty list")
        routes[tier] = tuple(_slot(s, f"routes.{tier}[{i}]", upstreams) for i, s in enumerate(slots))
    default_route = _typed(raw.get("default_route", "complex"), str, "default_route")
    if default_route not in routes:
        raise ConfigError("default_route: no route has that name")
    hints = _mapping(raw.get("channel_hints") or {}, "channel_hints")
    for platform, tier in hints.items():
        if _typed(tier, str, f"channel_hints.{platform}") not in routes:
            raise ConfigError(f"channel_hints.{platform}: no route has that name")
    classifier, max_tokens, timeout_s = _classifier(raw.get("classifier", _ABSENT), upstreams, use_defaults)
    memory_to_cloud = _typed(raw.get("memory_to_cloud", "strip"), str, "memory_to_cloud")
    if memory_to_cloud not in MEMORY_MODES:
        raise ConfigError("memory_to_cloud: expected strip or allow")
    return RouterConfig(
        upstreams=upstreams,
        routes=routes,
        classifier=classifier,
        classifier_max_tokens=max_tokens,
        classifier_timeout_s=timeout_s,
        default_route=default_route,
        channel_hints=dict(hints),
        save_traces=_typed(raw.get("save_traces", True), bool, "save_traces"),
        cloud_window_default=_typed(raw.get("cloud_window_default", 128_000), int, "cloud_window_default"),
        show_steps=_typed(raw.get("show_steps", True), bool, "show_steps"),
        memory_to_cloud=memory_to_cloud,
    )


def load_config(hermes_home: Path) -> tuple[RouterConfig, list[str]]:
    path = Path(hermes_home) / "config.yaml"
    try:
        data = safe_load(path.read_text()) or {}
        section = data["plugins"]["entries"][SECTION]
    except (OSError, KeyError, TypeError):
        return DEFAULT_CONFIG, []
    except Exception as e:  # unparsable YAML must not stop Hermes
        # Never format the exception: its message quotes the offending line, which may hold a secret.
        # Not even e.problem: ruamel's duplicate-key error quotes both values.
        mark = getattr(e, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        return DEFAULT_CONFIG, [f"config.yaml: {type(e).__name__}{where}"]
    try:
        return parse_config(section or {}), []
    except ConfigError as e:
        return DEFAULT_CONFIG, [str(e)]


def window(cfg: RouterConfig, slot: Slot) -> int:
    up = cfg.upstreams[slot.upstream]
    return up.context_window or (0 if up.local else cfg.cloud_window_default)


def _cloud_windows(cfg: RouterConfig) -> list[tuple[Slot, int]]:
    return [(s, window(cfg, s)) for slots in cfg.routes.values() for s in slots
            if not cfg.upstreams[s.upstream].local]


def reported_context(cfg: RouterConfig) -> int:
    return max(FLOOR, min((w for _, w in _cloud_windows(cfg)), default=FLOOR))


def cloud_slots_below_floor(cfg: RouterConfig) -> list[Slot]:
    return list(dict.fromkeys(s for s, w in _cloud_windows(cfg) if w < FLOOR))
