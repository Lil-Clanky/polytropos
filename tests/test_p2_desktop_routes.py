"""The Desktop half's server side (docs/dev/desktop.md): where the router's models run, the models of each chat across
its compactions [123], the glance at today's counts and the lowest free quota pools, the TUI widget's install and its
pools after a turn [180], and the ponytail switch of the settings API."""

import contextvars
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

from polytropos import desktop_view as dk
from polytropos import filechanges, settings
from polytropos._shared import livefiles, paths, tallyfile
from polytropos.settings import Invalid
from polytropos.state import State
from polytropos_router.config import RouterConfig, Slot, Upstream
from test_settings import config

ROOT = Path(__file__).resolve().parent.parent
QWEN, AUTO = Slot("ollama", "qwen3:8b"), Slot("freellmapi", "auto")
BIG_CLOUD = Slot("ollama", "gpt-oss:120b-cloud")  # one of Ollama's cloud models: not on this machine


def cfg(routes: dict, default: str = "complex") -> RouterConfig:
    ups = {"ollama": Upstream("ollama", "http://127.0.0.1:11434/v1", local=True),
           "freellmapi": Upstream("freellmapi", "http://127.0.0.1:3001/v1")}
    return RouterConfig(ups, routes, None, default_route=default)


# --- where the router's models run

def test_the_marks_say_where_each_model_of_the_router_runs():
    marks = dk.model_marks(cfg({"simple": (QWEN,), "complex": (AUTO,), "private": (QWEN,), "big": (BIG_CLOUD,)}))
    assert marks == {"auto": "mixed", "local": "local", "cloud": "cloud", "simple": "mixed",  # simple goes on to complex
                     "complex": "cloud", "private": "local", "big": "cloud"}


def test_without_a_local_model_local_says_so_and_without_a_router_there_are_no_marks():
    assert dk.model_marks(cfg({"simple": (AUTO,), "complex": (AUTO,)}))["local"] == "none"
    assert dk.model_marks(None) == {}


# --- the models of each chat, across its compactions

def make_db(path: Path, rows: list[tuple]) -> Path:
    """Hermes's sessions table, the columns a lineage reads: (id, parent, end_reason, ended_at, started_at[, source,
    model_config])."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, parent_session_id TEXT, end_reason TEXT, "
                "ended_at REAL, started_at REAL, source TEXT, model_config TEXT)")
    con.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?)", [r + (None,) * (7 - len(r)) for r in rows])
    con.commit()
    con.close()
    return path


def test_a_chat_follows_its_compactions_and_not_its_branches(tmp_path):
    db = make_db(tmp_path / "state.db", [
        ("a", None, "compression", 100.0, 10.0),
        # children that would come first, were they not another chat: each ended by compression, started after b
        ("fork", "a", "compression", 400.0, 150.0, "desktop", '{"_branched_from": "a"}'),  # /branch of it
        ("sub", "a", "compression", 140.0, 130.0, "subagent", '{"_delegate_from": "a"}'),  # a delegate's run
        ("new", "a", "compression", 500.0, 120.0, "desktop", '{"_reset_from": "a"}'),      # /new
        ("run", "a", "compression", 300.0, 101.0, "tool"),                                 # a tool's own run
        ("b", "a", "compression", 200.0, 99.5),  # published just before a's end was stamped: still its continuation
        ("c", "b", None, None, 200.0, None, "not json"),  # a malformed config marks nothing
        ("x", None, "user_exit", 30.0, 1.0),   # ended without a compaction
        ("loop", "loop", "compression", 5.0, 5.0),  # a broken store must not loop
    ])
    assert dk.lineages(db, ["a", "b", "fork", "x", "loop", "gone"]) == {
        "a": ["a", "b", "c"], "b": ["b", "c"], "fork": ["fork"], "x": ["x"], "loop": ["loop"], "gone": ["gone"]}


def test_a_chat_follows_as_many_compactions_as_hermes_does(tmp_path, monkeypatch):
    db = make_db(tmp_path / "state.db", [(f"s{i}", f"s{i - 1}" if i else None, "compression" if i < 59 else None,
                                          float(i + 1) if i < 59 else None, float(i)) for i in range(60)])
    assert dk.lineages(db, ["s0"])["s0"] == [f"s{i}" for i in range(60)]  # past the 50 it stopped at before
    monkeypatch.setattr(dk, "MAX_SEGMENTS", 5)
    assert dk.lineages(db, ["s0"])["s0"] == [f"s{i}" for i in range(6)]


def make_newer_db(path: Path, rows: list[tuple], messages: list[tuple] = ()) -> Path:
    """state.db as later Hermes lays it out: sessions also have last_activity_at, and messages their timestamp.
    A row is (id, parent, end_reason, ended_at, started_at, last_activity_at); a message (session_id, timestamp)."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, parent_session_id TEXT, end_reason TEXT, ended_at REAL, "
                "started_at REAL, source TEXT, model_config TEXT, last_activity_at REAL)")
    con.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, timestamp REAL)")
    con.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, NULL, NULL, ?)", rows)
    con.executemany("INSERT INTO messages (session_id, timestamp) VALUES (?, ?)", messages)
    con.commit()
    con.close()
    return path


def test_of_several_continuations_the_chat_goes_on_in_the_one_hermes_takes(tmp_path):
    two = [("p", None, "compression", 100.0, 10.0, 100.0),
           ("early", "p", None, None, 110.0, 300.0),  # started first, active last
           ("late", "p", None, None, 120.0, 200.0)]
    db = make_newer_db(tmp_path / "state.db", two + [
        ("q", None, "compression", 100.0, 10.0, 100.0),  # compacted again comes first, however old
        ("again", "q", "compression", 140.0, 101.0, 140.0), ("open", "q", None, None, 120.0, 200.0),
        ("closed", "q", "user_exit", 150.0, 130.0, 900.0),
        ("r", None, "compression", 100.0, 10.0, 100.0),  # then an open one before one that ended otherwise
        ("open2", "r", None, None, 120.0, 200.0), ("closed2", "r", "user_exit", 150.0, 130.0, 900.0)])
    assert dk.lineages(db, ["p", "q", "r"]) == {"p": ["p", "early"], "q": ["q", "again"], "r": ["r", "open2"]}
    # its newest message counts as activity; a time outside Hermes's window is a damaged cell and counts as none
    db = make_newer_db(tmp_path / "messages.db", two, [("late", 400.0), ("early", 9e12)])
    assert dk.lineages(db, ["p"])["p"] == ["p", "late"]
    db = make_newer_db(tmp_path / "damaged.db", [two[0], ("early", "p", None, None, 110.0, 5e12), two[2]])
    assert dk.lineages(db, ["p"])["p"] == ["p", "late"]
    # without last_activity_at and messages: the later start
    db = make_db(tmp_path / "older.db", [r[:5] for r in two])
    assert dk.lineages(db, ["p"])["p"] == ["p", "late"]


def test_a_missing_or_foreign_store_leaves_each_chat_alone(tmp_path):
    assert dk.lineages(tmp_path / "none.db", ["a"]) == {"a": ["a"]}
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE t (x)").connection.close()
    assert dk.lineages(other, ["a", "b"]) == {"a": ["a"], "b": ["b"]}


def test_the_segments_of_a_chat_are_counted_together():
    found = {"a": {"models": [{"model": "ollama/qwen3:8b", "local": True, "requests": 2}], "last": "ollama/qwen3:8b"},
             "b": {"models": [{"model": "groq/llama-3.3-70b", "local": False, "requests": 1},
                              {"model": "ollama/qwen3:8b", "local": True, "requests": 1}], "last": "groq/llama-3.3-70b"}}
    merged = dk.merge_sessions(found, {"a": ["a", "b"], "z": ["z"]}, ["a", "z"])
    assert merged == {"a": {"models": [{"model": "ollama/qwen3:8b", "local": True, "requests": 3},
                                       {"model": "groq/llama-3.3-70b", "local": False, "requests": 1}],
                            "last": "groq/llama-3.3-70b", "segments": 2, "local_share": 0.75}}  # z: unknown, left out


# --- the lowest pools and the TUI widget's file

QUOTA = {"available": True, "pools": [
    {"name": "Groq", "platform": "groq", "pool": "groq:requests", "metric": "requests", "remaining_pct": 12.5,
     "low_balance": False, "runs_out_soon": True, "minutes_left": 20, "key": "not-for-the-glance"},
    {"name": "Cerebras", "platform": "cerebras", "pool": "cerebras:tokens", "metric": "tokens", "remaining_pct": 80},
    {"name": "Mistral", "platform": "mistral", "pool": "mistral:requests", "remaining_pct": 3, "low_balance": True},
    {"name": "Unknown", "platform": "x", "pool": "x", "remaining_pct": None},
    {"name": "Gemini", "platform": "gemini", "pool": "gemini:requests", "remaining_pct": 55},
]}


def test_the_glance_keeps_the_three_lowest_known_pools_without_other_fields():
    got = dk.lowest_pools(QUOTA)
    assert [p["name"] for p in got["pools"]] == ["Mistral", "Groq", "Gemini"] and got["low"] == 2
    assert got["available"] and "key" not in got["pools"][1] and got["pools"][1]["minutes_left"] == 20


@pytest.mark.parametrize("quota, reason", [
    ({"available": False, "state": "no_key", "reason": "This profile has no FreeLLMAPI key."},
     "This profile has no FreeLLMAPI key."),
    ({"error": "FreeLLMAPI is not running"}, "FreeLLMAPI is not running"),
    (None, "FreeLLMAPI could not be asked"),
])
def test_a_glance_without_quota_says_why(quota, reason):
    assert dk.lowest_pools(quota) == {"available": False, "reason": reason, "pools": [], "low": 0}


def test_the_glance_file_is_replaced_whole_and_kept_when_freellmapi_is_gone(tmp_path):
    dk.save_glance("/p", dk.lowest_pools(QUOTA), tmp_path)
    path = dk.glance_file("/p", tmp_path)
    assert path == tmp_path / "glance" / f"{livefiles.prefix('/p')}.json"
    saved = json.loads(path.read_text())
    assert saved["v"] == 1 and [p["name"] for p in saved["pools"]] == ["Mistral", "Groq", "Gemini"]
    assert "not-for-the-glance" not in path.read_text()
    dk.save_glance("/p", dk.lowest_pools({"available": False}), tmp_path)
    assert json.loads(path.read_text()) == saved  # the last good glance stays
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    dk.save_glance("/p", dk.lowest_pools(QUOTA), blocked)  # no folder can be made there: nothing breaks
    assert list(tmp_path.glob("glance/.glance.*")) == []


# --- the TUI widget's install

def test_install_writes_the_widget_and_uninstall_removes_it(tmp_path):
    state, home = State(), tmp_path / ".hermes"
    said = dk.install_widget(state, str(home), home)
    target = home / "tui-widgets" / "polytropos.mjs"
    assert target.read_text(encoding="utf-8") == dk.widget_source() and "/polytropos-glance" in said
    assert "up to date" in dk.install_widget(state, str(home), home)
    [record] = state.profiles[str(home)]["file_changes"]
    assert record["path"] == str(target) and "old" not in record
    assert filechanges.undo(record) is None and not target.exists()


def test_a_widget_the_user_changed_stays_at_uninstall(tmp_path):
    state, home = State(), tmp_path / ".hermes"
    dk.install_widget(state, str(home), home)
    target = home / "tui-widgets" / "polytropos.mjs"
    target.write_text("// mine", encoding="utf-8")
    [record] = state.profiles[str(home)]["file_changes"]
    assert "changed after Polytropos changed it" in filechanges.undo(record) and target.exists()


def test_the_widget_reads_no_key_and_asks_no_server():
    source = dk.widget_source()
    assert "API_KEY" not in source and "fetch(" not in source and "http" not in source.replace("https://", "")


# --- the widget's pools after a turn, without Hermes Desktop [180]

@pytest.fixture
def widget_home(tmp_home, monkeypatch):
    monkeypatch.setattr(dk, "_glance_started", {})
    monkeypatch.delenv("FREELLMAPI_API_KEY", raising=False)  # never a real key in a test
    home = tmp_home / ".hermes"
    dk.widget_file(home).parent.mkdir(parents=True)
    dk.widget_file(home).write_text("// the widget", encoding="utf-8")
    return home


def now_here(fn):
    fn()


def test_a_turn_leaves_the_lowest_pools_for_the_widget(widget_home):
    asked = []
    assert dk.refresh_glance(widget_home, quota=lambda base, key: asked.append(base) or QUOTA, start=now_here)
    assert len(asked) == 1 and asked[0].startswith("http://127.0.0.1:")
    saved = json.loads(dk.glance_file(str(widget_home)).read_text())
    assert [p["name"] for p in saved["pools"]] == ["Mistral", "Groq", "Gemini"]


def test_the_pools_are_asked_at_most_every_five_minutes_and_only_for_the_widget(widget_home, tmp_path, monkeypatch):
    asked = []
    run = {"quota": lambda base, key: asked.append(base) or QUOTA, "start": now_here}
    t = time.time()
    assert dk.refresh_glance(widget_home, now=t, **run)
    assert not dk.refresh_glance(widget_home, now=t + 10, **run)  # this process asked a moment ago
    monkeypatch.setattr(dk, "_glance_started", {})
    assert not dk.refresh_glance(widget_home, now=t + 10, **run)  # the file is fresh: the Desktop or another process
    assert dk.refresh_glance(widget_home, now=t + dk.GLANCE_EVERY + 1, **run)
    bare = tmp_path / "bare"
    assert not dk.refresh_glance(bare, now=t + 2000, **run)  # no widget in that profile: nobody would read them
    assert len(asked) == 2 and not dk.glance_file(str(bare)).exists()


def test_a_failed_ask_keeps_the_last_pools(widget_home):
    def gone(base, key):
        raise ConnectionError("FreeLLMAPI is gone")
    assert dk.refresh_glance(widget_home, quota=gone, start=now_here)
    assert not dk.glance_file(str(widget_home)).exists()


def test_the_ask_runs_beside_the_turn_in_its_context(widget_home):
    scope = contextvars.ContextVar("scope")  # as Hermes keeps a turn's profile and secrets
    token = scope.set("work")
    seen = []

    def quota(base, key):
        seen.append((scope.get(None), threading.current_thread().name))
        return QUOTA
    try:
        assert dk.refresh_glance(widget_home, quota=quota)
    finally:
        scope.reset(token)
    for thread in threading.enumerate():
        if thread.name == "polytropos-glance":
            thread.join(5)
    assert seen == [("work", "polytropos-glance")] and dk.glance_file(str(widget_home)).exists()


def test_the_hook_after_each_call_refreshes_the_glance_and_never_fails_the_turn(tmp_home, monkeypatch):
    from polytropos import hooks
    homes = []
    monkeypatch.setattr(dk, "refresh_glance", homes.append)
    hooks.on_post_llm_call("s1")
    assert homes == [hooks.hermes_home()]

    def broken(home):
        raise RuntimeError("no")
    monkeypatch.setattr(dk, "refresh_glance", broken)
    hooks.on_post_llm_call("s1")


def test_the_dashboard_link_finds_a_running_web_dashboard_and_never_the_headless_backend():
    serve = {"purpose": "serve", "host": "127.0.0.1", "port": 9119}
    assert dk.dashboard_url([]) is None and dk.dashboard_url([serve]) is None
    assert dk.dashboard_url([serve, {"purpose": "dashboard", "host": "0.0.0.0", "port": 9200}]) == "http://127.0.0.1:9200"
    iso = {"purpose": "dashboard", "host": "127.0.0.1", "port": 9300, "isolated": True, "hermes_home": "/h/profiles/a"}
    assert dk.dashboard_url([iso], "/h/profiles/b") is None
    assert dk.dashboard_url([iso], "/h/profiles/a") == "http://127.0.0.1:9300"
    assert dk.dashboard_url([{"purpose": "dashboard", "host": "127.0.0.1", "port": True}]) is None
    assert dk.dashboard_url([{"purpose": "dashboard", "host": "fe80::1", "port": 9119}]) == "http://[fe80::1]:9119"


# --- the settings API

def test_ponytail_on_local_models_is_a_router_switch_that_is_off_by_default():
    view = settings.view(config(), models=[], polymetis_skills=[], polymetis_installed=False, memory_provider=None)
    assert view["router"]["values"]["ponytail_local"] == "strip"
    assert settings.changes("router", config(), {"ponytail_local": "keep"}) == [
        (f"{settings.ROUTER}.ponytail_local", None, "keep")]
    with pytest.raises(Invalid) as error:
        settings.changes("router", config(), {"ponytail_local": "evil"})
    assert error.value.field == "ponytail_local" and "evil" not in str(error.value)


# --- the routes

@pytest.fixture
def api(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    import importlib.util
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_p2_desktop_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = fastapi.FastAPI()
    app.include_router(module.router, prefix="/api/plugins/polytropos")
    return TestClient(app), home, module


URL = "/api/plugins/polytropos"


def test_the_models_route_marks_this_profiles_router(api, monkeypatch):
    client, home, module = api
    asked = []
    monkeypatch.setattr(module.board, "router_config",
                        lambda h: asked.append(h) or cfg({"simple": (QWEN,), "complex": (AUTO,)}))
    body = client.get(URL + "/desktop/models").json()
    assert body == {"provider": "polytropos-router",
                    "marks": {"auto": "mixed", "local": "local", "cloud": "cloud", "simple": "mixed", "complex": "cloud"}}
    assert asked == [home]


def test_the_sessions_route_counts_a_chat_with_its_compactions(api):
    client, home, _ = api
    make_db(home / "state.db", [("a", None, "compression", 100.0, 10.0), ("b", "a", None, None, 100.0)])
    traces = paths.state_dir() / "router-traces.jsonl"
    traces.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"time": 50, "profile": str(home), "session": "a", "slot": "ollama/qwen3:8b", "local": True},
             {"time": 150, "profile": str(home), "session": "b", "slot": "freellmapi/auto",
              "served_by": "groq/llama-3.3-70b", "local": False},
             {"time": 160, "profile": "/someone/else", "session": "a", "slot": "freellmapi/auto", "local": False}]
    traces.write_text("".join(json.dumps(line) + "\n" for line in lines))
    body = client.get(URL + "/desktop/sessions?ids=a,unknown").json()
    assert body == {"sessions": {"a": {"models": [{"model": "groq/llama-3.3-70b", "local": False, "requests": 1},
                                                  {"model": "ollama/qwen3:8b", "local": True, "requests": 1}],
                                       "last": "groq/llama-3.3-70b", "segments": 2, "local_share": 0.5}}}
    for ids in ("", "a/b", ",".join(f"s{i}" for i in range(101))):
        answer = client.get(URL + "/desktop/sessions", params={"ids": ids})
        assert answer.status_code == 400 and answer.json()["detail"].startswith("ids: ")


def test_the_glance_route_gives_today_and_the_lowest_pools_and_leaves_them_for_the_tui(api, monkeypatch):
    client, home, module = api
    import datetime as dt
    tally = tallyfile.path(str(home), paths.state_dir())
    tally.parent.mkdir(parents=True, exist_ok=True)
    day = {**tallyfile.new_day(), "requests": 5, "local": 4, "cloud": 1}
    tally.write_text(json.dumps({"v": tallyfile.VERSION, "profile": str(home), "streak": 1,
                                 "days": {dt.date.today().isoformat(): day}}))
    monkeypatch.setattr(module, "freellmapi_quota", lambda: QUOTA)
    body = client.get(URL + "/desktop/glance").json()
    assert body["today"]["local"] == 4 and body["today"]["cloud"] == 1
    assert [p["name"] for p in body["pools"]["pools"]] == ["Mistral", "Groq", "Gemini"]
    saved = json.loads(dk.glance_file(str(home)).read_text())
    assert [p["name"] for p in saved["pools"]] == ["Mistral", "Groq", "Gemini"]

    def broken():
        raise RuntimeError("secret-looking detail")
    monkeypatch.setattr(module, "freellmapi_quota", broken)
    body = client.get(URL + "/desktop/glance").json()
    assert body["pools"] == {"available": False, "reason": "FreeLLMAPI could not be asked: RuntimeError",
                             "pools": [], "low": 0}
    assert body["today"]["requests"] == 5 and "secret-looking" not in json.dumps(body)


def test_the_dashboard_route_reads_hermess_spawn_ledger_and_says_null_without_it(api, monkeypatch):
    client, home, _ = api
    assert client.get(URL + "/desktop/dashboard").json() == {"url": None}  # no hermes_cli here: an older Hermes
    identity = type(sys)("hermes_cli.process_identity")
    identity.ledger_entries = lambda: [{"purpose": "serve", "host": "127.0.0.1", "port": 61234},
                                       {"purpose": "dashboard", "host": "127.0.0.1", "port": 9119}]
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.process_identity", identity)
    monkeypatch.setattr(sys.modules["hermes_constants"], "hermes_home_key", lambda path: str(path), raising=False)
    assert client.get(URL + "/desktop/dashboard").json() == {"url": "http://127.0.0.1:9119"}

    def broken():
        raise OSError("the ledger cannot be read")
    identity.ledger_entries = broken
    assert client.get(URL + "/desktop/dashboard").json() == {"url": None}
