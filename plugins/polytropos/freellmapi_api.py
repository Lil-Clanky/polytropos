"""FreeLLMAPI in the Polytropos tab: one health state with attention items, quota, usage, Connect (the unified key),
the key helper and the actions. docs/dev/freellmapi.md is the contract for the views.

It runs in the dashboard's process and talks to FreeLLMAPI on this machine; the browser never does (FreeLLMAPI's CORS
allows only its own dashboard). Secrets stay on this side: the unified key goes into the profile's .env through
Hermes, provider keys go to FreeLLMAPI only, and the dashboard session is held in this process and in a 0600 file in
Polytropos's data folder. None of them is returned, logged or echoed."""

import contextlib
import hashlib
import http.client
import importlib
import ipaddress
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from . import board, freellm
from . import freellmapi_providers as providers
from . import freellmapi_service as service
from ._shared import paths
from .freellmapi_service import Problem, mask
from .settings import shown_url

log = logging.getLogger(__name__)
Call = Callable[..., tuple[int | None, Any]]
SESSION_FILE = "dashboard-session.json"
# Why the install account does not sign in by itself: {"stamp": the admin file's [mtime_ns, size] that FreeLLMAPI
# refused} and {"until": the time FreeLLMAPI's lock on sign-in ends}
REFUSED_FILE = "dashboard-admin-refused.json"
LOCKOUT_S = 15 * 60  # routes/auth.ts: 5 wrong passwords lock an email for 15 minutes
KEY_NAME = "FREELLMAPI_API_KEY"
ROUTER_URL = board.FREELLMAPI_ADDRESS
PLATFORM = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_KEY_SHAPE = re.compile(r"[\x21-\x7e]{8,512}")  # printable, no spaces: what FreeLLMAPI hands out
PROVIDER_KEY = re.compile(r"[\x21-\x7e]{4,4096}")  # one provider key, as FreeLLMAPI's form takes it (one line)
SOON_S = 3600  # a pool that FreeLLMAPI expects to run dry within this time gets an attention item


# --- HTTP

def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def call(method: str, url: str, *, key: str | None = None, token: str | None = None, body: Any = None,
         timeout: float = 5.0) -> tuple[int | None, Any]:
    """One request to FreeLLMAPI on this machine: (status, JSON body), also for an HTTP error, so /readyz's reason
    survives; (None, None) when nothing answers. No proxy and no redirects, as board's own requests."""
    headers = {"Accept": "application/json"}
    if token or key:
        headers["Authorization"] = f"Bearer {token or key}"
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with board._opener().open(request, timeout=timeout) as response:
            return response.status, _json(response.read())
    except urllib.error.HTTPError as error:
        try:
            return error.code, _json(error.read())
        except (OSError, http.client.HTTPException):
            return error.code, None
    except (OSError, ValueError, http.client.HTTPException):
        return None, None


def _loopback(url: str) -> bool:
    host = urlparse(url).hostname or ""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _port(url: str) -> int | None:
    try:
        parsed = urlparse(url)
        return parsed.port or {"http": 80, "https": 443}.get(parsed.scheme)
    except ValueError:
        return None


def _error(data: Any, status: int | None, secret: str | None = None) -> str:
    """FreeLLMAPI's own error message, masked; a key the user sent never comes back in it."""
    err = data.get("error") if isinstance(data, dict) else None
    text = err.get("message") if isinstance(err, dict) else err if isinstance(err, str) else None
    text = str(text or (f"FreeLLMAPI answered HTTP {status}" if status else "FreeLLMAPI is not running"))
    if secret:
        text = text.replace(secret, "[key]")
    return mask(text)[:300]


# --- the dashboard session

_sessions: dict[str, str] = {}  # FreeLLMAPI's URL -> its dashboard session, in this process
_sessions_lock = threading.Lock()


def _folder() -> Path:
    return paths.data_dir() / "freellmapi"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _keep(base: str, token: str) -> None:
    with _sessions_lock:
        _sessions[base] = token
        try:
            freellm.write_private(_folder() / SESSION_FILE, {"base": base, "token": token})
        except OSError:  # a data folder that cannot be written: the session lives in this process only
            pass


def _drop(base: str) -> None:
    with _sessions_lock:
        _sessions.pop(base, None)
        try:
            if _read(_folder() / SESSION_FILE).get("base") == base:
                (_folder() / SESSION_FILE).unlink(missing_ok=True)
        except OSError:
            pass


def _token(base: str, call: Call, *, fresh: bool = False) -> str | None:
    """A dashboard session for FreeLLMAPI at base: the one held; else a desktop session, which FreeLLMAPI's desktop
    app gives to a loopback caller; else a sign-in with the account Polytropos created at install. Each new session is
    a row in FreeLLMAPI's database, so one is kept for its 30 days instead of asking per request."""
    if not fresh:
        with _sessions_lock:
            held = _sessions.get(base)
        saved = _read(_folder() / SESSION_FILE)
        held = held or (saved.get("token") if saved.get("base") == base else None)
        if isinstance(held, str) and held:
            with _sessions_lock:
                _sessions[base] = held
            return held
    status, data = call("POST", f"{base}/api/auth/desktop-session")
    token = data.get("token") if status == 200 and isinstance(data, dict) else None
    if not token and _loopback(base):  # this machine's install account: never sent elsewhere
        token = _admin_login(base, call)
    if isinstance(token, str) and token:
        _keep(base, token)
        return token
    return None


_admin_refusal: dict = {}  # REFUSED_FILE's content in this process, also when the data folder cannot be written
_login_lock = threading.Lock()  # requests that come together try the install password once


def _stamp(path: Path) -> list[int] | None:
    try:
        info = path.stat()
    except OSError:
        return None
    return [info.st_mtime_ns, info.st_size]


def _refuse(**record: Any) -> None:
    _admin_refusal.update(_admin_refusal or _read(_folder() / REFUSED_FILE), **record)
    try:
        freellm.write_private(_folder() / REFUSED_FILE, dict(_admin_refusal))
    except OSError:
        pass


def _admin_trouble(admin_file: Path) -> str | None:
    """Why the install account does not sign in by itself now, or None. FreeLLMAPI deletes every session when the
    password is reset or changed, and locks an email for 15 minutes after 5 wrong passwords (also the user's own
    sign-in), so a refused password is not sent again until its file changes."""
    refusal = _admin_refusal or _read(_folder() / REFUSED_FILE)
    until = refusal.get("until")
    if isinstance(until, (int, float)) and until > time.time():
        return "FreeLLMAPI locked sign-in for 15 minutes after too many wrong passwords. Sign in after that."
    stamp = _stamp(admin_file)
    if stamp is not None and refusal.get("stamp") == stamp:
        return ("The password Polytropos saved at install no longer works, as after a password reset. Sign in once "
                "with FreeLLMAPI's dashboard email and password.")
    return None


def _admin_login(base: str, call: Call) -> str | None:
    """A session from the account a managed install created (dashboard-admin.json), until FreeLLMAPI refuses it."""
    admin_file = _folder() / freellm.ADMIN_FILE
    with _login_lock:
        admin = _read(admin_file)
        if not isinstance(admin.get("email"), str) or not isinstance(admin.get("password"), str) or \
                _admin_trouble(admin_file):
            return None
        status, data = call("POST", f"{base}/api/auth/login", body={"email": admin["email"],
                                                                    "password": admin["password"]})
        if status == 200 and isinstance(data, dict) and isinstance(data.get("token"), str):
            return data["token"]
        if status == 401:
            _refuse(stamp=_stamp(admin_file))
        elif status == 429:
            _refuse(until=time.time() + LOCKOUT_S)
        return None


def _sign_in_needed(base: str, call: Call) -> Problem:
    status, data = call("GET", f"{base}/api/auth/status")
    if status is None:
        return Problem(503, "FreeLLMAPI is not running.", session="not_running")
    if isinstance(data, dict) and data.get("needsSetup"):
        return Problem(401, "FreeLLMAPI has no account yet. Open its dashboard on the machine that runs it, create "
                            "the account, then sign in here.", session="setup_needed")
    why = _admin_trouble(_folder() / freellm.ADMIN_FILE) if _loopback(base) else None
    return Problem(401, why or "Sign in to FreeLLMAPI once with its dashboard email and password, so Polytropos can "
                               "manage its keys.", session="sign_in_needed")


def _answers(base: str, call: Call) -> bool:
    """FreeLLMAPI's own /livez answers at base, as health() tells it apart from another program."""
    # shortcut: a program that copies /livez's JSON still passes; only the managed service holding the port stops it
    code, live = call("GET", f"{base}/livez", timeout=2.0)
    return code is not None and isinstance(live, dict) and "status" in live


def _not_answering(base: str) -> Problem:
    return Problem(503, f"FreeLLMAPI does not answer at {shown_url(base)}: it is not running, or another program uses "
                        "its port.", session="not_running")


def api(method: str, base: str, path: str, *, body: Any = None, call: Call = call) -> tuple[int | None, Any]:
    """A dashboard API call with the session. A refused session is replaced once; with none to be had it raises the
    Problem that says how to get one. No session or password goes out before FreeLLMAPI itself answers at base."""
    if not _answers(base, call):
        raise _not_answering(base)
    token = _token(base, call)
    if token is None:
        raise _sign_in_needed(base, call)
    status, data = call(method, base + path, token=token, body=body)
    if status == 401:
        _drop(base)
        token = _token(base, call, fresh=True)
        if token is None:
            raise _sign_in_needed(base, call)
        status, data = call(method, base + path, token=token, body=body)
    return status, data


def sign_in(base: str, email: str, password: str, *, call: Call = call) -> dict:
    """Sign in with the user's dashboard account. The password goes to FreeLLMAPI only; the session stays here."""
    if not _answers(base, call):
        raise _not_answering(base)
    status, data = call("POST", f"{base}/api/auth/login", body={"email": email, "password": password})
    if status == 200 and isinstance(data, dict) and isinstance(data.get("token"), str):
        _keep(base, data["token"])
        return {"ok": True, "message": "Signed in. Polytropos keeps this session for FreeLLMAPI's 30 days."}
    if status is None:
        raise Problem(503, "FreeLLMAPI is not running.")
    if status == 401:
        raise Problem(401, "FreeLLMAPI did not accept this email and password.")
    if status == 429:
        raise Problem(429, "FreeLLMAPI locked sign-in for 15 minutes after too many wrong passwords. Try again after "
                           "that.")
    err = data.get("error") if isinstance(data, dict) else None
    if status == 403 and isinstance(err, dict) and err.get("type") == "password_login_disabled":
        raise Problem(403, "This FreeLLMAPI signs in only through single sign-on, which Polytropos cannot do.")
    raise Problem(502, _error(data, status, password))


def sign_out(base: str) -> dict:
    """Forget the session here. FreeLLMAPI keeps its row until it expires."""
    _drop(base)
    return {"ok": True}


# --- health

STATES = ("not_installed", "not_running", "port_moved", "unhealthy", "no_key", "key_refused", "no_providers",
          "providers_failing", "providers_limited", "client_profile_key", "healthy")
_CONNECT = {"action": "freellmapi.connect", "label": "Connect"}


def models_get(scope: str, call: Call = call) -> board.Get:
    """A board.Get whose keyed GET /v1/models answers are shared for 60 s by the status and the Models view, per
    profile. Other URLs go straight through."""
    def get(url: str, key: str | None = None, timeout: float = 3.0) -> tuple[int | None, Any]:
        if not url.endswith("/v1/models"):
            return call("GET", url, key=key, timeout=timeout)
        mark = hashlib.sha256((key or "").encode()).hexdigest()  # a changed key is a new answer
        cache = ("freellmapi-models", scope, url)
        hit = board.cached(cache, lambda: (mark, *call("GET", url, key=key, timeout=timeout)), ttl=60.0)
        if hit[0] != mark:
            board.forget(cache)
            hit = board.cached(cache, lambda: (mark, *call("GET", url, key=key, timeout=timeout)), ttl=60.0)
        if hit[1] is None:  # nothing answered: the next look asks again, so a FreeLLMAPI that starts shows at once
            board.forget(cache)
        return hit[1], hit[2]
    return get


def _minutes(iso: Any, now: float) -> int | None:
    at = _when(iso)
    return max(1, round((at - now) / 60)) if at is not None and at > now else None


def _when(iso: Any) -> float | None:
    if not isinstance(iso, str):
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _state(state: str, title: str, detail: str, fix: dict | None = None, **extra: Any) -> dict:
    level = {"healthy": "ok", "providers_limited": "warn", "client_profile_key": "info"}.get(state, "fail")
    return {"state": state, "level": level, "title": title, "detail": detail, "fix": fix, **extra}


def _down(kind: str | None, base: str, moved_to: str | None, call: Call) -> dict:
    """The state when the router's FreeLLMAPI address does not answer."""
    if moved_to and call("GET", f"{moved_to}/livez", timeout=2.0)[0] is not None:
        port = _port(moved_to)
        return _state("port_moved", f"FreeLLMAPI moved to port {port}",
                      f"The router still uses port {_port(base)}. Point it at port {port}; your routes stay as they "
                      "are.", {"action": "freellmapi.repoint", "label": f"Use port {port}"})
    if kind is None:
        if service.platform_name() == "windows":
            return _state("not_installed", "FreeLLMAPI is not installed",
                          "Polytropos sends cloud turns through FreeLLMAPI's desktop app. Install it from the "
                          "Microsoft Store.", {"action": "freellmapi.install_store", "label": "Install from the Store"})
        return _state("not_installed", "FreeLLMAPI is not installed",
                      "Polytropos sends cloud turns through FreeLLMAPI. Install it as a service.",
                      {"command": "hermes polytropos install --only freellmapi"})
    start = {"action": "freellmapi.start", "label": "Start FreeLLMAPI"}
    if kind == "managed":
        return _state("not_running", "FreeLLMAPI is not running",
                      "The service Polytropos runs has stopped. Start it, and look at its log if it stops again.",
                      start)
    if kind == "desktop" and service.platform_name() in ("windows", "macos"):
        return _state("not_running", "FreeLLMAPI is not running",
                      "Start FreeLLMAPI's desktop app. On Windows its tray icon can hide in the overflow area next to "
                      "the clock.", start)
    return _state("not_running", "FreeLLMAPI is not running", "Start FreeLLMAPI the way you installed it.")


def health(base: str, key: str | None, *, kind: str | None, models: board.Get, moved_to: str | None = None,
           call: Call = call, now: float | None = None) -> dict:
    """One state for FreeLLMAPI, from /livez, the keyed /v1/models call the Models view shares, /readyz and
    /v1/providers. The first state that blocks cloud turns wins; see STATES for the order."""
    now = time.time() if now is None else now
    extra = {"api_version": None, "ready_reason": None, "ready_upstreams": None, "unified_key": None,
             "enabled_providers": []}  # every state carries these, so the views can read them without checks
    code, live = call("GET", f"{base}/livez", timeout=2.0)
    if code is None:
        return {**_down(kind, base, moved_to, call), **extra}
    if not isinstance(live, dict) or "status" not in live:
        return _state("unhealthy", f"Another program answers at {shown_url(base)}",
                      "FreeLLMAPI cannot run there while it does. Stop that program or move FreeLLMAPI.", **extra)
    extra["api_version"] = live.get("version")  # set only when FreeLLMAPI itself answers: _fill_card relies on it
    if code != 200 or live.get("status") != "ok":
        checks = live.get("checks") if isinstance(live.get("checks"), dict) else {}  # {db, encryption_key}: booleans
        failed = ", ".join(sorted({"db": "database", "encryption_key": "encryption key"}.get(name, name)
                                  for name, ok in checks.items() if ok is not True)) or "a check"
        return _state("unhealthy", "FreeLLMAPI is not healthy",
                      f"Its own health check fails ({failed}). Restart it, and look at its log if it stays like this.",
                      {"action": "freellmapi.restart", "label": "Restart"} if kind == "managed" else None, **extra)
    if live.get("stored_keys_decryptable") is False:
        return _state("unhealthy", "FreeLLMAPI cannot read its provider keys",
                      "Its encryption key no longer opens the stored keys, so every provider fails. Restore the backup "
                      "that belongs with this encryption key, or add the keys again.", **extra)
    if not key:
        return _state("no_key", "Connect FreeLLMAPI to this profile",
                      "This profile has no FREELLMAPI_API_KEY, so cloud turns and the classifier fail. Connect fetches "
                      "FreeLLMAPI's unified key and saves it in this profile.", _CONNECT, **extra)
    keyed, _ = models(f"{base}/v1/models", key, 3.0)
    if keyed is None:
        return {**_down(kind, base, moved_to, call), **extra}
    if keyed in (401, 403):
        return _state("key_refused", "FreeLLMAPI refused this profile's key",
                      "The key was changed or made anew in FreeLLMAPI. Connect again to fetch the current one.",
                      {**_CONNECT, "label": "Connect again"}, **extra)
    if keyed != 200:
        return _state("unhealthy", "FreeLLMAPI is not healthy",
                      f"Its model list answers HTTP {keyed}. Restart it, and look at its log if it stays like this.",
                      {"action": "freellmapi.restart", "label": "Restart"} if kind == "managed" else None, **extra)
    rcode, ready = call("GET", f"{base}/readyz", timeout=2.0)
    pcode, provs = call("GET", f"{base}/v1/providers", key=key, timeout=3.0)
    rows = [p for p in (provs or {}).get("providers") or [] if isinstance(p, dict)] if isinstance(provs, dict) else []
    extra.update(unified_key=pcode == 200 if pcode in (200, 401) else None,
                 enabled_providers=[p["platform"] for p in rows if isinstance(p.get("platform"), str)],
                 ready_upstreams=ready.get("ready_upstreams") if isinstance(ready, dict) else None,
                 ready_reason=ready.get("reason") if rcode == 503 and isinstance(ready, dict) else None)
    reason = extra["ready_reason"]
    if reason == "no_upstreams_configured":
        return _state("no_providers", "FreeLLMAPI has no provider keys yet",
                      "Add a key for at least one provider on the FreeLLMAPI page, or accept the providers that need "
                      "no key. Until then every cloud turn fails.", **extra)
    if reason == "all_upstreams_unhealthy":
        return _state("providers_failing", "No FreeLLMAPI provider works right now",
                      "Every provider key fails its health check. Test the keys on the FreeLLMAPI page.", **extra)
    if reason == "all_upstreams_rate_limited":
        back = min((m for p in rows if (m := _minutes(p.get("resume_at"), now))), default=None)
        return _state("providers_limited", "Every FreeLLMAPI provider is rate limited",
                      "Cloud turns fail until the first provider is back" +
                      (f", in about {back} minutes." if back else "."), **extra)
    if reason == "db_unreachable":
        return _state("unhealthy", "FreeLLMAPI cannot reach its database",
                      "Restart FreeLLMAPI, and look at its log if it stays like this.",
                      {"action": "freellmapi.restart", "label": "Restart"} if kind == "managed" else None, **extra)
    if pcode == 401:
        return _state("client_profile_key", "Quota needs FreeLLMAPI's unified key",
                      "This profile uses a client key: turns work, but quota and usage need the unified key. Connect "
                      "saves the unified key instead.", {**_CONNECT, "label": "Use the unified key"}, **extra)
    count = extra["ready_upstreams"]
    return _state("healthy", "FreeLLMAPI is healthy",
                  f"{count} providers ready." if isinstance(count, int) else "Cloud turns can run.", **extra)


def router_replaced(config: dict, base: str) -> dict | None:
    """FreeLLMAPI's own 'Connect Hermes' makes a custom provider at FreeLLMAPI the default model, so turns skip the
    router. Seen as model.provider custom pointing at FreeLLMAPI, or using its key."""
    model = config.get("model") if isinstance(config.get("model"), dict) else {}
    if model.get("provider") != "custom":
        return None
    url = str(model.get("base_url") or "")
    here = _loopback(url) and _port(url) in {_port(base), paths.freellmapi_port()}
    if not here and KEY_NAME not in str(model.get("api_key") or ""):
        return None
    return {"model": model.get("default"), "base_url": shown_url(url) if url else None}


def links(base: str) -> dict | None:
    """Links into FreeLLMAPI's own dashboard. It answers only on the machine that runs it, so a view opened from
    another device hides them (or says so) when loopback_only is true; the key helper works from anywhere."""
    if not base.lower().startswith(("http://", "https://")):
        return None
    return {"dashboard": base, "keys": f"{base}/keys", "loopback_only": _loopback(base)}


def real_version(base: str, kind: str | None, call: Call = call) -> str | None:
    """FreeLLMAPI's release, not the API spec's version that /livez sends: the managed tag, else the app's own answer
    through the dashboard session, asked at most every 10 minutes."""
    if kind == "managed":
        return _managed_tag().removeprefix("v") or None

    def ask() -> str | None:
        try:
            status, data = api("GET", base, "/api/settings/version", call=call)
        except Problem:
            return None
        version = data.get("version") if status == 200 and isinstance(data, dict) else None
        return version.removeprefix("v") if isinstance(version, str) and version else None
    return board.cached(("freellmapi-version", base), ask, ttl=600.0)


def _managed_tag() -> str:
    return freellm.FreeLLM(node="node").current_tag()  # the release the managed service runs, e.g. v0.16.36


def _rated(pool: dict, now: float) -> bool:
    """As the outlook rates a pool (FreeLLMAPI's quota-balance.ts): not one that refills within the hour, nor an empty
    one whose reset passed (_forecast_pool already dropped it), so attention, the notice and the Desktop agree."""
    reset = _when(pool["reset_at"])
    if reset is not None:
        return reset - now >= 3600
    return not (isinstance(pool["remaining"], (int, float)) and pool["remaining"] <= 0)


def _low_pools(base: str, key: str, now: float, call: Call) -> list[dict]:
    status, forecast = call("GET", f"{base}/v1/quota-forecast", key=key, timeout=3.0)
    if status != 200 or not isinstance(forecast, dict):
        return []
    pools = [_forecast_pool(p, {}, now) for p in forecast.get("pools") or [] if isinstance(p, dict)]
    return [p for p in pools if (p["low_balance"] or p["runs_out_soon"]) and _rated(p, now)]


def add_to_status(data: dict, home: Path, key: str | None, *, call: Call = call, now: float | None = None) -> None:
    """Fill in /status's FreeLLMAPI card: `version` becomes the real release (the spec's moves to `api_version`) and
    `health` holds the state and the facts freellmapi_attention reads. A check that fails leaves them null."""
    card = data.setdefault("freellmapi", {})
    try:
        _fill_card(card, home, key, call, time.time() if now is None else now)
    except Exception as error:  # as board's guard card: a failed check never takes the whole page down
        log.warning("FreeLLMAPI health check failed: %s", type(error).__name__)
        card.update(version=None, api_version=None, health=None)


def _settle() -> None:
    """The managed service answers, so this boot applied its declarative config: the file becomes {}, also when the
    install's own wait for the first boot ran out."""
    try:
        freellm.FreeLLM(node="node").settle_config()
    except OSError:
        log.warning("FreeLLMAPI's declarative config could not be settled")


def _fill_card(card: dict, home: Path, key: str | None, call: Call, now: float) -> None:
    base, explicit = base_url(home), _explicit(home) is not None
    kind = service.kind()
    expected = f"http://127.0.0.1:{paths.freellmapi_port()}"
    moved_to = expected if explicit and _loopback(base) and _port(base) != _port(expected) else None
    state = health(base, key, kind=kind, models=models_get(str(home), call), moved_to=moved_to, call=call, now=now)
    if kind == "managed" and state["api_version"]:
        _settle()
    desktop = service.desktop_settings()
    tag = _managed_tag() if kind == "managed" else ""
    pinned = service.pinned_tag() if tag else None
    running = state["state"] not in ("not_installed", "not_running", "port_moved")
    low = board.cached(("freellmapi-low", str(home)), lambda: _low_pools(base, key, now, call), ttl=30.0) \
        if key and state.get("unified_key") else []
    shown = shown_url(base)  # a user, password or query in the address can hold a key: the browser gets none
    state.update(
        mode=kind, url=shown, links=links(shown),
        port={"configured": _port(base), "expected": _port(expected), "explicit": explicit},
        lan_access=desktop["lan_access"] if desktop else None,
        login_start=service.login_start(),
        router_replaced=router_replaced(board.config(home), base),
        low_pools=low,
        logging_providers=[p for p in state.pop("enabled_providers") if p in providers.OFF_BY_DEFAULT],
        update={"tag": tag, "pinned": pinned} if tag and pinned and tag != pinned else None)
    card["api_version"] = state["api_version"]
    card["version"] = real_version(base, kind, call) if running else None
    card["health"] = state


# --- attention

def _item(item_id: str, level: str, title: str, detail: str, fix: dict | None = None) -> dict:
    return {"id": item_id, "part": "freellmapi", "level": level, "title": title, "detail": detail, "fix": fix}


def freellmapi_attention(status: dict) -> list[dict]:
    """The FreeLLMAPI items for /attention, from /status as add_to_status filled it in. Items keep their id while the
    cause stays, so the tab can tell new ones from old ones."""
    h = (status.get("freellmapi") or {}).get("health") if isinstance(status, dict) else None
    if not isinstance(h, dict):
        return []
    items = []
    if h.get("state") not in (None, "healthy"):
        items.append(_item(f"freellmapi.{h['state']}", h["level"], h["title"], h["detail"], h.get("fix")))
    for pool in h.get("low_pools") or []:
        left = f"{pool['remaining']:,} {pool['metric']} left" if isinstance(pool.get("remaining"), (int, float)) \
            else "FreeLLMAPI marks it low"
        soon = f", runs out in about {m} minutes" if (m := pool.get("minutes_left")) else ""
        items.append(_item(f"freellmapi.quota.{pool['pool']}", "warn", f"{pool['name']} runs low on free quota",
                           f"{left}{soon}. Turns move to other providers when it is empty."))
    if h.get("router_replaced"):
        items.append(_item("freellmapi.router_replaced", "warn", "FreeLLMAPI's Connect Hermes replaced the router",
                           "Hermes's default model now goes straight to FreeLLMAPI, so turns skip the router. Put the "
                           "router back as the default model.",
                           {"action": "router.make_default", "label": "Put the router back"}))
    if h.get("lan_access"):
        items.append(_item("freellmapi.lan_access", "warn", "FreeLLMAPI listens on your network",
                           "Its LAN access setting is on, so other devices can reach its API, guarded only by the "
                           "unified key. Turn LAN access off in FreeLLMAPI's settings unless you need it."))
    login = h.get("login_start")
    if isinstance(login, dict) and login.get("enabled") is False:
        items.append(_item("freellmapi.login_start", "warn", "FreeLLMAPI does not start when you sign in",
                           "After a restart, cloud turns fail until you open FreeLLMAPI. " +
                           ("Add it to your Startup folder." if login.get("fix") else login.get("how", "")),
                           {"action": "freellmapi.login_start", "label": "Start at login"} if login.get("fix")
                           else None))
    if h.get("logging_providers"):
        names = ", ".join(providers.name(p) for p in h["logging_providers"])
        items.append(_item("freellmapi.privacy", "info", "Providers that log prompts are on",
                           f"{names} log or may share your prompts. Polytropos keeps them off unless you choose them.",
                           {"action": "freellmapi.privacy_default", "label": "Turn them off"}))
    if h.get("update"):
        items.append(_item("freellmapi.update", "info", f"FreeLLMAPI {h['update']['pinned']} is available",
                           f"{h['update']['tag']} runs now. Update it; a failed update rolls back.",
                           {"action": "update.freellmapi", "label": "Update FreeLLMAPI",
                            "command": "hermes polytropos update freellmapi"}))
    return items


# --- quota and usage

def _num(value: Any) -> int | float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _forecast_pool(p: dict, names: dict, now: float) -> dict:
    """One pool of /v1/quota-forecast. An unknown balance stays unknown (never 0), and a reset time that has passed is
    dropped: FreeLLMAPI resets it on its next request."""
    platform = str(p.get("platform") or "")
    reset = p.get("reset_at") if (_when(p.get("reset_at")) or 0) > now else None
    out_at = p.get("estimated_exhaustion_at") if (_when(p.get("estimated_exhaustion_at")) or 0) > now else None
    minutes = _minutes(out_at, now)
    return {"platform": platform, "name": names.get(platform) or providers.name(platform), "pool": p.get("pool"),
            "metric": "requests", "source": "forecast", "window": None,
            "used": _num(p.get("used")), "remaining": _num(p.get("remaining")), "limit": _num(p.get("limit")),
            "remaining_pct": _num(p.get("remaining_pct")),
            "balance": "known" if _num(p.get("remaining")) is not None else "unknown",
            "reset_at": reset, "seconds_until_reset": _num(p.get("seconds_until_reset")) if reset else None,
            "low_balance": p.get("low_balance") is True, "rate_per_min": _num(p.get("rate_per_min")),
            "estimated_exhaustion_at": out_at, "minutes_left": minutes,
            "runs_out_soon": minutes is not None and minutes * 60 <= SOON_S}


def _health_pools(base: str, names: dict, now: float, call: Call) -> tuple[list[dict], dict, str]:
    """Token, credit and Neuron pools, which /v1/quota-forecast leaves out, and every pool's reset window, from
    /api/health through the session. The tightest row per pool counts, as in FreeLLMAPI's own forecast."""
    try:
        status, data = api("GET", base, "/api/health", call=call)
    except Problem as problem:
        return [], {}, problem.extra.get("session", "sign_in_needed")
    if status != 200 or not isinstance(data, dict):
        return [], {}, "unavailable"
    states = [q for q in data.get("quotaStates") or [] if isinstance(q, dict)]
    # the forecast's pools are request pools; a pool's token row (Cerebras: per minute) has its own window
    windows = {(q.get("platform"), q.get("quotaPoolKey") or f"{q.get('platform')}::default"): q.get("resetStrategy")
               for q in states if q.get("metric") == "requests"}
    tightest: dict[tuple, dict] = {}
    for q in states:
        if q.get("metric") in (None, "requests"):
            continue
        pool = (q.get("platform"), q.get("quotaPoolKey") or f"{q.get('platform')}::default", q.get("metric"))
        old = tightest.get(pool)
        if old is None or (_num(q.get("remaining")) is not None and
                           (_num(old.get("remaining")) is None or q["remaining"] < old["remaining"])):
            tightest[pool] = q
    pools = []
    for (platform, pool, metric), q in tightest.items():
        reset = q.get("resetAt") if (_when(q.get("resetAt")) or 0) > now else None
        pools.append({"platform": platform, "name": names.get(platform) or providers.name(str(platform)),
                      "pool": pool, "metric": metric, "source": "health", "window": q.get("resetStrategy"),
                      "used": None, "remaining": _num(q.get("remaining")), "limit": _num(q.get("limit")),
                      "remaining_pct": None, "balance": "known" if _num(q.get("remaining")) is not None else "unknown",
                      "reset_at": reset, "seconds_until_reset": round(_when(reset) - now) if reset else None,
                      "low_balance": None, "rate_per_min": None, "estimated_exhaustion_at": None,
                      "minutes_left": None, "runs_out_soon": False})
    return pools, windows, "ok"


def _refused(base: str, key: str | None, status: int | None, call: Call) -> dict:
    """Why a unified-key endpoint said no, in health's terms."""
    if not key:
        return {"state": "no_key", "reason": "This profile has no FREELLMAPI_API_KEY. Connect first."}
    if status is None:
        return {"state": "not_running", "reason": "FreeLLMAPI is not running."}
    if status in (401, 403):
        if call("GET", f"{base}/v1/models", key=key, timeout=3.0)[0] == 200:
            return {"state": "client_profile_key",
                    "reason": "This profile uses a client key; quota and usage need FreeLLMAPI's unified key. "
                              "Connect saves the unified key instead."}
        return {"state": "key_refused", "reason": "FreeLLMAPI refused this profile's key. Connect again."}
    return {"state": "error", "reason": f"FreeLLMAPI answered HTTP {status}."}


def quota(base: str, key: str | None, *, call: Call = call, now: float | None = None) -> dict:
    """Every pool with its unit (metric) and FreeLLMAPI's reset window, the low-balance threshold, the per-status
    provider counts and the providers with display names."""
    now = time.time() if now is None else now
    status, forecast = call("GET", f"{base}/v1/quota-forecast", key=key) if key else (None, None)
    if status != 200 or not isinstance(forecast, dict):
        return {"available": False, **_refused(base, key, status, call)}
    _, provs = call("GET", f"{base}/v1/providers", key=key)
    rows = [p for p in (provs or {}).get("providers") or [] if isinstance(p, dict)] if isinstance(provs, dict) else []
    names = {p.get("platform"): p.get("name") for p in rows if isinstance(p.get("name"), str)}
    extra, windows, more = _health_pools(base, names, now, call)
    pools = [_forecast_pool(p, names, now) for p in forecast.get("pools") or [] if isinstance(p, dict)]
    for pool in pools:
        pool["window"] = windows.get((pool["platform"], pool["pool"]))
    return {"available": True, "generated_at": forecast.get("generated_at"),
            "threshold": forecast.get("low_balance_threshold"),
            "counts": provs.get("counts") if isinstance(provs, dict) else None,
            "providers": [{"platform": p.get("platform"), "name": p.get("name") or providers.name(str(p.get("platform"))),
                           "status": p.get("status"), "keys": _num(p.get("keys")),
                           "resume_at": p.get("resume_at") if (_when(p.get("resume_at")) or 0) > now else None,
                           "last_error": mask(str(p["last_error"]))[:300] if p.get("last_error") else None,
                           "requests_remaining_pct": _num(p.get("requests_remaining_pct"))} for p in rows],
            "pools": pools + extra, "more_pools": more}


def usage(base: str, key: str | None, *, call: Call = call) -> dict:
    """This month's requests and tokens per provider and per key, from GET /v1/usage (unified key only)."""
    status, data = call("GET", f"{base}/v1/usage", key=key) if key else (None, None)
    if status != 200 or not isinstance(data, dict):
        return {"available": False, **_refused(base, key, status, call)}

    def name(platform: Any) -> str:
        return "Removed keys" if platform == "removed" else providers.name(str(platform))
    return {"available": True, "month": data.get("month"), "resets_at": data.get("resetsAt"),
            "requests": _num(data.get("requests")), "tokens": _num(data.get("tokens")),
            "by_provider": [{"platform": r.get("platform"), "name": name(r.get("platform")),
                             "requests": _num(r.get("requests")), "tokens": _num(r.get("tokens"))}
                            for r in data.get("byPlatform") or [] if isinstance(r, dict)],
            "by_key": [{"key_id": r.get("keyId"), "platform": r.get("platform"), "name": name(r.get("platform")),
                        "label": r.get("label"), "enabled": r.get("enabled"), "requests": _num(r.get("requests")),
                        "tokens": _num(r.get("tokens")), "request_cap": _num(r.get("requestCap")),
                        "token_cap": _num(r.get("tokenCap"))}
                       for r in data.get("byKey") or [] if isinstance(r, dict)]}


# --- the key helper

def _safe_key(row: dict) -> dict:
    """A key row without the key: FreeLLMAPI's masked key and proxy URL stay here too."""
    error = row.get("lastHealthError")
    return {"id": row.get("id"), "label": row.get("label"), "status": row.get("status"),
            "enabled": row.get("enabled"), "keyless": row.get("keyless"), "last_checked_at": row.get("lastCheckedAt"),
            "last_error": mask(str(error))[:300] if error else None}


def provider_list(base: str, *, call: Call = call) -> dict:
    """Every provider with configured, keyless, key count and enabled, plus Polytropos's signup links, privacy labels
    and key help. Without a session it still lists the providers, so the view can show where to sign up."""
    try:
        status, data = api("GET", base, "/api/keys/providers", call=call)
        if status != 200 or not isinstance(data, dict):
            raise Problem(502, _error(data, status), session="ok")
        kstatus, keys = api("GET", base, "/api/keys", call=call)
        _, keyless = api("GET", base, "/api/keys/keyless-available", call=call)
    except Problem as problem:
        return {"available": False, "session": problem.extra.get("session", "ok"), "reason": str(problem),
                "summary": None, "keyless_available": [],
                "providers": [{**p, "kind": "search" if p["search"] else "chat", "configured": None, "key_count": None,
                               "enabled_key_count": None, "enabled": None, "keys": []}
                              for p in providers.all_providers() if not p["hidden"] and not p["retired"]]}
    by_platform: dict[str, list] = {}
    for row in keys if kstatus == 200 and isinstance(keys, list) else []:
        if isinstance(row, dict):
            by_platform.setdefault(row.get("platform"), []).append(_safe_key(row))
    rows = []
    for p in data.get("providers") or []:
        if not isinstance(p, dict) or not isinstance(p.get("platform"), str):
            continue
        enabled = _num(p.get("enabledKeyCount"))
        rows.append({**providers.info(p["platform"], p.get("name")), "kind": p.get("kind"),
                     "keyless": bool(p.get("keyless")), "configured": bool(p.get("configured")),
                     "key_count": _num(p.get("keyCount")), "enabled_key_count": enabled,
                     "enabled": bool(enabled), "keys": by_platform.get(p["platform"], [])})
    return {"available": True, "session": "ok", "reason": None, "summary": data.get("summary"), "providers": rows,
            "keyless_available": [providers.info(k["platform"], k.get("name"))
                                  for k in (keyless or {}).get("providers") or []
                                  if isinstance(k, dict) and isinstance(k.get("platform"), str)]
            if isinstance(keyless, dict) else []}


def add_key(base: str, platform: str, key: str | None, label: str | None = None, *, call: Call = call) -> dict:
    """Give FreeLLMAPI a provider key, or accept a provider that needs none (no key). The key is not kept, logged or
    sent back: the answer holds FreeLLMAPI's id, status and notice only."""
    body = {"platform": platform, **({"key": key} if key else {}), **({"label": label} if label else {})}
    status, data = api("POST", base, "/api/keys", body=body, call=call)
    if status in (200, 201) and isinstance(data, dict):
        notice = data.get("notice")
        return {"ok": True, "id": data.get("id"), "platform": platform, "status": data.get("status"),
                "enabled": data.get("enabled"), "models_available": _num(data.get("modelsAvailable")),
                "notice": mask(str(notice))[:300] if notice else None}
    raise Problem(400 if status == 400 else 502, _error(data, status, key))


def check_key(base: str, key_id: int, *, call: Call = call) -> dict:
    """FreeLLMAPI's own test of one stored key (its Test button): the key's new status. FreeLLMAPI answers status
    'error' for an id it does not have (services/health.ts), so a gone key is told apart by the key list."""
    status, data = api("POST", base, f"/api/health/check/{key_id}", call=call)
    if status != 200 or not isinstance(data, dict):
        raise Problem(502, _error(data, status))
    if data.get("status") == "error":
        kstatus, keys = api("GET", base, "/api/keys", call=call)
        if kstatus == 200 and isinstance(keys, list) and \
                not any(isinstance(k, dict) and k.get("id") == key_id for k in keys):
            raise Problem(404, "FreeLLMAPI has no key with this id any more. Load the list again.")
    return {"ok": True, "id": key_id, "status": data.get("status")}


def set_provider(base: str, platform: str, enabled: bool, *, call: Call = call) -> dict:
    """Switch every key of a provider on or off."""
    status, data = api("PATCH", base, f"/api/keys/platform/{platform}", body={"enabled": enabled}, call=call)
    if status == 200 and isinstance(data, dict):
        return {"ok": True, "platform": platform, "enabled": data.get("enabled"),
                "updated_keys": _num(data.get("updatedKeys"))}
    raise Problem(400 if status == 400 else 502, _error(data, status))


def keyless_choice(base: str, choice: str, *, call: Call = call) -> dict:
    """FreeLLMAPI's offer of the providers that need no key: enable all of them, or dismiss the offer. One provider
    is accepted with add_key without a key."""
    status, data = api("POST", base, f"/api/keys/keyless-available/{choice}", call=call)
    if status == 200 and isinstance(data, dict):
        return {"ok": True, "enabled": [p for p in data.get("enabled") or [] if isinstance(p, str)]}
    raise Problem(502, _error(data, status))


# --- actions

def _explicit(home: Path) -> str | None:
    """The FreeLLMAPI address this profile's config.yaml sets, or None."""
    url = board.dig(board.config(home), ROUTER_URL)
    return url if isinstance(url, str) else None


def base_url(home: Path) -> str:
    """FreeLLMAPI's root for this profile: the address config.yaml sets, as the router reads it. Without one, the
    port FreeLLMAPI uses now: the router's default takes the port when its process starts (polytropos_router/
    config.py), so new sessions follow a moved desktop app at once and the gateway after a restart."""
    return board.freellmapi_base(home)


def forget(home: Path) -> None:
    """Drop the cached views of this profile, so a change shows at once."""
    board.forget(("status", str(home)), ("models", str(home)), ("quota", str(home)), ("freellmapi-low", str(home)),
                 ("freellmapi-quota", str(home)), ("freellmapi-usage", str(home)), ("freellmapi-service",),
                 ("freellmapi-providers", str(home)), ("freellmapi-models", str(home), f"{base_url(home)}/v1/models"))


def _save_env(name: str, value: str) -> None:
    from hermes_cli.config import save_env_value_secure  # Hermes's own writer of this profile's .env
    save_env_value_secure(name, value)


def connect(home: Path, params: dict | None = None, *, call: Call = call,
            save: Callable[[str, str], None] | None = None) -> dict:
    """Fetch FreeLLMAPI's unified key through its own API (never its database or .env) and save it as this profile's
    FREELLMAPI_API_KEY. Also what to do after a 401: the key was made anew."""
    base = base_url(home)
    status, data = api("GET", base, "/api/settings/api-key", call=call)
    key = data.get("apiKey") if status == 200 and isinstance(data, dict) else None
    if not isinstance(key, str) or not _KEY_SHAPE.fullmatch(key):
        raise Problem(502, f"FreeLLMAPI did not hand out its key ({_error(data, status)}).")
    try:
        (save or _save_env)(KEY_NAME, key)
    except ValueError as error:  # Hermes refuses: the key is locked by a managed scope
        raise Problem(409, mask(str(error))[:300])
    forget(home)
    return {"ok": True, "message": "Connected: this profile now uses FreeLLMAPI's unified key."}


_own_lock = threading.RLock()


def _config_lock():
    """The lock Hermes's own dashboard holds while it changes config.yaml, else one of this module's own."""
    try:
        lock = getattr(importlib.import_module("hermes_cli.config_backend"), "CONFIG_MUTATION_LOCK", None)
    except Exception:  # not in this Hermes
        lock = None
    return lock or _own_lock


BUSY = "Polytropos is installing, updating or changing settings in another command right now. Try again when it ends."


@contextlib.contextmanager
def _command_lock():
    """state.lock, which every Polytropos command that changes state.json or the FreeLLMAPI service holds, in a
    terminal or in any profile's dashboard: refused at once while one runs, before anything changes."""
    from . import state
    try:
        with state.lock():
            yield
    except state.Busy:
        raise Problem(409, BUSY) from None


def _refuse_when_managed(action: str) -> None:
    """On a managed Hermes, save_config writes nothing and says so on stderr only: refuse, as PUT /settings does."""
    try:
        from hermes_cli.config import format_managed_message, is_managed
    except ImportError:  # a Hermes without managed installs
        return
    if is_managed():
        raise Problem(409, " ".join(format_managed_message(action).split()))


def repoint(home: Path, params: dict | None = None) -> dict:
    """Point the router's freellmapi upstream at the port FreeLLMAPI uses now. Only that base_url changes, never the
    routes, and uninstall can put the old value back."""
    from hermes_cli.config import load_config, save_config
    from . import settings, state
    port, name = paths.freellmapi_port(), ROUTER_URL
    _refuse_when_managed("change the router's FreeLLMAPI address")
    with _config_lock(), _command_lock():  # a command running meanwhile would write over state.json's record
        old = board.dig(board.config(home), name)
        if not isinstance(old, str):
            raise Problem(409, "This profile sets no FreeLLMAPI address of its own: the router follows FreeLLMAPI's "
                               "port by itself after the gateway restarts.")
        parsed = urlparse(old)
        if not _loopback(old) or parsed.port is None:
            raise Problem(409, "The router's FreeLLMAPI address is not on this machine, so Polytropos leaves it.")
        if parsed.port == port:
            return {"ok": True, "changed": False, "message": f"The router already uses port {port}."}
        new = parsed._replace(netloc=f"{parsed.hostname}:{port}" if ":" not in (parsed.hostname or "")
                              else f"[{parsed.hostname}]:{port}").geturl()
        config = load_config()
        settings.put(config, name, new)
        save_config(config)
        saved = state.load_state()
        state.record_config_change(saved, str(home), name, old, new)
        state.save_state(saved)
    forget(home)
    return {"ok": True, "changed": True, "message": f"The router now uses FreeLLMAPI on port {port}."}


def privacy_default(home: Path, params: dict | None = None, *, call: Call = call) -> dict:
    """Turn off the providers that log or train on prompts (Kilo, AI Horde, OVH), as a new managed install has them.
    A provider without keys has nothing to turn off."""
    base, done, failed = base_url(home), [], []
    for platform in providers.OFF_BY_DEFAULT:
        status, data = api("PATCH", base, f"/api/keys/platform/{platform}", body={"enabled": False}, call=call)
        if status == 200 and isinstance(data, dict):
            done += [platform] if data.get("updatedKeys") else []
        elif status != 400:  # 400: a FreeLLMAPI that does not know the provider
            failed.append(platform)
    forget(home)
    if failed:
        raise Problem(502, f"FreeLLMAPI did not turn off {', '.join(failed)}.", turned_off=done)
    names = ", ".join(providers.name(p) for p in done)
    return {"ok": True, "turned_off": done,
            "message": f"Turned off {names}." if done else "None of them was on."}


def _with_forget(run: Callable[..., dict]) -> Callable[[Path, dict], dict]:
    def action(home: Path, params: dict) -> dict:
        result = run()
        forget(home)
        return result
    return action


def _locked(run: Callable[..., dict]) -> Callable[[Path, dict], dict]:
    """_with_forget for a change to the service, while no Polytropos command holds the lock: an update or a rollback
    stops the service and copies its database, and a start in between could tear the copy."""
    action = _with_forget(run)

    def locked(home: Path, params: dict) -> dict:
        with _command_lock():
            return action(home, params)
    return locked


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    run: Callable[[Path, dict], dict]  # (profile home, params) -> {"ok", "message", ...}; raises Problem
    confirm: str | None = None  # the question the tab asks first; run_action refuses without params["confirm"]
    long: bool = False  # minutes rather than seconds: run it as a job
    available: Callable[[Path], bool] = lambda home: True


def _managed(home: Path) -> bool:
    return service.kind() == "managed"


def _moved(home: Path) -> bool:
    """Repoint can help: config.yaml sets an address on this machine and FreeLLMAPI now uses another port."""
    base = base_url(home)
    return _explicit(home) is not None and _loopback(base) and _port(base) != paths.freellmapi_port()


ACTIONS = {a.id: a for a in (
    Action("freellmapi.connect", "Connect", connect),
    Action("freellmapi.repoint", "Use FreeLLMAPI's new port", repoint, available=_moved),
    Action("freellmapi.start", "Start FreeLLMAPI", _locked(service.start),
           available=lambda home: service.kind() == "managed" or service.windows_app()["kind"] is not None or (
               service.platform_name() == "macos" and service.kind() == "desktop")),
    Action("freellmapi.stop", "Stop FreeLLMAPI", _locked(service.stop),
           confirm="Stop FreeLLMAPI? Cloud turns fail until it runs again.", available=_managed),
    Action("freellmapi.restart", "Restart FreeLLMAPI", _locked(service.restart), available=_managed),
    Action("freellmapi.install_store", "Install from the Microsoft Store", _with_forget(service.install_store),
           confirm="Install FreeLLMAPI from the Microsoft Store with winget? This accepts the Microsoft Store's terms "
                   "and FreeLLMAPI's license for you.", long=True,
           available=lambda home: service.platform_name() == "windows" and service.windows_app()["kind"] is None),
    Action("freellmapi.login_start", "Start at login", _with_forget(service.enable_login_start),
           confirm="Add FreeLLMAPI to your Startup folder, so it starts when you sign in to Windows?",
           available=lambda home: (service.login_start() or {}).get("fix") == "freellmapi.login_start"),
    Action("freellmapi.privacy_default", "Turn off providers that log prompts", privacy_default,
           confirm="Turn off Kilo, AI Horde and OVH in FreeLLMAPI? They log or may share your prompts. You can turn "
                   "them on again in the key helper."),
)}


def describe_actions(home: Path) -> list[dict]:
    """The actions for /actions: whether each can run now on this machine."""
    out = []
    for a in ACTIONS.values():
        try:
            ok = bool(a.available(home))
        except Exception:  # a check that cannot run here means the action cannot either
            ok = False
        out.append({"id": a.id, "label": a.label, "confirm": a.confirm, "long": a.long, "available": ok})
    return out


def run_action(action_id: str, home: Path, params: dict | None = None) -> dict:
    """Run one action by id, in the request. One with a confirm question runs only with {"confirm": true}. A long one
    runs as a job only (POST /actions/<id>), where it cannot run twice or outlast the request."""
    action = ACTIONS.get(action_id)
    if action is None:
        raise Problem(404, f"No action {action_id}.")
    params = params if isinstance(params, dict) else {}
    if action.confirm and params.get("confirm") is not True:
        raise Problem(400, "Confirm this action first.", confirm=action.confirm)
    if action.long:
        raise Problem(409, f"{action.label} takes minutes, so it runs as a job: POST /actions/{action_id}.")
    return action.run(home, params)


# --- orchestrator: the same actions in the tab's generic registry (actions.py), so an attention fix or a part can run
# them by id. Each runs as a job; the POST to /actions/<id> is the confirmation, as for every generic action.
from . import actions as _generic  # noqa: E402
from . import jobs as _jobs  # noqa: E402

_ALONE = {"freellmapi.start", "freellmapi.stop", "freellmapi.restart", "freellmapi.install_store"}


def _as_job(a: Action) -> Callable:
    def run(args: dict, job: "_jobs.Job") -> dict:
        try:
            result = a.run(job.home, {"confirm": True})
        except Problem as problem:
            raise _jobs.JobError(str(problem))
        if isinstance(result, dict) and isinstance(result.get("message"), str):
            job.say(result["message"])
        return result
    return run


def _why_not(a: Action) -> Callable[[Path], str | None]:
    return lambda home: None if a.available(home) else "FreeLLMAPI does not offer this on this machine now"


for _a in ACTIONS.values():
    if _a.id not in _generic.REGISTRY:  # a reload must not register twice
        _generic.action(_a.id, _a.label, "freellmapi", _a.confirm, available=_why_not(_a),
                        alone=_a.id in _ALONE)(_as_job(_a))
