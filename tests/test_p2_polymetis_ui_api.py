"""p2-polymetis-ui: the /polymetis routes check what they are sent and answer errors as sentences; the view's actions run
Hermes's own commands; the settings refuse what Polymetis would. No network, no real hermes command."""

import importlib.util
import sys
import time
from pathlib import Path

import pytest

from polytropos import actions, actions_polymetis_ui as pm_actions, polymetis_panel as panel
from test_cli_jobs import wait
from test_p2_polymetis_ui_panel import NEW, OLD, profile

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos"


@pytest.fixture
def home(tmp_home):
    return tmp_home / ".hermes"


@pytest.fixture
def client(home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_p2_polymetis_ui", PLUGIN / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    return TestClient(app)


P = "/api/plugins/polytropos"


def test_routes_answer_and_are_never_cached(home, client):
    profile(home, settings={"apply": ["tips"]})
    for path in ("/polymetis/state", "/polymetis/decisions?days=7&limit=5&level=lean", "/polymetis/report?days=7",
                 "/polymetis/skills?days=30", "/polymetis/files"):
        res = client.get(P + path)
        assert res.status_code == 200, path
        assert res.headers["cache-control"] == "no-store", path
    assert client.get(P + "/polymetis/decisions?level=lean").json()["total"] == 8
    res = client.post(P + "/polymetis/explain", json={"message": "commit with git", "platform": "cli", "min_score": 1})
    assert res.status_code == 200 and res.json()["tip"] == ["git"]


@pytest.mark.parametrize("query, word", [("level=big", "level"), ("tip=maybe", "tip"), ("arm=x", "arm"),
                                         ("outcome=Done!", "completed"), ("platform=a b", "platform"), ("days=91", "")])
def test_decision_filters_are_checked(home, client, query, word):
    profile(home)
    res = client.get(P + "/polymetis/decisions?" + query)
    assert res.status_code in (400, 422) and word in res.text


@pytest.mark.parametrize("body", [{}, {"message": ""}, {"message": "x" * 4001}, {"message": "hi", "max_tips": 1.5},
                                  {"message": "hi", "min_score": True}, {"message": "hi", "extra": 1}, ["hi"]])
def test_explain_checks_what_it_is_sent(home, client, body):
    profile(home)
    res = client.post(P + "/polymetis/explain", json=body)
    assert res.status_code == 400 and "x" * 50 not in res.text


def test_explain_without_a_polymetis_that_can_is_a_409(home, client):
    profile(home, code=OLD)
    res = client.post(P + "/polymetis/explain", json={"message": "a secret plan"})
    assert res.status_code == 409 and "Update it" in res.json()["detail"] and "secret" not in res.text


def test_settings_refuse_an_empty_tool_list(home, client, monkeypatch):
    import yaml
    profile(home)
    hc = type(sys)("hermes_cli.config")  # stand-ins for Hermes's config functions, as test_board does
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = lambda data: (home / "config.yaml").write_text(yaml.safe_dump(data))
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", hc)
    res = client.put(P + "/settings/polymetis", json={"local_tools": []})
    assert res.status_code == 400 and "at least one tool" in res.text
    res = client.put(P + "/settings/polymetis", json={"ablation": {"share": 0.25, "until": "2099-01-31"}})
    assert res.status_code == 200
    assert panel.state(home)["ablation"]["until"] == "2099-01-31"


class Job:
    def __init__(self, home):
        self.home, self.lines, self.code = home, [], 0

    def say(self, text):
        self.lines.append(text)


def test_actions_are_listed_with_why_they_cannot_run(home):
    home.mkdir(parents=True)
    listed = {a["id"]: a for a in actions.listing(home)["actions"] if a["part"] == "polymetis"}
    assert {"polymetis.install", "polymetis.enable", "polymetis.disable", "polymetis.reload", "polymetis.clear_decisions"} <= set(listed)
    assert listed["polymetis.enable"]["why"] == "Polymetis is not installed in this profile"
    assert listed["polymetis.install"]["confirm"] and listed["polymetis.clear_decisions"]["confirm"]
    profile(home)
    listed = {a["id"]: a for a in actions.listing(home)["actions"] if a["part"] == "polymetis"}
    assert listed["polymetis.install"]["why"] == "Polymetis is installed in this profile already"
    assert listed["polymetis.enable"]["why"] == "Polymetis is on already" and listed["polymetis.disable"]["available"]
    assert listed["polymetis.clear_decisions"]["available"]


def test_a_refused_hermes_command_fails_the_switch(home, monkeypatch):
    profile(home)
    monkeypatch.setattr(pm_actions.jobs, "hermes_command",
                        lambda argv: [sys.executable, "-c", "print('refused'); raise SystemExit(3)"])
    view = wait(home, actions.start("polymetis.disable", {}, home)["job"])
    assert view["state"] == "failed" and "ended with exit code 3" in view["error"]
    assert view["lines"][0] == "$ hermes plugins disable polymetis" and "refused" in view["lines"]


def test_actions_run_hermes_own_commands(home, monkeypatch):
    profile(home)
    ran = []
    monkeypatch.setattr(pm_actions, "_hermes", lambda job, argv: ran.append(argv) or 0)
    pm_actions._install({}, Job(home))
    pm_actions._enable({}, Job(home))
    pm_actions._disable({}, Job(home))
    assert ran == [["plugins", "install", "Lil-Clanky/polymetis", "--enable"], ["plugins", "enable", "polymetis"],
                   ["plugins", "disable", "polymetis"]]


def test_start_now_reloads_the_gateway_and_says_when_none_answers(home, monkeypatch):
    profile(home)
    monkeypatch.setattr(pm_actions, "_reloader", lambda: lambda: {"reloaded": True})
    assert pm_actions._reload({}, Job(home)) == {"reloaded": True}
    monkeypatch.setattr(pm_actions, "_reloader", lambda: lambda: {"reloaded": False, "error": "busy"})
    with pytest.raises(Exception, match="busy"):
        pm_actions._reload({}, Job(home))
    monkeypatch.setattr(pm_actions, "_reloader", lambda: lambda: None)
    with pytest.raises(Exception, match="No gateway"):
        pm_actions._reload({}, Job(home))
    monkeypatch.setattr(pm_actions, "_reloader", lambda: None)
    assert "Restart the gateway" in pm_actions._can_reload(home)


def test_clearing_the_log_keeps_the_index(home):
    profile(home)
    found = pm_actions._clear({}, Job(home))
    assert found == {"deleted": ["decisions.jsonl", "live.json"], "failed": []}
    assert pm_actions._can_clear(home) == "Polymetis has no decision log here"
    assert (home / "plugin-data" / "agent-plugin-polymetis-1717164d" / "index-cli.json").exists()
