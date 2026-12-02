"""p2-onboarding: the Setup view's checklist, made from /status and the parts list, and its three routes
(docs/dev/onboarding.md). Nothing is probed: /status, the parts and the router's settings come canned."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from polytropos import onboarding

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos"
LOCAL = NS(upstreams={"ollama": NS(local=True), "freellmapi": NS(local=False)},
           routes={"simple": (NS(upstream="ollama", model="qwen3:8b"), NS(upstream="freellmapi", model="gemini-2.5-flash")),
                   "complex": (NS(upstream="freellmapi", model="gemini-2.5-flash"),)}, ponytail_local="strip")
CLOUD = NS(upstreams={"freellmapi": NS(local=False)}, routes={"simple": (NS(upstream="freellmapi", model="gemini-2.5-flash"),)},
           ponytail_local="strip")
ALL = {"ponytail": {"installed": True}, "rtk": {"installed": True, "enabled": True, "platform_ok": True},
       "graphify": {"installed": True}}
NONE = {"ponytail": {"installed": False}, "rtk": {"installed": False, "enabled": False, "platform_ok": True},
        "graphify": {"installed": False}}


def health(state="healthy", **extra):
    h = {"state": state, "level": "ok", "title": "FreeLLMAPI is ready", "detail": "3 providers answer.", "fix": None,
         "mode": "managed", "url": "http://127.0.0.1:3001",
         "links": {"dashboard": "http://127.0.0.1:3001", "keys": "http://127.0.0.1:3001/keys", "loopback_only": True},
         "unified_key": True, "ready_upstreams": 3, "router_replaced": None, "login_start": None,
         "logging_providers": [], "low_pools": [], "lan_access": None, "update": None}
    h.update(extra)
    return h


def status(h="healthy", default=True, provider="holographic", **router):
    """/status as add_to_status leaves it, for a profile with everything set up unless told otherwise."""
    return {"router": {"installed": True, "default": default, "last_trace": 1000.0, **router},
            "memory": {"provider": provider},
            "ollama": [{"upstream": "ollama", "url": "http://127.0.0.1:11434", "running": True}],
            "freellmapi": {"health": health() if h == "healthy" else h, "version": "1.2.0", "url": "http://127.0.0.1:3001"}}


@pytest.fixture
def home(tmp_home, monkeypatch):
    path = tmp_home / ".hermes"
    (path / "plugins" / "rtk-rewrite").mkdir(parents=True)
    monkeypatch.setattr(onboarding.board, "router_config", lambda home: LOCAL)
    return path


def steps(home, current, found=ALL, platform="linux", environ=None):
    data = onboarding.checklist(home, current, found=found, platform=platform, environ={} if environ is None else environ)
    return data, {s["id"]: s for s in data["steps"]}


def item(by, name):
    return next(i for i in by["savers"]["items"] if i["id"] == name)


def test_a_profile_set_up_has_every_step_done_but_desktop(home):
    data, by = steps(home, status())
    assert [s["id"] for s in data["steps"]] == ["freellmapi", "key", "router", "local", "memory", "savers", "privacy",
                                                "desktop", "done"]
    assert {i: s["state"] for i, s in by.items()} == {
        "freellmapi": "ok", "key": "ok", "router": "ok", "local": "ok", "memory": "ok", "savers": "ok", "privacy": "ok",
        "desktop": "todo", "done": "todo"}
    assert data["counts"] == {"ready": 7, "total": 8} and data["state"] == "new" and data["platform"] == "linux"
    assert by["done"]["open"] == 1 and by["done"]["last_turn"] == 1000.0
    assert "ollama/qwen3:8b (simple #1)" in by["local"]["detail"]
    assert "release 1.2.0" in by["freellmapi"]["detail"]
    assert by["desktop"]["by_hand"] and by["desktop"]["optional"] and not by["router"]["optional"]
    assert by["desktop"]["skip_label"] == "I don't use Desktop"


def test_memory_without_a_notes_folder_links_to_the_memory_view(home):
    _, by = steps(home, status())
    assert by["memory"]["state"] == "ok"
    assert by["memory"]["link"] == {"view": "memory", "label": "Choose your notes folder in Memory"}
    assert by["memory"]["detail"].endswith("The agent has no notes folder to search yet.")
    current = status()
    current["memory"]["vault"] = True
    _, by = steps(home, current)
    assert by["memory"]["link"] is None and by["memory"]["detail"] == "Holographic keeps facts in this profile."


def test_a_fresh_profile_offers_the_action_of_each_step(home, monkeypatch):
    monkeypatch.setattr(onboarding.board, "router_config", lambda home: CLOUD)
    fix = {"action": "freellmapi.start", "label": "Start FreeLLMAPI"}
    current = status(health("not_running", title="FreeLLMAPI is not running", detail="Cloud models do not answer.", fix=fix,
                            unified_key=None, ready_upstreams=None), default=False, provider=None)
    data, by = steps(home, current, found=NONE)
    assert by["freellmapi"]["state"] == "todo"
    assert by["freellmapi"]["detail"] == "FreeLLMAPI is not running. Cloud models do not answer."
    assert by["freellmapi"]["actions"] == [{"id": "freellmapi.start", "label": "Start FreeLLMAPI", "restart": False}]
    assert by["freellmapi"]["command"] == "hermes polytropos service start"
    assert by["key"]["state"] == "wait" and by["privacy"]["state"] == "wait"
    assert [a["id"] for a in by["router"]["actions"]] == ["router.make_default"]
    assert by["router"]["command"] == "hermes polytropos default" and by["router"]["warning"] is None
    assert [a["id"] for a in by["local"]["actions"]] == ["ollama.add_local", "llamacpp.add_local"]
    assert by["local"]["command"] == "hermes config edit"
    assert by["memory"]["actions"] == [{"id": "install.memory", "label": "Set up memory", "restart": True}]
    assert by["memory"]["command"] == "hermes polytropos install --only memory"
    assert [a["id"] for a in item(by, "ponytail")["actions"]] == ["ponytail.install"]
    assert [a["id"] for a in item(by, "rtk")["actions"]] == ["install.rtk"]
    assert [a["id"] for a in item(by, "graphify")["actions"]] == ["install.graphify"]
    assert by["savers"]["state"] == "todo"
    assert data["counts"] == {"ready": 0, "total": 8} and by["done"]["open"] == 8


def test_marks_count_only_while_a_step_is_not_done(home):
    onboarding.save(home, {"state": "done", "marks": {"desktop": "done", "memory": "skipped"}})
    data, by = steps(home, status(provider=None))
    assert by["desktop"]["state"] == "ok" and by["desktop"]["mark"] == "done"
    assert by["memory"]["state"] == "skipped" and by["memory"]["mark"] == "skipped"
    assert by["done"]["state"] == "ok" and data["counts"] == {"ready": 8, "total": 8}
    _, by = steps(home, status())  # memory set up after all: the step is done, its mark stays
    assert by["memory"]["state"] == "ok" and by["memory"]["mark"] == "skipped"


def test_a_router_replaced_by_connect_hermes_is_named(home):
    current = status(health(router_replaced={"model": "gemini-2.5-flash", "base_url": "http://127.0.0.1:3001/v1"}), default=False)
    _, by = steps(home, current)
    assert by["router"]["state"] == "todo"
    assert "Connect Hermes made gemini-2.5-flash the default model" in by["router"]["warning"]
    assert by["router"]["actions"] == [{"id": "router.make_default", "label": "Put the router back", "restart": False}]
    _, by = steps(home, status(installed=False, default=False))
    assert by["router"]["state"] == "todo" and by["router"]["actions"] == [] and by["router"]["command"] is None


@pytest.mark.parametrize("platform, state, mode, fix, actions, command", [
    ("linux", "not_installed", None, {"command": "hermes polytropos install --only freellmapi"}, ["install.freellmapi"],
     "hermes polytropos install --only freellmapi"),
    ("win32", "not_installed", None, {"action": "freellmapi.install_store", "label": "Install from the Store"},
     ["freellmapi.install_store"], None),
    ("linux", "unhealthy", "managed", {"action": "freellmapi.restart", "label": "Restart FreeLLMAPI"}, ["freellmapi.restart"],
     "hermes polytropos service restart"),
    ("darwin", "not_running", "desktop", {"action": "freellmapi.start", "label": "Start FreeLLMAPI"}, ["freellmapi.start"], None),
    ("linux", "port_moved", "managed", {"action": "freellmapi.repoint", "label": "Use the new port"}, ["freellmapi.repoint"], None),
])
def test_freellmapi_states(home, platform, state, mode, fix, actions, command):
    _, by = steps(home, status(health(state, mode=mode, fix=fix)), platform=platform)
    assert by["freellmapi"]["state"] == "todo"
    assert [a["id"] for a in by["freellmapi"]["actions"]] == actions and by["freellmapi"]["command"] == command
    assert by["key"]["state"] == "wait"


def test_without_freellmapi_health_or_status_the_steps_say_they_could_not_check(home):
    _, by = steps(home, status(None))
    assert by["freellmapi"]["state"] == by["key"]["state"] == "unknown"
    assert by["freellmapi"]["command"] == "hermes polytropos doctor"
    assert by["privacy"]["state"] == "wait"
    _, by = steps(home, {})  # /status itself failed
    assert by["router"]["state"] == by["memory"]["state"] == "unknown"
    assert by["done"]["last_turn"] is None


def test_key_states(home):
    connect = {"action": "freellmapi.connect", "label": "Connect"}
    _, by = steps(home, status(health("no_key", title="No key", detail="d", fix=connect, unified_key=None)))
    assert by["key"]["state"] == "todo" and by["key"]["actions"][0]["id"] == "freellmapi.connect"
    assert by["key"]["command"] == "hermes config set FREELLMAPI_API_KEY <key>"
    assert "http://127.0.0.1:3001" in by["key"]["command_note"]
    # Connect can need a sign-in to FreeLLMAPI first: the tab's FreeLLMAPI view has it, else FreeLLMAPI's dashboard
    assert by["key"]["link"] == {"view": "freellmapi", "href": "http://127.0.0.1:3001", "label": "Open FreeLLMAPI",
                                 "loopback_only": True}
    _, by = steps(home, status(health("key_refused", title="The key is refused", detail="d", fix=connect)))
    assert by["key"]["state"] == "todo" and by["key"]["link"]["label"] == "Open FreeLLMAPI"
    _, by = steps(home, status(health("no_providers", title="No provider has a key", detail="d")))
    assert by["key"]["state"] == "todo"
    assert by["key"]["link"] == {"view": "freellmapi", "href": "http://127.0.0.1:3001/keys", "label": "Add a provider key",
                                 "loopback_only": True}
    other = {"action": "freellmapi.connect", "label": "Use the unified key"}
    _, by = steps(home, status(health("client_profile_key", title="t", detail="d", unified_key=None, fix=other)))
    assert by["key"]["state"] == "ok"
    assert by["privacy"]["state"] == "wait" and by["privacy"]["actions"][0]["label"] == "Use the unified key"


def test_privacy_names_the_providers_that_log_or_train(home):
    _, by = steps(home, status(health(logging_providers=["kilo"])))
    privacy = by["privacy"]
    assert privacy["state"] == "todo" and privacy["actions"][0]["id"] == "freellmapi.privacy_default"
    assert privacy["skip_label"] == "Keep them on" and "is on" in privacy["detail"]
    on = {p["id"]: p["on"] for p in privacy["providers"]}
    assert on["kilo"] is True and on["aihorde"] is False and on["ovh"] is False and on["google"] is None
    assert all(p["note"] for p in privacy["providers"])
    _, by = steps(home, status())
    assert by["privacy"]["state"] == "ok"


def test_windows_has_a_login_step(home):
    def login(platform, value):
        data, by = steps(home, status(health(login_start=value)), platform=platform)
        return [s["id"] for s in data["steps"]], by.get("login")
    names, step = login("linux", None)
    assert "login" not in names and step is None
    names, step = login("win32", {"kind": "store", "enabled": False, "fix": "freellmapi.login_start"})
    assert names[-2:] == ["login", "done"] and step["state"] == "todo" and step["optional"]
    assert step["actions"] == [{"id": "freellmapi.login_start", "label": "Start at login", "restart": False}]
    assert login("win32", {"kind": "store", "enabled": True, "fix": None})[1]["state"] == "ok"
    _, step = login("win32", {"kind": "exe", "enabled": None, "fix": None, "how": "Right-click FreeLLMAPI's tray icon."})
    assert step["state"] == "unknown" and step["detail"].endswith("Right-click FreeLLMAPI's tray icon.")
    assert step["command"] == "hermes polytropos doctor"  # it says why the start at login could not be read
    _, step = login("win32", {"kind": "exe", "enabled": False, "fix": None, "how": "Right-click FreeLLMAPI's tray icon."})
    assert step["state"] == "todo" and step["command"] is None
    assert login("win32", None)[1]["state"] == "wait"


def test_ponytail_shows_its_level_and_cost(home, monkeypatch):
    monkeypatch.delitem(onboarding.actions.REGISTRY, "ponytail.set_level", raising=False)
    (home / ".env").write_text("PONYTAIL_DEFAULT_MODE=lite\n", encoding="utf-8")
    _, by = steps(home, status())
    ponytail = item(by, "ponytail")
    assert ponytail["level"] == "lite" and ponytail["level_source"] == "PONYTAIL_DEFAULT_MODE"
    assert ponytail["levels"] == ["off", "lite", "full", "ultra"]
    assert ponytail["level_command"] == "hermes config set PONYTAIL_DEFAULT_MODE {level}"
    assert "about 700 tokens" in ponytail["detail"] and "no gain on small local models" in ponytail["detail"]
    assert ponytail["level_action"] is None  # without ponytail.set_level the view shows the command


def test_ponytail_level_is_each_profiles_own(home, tmp_path, monkeypatch):
    """One dashboard serves every profile: the level comes from the profile's .env, and this process's own value counts
    only for the profile the process runs for, as in the Ponytail view. The folders of ponytail's config.json count
    from this process."""
    from polytropos import ponytail_card
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text("HERMES_MODEL=x\nPONYTAIL_DEFAULT_MODE='ultra'  # quieter\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(ponytail_card, "_process_home", lambda: home)
    xdg = tmp_path / "xdg"
    started_in = {"PONYTAIL_DEFAULT_MODE": "lite", "XDG_CONFIG_HOME": str(xdg), "PATH": "/usr/bin"}
    _, by = steps(work, status(), environ=started_in)
    assert item(by, "ponytail")["level"] == "ultra" and item(by, "ponytail")["level_source"] == "PONYTAIL_DEFAULT_MODE"
    assert item(by, "ponytail")["level_where"] == "the profile's .env"
    _, by = steps(home, status(), environ=started_in)  # the process's own profile: its environment counts
    assert (item(by, "ponytail")["level"], item(by, "ponytail")["level_where"]) == ("lite", "the environment Hermes runs in")
    _, by = steps(other, status(), environ=started_in)  # another profile: never the process's value
    assert (item(by, "ponytail")["level"], item(by, "ponytail")["level_source"]) == ("full", "ponytail's default")
    assert "level_where" not in item(by, "ponytail")
    (xdg / "ponytail").mkdir(parents=True)
    (xdg / "ponytail" / "config.json").write_text('{"defaultMode": "off"}', encoding="utf-8")
    _, by = steps(other, status(), environ=started_in)
    assert item(by, "ponytail")["level"] == "off" and item(by, "ponytail")["level_source"].endswith("config.json")


def test_ponytail_turned_off_says_how_to_turn_it_on(home):
    _, by = steps(home, status(), found={**ALL, "ponytail": {"installed": True, "enabled": False}})
    ponytail = item(by, "ponytail")
    assert ponytail["state"] == "todo" and ponytail["actions"] == []
    assert ponytail["command"] == "hermes plugins enable ponytail" and "Restart the gateway" in ponytail["detail"]
    assert by["savers"]["state"] == "todo"


def test_ponytail_level_action_takes_its_argument_name_from_the_registry(home, monkeypatch):
    entry = NS(id="ponytail.set_level", label="Set ponytail's level", args={"level": ("off", "lite", "full", "ultra")})
    monkeypatch.setitem(onboarding.actions.REGISTRY, "ponytail.set_level", entry)
    _, by = steps(home, status())
    assert item(by, "ponytail")["level_action"] == {"id": "ponytail.set_level", "label": "Set ponytail's level", "arg": "level",
                                                    "restart": False}  # ponytail reads the level every turn
    monkeypatch.setitem(onboarding.actions.REGISTRY, "ponytail.set_level", NS(id="ponytail.set_level", label="x", args={}))
    _, by = steps(home, status())
    assert item(by, "ponytail")["level_action"] is None  # no argument that takes a level: the command instead


@pytest.mark.parametrize("rtk, folder, state, action, command", [
    ({"installed": True, "enabled": True, "platform_ok": False}, True, "na", None, None),
    ({"installed": False, "enabled": False, "platform_ok": True}, True, "todo", "install.rtk", "hermes polytropos install --only rtk"),
    ({"installed": True, "enabled": False, "platform_ok": True}, False, "todo", "install.rtk", "hermes polytropos install --only rtk"),
    ({"installed": True, "enabled": False, "platform_ok": True}, True, "todo", None, "hermes plugins enable rtk-rewrite"),
])
def test_rtk_states(home, rtk, folder, state, action, command):
    if not folder:
        (home / "plugins" / "rtk-rewrite").rmdir()
    _, by = steps(home, status(), found={**ALL, "rtk": rtk})
    rtk_item = item(by, "rtk")
    assert rtk_item["state"] == state and rtk_item["command"] == command
    assert [a["id"] for a in rtk_item["actions"]] == ([action] if action else [])
    assert by["savers"]["state"] == ("ok" if state == "na" else "todo")


def test_graphify_offers_a_free_code_graph(home):
    _, by = steps(home, status())
    graphify = item(by, "graphify")
    assert graphify["state"] == "ok" and graphify["actions"] == []  # graphify.build needs a project, which Token savers lists
    assert graphify["link"] == {"view": "savers", "label": "Build a graph for a project"}
    assert graphify["command"] == "graphify update" and "project's folder" in graphify["command_note"]


def test_local_model_states(home, monkeypatch):
    current = status()
    current["ollama"] = [{"upstream": "ollama", "url": "http://127.0.0.1:11434", "running": False}]
    _, by = steps(home, current)
    assert by["local"]["state"] == "todo" and by["local"]["command"] == "ollama serve"
    monkeypatch.setattr(onboarding.board, "router_config", lambda home: NS(upstreams=LOCAL.upstreams, routes=CLOUD.routes,
                                                                            ponytail_local="strip"))
    _, by = steps(home, status())
    assert by["local"]["state"] == "todo" and by["local"]["link"] == {"view": "models", "label": "Choose one in Models"}
    monkeypatch.setattr(onboarding.board, "router_config", lambda home: None)
    _, by = steps(home, status())
    assert by["local"]["state"] == "wait"


def test_a_broken_parts_list_takes_only_the_savers_step_down(home, monkeypatch):
    def broken(home):
        raise RuntimeError("boom")
    monkeypatch.setattr(onboarding.parts, "view", broken)
    data = onboarding.checklist(home, status(), platform="linux", environ={})
    by = {s["id"]: s for s in data["steps"]}
    assert by["savers"]["state"] == "unknown" and by["savers"]["command"] == "hermes polytropos doctor"
    assert by["memory"]["state"] == "ok"


# --- the routes

@pytest.fixture
def client(home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_onboarding_test", PLUGIN / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    monkeypatch.setattr(api, "status", lambda: status())  # no probes of FreeLLMAPI, Ollama or memory
    monkeypatch.setattr(api.onboarding.parts, "view", lambda home: {"parts": [{"id": k, **v} for k, v in ALL.items()]})
    monkeypatch.setattr(api.onboarding.board, "router_config", lambda home: LOCAL)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    return TestClient(app), api


URL = "/api/plugins/polytropos/onboarding"


def test_the_routes_save_and_show_the_answer(client, home):
    c, _ = client
    assert c.get(URL).json() == {"state": "new", "marks": {}, "updated": None}
    r = c.put(URL, json={"state": "seen", "marks": {"local": "skipped"}})
    assert r.status_code == 200 and r.json()["state"] == "seen" and r.json()["marks"] == {"local": "skipped"}
    assert (home / "plugin-data" / "polytropos" / "onboarding.json").is_file()
    data = c.get(URL + "/checklist").json()
    by = {s["id"]: s for s in data["steps"]}
    assert data["state"] == "seen" and by["local"]["mark"] == "skipped" and by["memory"]["state"] == "ok"
    assert data["counts"]["total"] == len(data["steps"]) - 1


@pytest.mark.parametrize("body", [{"state": "gone"}, {"marks": {"router": "skipped"}}, [], None])
def test_a_change_the_route_does_not_take_is_a_clear_400(client, body):
    c, _ = client
    r = c.put(URL, json=body)
    assert r.status_code == 400
    assert r.json()["error"] and r.json()["error"] == r.json()["detail"]


def test_a_save_that_fails_is_a_500_without_a_traceback(client, monkeypatch):
    c, api = client

    def fail(home, change):
        raise PermissionError("/home/someone/.hermes is not writable")
    monkeypatch.setattr(api.onboarding, "save", fail)
    r = c.put(URL, json={"state": "seen"})
    said = "Polytropos could not save the setup state: PermissionError"
    assert r.status_code == 500 and r.json() == {"error": said, "detail": said}


def test_the_checklist_answers_when_the_status_fails(client, monkeypatch):
    c, api = client

    def fail():
        raise RuntimeError("a probe failed")
    monkeypatch.setattr(api, "status", fail)
    r = c.get(URL + "/checklist")
    assert r.status_code == 200
    by = {s["id"]: s for s in r.json()["steps"]}
    assert by["freellmapi"]["state"] == by["router"]["state"] == "unknown"
