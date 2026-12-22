"""The Ponytail view's routes in plugin_api.py (docs/dev/ponytail.md): thin, every input checked, errors as JSON with
a reason, and the level switch through POST /actions/ponytail.set_level."""

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

from polytropos import ponytail_card, settings
from test_p2_ponytail_board import make_store, session

ROOT = Path(__file__).resolve().parent.parent
BASE = "/api/plugins/polytropos"


@pytest.fixture
def client(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    for name in ("PONYTAIL_DEFAULT_MODE", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_home / ".hermes"
    home.mkdir()
    constants = type(sys)("hermes_constants")
    constants.get_hermes_home = lambda: home
    monkeypatch.setitem(sys.modules, "hermes_constants", constants)
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_ponytail_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix=BASE)
    return TestClient(app), home


def test_the_board_checks_its_period_and_is_not_cached_by_the_browser(client):
    http, home = client
    got = http.get(f"{BASE}/ponytail/board", params={"days": 30})
    assert got.status_code == 200 and got.headers["cache-control"] == "no-store"
    assert got.json()["found"] is False and got.json()["days"] == 30 and got.json()["claude_code"] is None
    assert http.get(f"{BASE}/ponytail/board", params={"days": 8}).json() == {"detail": "days must be 7, 30, 90 or 365"}
    assert http.get(f"{BASE}/ponytail/board", params={"days": "x"}).status_code == 422
    (home / "state.db").write_bytes(b"no database" * 100)
    broken = http.get(f"{BASE}/ponytail/board", params={"days": 7}).json()
    assert broken["found"] is True and "could not" in broken["problem"]


def test_the_card_and_the_level_switch(client, tmp_home):
    http, home = client
    card = http.get(f"{BASE}/ponytail/card").json()
    assert card["install"]["installed"] is False and card["level"]["mode"] == "full"
    assert card["local"]["router"] is False and len(card["commands"]) == 6
    entry = next(a for a in http.get(f"{BASE}/actions").json()["actions"] if a["id"] == "ponytail.set_level")
    assert entry["available"] is False and entry["why"] == "ponytail is not installed in this profile"
    (home / "plugins" / "ponytail").mkdir(parents=True)
    install = http.get(f"{BASE}/ponytail/card").json()["install"]  # read for every request, not cached
    # a Hermes without get_process_hermes_home: the process's own HERMES_HOME, which is this profile here
    assert (install["enabled"], install["switch"], install["command"]) == (
        False, True, "hermes -p default plugins enable ponytail")
    done = http.post(f"{BASE}/actions/ponytail.set_level", json={"args": {"level": "lite"}})
    assert done.status_code == 200 and done.json()["result"]["level"] == "lite"
    path = ponytail_card.config_path()  # %APPDATA%\ponytail on Windows, ~/.config/ponytail elsewhere
    assert json.loads(path.read_text(encoding="utf-8")) == {"defaultMode": "lite"}
    assert http.get(f"{BASE}/ponytail/card").json()["level"]["source"] == "file"  # at once, not after a cache
    bad = http.post(f"{BASE}/actions/ponytail.set_level", json={"args": {"level": "max"}})
    assert bad.status_code == 400 and "level must be one of" in bad.json()["detail"]
    (home / ".env").write_text("PONYTAIL_DEFAULT_MODE=ultra\n", encoding="utf-8")
    refused = http.post(f"{BASE}/actions/ponytail.set_level", json={"args": {"level": "off"}})
    assert refused.status_code == 409 and "PONYTAIL_DEFAULT_MODE=ultra" in refused.json()["detail"]
    assert http.get(f"{BASE}/ponytail/card").json()["level"]["env"]["where"] == "the profile's .env"


def test_the_marker_takes_one_word_or_null(client):
    http, _ = client
    assert http.put(f"{BASE}/ponytail/marker", json={"marker": "debt"}).json() == {"marker": "debt"}
    assert http.get(f"{BASE}/ponytail/projects").json()["marker"] == "debt"
    for body in ({"marker": "two words"}, {"marker": "debt", "x": 1}, ["debt"], {"word": "debt"}):
        got = http.put(f"{BASE}/ponytail/marker", json=body)
        assert got.status_code == 400 and isinstance(got.json()["detail"], str)
    assert http.put(f"{BASE}/ponytail/marker", json={"marker": None}).json() == {"marker": "shortcut"}


def test_the_band_takes_a_session_id_only(client):
    http, home = client
    make_store(home, sessions=[session("s1", time.time() - 5, input_tokens=10, output_tokens=2)])
    assert http.get(f"{BASE}/ponytail/band", params={"session": "../etc"}).status_code == 400
    assert http.get(f"{BASE}/ponytail/band", params={"session": "x" * 200}).status_code == 422
    got = http.get(f"{BASE}/ponytail/band", params={"session": "s1"})
    assert got.headers["cache-control"] == "no-store"
    body = got.json()
    assert body["session"] == "s1" and body["level"] == "none" and body["installed"] is False
    assert body["default"] == "full" and body["tokens_today"] == {"in": 10, "out": 2}
    assert body["enabled"] is None and body["open"] is None
    assert http.get(f"{BASE}/ponytail/band").json()["session"] is None


def test_the_router_setting_ponytail_local_saves_through_the_router_section():
    raw = {"plugins": {"entries": {"polytropos-router": {"show_steps": True}}}}
    assert settings.changes("router", raw, {"ponytail_local": "keep"}) == [
        ("plugins.entries.polytropos-router.ponytail_local", None, "keep")]
    with pytest.raises(settings.Invalid):
        settings.changes("router", raw, {"ponytail_local": "sometimes"})
    assert settings.recorded("plugins.entries.polytropos-router.ponytail_local")  # uninstall puts it back
