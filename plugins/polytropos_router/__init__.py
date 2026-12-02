"""Hermes model-provider plugin: registers the router as the provider ``polytropos-router``."""

import logging
from pathlib import Path

from ._shared import paths
from .client import LOCAL_ONLY, LocalOnly, RouterClient, UpstreamDown
from .config import load_config, models, reported_context

logger = logging.getLogger("hermes_plugins.polytropos_router")
REGISTERED: list = []  # profiles registered while Hermes is absent (tests)

try:
    from providers import register_provider
    from providers.base import ProviderProfile
except ImportError:
    class ProviderProfile:  # stand-in so the package imports without Hermes
        def __init__(self, **fields):
            self.__dict__.update(fields)

    register_provider = REGISTERED.append


def _home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # lazy: follows the active profile
    except ImportError:
        return paths.hermes_home()
    return get_hermes_home()


def _config():
    cfg, problems = load_config(_home())
    for problem in problems:
        logger.warning("router config: %s", problem)
    return cfg


def classify_api_error(error, model=None, **_) -> dict | None:
    """Hermes asks the provider how to treat its errors (agent/error_classifier.py, _profile_verdict). An upstream
    that is not running is no reason to retry: Hermes then tries its fallback providers, or shows the message. An error
    of the model local never goes on to a fallback provider, which can be a cloud one. ``model``: the session's model,
    which Hermes passes, so that an error Hermes raises itself on local, such as a stale stream, stays here too."""
    if isinstance(error, LocalOnly) and error.overflow:  # too big for every local window: a compressed one may fit
        return {"reason": "context_overflow", "should_compress": True, "should_fallback": False}
    if getattr(error, LOCAL_ONLY, False) or model == "local":
        # Not "unknown": Hermes still falls back on an unknown ValueError or TypeError (turn_api_error.py,
        # _unclassified_local). This reason has no recovery of its own, and Hermes words it as the default refusal.
        return {"reason": "incomplete_response", "retryable": False, "should_fallback": False}
    if isinstance(error, UpstreamDown):
        return {"reason": "unknown", "retryable": False, "should_fallback": True}
    return None


class PolytroposRouterProfile(ProviderProfile):
    def create_client(self, **client_kwargs) -> RouterClient:
        extra = {}
        try:
            from agent.secret_scope import get_secret  # the active profile's secret, as Hermes resolves it
            extra["env_lookup"] = get_secret
        except ImportError:
            pass
        # profile: the same key as state.json's (str of the Hermes home), as the trace file is shared by all profiles
        return RouterClient(_config(), api_key=client_kwargs.get("api_key"), profile=str(_home()),
                            trace_path=paths.state_dir() / "router-traces.jsonl", **extra)

    def get_model_context_length(self, model: str) -> int:
        return reported_context(_config(), model)

    def fetch_models(self, *, api_key=None, base_url=None, timeout=8.0) -> list[str]:
        return models(_config())


register_provider(PolytroposRouterProfile(
    name="polytropos-router", display_name="Polytropos router",
    description="Routes each turn to a local or free cloud model", base_url="polytropos://router",
    env_vars=("FREELLMAPI_API_KEY",), fallback_models=("auto", "local", "cloud", "simple", "complex"),
    supports_streaming=True,
    supports_health_check=False, supports_model_listing=False, classify_api_error=classify_api_error))
