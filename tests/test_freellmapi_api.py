"""FreeLLMAPI in the tab: health, attention, session, Connect, quota, usage, key helper and actions, against a loopback
fake of FreeLLMAPI's routes (tests/fake_freellmapi.py)."""

import importlib.util
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest
import yaml

from fake_freellmapi import CLIENT, UNIFIED, FakeFreeLLMAPI
from polytropos import actions, board, freellm
from polytropos import freellmapi_api as fl
from test_cli_jobs import wait

ROOT = Path(__file__).resolve().parent.parent
NOW = time.time()
SILENT = "http://127.0.0.1:9"  # discard port: nothing answers


@pytest.fixture(autouse=True)
def _clean(tmp_home):
    board._health.clear()
    fl._sessions.clear()
    fl._admin_refusal.clear()
    yield
    board._health.clear()
    fl._sessions.clear()
    fl._admin_refusal.clear()


@pytest.fixture
def fake():
    with FakeFreeLLMAPI() as server:
        yield server


def health(fake, key=UNIFIED, kind="desktop", **kw):
    return fl.health(fake.url, key, kind=kind, models=fl.models_get("/p"), **kw)


def iso(seconds_from_now: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW + seconds_from_now))


# --- HTTP

def test_call_keeps_the_body_of_an_error_and_says_none_when_nothing_answers(fake):
    fake.ready = (503, {"status": "unavailable", "reason": "no_upstreams_configured"})
    assert fl.call("GET", f"{fake.url}/readyz") == (503, {"status": "unavailable", "reason": "no_upstreams_configured"})
    assert fl.call("GET", f"{SILENT}/livez", timeout=0.5) == (None, None)
    fl.call("GET", f"{fake.url}/v1/models", key=UNIFIED)
    assert fake.seen("GET", "/v1/models")[-1]["auth"] == f"Bearer {UNIFIED}"
    assert fake.seen("GET", "/v1/models")[-1]["host"].startswith("127.0.0.1:")  # desktop sign-in needs a local Host


# --- health

def test_the_state_follows_the_first_thing_that_blocks_cloud_turns(fake, monkeypatch):
    assert health(fake)["state"] == "healthy" and health(fake)["detail"] == "3 providers ready."
    assert health(fake, key=None)["state"] == "no_key"
    assert health(fake, key=None)["fix"] == {"action": "freellmapi.connect", "label": "Connect"}
    board._health.clear()
    refused = health(fake, key="freellmapi-wrong-key")
    assert refused["state"] == "key_refused" and refused["level"] == "fail"
    board._health.clear()
    client = health(fake, key=CLIENT)
    assert client["state"] == "client_profile_key" and client["level"] == "info" and client["unified_key"] is False
    fake.ready = (503, {"status": "unavailable", "reason": "no_upstreams_configured"})
    assert health(fake, key=CLIENT)["state"] == "no_providers"  # worse than a client key: nothing can answer
    fake.ready = (503, {"status": "unavailable", "reason": "all_upstreams_unhealthy"})
    assert health(fake)["state"] == "providers_failing"
    fake.ready = (503, {"status": "unavailable", "reason": "all_upstreams_rate_limited"})
    fake.providers[1]["resume_at"] = iso(25 * 60)
    limited = health(fake, now=NOW)
    assert limited["state"] == "providers_limited" and limited["level"] == "warn"
    assert "in about 25 minutes" in limited["detail"]
    fake.live = {**fake.live, "stored_keys_decryptable": False}
    assert health(fake)["title"] == "FreeLLMAPI cannot read its provider keys"
    fake.live_code, fake.live = 503, {"status": "unavailable", "version": "0.4.1", "uptime_s": 1,
                                      "checks": {"db": True, "encryption_key": False}}
    sick = health(fake, kind="managed")
    assert sick["state"] == "unhealthy" and "encryption key" in sick["detail"]
    assert sick["fix"] == {"action": "freellmapi.restart", "label": "Restart"}


def test_when_nothing_answers_the_state_says_what_to_do(fake, monkeypatch):
    def down(kind, moved_to=None):
        return fl.health(SILENT, UNIFIED, kind=kind, models=fl.models_get("/p"), moved_to=moved_to)
    monkeypatch.setattr(fl.service, "platform_name", lambda: "linux")
    assert down(None)["state"] == "not_installed"
    assert down(None)["fix"] == {"command": "hermes polytropos install --only freellmapi"}
    assert down("managed")["fix"] == {"action": "freellmapi.start", "label": "Start FreeLLMAPI"}
    assert down("external")["fix"] is None and down("desktop")["fix"] is None  # Linux: no known way to open the app
    monkeypatch.setattr(fl.service, "platform_name", lambda: "windows")
    assert down(None)["fix"]["action"] == "freellmapi.install_store"
    assert down("desktop")["fix"]["action"] == "freellmapi.start"
    moved = down("desktop", moved_to=fake.url)
    assert moved["state"] == "port_moved" and moved["fix"]["action"] == "freellmapi.repoint"
    assert down("desktop", moved_to=SILENT)["state"] == "not_running"


def test_the_status_and_the_models_view_share_one_keyed_models_call(fake, monkeypatch):
    get = fl.models_get("/p")
    assert board.cloud_models(fake.url, UNIFIED, get=get)["available"] is True  # the Models view
    assert health(fake)["state"] == "healthy"  # the status
    assert len(fake.seen("GET", "/v1/models")) == 1
    assert get(f"{fake.url}/v1/models", CLIENT, 3.0)[0] == 200  # another key: asked again
    assert len(fake.seen("GET", "/v1/models")) == 2


def test_a_models_call_that_nothing_answered_is_not_kept():
    answers, seen = iter([(None, None), (200, {"data": []})]), []

    def call(method, url, **kw):
        seen.append(url)
        return next(answers)
    get = fl.models_get("/p", call)
    assert get(f"{SILENT}/v1/models", UNIFIED, 3.0) == (None, None)
    assert get(f"{SILENT}/v1/models", UNIFIED, 3.0) == (200, {"data": []})  # it started: the card shows it at once
    assert get(f"{SILENT}/v1/models", UNIFIED, 3.0) == (200, {"data": []})
    assert len(seen) == 2  # an answer is kept


def test_add_to_status_fills_in_the_card(fake, tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom", "default": "auto",
                                                                "base_url": f"{fake.url}/v1",
                                                                "api_key": "${FREELLMAPI_API_KEY}"}}))
    monkeypatch.setattr(fl.service, "kind", lambda: "desktop")
    monkeypatch.setattr(fl.service, "desktop_settings", lambda: {"port": 31415, "lan_access": True, "config": "x"})
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))
    fake.forecast["pools"] = [
        {"platform": "groq", "pool": "groq::account", "used": 990, "remaining": 10, "limit": 1000,
         "remaining_pct": 1, "reset_at": iso(7200), "low_balance": True, "seconds_until_reset": 7200,
         "rate_per_min": 2, "estimated_exhaustion_at": iso(300)},
        {"platform": "kilo", "pool": "kilo::default", "used": None, "remaining": None, "limit": 200,
         "remaining_pct": None, "reset_at": None, "low_balance": False, "seconds_until_reset": None,
         "rate_per_min": None, "estimated_exhaustion_at": None}]
    data = {"freellmapi": {"url": fake.url, "running": True, "healthy": True, "version": "0.4.1", "ready": 3,
                           "reason": None, "key": True}}
    fl.add_to_status(data, home, UNIFIED, now=NOW)
    card = data["freellmapi"]
    assert card["version"] == "0.16.36" and card["api_version"] == "0.4.1"  # [78]: the release, not the spec
    assert card["running"] is True and card["key"] is True  # the old fields stay
    h = card["health"]
    assert h["state"] == "healthy" and h["mode"] == "desktop" and h["lan_access"] is True
    assert h["links"] == {"dashboard": fake.url, "keys": f"{fake.url}/keys", "loopback_only": True}
    assert h["router_replaced"] == {"model": "auto", "base_url": f"{fake.url}/v1"}
    assert h["logging_providers"] == ["kilo"] and "enabled_providers" not in h
    assert [p["pool"] for p in h["low_pools"]] == ["groq::account"]
    assert h["port"]["configured"] == h["port"]["expected"] and h["port"]["explicit"] is False
    assert UNIFIED not in json.dumps(data)


def test_low_pools_leave_out_what_the_outlook_does_not_rate(fake, tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setattr(fl.service, "kind", lambda: "desktop")
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))

    def low(platform, **extra):
        return {"platform": platform, "pool": f"{platform}::default", "used": 95, "remaining": 5, "limit": 100,
                "remaining_pct": 5, "low_balance": True, "rate_per_min": None, "estimated_exhaustion_at": None,
                **extra}
    fake.forecast["pools"] = [
        low("groq", reset_at=iso(1800), seconds_until_reset=1800),  # a per-minute window: refills within the hour
        low("cerebras", remaining=0, reset_at=None, seconds_until_reset=None),  # its reset passed: an old reading
        low("google", reset_at=iso(7200), seconds_until_reset=7200)]
    data = {"freellmapi": {"url": fake.url}}
    fl.add_to_status(data, home, UNIFIED, now=NOW)
    assert [p["pool"] for p in data["freellmapi"]["health"]["low_pools"]] == ["google::default"]
    items = [i["id"] for i in fl.freellmapi_attention(data) if i["id"].startswith("freellmapi.quota.")]
    assert items == ["freellmapi.quota.google::default"]


def router_address(home: Path, url: str) -> None:
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos-router": {
        "upstreams": {"freellmapi": {"base_url": f"{url}/v1", "api_key_env": "FREELLMAPI_API_KEY"}},
        "routes": {"simple": ["freellmapi/auto"], "complex": ["freellmapi/auto"]}}}}}))


def test_a_moved_port_needs_repoint_only_when_the_profile_sets_the_address(fake, tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setattr(fl.service, "kind", lambda: "desktop")
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))  # the app moved here
    data = {"freellmapi": {"url": SILENT}}  # the router's default, read when this process started
    fl.add_to_status(data, home, UNIFIED)
    h = data["freellmapi"]["health"]
    assert h["state"] == "healthy" and h["url"] == fake.url and h["port"]["explicit"] is False  # follows the app
    assert fl._moved(home) is False and fl.base_url(home) == fake.url
    router_address(home, SILENT)  # config.yaml sets the old port: only repoint changes it
    board._health.clear()
    fl.add_to_status(data, home, UNIFIED)
    h = data["freellmapi"]["health"]
    assert h["state"] == "port_moved" and h["fix"]["action"] == "freellmapi.repoint" and h["port"]["explicit"] is True
    assert fl._moved(home) is True and fl.base_url(home) == SILENT


def test_no_address_reaches_the_browser_with_its_user_or_password(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos-router": {
        "upstreams": {"freellmapi": {"base_url": "https://poly:S3cret@192.0.2.10:8443/v1"},
                      "ollama": {"base_url": "http://me:S3cret@192.0.2.11:11434/v1", "local": True,
                                 "runtime": "ollama"}},
        "routes": {"simple": ["ollama/qwen3:4b"], "complex": ["freellmapi/auto"]}}}}}))
    monkeypatch.setattr(fl.service, "kind", lambda: "external")
    silent = lambda *a, **kw: (None, None)  # noqa: E731
    data = board.status(home, UNIFIED, get=silent, signals=lambda: board.guard.Signals("normal", 0, 10**12))
    fl.add_to_status(data, home, UNIFIED, call=silent)
    assert data["freellmapi"]["url"] == data["freellmapi"]["health"]["url"] == "https://192.0.2.10:8443"
    assert data["ollama"][0]["url"] == "http://192.0.2.11:11434"
    other = lambda method, url, **kw: (200, "<html>") if url.endswith("/livez") else (None, None)  # noqa: E731
    fl.add_to_status(data, home, UNIFIED, call=other)
    assert data["freellmapi"]["health"]["title"] == "Another program answers at https://192.0.2.10:8443"
    assert data["freellmapi"]["health"]["links"]["dashboard"] == "https://192.0.2.10:8443"
    assert "S3cret" not in json.dumps(data)


def test_a_status_that_sees_the_managed_service_answer_settles_its_declarative_config(fake, tmp_home, monkeypatch):
    path = freellm.FreeLLM(node="node").ensure_config()  # a new install whose wait for the first boot ran out
    monkeypatch.setattr(fl.service, "kind", lambda: "managed")
    monkeypatch.setattr(fl, "_managed_tag", lambda: "v0.16.57")
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: 9)
    fl.add_to_status({"freellmapi": {}}, tmp_home / ".hermes", UNIFIED)
    assert json.loads(path.read_text())["keys"]  # nothing answers: the next boot must still apply it
    fake.live = {"version": "0.4.1"}  # another program: not FreeLLMAPI's boot
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))
    fl.add_to_status({"freellmapi": {}}, tmp_home / ".hermes", UNIFIED)
    assert json.loads(path.read_text())["keys"]
    fake.live = {"status": "ok", "version": "0.4.1", "uptime_s": 5, "stored_keys_decryptable": True}
    board._health.clear()
    fl.add_to_status({"freellmapi": {}}, tmp_home / ".hermes", UNIFIED)
    assert json.loads(path.read_text()) == {}


def test_add_to_status_works_when_freellmapi_is_down(tmp_home, monkeypatch):
    monkeypatch.setattr(fl.service, "kind", lambda: "managed")
    monkeypatch.setattr(fl, "_managed_tag", lambda: "v0.16.1")
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: 9)  # where FreeLLMAPI should be: nothing moved
    data = {"freellmapi": {"url": SILENT, "running": False, "healthy": False, "version": None, "key": True}}
    fl.add_to_status(data, tmp_home / ".hermes", UNIFIED)
    card = data["freellmapi"]
    assert card["version"] is None and card["api_version"] is None and card["running"] is False
    assert card["health"]["state"] == "not_running" and card["health"]["low_pools"] == []
    assert card["health"]["update"] == {"tag": "v0.16.1", "pinned": fl.service.pinned_tag()}
    items = fl.freellmapi_attention(data)
    assert [i["id"] for i in items] == ["freellmapi.not_running", "freellmapi.update"]
    assert items[0]["fix"] == {"action": "freellmapi.start", "label": "Start FreeLLMAPI"}
    assert items[1]["fix"]["action"] == "update.freellmapi"  # the attention panel's one-click Update


def test_a_failed_check_leaves_the_rest_of_the_status(tmp_home, monkeypatch):
    monkeypatch.setattr(fl.service, "kind", lambda: 1 / 0)
    data = {"freellmapi": {"url": SILENT, "running": False, "version": "0.4.1", "key": True}}
    fl.add_to_status(data, tmp_home / ".hermes", UNIFIED)
    assert data["freellmapi"] == {"url": SILENT, "running": False, "version": None, "key": True,
                                  "api_version": None, "health": None}
    assert fl.freellmapi_attention(data) == []


# --- attention

def test_attention_items_follow_the_contract(fake):
    status = {"freellmapi": {"health": {
        "state": "no_key", "level": "fail", "title": "Connect FreeLLMAPI to this profile", "detail": "d",
        "fix": {"action": "freellmapi.connect", "label": "Connect"},
        "low_pools": [{"platform": "groq", "name": "Groq", "pool": "groq::account", "metric": "requests",
                       "remaining": 1200, "minutes_left": 12}],
        "router_replaced": {"model": "auto", "base_url": "http://127.0.0.1:31415/v1"}, "lan_access": True,
        "login_start": {"kind": "store", "enabled": False, "fix": "freellmapi.login_start"},
        "logging_providers": ["kilo", "ovh"], "update": {"tag": "v0.16.36", "pinned": "v0.16.57"}}}}
    items = fl.freellmapi_attention(status)
    assert [i["id"] for i in items] == ["freellmapi.no_key", "freellmapi.quota.groq::account",
                                        "freellmapi.router_replaced", "freellmapi.lan_access",
                                        "freellmapi.login_start", "freellmapi.privacy", "freellmapi.update"]
    for item in items:
        assert set(item) == {"id", "part", "level", "title", "detail", "fix"} and item["part"] == "freellmapi"
        assert item["level"] in ("fail", "warn", "info")
        fix = item["fix"]
        assert fix is None or set(fix) in ({"action", "label"}, {"command"}, {"action", "label", "command"})
        assert "—" not in item["title"] + item["detail"]  # no em dashes in the tab's text
    assert "1,200 requests left, runs out in about 12 minutes" in items[1]["detail"]
    assert items[2]["fix"] == {"action": "router.make_default", "label": "Put the router back"}
    assert "Kilo Gateway, OVH AI Endpoints" in items[5]["detail"]
    healthy = {"freellmapi": {"health": {"state": "healthy", "level": "ok", "title": "t", "detail": "d", "fix": None}}}
    assert fl.freellmapi_attention(healthy) == [] and fl.freellmapi_attention({}) == []


# --- session and Connect

def test_one_desktop_session_serves_every_call_and_lives_in_a_private_file(fake):
    fl.api("GET", fake.url, "/api/keys")
    fl.api("GET", fake.url, "/api/keys")
    assert len(fake.seen("POST", "/api/auth/desktop-session")) == 1  # each one is a row in FreeLLMAPI's database
    file = fl._folder() / fl.SESSION_FILE
    assert json.loads(file.read_text())["base"] == fake.url
    if os.name == "posix":
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
    fl._sessions.clear()  # a new dashboard process reads the file
    fl.api("GET", fake.url, "/api/keys")
    assert len(fake.seen("POST", "/api/auth/desktop-session")) == 1
    fake.sessions.clear()  # FreeLLMAPI forgot it: one new session, one retry
    assert fl.api("GET", fake.url, "/api/keys")[0] == 200
    assert len(fake.seen("POST", "/api/auth/desktop-session")) == 2


def test_without_the_desktop_app_the_install_account_signs_in_else_the_user_must(fake):
    fake.desktop = False
    with pytest.raises(fl.Problem) as need:
        fl.api("GET", fake.url, "/api/keys")
    assert need.value.status == 401 and need.value.extra == {"session": "sign_in_needed"}
    freellm.write_private(fl._folder() / freellm.ADMIN_FILE, {"email": "me@example.com", "password": "correct horse"})
    assert fl.api("GET", fake.url, "/api/keys")[0] == 200
    fake.accounts.clear()
    fake.sessions.clear()
    (fl._folder() / freellm.ADMIN_FILE).unlink()
    with pytest.raises(fl.Problem) as setup:
        fl.api("GET", fake.url, "/api/keys")
    assert setup.value.extra == {"session": "setup_needed"}
    with pytest.raises(fl.Problem) as down:
        fl.api("GET", SILENT, "/api/keys")
    assert down.value.status == 503


def test_a_refused_install_password_is_not_sent_again_until_its_file_changes(fake):
    fake.desktop = False
    admin = fl._folder() / freellm.ADMIN_FILE
    freellm.write_private(admin, {"email": "me@example.com", "password": "before the reset"})
    for _ in range(6):  # quota and key helper loads: five failures would lock the user's own sign-in
        with pytest.raises(fl.Problem) as need:
            fl.api("GET", fake.url, "/api/keys")
    assert len(fake.seen("POST", "/api/auth/login")) == 1 and fake.failed_logins == 1
    assert need.value.extra == {"session": "sign_in_needed"} and "no longer works" in str(need.value)
    fl._admin_refusal.clear()  # a new dashboard process remembers it as well
    with pytest.raises(fl.Problem):
        fl.api("GET", fake.url, "/api/keys")
    assert len(fake.seen("POST", "/api/auth/login")) == 1
    freellm.write_private(admin, {"email": "me@example.com", "password": "correct horse"})  # the new password
    assert fl.api("GET", fake.url, "/api/keys")[0] == 200
    assert len(fake.seen("POST", "/api/auth/login")) == 2


def test_no_install_sign_in_while_freellmapi_locks_sign_in(fake):
    fake.desktop, fake.failed_logins = False, 5  # locked by wrong passwords typed elsewhere
    freellm.write_private(fl._folder() / freellm.ADMIN_FILE, {"email": "me@example.com", "password": "correct horse"})
    for _ in range(3):
        with pytest.raises(fl.Problem) as locked:
            fl.api("GET", fake.url, "/api/keys")
    assert len(fake.seen("POST", "/api/auth/login")) == 1 and "locked sign-in" in str(locked.value)
    fake.failed_logins = 0
    fl._admin_refusal["until"] = time.time() - 1  # the 15 minutes have passed
    assert fl.api("GET", fake.url, "/api/keys")[0] == 200


def test_the_install_account_signs_in_on_this_machine_only():
    freellm.write_private(fl._folder() / freellm.ADMIN_FILE, {"email": "a@b.example", "password": "pw-of-this-machine"})
    sent = []

    def call(method, url, **kw):
        sent.append((method, url, kw.get("body")))
        if url.endswith("/livez"):
            return 200, {"status": "ok"}
        return 403, {"error": {"message": "Desktop sign-in is not available"}}
    with pytest.raises(fl.Problem):
        fl.api("GET", "http://192.0.2.10:3001", "/api/keys", call=call)  # a FreeLLMAPI elsewhere
    assert [url for _, url, _ in sent] == ["http://192.0.2.10:3001/livez",
                                           "http://192.0.2.10:3001/api/auth/desktop-session",
                                           "http://192.0.2.10:3001/api/auth/status"]
    assert "pw-of-this-machine" not in repr(sent)


def test_no_session_or_password_goes_to_another_program_on_freellmapis_port(tmp_home):
    from polytropos import freellmapi_ui
    freellm.write_private(fl._folder() / freellm.ADMIN_FILE, {"email": "a@b.example", "password": "pw-of-this-machine"})
    fl._keep("http://127.0.0.1:3001", "held-session")
    fl._sessions.clear()  # held in the file only: a new dashboard process
    sent = []

    def squatter(method, url, **kw):  # FreeLLMAPI is stopped and another program took its port
        sent.append((method, url, kw.get("token"), kw.get("body")))
        return (200, None) if url.endswith("/livez") else (200, {})
    base = "http://127.0.0.1:3001"
    listing = fl.provider_list(base, call=squatter)
    assert listing["available"] is False and listing["session"] == "not_running"
    assert fl.quota(base, UNIFIED, call=squatter)["more_pools"] == "not_running"
    assert freellmapi_ui.setup(base, call=squatter)["session"] == "not_running"
    with pytest.raises(fl.Problem) as down:
        fl.sign_in(base, "me@example.com", "the user's own password", call=squatter)
    assert down.value.status == 503
    assert not [s for s in sent if s[1].endswith(("/api/auth/desktop-session", "/api/auth/login")) or s[2]]
    assert "pw-of-this-machine" not in repr(sent) and "the user's own password" not in repr(sent)


def test_sign_in_keeps_the_session_and_never_the_password(fake):
    fake.desktop = False
    with pytest.raises(fl.Problem) as wrong:
        fl.sign_in(fake.url, "me@example.com", "nope")
    assert wrong.value.status == 401
    assert fl.sign_in(fake.url, "me@example.com", "correct horse")["ok"] is True
    assert "correct horse" not in (fl._folder() / fl.SESSION_FILE).read_text()
    assert fl.api("GET", fake.url, "/api/keys")[0] == 200
    fake.failed_logins = 5
    with pytest.raises(fl.Problem) as locked:
        fl.sign_in(fake.url, "me@example.com", "correct horse")
    assert locked.value.status == 429
    fl.sign_out(fake.url)
    assert not (fl._folder() / fl.SESSION_FILE).exists()


def test_connect_saves_the_unified_key_through_hermes_and_returns_none_of_it(fake, tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    monkeypatch.setattr(fl.board, "freellmapi_url", lambda cfg: fake.url)
    saved = {}
    result = fl.connect(home, {}, save=lambda name, value: saved.update({name: value}))
    assert saved == {"FREELLMAPI_API_KEY": UNIFIED} and UNIFIED not in json.dumps(result)
    assert result["ok"] is True

    def locked(name, value):
        raise ValueError("FREELLMAPI_API_KEY is managed by your administrator")
    with pytest.raises(fl.Problem) as refused:
        fl.connect(home, {}, save=locked)
    assert refused.value.status == 409


# --- quota and usage

def test_quota_keeps_unknown_balances_unknown_and_drops_past_resets(fake):
    fake.forecast["pools"] = [
        {"platform": "groq", "pool": "groq::account", "used": 10, "remaining": 990, "limit": 1000,
         "remaining_pct": 99, "reset_at": iso(-60), "low_balance": False, "seconds_until_reset": 0,
         "rate_per_min": None, "estimated_exhaustion_at": None},
        {"platform": "openrouter", "pool": "openrouter::account", "used": None, "remaining": None, "limit": 50,
         "remaining_pct": None, "reset_at": iso(3600), "low_balance": False, "seconds_until_reset": 3600,
         "rate_per_min": None, "estimated_exhaustion_at": None},
        {"platform": "cerebras", "pool": "cerebras::default", "used": 100, "remaining": 14300, "limit": 14400,
         "remaining_pct": 99, "reset_at": iso(3600), "low_balance": False, "seconds_until_reset": 3600,
         "rate_per_min": None, "estimated_exhaustion_at": None}]
    fake.quota_states = [
        {"platform": "groq", "keyId": 1, "quotaPoolKey": "groq::account", "metric": "requests", "limit": 1000,
         "remaining": 990, "resetAt": None, "resetStrategy": "fixed_calendar"},
        {"platform": "cloudflare", "keyId": 3, "quotaPoolKey": None, "metric": "neurons", "limit": 10000,
         "remaining": 4000, "resetAt": iso(7200), "resetStrategy": "fixed_calendar"},
        {"platform": "cloudflare", "keyId": 4, "quotaPoolKey": None, "metric": "neurons", "limit": 10000,
         "remaining": 9000, "resetAt": iso(7200), "resetStrategy": "fixed_calendar"},
        # provider-quota.ts: Cerebras reports requests per day and tokens per minute, in one pool, metric order
        {"platform": "cerebras", "keyId": 5, "quotaPoolKey": None, "metric": "requests", "limit": 14400,
         "remaining": 14300, "resetAt": iso(3600), "resetStrategy": "provider_reported"},
        {"platform": "cerebras", "keyId": 5, "quotaPoolKey": None, "metric": "tokens", "limit": 60000,
         "remaining": 59000, "resetAt": iso(30), "resetStrategy": "token_bucket"}]
    q = fl.quota(fake.url, UNIFIED, now=NOW)
    groq, openrouter, cerebras, neurons, tokens = q["pools"]
    assert groq["name"] == "Groq" and groq["reset_at"] is None and groq["seconds_until_reset"] is None
    assert groq["window"] == "fixed_calendar" and groq["metric"] == "requests"
    assert groq["remaining_pct"] == 99  # FreeLLMAPI's whole percent, passed as it is; threshold.pct is a fraction
    assert openrouter["balance"] == "unknown" and openrouter["remaining"] is None and openrouter["reset_at"]
    assert cerebras["window"] == "provider_reported"  # its daily request limit, not the token row's per-minute bucket
    assert (tokens["platform"], tokens["metric"], tokens["window"]) == ("cerebras", "tokens", "token_bucket")
    assert neurons["metric"] == "neurons" and neurons["remaining"] == 4000 and neurons["name"] == "Cloudflare Workers AI"
    assert q["threshold"] == {"pct": 0.1, "absolute": 20, "absolute_min_limit": 200}
    assert q["counts"]["rate_limited"] == 1 and q["more_pools"] == "ok"
    assert q["providers"][0]["requests_remaining_pct"] == 80 and q["providers"][1]["name"] == "Kilo Gateway"
    assert fl.quota(fake.url, None)["state"] == "no_key"
    client = fl.quota(fake.url, CLIENT)
    assert client["available"] is False and client["state"] == "client_profile_key"
    assert fl.quota(fake.url, "freellmapi-nope")["state"] == "key_refused"


def test_usage_per_provider_and_key(fake):
    u = fl.usage(fake.url, UNIFIED)
    assert u["month"] == "2026-12" and u["requests"] == 42
    assert u["by_provider"] == [{"platform": "groq", "name": "Groq", "requests": 40, "tokens": 8000},
                                {"platform": "removed", "name": "Removed keys", "requests": 2, "tokens": 1000}]
    assert u["by_key"][0] == {"key_id": 1, "platform": "groq", "name": "Groq", "label": "main", "enabled": True,
                              "requests": 40, "tokens": 8000, "request_cap": None, "token_cap": 100000}
    assert fl.usage(fake.url, CLIENT)["state"] == "client_profile_key"  # FreeLLMAPI answers 403 permission_error


# --- the key helper

def test_the_provider_list_merges_freellmapi_and_polytropos_and_shows_no_key(fake):
    listing = fl.provider_list(fake.url)
    rows = {p["platform"]: p for p in listing["providers"]}
    assert rows["groq"]["configured"] is True and rows["groq"]["enabled"] is True and rows["groq"]["key_count"] == 1
    assert rows["groq"]["signup_url"] == "https://console.groq.com/keys" and rows["groq"]["name"] == "Groq"
    assert rows["kilo"]["privacy"]["trains"] is True and rows["kilo"]["off_by_default"] is True
    assert rows["google"]["configured"] is False
    assert listing["keyless_available"][0]["platform"] == "ovh"
    assert "maskedKey" not in json.dumps(listing) and "gsk_" not in json.dumps(listing)
    fake.desktop = False
    fl._sessions.clear()
    (fl._folder() / fl.SESSION_FILE).unlink()
    offline = fl.provider_list(fake.url)
    assert offline["available"] is False and offline["session"] == "sign_in_needed"
    assert any(p["platform"] == "groq" for p in offline["providers"])  # still says where to sign up


def test_keys_go_to_freellmapi_only(fake):
    added = fl.add_key(fake.url, "google", "AIzaSyTESTKEY0123456789abcdef", "home")
    assert added["ok"] is True and added["status"] == "unknown"
    assert "AIza" not in json.dumps(added)
    assert fake.seen("POST", "/api/keys")[-1]["body"]["key"] == "AIzaSyTESTKEY0123456789abcdef"
    with pytest.raises(fl.Problem) as bad:
        fl.add_key(fake.url, "google", "bad-key-value-123")
    assert bad.value.status == 400 and "bad-key-value-123" not in str(bad.value)
    assert fl.add_key(fake.url, "ovh", None)["ok"] is True  # a provider that needs no key
    assert fl.check_key(fake.url, 1) == {"ok": True, "id": 1, "status": "healthy"}
    fake.check_status = "error"  # a key that fails its test is still there
    assert fl.check_key(fake.url, 1) == {"ok": True, "id": 1, "status": "error"}
    with pytest.raises(fl.Problem) as gone:  # FreeLLMAPI answers 200 with status error for an id it does not have
        fl.check_key(fake.url, 99)
    assert gone.value.status == 404
    assert fl.set_provider(fake.url, "groq", False)["updated_keys"] == 1
    with pytest.raises(fl.Problem) as unknown:
        fl.set_provider(fake.url, "nope", True)
    assert unknown.value.status == 400
    assert fl.keyless_choice(fake.url, "enable") == {"ok": True, "enabled": ["ovh"]}
    assert fl.keyless_choice(fake.url, "dismiss")["ok"] is True


# --- actions

def test_privacy_default_turns_off_only_the_logging_providers(fake, tmp_home, monkeypatch):
    monkeypatch.setattr(fl.board, "freellmapi_url", lambda cfg: fake.url)
    with pytest.raises(fl.Problem) as ask:
        fl.run_action("freellmapi.privacy_default", tmp_home, {})
    assert ask.value.status == 400 and "Kilo, AI Horde and OVH" in ask.value.extra["confirm"]
    result = fl.run_action("freellmapi.privacy_default", tmp_home, {"confirm": True})
    assert result["turned_off"] == ["kilo"] and result["message"] == "Turned off Kilo Gateway."
    assert [k["enabled"] for k in fake.keys] == [True, False]
    assert [r["path"] for r in fake.seen("PATCH", "/api/keys/platform/aihorde")] == ["/api/keys/platform/aihorde"]


def test_the_service_waits_while_a_polytropos_command_runs(tmp_home, monkeypatch):
    from polytropos import state
    from polytropos.services import ServiceManager
    started = []
    monkeypatch.setattr(ServiceManager, "start", lambda self: started.append(1))
    monkeypatch.setattr(fl.service, "kind", lambda: "managed")
    monkeypatch.setattr(fl.freellm, "_default_get", lambda url, headers: (0, b""))  # start asks whether it answers
    with state.lock():  # an update in a terminal: it stops the service and copies its database
        for action_id, params in (("freellmapi.start", {}), ("freellmapi.restart", {}),
                                  ("freellmapi.stop", {"confirm": True})):
            with pytest.raises(fl.Problem) as busy:
                fl.run_action(action_id, tmp_home, params)
            assert busy.value.status == 409 and str(busy.value) == fl.BUSY
    assert started == []
    assert fl.run_action("freellmapi.start", tmp_home, {})["ok"] is True and started == [1]


def test_a_freellmapi_stop_runs_as_a_job_and_fails_with_its_fix(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setattr(fl.service, "kind", lambda: "managed")
    monkeypatch.setattr(freellm.FreeLLM, "_stop", lambda self: None)
    view = wait(home, actions.start("freellmapi.stop", {}, home)["job"])  # the POST is the confirmation
    assert view["state"] == "done" and view["lines"] == ["FreeLLMAPI stopped. Cloud turns fail until it runs again."]

    def stuck(self):
        raise freellm.BuildError("the service did not stop; port 3001 still answers")
    monkeypatch.setattr(freellm.FreeLLM, "_stop", stuck)
    view = wait(home, actions.start("freellmapi.stop", {}, home)["job"])
    assert view["state"] == "failed" and view["error"].startswith("FreeLLMAPI still runs. Stop it by hand: ")


def test_repoint_changes_only_the_upstream_url(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    config = {"model": {"provider": "polytropos-router"}, "plugins": {"entries": {"polytropos-router": {
        "upstreams": {"freellmapi": {"base_url": "http://127.0.0.1:31415/v1", "api_key_env": "FREELLMAPI_API_KEY"}},
        "routes": {"simple": ["ollama/qwen3:4b", "freellmapi/auto"]}}}}}
    (home / "config.yaml").write_text(yaml.safe_dump(config))
    hc = type(sys)("hermes_cli.config")
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = lambda data: (home / "config.yaml").write_text(yaml.safe_dump(data))
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", hc)
    monkeypatch.setattr(fl.paths, "freellmapi_port", lambda: 31416)
    from polytropos import state
    with state.lock(), pytest.raises(fl.Problem) as busy:  # a command would write over state.json's record
        fl.run_action("freellmapi.repoint", home)
    assert busy.value.status == 409 and yaml.safe_load((home / "config.yaml").read_text()) == config
    hc.is_managed, hc.format_managed_message = lambda: True, lambda action: f"Cannot {action}: nix has it.\nUse nix."
    with pytest.raises(fl.Problem) as managed:  # save_config would write nothing
        fl.run_action("freellmapi.repoint", home)
    assert managed.value.status == 409 and str(managed.value) == ("Cannot change the router's FreeLLMAPI address: nix "
                                                                  "has it. Use nix.")
    hc.is_managed = lambda: False
    assert fl.run_action("freellmapi.repoint", home)["changed"] is True
    written = yaml.safe_load((home / "config.yaml").read_text())
    router = written["plugins"]["entries"]["polytropos-router"]
    assert router["upstreams"]["freellmapi"] == {"base_url": "http://127.0.0.1:31416/v1",
                                                 "api_key_env": "FREELLMAPI_API_KEY"}
    assert router["routes"] == {"simple": ["ollama/qwen3:4b", "freellmapi/auto"]}
    changes = json.loads((board.paths.state_dir() / "state.json").read_text())["profiles"][str(home)]
    assert changes["config_changes"][0]["key"].endswith("upstreams.freellmapi.base_url")
    assert fl.repoint(home)["changed"] is False
    router["upstreams"]["freellmapi"]["base_url"] = "https://remote.example/v1"
    (home / "config.yaml").write_text(yaml.safe_dump(written))
    with pytest.raises(fl.Problem):
        fl.repoint(home)
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {}}))
    with pytest.raises(fl.Problem) as none:
        fl.repoint(home)
    assert none.value.status == 409


def test_actions_are_listed_and_checked(tmp_home):
    ids = [a["id"] for a in fl.describe_actions(tmp_home)]
    assert ids == ["freellmapi.connect", "freellmapi.repoint", "freellmapi.start", "freellmapi.stop",
                   "freellmapi.restart", "freellmapi.install_store", "freellmapi.login_start",
                   "freellmapi.privacy_default"]
    assert all(isinstance(a["available"], bool) for a in fl.describe_actions(tmp_home))
    with pytest.raises(fl.Problem) as missing:
        fl.run_action("freellmapi.nope", tmp_home)
    assert missing.value.status == 404
    with pytest.raises(fl.Problem) as unconfirmed:
        fl.run_action("freellmapi.stop", tmp_home, {"confirm": "yes"})  # only true counts
    assert unconfirmed.value.status == 400
    with pytest.raises(fl.Problem) as long:  # minutes in a request: it runs as a job, which cannot run twice
        fl.run_action("freellmapi.install_store", tmp_home, {"confirm": True})
    assert long.value.status == 409 and "POST /actions/freellmapi.install_store" in str(long.value)


# --- the routes

def _api(tmp_home, monkeypatch, fake):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir(exist_ok=True)
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_fl_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    monkeypatch.setattr(api.fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))  # never 3001
    monkeypatch.setattr(api, "_key", lambda: UNIFIED)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    return TestClient(app), api


def test_the_routes_answer_and_validate(fake, tmp_home, monkeypatch):
    client, api = _api(tmp_home, monkeypatch, fake)
    url = "/api/plugins/polytropos/freellmapi"
    status = client.get("/api/plugins/polytropos/status").json()
    assert status["freellmapi"]["health"]["state"] == "healthy"
    assert client.get(f"{url}/quota").json()["available"] is True
    assert client.get(f"{url}/usage").json()["requests"] == 42
    assert client.get(f"{url}/providers").json()["available"] is True
    added = client.post(f"{url}/keys", json={"platform": "google", "key": "AIzaSyROUTEKEY0123456789"})
    assert added.status_code == 200 and "AIza" not in added.text
    assert client.post(f"{url}/keys", json={"platform": "Bad Name", "key": "x" * 10}).status_code == 400
    assert client.post(f"{url}/keys", json={"platform": "google", "key": 5}).status_code == 400
    assert client.post(f"{url}/keys", json={"platform": "google", "key": "k\ney"}).status_code == 400
    refused = client.post(f"{url}/keys", json={"platform": "google", "key": "bad-route-key-1"})
    assert refused.status_code == 400 and refused.json()["error"] and "bad-route-key-1" not in refused.text
    assert client.post(f"{url}/keys/1/test").json()["status"] == "healthy"
    assert client.post(f"{url}/providers/groq", json={"enabled": False}).json()["updated_keys"] == 1
    assert client.post(f"{url}/providers/groq", json={"enabled": "no"}).status_code == 400
    assert client.post(f"{url}/keyless/enable").json()["enabled"] == ["ovh"]
    assert client.post(f"{url}/keyless/maybe").status_code == 400
    assert client.post(f"{url}/sign-in", json={"email": "me@example.com", "password": "nope"}).status_code == 401
    assert client.post(f"{url}/sign-in", json={"email": "me@example.com"}).status_code == 400
    assert client.post(f"{url}/sign-out").json() == {"ok": True}
    service = client.get(f"{url}/service").json()
    assert set(service) >= {"kind", "platform", "installed", "managed", "windows", "desktop"}
    assert client.get(f"{url}/logs").json()["available"] is False  # not a managed install
    assert client.post(f"{url}/actions/freellmapi.install_store", json={"confirm": True}).status_code == 409


def test_the_views_follow_freellmapi_to_a_new_port_while_the_dashboard_runs(fake, tmp_home, monkeypatch):
    client, api = _api(tmp_home, monkeypatch, fake)
    root = "/api/plugins/polytropos"
    monkeypatch.setattr(api.fl.paths, "freellmapi_port", lambda: 9)  # where the desktop app was
    card = client.get(f"{root}/status").json()["freellmapi"]
    assert card["url"] == card["health"]["url"] == SILENT and card["running"] is False
    monkeypatch.setattr(api.fl.paths, "freellmapi_port", lambda: int(fake.url.rsplit(":", 1)[1]))  # it moved
    api.board._health.clear()  # the views' few seconds went by
    card = client.get(f"{root}/status").json()["freellmapi"]
    assert card["url"] == card["health"]["url"] == fake.url and card["health"]["state"] == "healthy"
    assert client.get(f"{root}/models").json()["cloud"]["available"] is True
    assert client.get(f"{root}/quota").json()["available"] is True


def test_a_client_key_leaves_the_doctors_freellmapi_items(fake, tmp_home, monkeypatch):
    client, api = _api(tmp_home, monkeypatch, fake)
    doctor = {"id": "freellmapi.version", "part": "freellmapi", "level": "warn", "title": "t", "detail": "d",
              "fix": None}
    monkeypatch.setattr(api.attention, "view", lambda home, version: {"items": [doctor]})
    monkeypatch.setattr(api, "_key", lambda: CLIENT)  # info: turns work, only quota and usage need the unified key
    ids = [i["id"] for i in client.get("/api/plugins/polytropos/attention").json()["items"]]
    assert {"freellmapi.version", "freellmapi.client_profile_key"} <= set(ids)
    monkeypatch.setattr(api, "_key", lambda: "freellmapi-wrong-key")  # a problem: the doctor's items say it twice
    api.board._health.clear()
    ids = [i["id"] for i in client.get("/api/plugins/polytropos/attention").json()["items"]]
    assert "freellmapi.key_refused" in ids and "freellmapi.version" not in ids
