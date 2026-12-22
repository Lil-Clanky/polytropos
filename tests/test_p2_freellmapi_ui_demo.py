"""The demo's FreeLLMAPI stand-in (scripts/dashboard_demo.py) answers every FreeLLMAPI route the FreeLLMAPI view's
backend calls, in FreeLLMAPI's shapes, and never keeps or sends back a pasted key. Loopback only."""

import json

import pytest

import dashboard_demo as demo
from polytropos import board
from polytropos import freellmapi_api as fl
from polytropos import freellmapi_ui as fl_ui

PASTED = "sk-" + "pasted" * 6  # what someone types into the key helper
KEY = "sandbox-fake-key"  # the demo profile's FREELLMAPI_API_KEY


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
def stand_in():
    stand_ins = demo.StandIns(0, 0)
    yield stand_ins, f"http://127.0.0.1:{stand_ins.servers[0].server_address[1]}"
    stand_ins.stop()


def row(listed: dict, platform: str) -> dict:
    return next(p for p in listed["providers"] if p["platform"] == platform)


def test_the_view_reads_providers_quota_usage_and_the_key_from_the_stand_in(stand_in):
    _, base = stand_in
    listed = fl.provider_list(base)
    assert listed["available"] and listed["session"] == "ok"
    assert listed["summary"] == {"total": len(demo.FL_PLATFORMS), "configured": 5,
                                 "unconfigured": len(demo.FL_PLATFORMS) - 5}
    groq = row(listed, "groq")
    assert groq["key_count"] == 2 and groq["enabled"] and [k["label"] for k in groq["keys"]] == ["main", "spare"]
    assert row(listed, "openrouter")["keys"][0]["last_error"] == "401 from the provider"
    assert [p["platform"] for p in listed["keyless_available"]] == ["ovh", "aihorde"]

    quota = fl.quota(base, KEY)
    assert quota["available"] and quota["more_pools"] == "ok"
    assert {(p["metric"], p["source"]) for p in quota["pools"]} == {("requests", "forecast"), ("tokens", "health")}
    assert all(p["window"] for p in quota["pools"])  # every pool says how it resets
    assert [p["platform"] for p in quota["pools"] if p["balance"] == "unknown"] == ["cerebras"]

    usage = fl.usage(base, KEY)
    assert usage["available"] and usage["requests"] == sum(r["requests"] for r in usage["by_provider"])
    assert "Removed keys" in [r["name"] for r in usage["by_provider"]]
    assert [k["token_cap"] for k in usage["by_key"] if k["key_id"] == 2] == [2_000_000]

    status, data = fl.api("GET", base, "/api/settings/api-key")
    assert status == 200 and fl._KEY_SHAPE.fullmatch(data["apiKey"])  # what Connect saves
    assert fl.api("GET", base, "/api/settings/version") == (200, {"version": "0.16.36"})
    with board._opener().open(f"{base}/", timeout=5) as page:  # the view links to FreeLLMAPI's own dashboard
        assert page.status == 200 and page.headers["Content-Type"] == "text/html"


def test_the_checklist_reads_the_request_count_through_the_session(stand_in):
    stand_ins, base = stand_in
    counted = fl_ui.setup(base)
    assert counted["available"] and counted["session"] == "ok"
    assert counted["requests"] == sum(stand_ins.fl.month.values()) + sum(stand_ins.used.values()) > 0


def test_a_pasted_key_is_used_once_and_never_kept_or_sent_back(stand_in):
    stand_ins, base = stand_in
    added = fl.add_key(base, "cloudflare", PASTED, "work")
    assert added["ok"] and added["status"] == "unknown"
    assert fl.check_key(base, added["id"]) == {"ok": True, "id": added["id"], "status": "healthy"}
    listed = fl.provider_list(base)
    assert row(listed, "cloudflare")["configured"] and row(listed, "cloudflare")["keys"][0]["status"] == "healthy"
    raw = [fl.api("GET", base, path)[1] for path in ("/api/keys", "/api/keys/providers", "/api/health")]
    raw.append(fl.call("GET", f"{base}/_seen")[1])
    assert PASTED not in json.dumps([added, listed, raw, stand_ins.seen])
    with pytest.raises(fl.Problem) as refused:
        fl.add_key(base, "groq", None)  # FreeLLMAPI: key is required
    assert refused.value.status == 400
    with pytest.raises(fl.Problem) as gone:
        fl.check_key(base, 999)
    assert gone.value.status == 404


def test_provider_switches_and_the_keyless_offer_change_the_list(stand_in):
    _, base = stand_in
    assert fl.set_provider(base, "groq", False) == {"ok": True, "platform": "groq", "enabled": False,
                                                    "updated_keys": 2}
    groq = row(fl.provider_list(base), "groq")
    assert groq["enabled"] is False and groq["enabled_key_count"] == 0
    with pytest.raises(fl.Problem) as unknown:
        fl.set_provider(base, "nope", True)
    assert unknown.value.status == 400

    fl.add_key(base, "ovh", None)  # one provider that needs no key, accepted on its own
    assert [p["platform"] for p in fl.provider_list(base)["keyless_available"]] == ["aihorde"]
    assert fl.keyless_choice(base, "enable") == {"ok": True, "enabled": ["aihorde"]}
    listed = fl.provider_list(base)
    assert listed["keyless_available"] == [] and row(listed, "aihorde")["keyless"] and row(listed, "aihorde")["enabled"]
    assert fl.keyless_choice(base, "dismiss") == {"ok": True, "enabled": []}


def test_the_dashboard_api_wants_a_session_and_hands_one_to_this_machine(stand_in):
    stand_ins, base = stand_in
    assert fl.call("GET", f"{base}/api/keys")[0] == 401
    assert fl.call("PATCH", f"{base}/api/keys/platform/groq", body={"enabled": False})[0] == 401
    assert fl.call("GET", f"{base}/api/auth/status")[1]["desktop"] is True
    assert fl.call("POST", f"{base}/api/auth/login", body={"email": "a@example.com", "password": "x"})[0] == 401
    assert fl.provider_list(base)["available"]  # a desktop session
    stand_ins.fl.sessions.clear()  # the stand-in started again
    assert fl.provider_list(base)["available"]  # the refused session is replaced once
    assert len(stand_ins.fl.sessions) == 1
