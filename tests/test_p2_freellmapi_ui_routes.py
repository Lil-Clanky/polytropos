"""The FreeLLMAPI view's own routes (docs/dev/freellmapi-ui.md): FreeLLMAPI's 30-day request count for the
getting-started checklist, and Check again, after which /status is a fresh check. FreeLLMAPI answers through a
stand-in of freellmapi_api.call: nothing goes on the network."""

import importlib.util
import sys
from pathlib import Path

import pytest

from polytropos import board
from polytropos import freellmapi_api as fl
from polytropos import freellmapi_ui as fl_ui

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:3001"


@pytest.fixture(autouse=True)
def _clean(tmp_home):
    board._health.clear()
    fl._sessions.clear()
    fl._admin_refusal.clear()
    yield
    board._health.clear()
    fl._sessions.clear()
    fl._admin_refusal.clear()


def freellmapi(summary=(200, {"totalRequests": 42}), desktop=True):
    """fl.call for a FreeLLMAPI that hands out a desktop session (or not) and answers its analytics summary."""
    seen = []

    def call(method, url, *, key=None, token=None, body=None, timeout=5.0):
        path = url[len(BASE):]
        seen.append((method, path, token))
        if path == "/livez":
            return 200, {"status": "ok"}
        if path == "/api/auth/desktop-session":
            return (200, {"token": "session-1"}) if desktop else (404, None)
        if path == "/api/auth/status":
            return 200, {"needsSetup": False}
        if path == "/api/analytics/summary?range=30d":
            return summary if token == "session-1" else (401, None)
        return 404, None
    call.seen = seen
    return call


def test_the_count_is_freellmapis_own_30_day_total():
    call = freellmapi()
    assert fl_ui.setup(BASE, call=call) == {"available": True, "requests": 42, "session": "ok", "reason": None}
    assert ("GET", "/api/analytics/summary?range=30d", "session-1") in call.seen
    assert fl_ui.setup(BASE, call=freellmapi((200, {"totalRequests": 0})))["requests"] == 0  # known: none yet


@pytest.mark.parametrize("summary", [(200, {"totalRequests": True}), (200, {"totalRequests": -1}),
                                     (200, {"totalRequests": "42"}), (200, {"totalRequests": 4.5}), (200, {}),
                                     (200, None), (500, {"error": "boom"}), (None, None)])
def test_an_answer_without_a_count_stays_unknown(summary):
    answer = fl_ui.setup(BASE, call=freellmapi(summary))
    assert answer["available"] is False and answer["requests"] is None and answer["reason"]


def test_without_a_session_it_says_how_to_get_one():
    answer = fl_ui.setup(BASE, call=freellmapi(desktop=False))
    assert answer == {"available": False, "requests": None, "session": "sign_in_needed", "reason": answer["reason"]}
    assert "Sign in to FreeLLMAPI" in answer["reason"]


def _api(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir(exist_ok=True)
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_fl_ui_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    api.board._health.clear()  # plugin_api's own copy of the package keeps its own caches
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    return TestClient(app), api


def test_the_count_is_kept_a_minute_and_check_again_forgets_every_cached_check(tmp_home, monkeypatch):
    client, api = _api(tmp_home, monkeypatch)
    asked = []

    def setup(base):
        asked.append(base)
        return {"available": True, "requests": len(asked), "session": "ok", "reason": None}
    monkeypatch.setattr(api.fl_ui, "setup", setup)
    url, home = "/api/plugins/polytropos/freellmapi", str(api._home())
    assert client.get(f"{url}/setup").json()["requests"] == 1
    assert client.get(f"{url}/setup").json()["requests"] == 1  # from the cache
    api.board.cached(("status", home), lambda: {"cached": True})
    assert client.post(f"{url}/check").json() == {"ok": True}
    assert ("status", home) not in api.board._health  # the next /status checks FreeLLMAPI anew
    assert client.get(f"{url}/setup").json()["requests"] == 2
    api.board._health.clear()
