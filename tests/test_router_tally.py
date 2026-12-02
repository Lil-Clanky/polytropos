"""The daily tally ([29] [146], docs/dev/tally.md) and the models of each chat ([165] [110], docs/dev/live.md): what
the router writes, what the dashboard reads, and its routes."""

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from polytropos import live as live_reader
from polytropos import tally as reader
from polytropos_router import tally
from polytropos_router._shared import paths, tallyfile
from polytropos_router.config import RouterConfig, Upstream
from polytropos_router.decisions import SAME_ROUTES
from test_router_client import CLS, SIMPLE, cloud, config, fresh_state, local, router, turn  # noqa: F401
from test_router_live import fresh_live  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
LOCAL, CLOUD = "ollama/llama3.2:3b", "freellmapi/auto"
TODAY = dt.date.today()
WAKE = tally._wake  # the real one: conftest turns the writer thread off in every test


@pytest.fixture(autouse=True)
def fresh_tally(monkeypatch):
    monkeypatch.setattr(tally, "_pending", {})
    monkeypatch.setattr(tally, "_cache", {})


def at(day: dt.date, hour: int = 12, minute: int = 0) -> float:
    return dt.datetime.combine(day, dt.time(hour, minute)).timestamp()  # local time, as the tally's days


def stamp(when: float) -> str:
    return dt.datetime.fromtimestamp(when).astimezone().isoformat(timespec="seconds")


def answered(when: float, slot: str = LOCAL, **more) -> dict:
    return {"time": when, "model": "auto", "slot": slot, "local": slot == LOCAL, "ended": "done", **more}


def counted(folder: Path, *records: dict, profile: str | None = "/p") -> dict:
    for record in records:
        tally.count(folder, profile, record)
    tally.drain()
    return json.loads(tallyfile.path(profile, folder).read_text())


def test_a_day_counts_what_the_router_did(tmp_path):
    day = TODAY - dt.timedelta(days=3)
    t = at(day, 9, 30)
    data = counted(
        tmp_path,
        answered(t, usage={"in": 100, "out": 20}, reason="classifier", classifier_ms=300, ponytail="stripped"),
        answered(t + 60, CLOUD, model="complex", served_by="groq/llama-3.3-70b", tokens_est=900, memory="stripped",
                 reason="model:complex"),
        {"time": t + 120, "model": "local", "slot": None, "ended": "failed", "error": "LocalOnly"},
        answered(t + 180, CLOUD, usage={"in": 50, "out": 7}, ended="cut", reason="default",
                 classifier_why=SAME_ROUTES),
        answered(t + 240, LOCAL, model="local", usage={"in": 5, "out": 1}, memory="dropped", ended="stopped",
                 reason="classifier_error", classifier_ms=8000, classifier_why="timeout"),
        answered(t + 300, LOCAL, usage={"in": 5, "out": 1}, reason="classifier_error", classifier_ms=0,
                 classifier_why="guard"),  # a local classifier that the guard left out: no call went out
    )
    assert (data["v"], data["profile"], data["streak"]) == (1, "/p", 2)
    assert data["days"] == {day.isoformat(): {
        "requests": 6, "local": 3, "cloud": 2, "failed": 1, "cut": 1, "stopped": 1,
        "tokens": {"local": {"in": 110, "out": 22, "est_in": 0, "unknown": 0},
                   "cloud": {"in": 50, "out": 7, "est_in": 900, "unknown": 1}},
        "served_by": {LOCAL: 3, "groq/llama-3.3-70b": 1, CLOUD: 1},
        "providers": {"ollama": 3, "groq": 1, "freellmapi": 1},
        "models": {"auto": 3, "complex": 1, "local": 2},
        "classifier": {"calls": 2, "skipped": 1, "failed": 1},
        "memory": {"stripped": 1, "dropped": 1}, "ponytail_stripped": 1, "local_streak": 2,
        "free_tokens": 57, "rescued": 0, "local_chats": {},  # FreeLLMAPI's own counts, even of a cut answer
        "first": stamp(t), "last": stamp(t + 300)}}


def test_a_day_keeps_what_the_achievements_count_after_the_traces_rotate(tmp_path):
    day = TODAY - dt.timedelta(days=1)
    t = at(day, 10)
    data = counted(
        tmp_path,
        answered(t, CLOUD, usage={"in": 6000, "out": 4000}, fell_back_from=[LOCAL], session="s3"),  # rescued, free
        answered(t + 1, CLOUD, served_by="groq/llama-3.3-70b", hops=[{"model": "gemini/gemini-2.5-flash"}]),
        answered(t + 2, CLOUD, fell_back_from=[LOCAL], ended="cut"),  # cut: no rescue
        answered(t + 3, CLOUD, fell_back_from=[CLOUD]),  # the router kept a broken first answer: no rescue
        answered(t + 4, "ollama/qwen3:8b-cloud", usage={"in": 9, "out": 1}),  # not FreeLLMAPI: no free tokens
        answered(t + 5, LOCAL, session="s1"), answered(t + 6, LOCAL, session="s1"), answered(t + 7, LOCAL, session="s2"),
        answered(t + 8, LOCAL, session=""),
        {"time": t + 9, "model": "auto", "slot": None, "ended": "failed", "session": "s4", "fell_back_from": [LOCAL]})
    got = data["days"][day.isoformat()]
    assert (got["free_tokens"], got["rescued"]) == (10_000, 2)
    assert got["local_chats"] == {tallyfile.chat_key("s1"): 2, tallyfile.chat_key("s2"): 1}
    assert "s1" not in json.dumps(data), "a chat is kept as a hash"


def test_the_local_streak_runs_across_midnight_and_a_failure(tmp_path):
    day, next_day = TODAY - dt.timedelta(days=2), TODAY - dt.timedelta(days=1)
    data = counted(tmp_path, answered(at(day, 23, 58)), answered(at(day, 23, 59)),
                   answered(at(next_day, 0, 1)),
                   {"time": at(next_day, 0, 2), "model": "auto", "slot": None, "ended": "failed"},
                   answered(at(next_day, 0, 3)), answered(at(next_day, 0, 4), CLOUD), answered(at(next_day, 0, 5)))
    days = data["days"]
    assert (days[day.isoformat()]["local_streak"], days[next_day.isoformat()]["local_streak"]) == (2, 4)
    assert data["streak"] == 1  # the run that goes on


def test_it_keeps_400_days(tmp_path):
    days = counted(tmp_path, *(answered(at(TODAY - dt.timedelta(days=back))) for back in (400, 399, 0)))["days"]
    assert sorted(days) == [(TODAY - dt.timedelta(days=399)).isoformat(), TODAY.isoformat()]


@pytest.mark.parametrize("content", ["{not json", json.dumps({"v": 1, "profile": "/other", "streak": 0, "days": {}}),
                                     json.dumps({"v": 2, "profile": "/p", "days": {}}), "[]"],
                         ids=["broken", "foreign", "newer", "list"])
def test_a_file_it_cannot_count_on_is_moved_aside(tmp_path, content):
    path = tallyfile.path("/p", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(content)
    assert counted(tmp_path, answered(at(TODAY)))["days"][TODAY.isoformat()]["requests"] == 1
    (aside,) = path.parent.glob(path.name + ".broken-*")
    assert aside.read_text() == content


def test_the_tally_is_on_disk_before_it_replaces_the_old_one(tmp_path, monkeypatch):
    done = []
    fsync, replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (done.append("fsync"), fsync(fd)))
    monkeypatch.setattr(os, "replace", lambda *a: (done.append("replace"), replace(*a)))
    counted(tmp_path, answered(at(TODAY)), answered(at(TODAY)))
    assert done == ["fsync", "replace"]  # a crash leaves the old file or the new one whole, never an empty one
    tally._replace(tmp_path / "turn.json", "{}")  # a live turn file lives for minutes: it does not wait for the disk
    assert done[2:] == ["replace"]


def test_a_burst_of_counts_is_one_write(tmp_path, monkeypatch):
    writes, replace = [], tally._replace
    monkeypatch.setattr(tally, "_replace", lambda *a, **k: (replace(*a, **k), writes.append(a[0])))
    for minute in range(3):
        tally.count(tmp_path, "/p", answered(at(TODAY, 12, minute)))
    assert writes == []  # the requests did not wait for the disk
    tally.drain()
    assert writes == [tallyfile.path("/p", tmp_path)] and tally._pending == {}
    assert json.loads(writes[0].read_text())["days"][TODAY.isoformat()]["requests"] == 3


def test_the_writer_thread_writes_a_burst_after_the_delay(tmp_path, monkeypatch):
    writes, replace = [], tally._replace
    monkeypatch.setattr(tally, "_replace", lambda *a, **k: (replace(*a, **k), writes.append(a[0])))
    monkeypatch.setattr(tally, "_wake", WAKE)
    monkeypatch.setattr(tally, "_writer", None)
    monkeypatch.setattr(tally, "FLUSH_DELAY_S", 0.5)
    for minute in range(3):
        tally.count(tmp_path, "/p", answered(at(TODAY, 12, minute)))
    assert writes == [] and tally._writer.daemon  # a daemon: it never keeps Hermes from exiting
    deadline = time.monotonic() + 10
    while not writes and time.monotonic() < deadline:
        time.sleep(0.01)
    assert writes == [tallyfile.path("/p", tmp_path)]
    assert json.loads(writes[0].read_text())["days"][TODAY.isoformat()]["requests"] == 3


def test_a_forked_child_leaves_the_counts_waiting_to_its_parent(tmp_path, monkeypatch):
    for name in ("_lock", "_writing", "_wakeup", "_writer"):
        monkeypatch.setattr(tally, name, getattr(tally, name))  # _forked replaces them: put them back afterwards
    tally.count(tmp_path, "/p", answered(at(TODAY)))
    tally._forked()
    assert tally._pending == {} and tally._writer is None


def test_a_count_waits_while_the_file_is_busy(tmp_path, monkeypatch):
    path = tallyfile.path("/p", tmp_path)
    with monkeypatch.context() as busy:
        busy.setattr(tally, "_try_lock", lambda fd: False)  # another process holds the lock
        tally.count(tmp_path, "/p", answered(at(TODAY)))
        with pytest.raises(TimeoutError):
            tally.drain()
    assert not path.exists() and len(tally._pending[path][1]) == 1
    assert counted(tmp_path, answered(at(TODAY)))["days"][TODAY.isoformat()]["requests"] == 2
    assert tally._pending == {}


def test_the_counts_still_waiting_are_written_at_exit(tmp_path, monkeypatch):
    path = tallyfile.path("/p", tmp_path)
    with monkeypatch.context() as busy:
        busy.setattr(tally, "_try_lock", lambda fd: False)
        tally.count(tmp_path, "/p", answered(at(TODAY)))
    tally._at_exit()
    assert json.loads(path.read_text())["days"][TODAY.isoformat()]["requests"] == 1 and tally._pending == {}


def test_a_file_changed_by_another_process_is_read_again(tmp_path):
    counted(tmp_path, answered(at(TODAY)))
    path = tallyfile.path("/p", tmp_path)
    data = json.loads(path.read_text())
    data["days"][TODAY.isoformat()]["requests"] = 41  # the other process's counts
    path.write_text(json.dumps(data))
    assert counted(tmp_path, answered(at(TODAY)))["days"][TODAY.isoformat()]["requests"] == 42


def test_processes_that_count_at_once_lose_nothing(tmp_path):
    code = ("import sys, time\nfrom pathlib import Path\nfrom polytropos_router import tally\n"
            "for i in range(20):\n"
            "    tally.count(Path(sys.argv[1]), '/p', {'time': time.time(), 'model': 'auto', 'slot': 'ollama/m',"
            " 'local': True})\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(ROOT / sub) for sub in ("shared", "plugins"))}
    runs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], env=env) for _ in range(3)]
    assert [run.wait(timeout=120) for run in runs] == [0, 0, 0]
    days = json.loads(tallyfile.path("/p", tmp_path).read_text())["days"]
    assert sum(day["requests"] for day in days.values()) == 60
    assert list(tmp_path.joinpath("tally").glob(".*.tmp")) == []


def test_each_request_counts_once_in_the_tally_of_its_profile(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl", profile="/p")
    rc.chat.completions.create(model="auto", messages=turn("hoi"))
    rc.chat.completions.create(model="complex", messages=turn("hoi again"))
    tally.drain()
    (day,) = json.loads(tallyfile.path("/p", tmp_path).read_text())["days"].values()
    assert (day["requests"], day["local"], day["cloud"], day["models"]) == (2, 1, 1, {"auto": 1, "complex": 1})
    assert day["classifier"] == {"calls": 1, "skipped": 0, "failed": 0}
    assert day["tokens"]["local"] == day["tokens"]["cloud"] == {"in": 1, "out": 1, "est_in": 0, "unknown": 0}
    assert not tallyfile.path("/q", tmp_path).exists()


def test_no_tally_without_traces(local, cloud, tmp_path):
    rc = router(local, cloud, config(local, cloud, save_traces=False), trace_path=tmp_path / "traces.jsonl")
    rc.chat.completions.create(model="complex", messages=turn("hoi"))
    assert not (tmp_path / "tally").exists()


# --- what the dashboard reads

def write_tally(folder: Path, profile: str, days: dict, streak: int = 0, owner: str | None = None) -> None:
    path = tallyfile.path(profile, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "profile": owner or profile, "streak": streak, "days": days}))


def test_the_dashboard_reads_the_last_days_of_its_own_profile(tmp_path):
    today = dt.date(2026, 6, 30)
    write_tally(tmp_path, "/p", {
        "2026-06-30": {**tallyfile.new_day(), "requests": 3, "local": 2, "cloud": 1, "local_streak": 4,
                       "first": "2026-06-30T08:00:00+02:00", "last": "2026-06-30T21:00:00+02:00"},
        "2026-06-01": {"requests": 2, "local": 2, "local_streak": 2, "served_by": {LOCAL: 2},
                       "first": "2026-06-01T07:00:00+02:00", "last": "2026-06-01T07:05:00+02:00"},
        "2026-05-31": {"requests": 9},  # 31 days back
        "2026-07-01": {"requests": 1},  # after today
        "2026-06-15": "broken",
    }, streak=4)
    view = reader.tally("/p", 30, tmp_path, today)
    assert [d["day"] for d in view["days"]] == ["2026-06-01", "2026-06-30"]
    assert view["days"][0] == {"day": "2026-06-01", **tallyfile.new_day(), "requests": 2, "local": 2,
                               "local_streak": 2, "served_by": {LOCAL: 2}, "first": "2026-06-01T07:00:00+02:00",
                               "last": "2026-06-01T07:05:00+02:00"}
    totals = view["totals"]
    assert (totals["requests"], totals["local"], totals["cloud"], totals["local_streak"]) == (5, 4, 1, 4)
    assert (totals["first"], totals["last"]) == ("2026-06-01T07:00:00+02:00", "2026-06-30T21:00:00+02:00")
    assert totals["served_by"] == {LOCAL: 2}
    assert (view["profile"], view["streak"], view["since"], view["until"]) == ("/p", 4, "2026-06-01", "2026-06-30")


def test_a_tally_of_another_profile_reads_as_empty(tmp_path):
    write_tally(tmp_path, "/p", {TODAY.isoformat(): {"requests": 1}}, owner="/other")
    view = reader.tally("/p", 7, tmp_path)
    assert view["days"] == [] and view["totals"] == tallyfile.new_day() and view["streak"] == 0
    assert reader.tally("/nobody", 7, tmp_path)["days"] == []


def test_merge_skips_what_a_hand_edited_file_got_wrong():
    day = tallyfile.merge(tallyfile.new_day(), {"requests": -1, "local": True, "cloud": "2", "failed": 1.5,
                                                "first": "yesterday", "served_by": [1], "models": {"auto": 2}})
    assert day == {**tallyfile.new_day(), "models": {"auto": 2}}


# --- the models of each chat

def test_each_chat_shows_the_models_that_answered_it():
    cfg = RouterConfig({"ollama": Upstream("ollama", "http://x/v1", local=True),
                        "freellmapi": Upstream("freellmapi", "http://y/v1")}, {}, None)
    records = [
        {"time": 1, "session": "a", "slot": "ollama/qwen3:8b", "local": True},
        {"time": 2, "session": "a", "slot": CLOUD, "served_by": "groq/llama-3.3-70b", "local": False},
        {"time": 4, "session": "a", "slot": "ollama/qwen3:8b", "local": True},
        {"time": 5, "session": "a", "slot": None, "error": "UpstreamDown"},  # no model answered it
        {"time": 3, "session": "b", "slot": "ollama/qwen3:8b"},  # an older line without local: the settings tell
        {"time": 3, "session": "b", "slot": "ollama/gpt-oss:120b-cloud"},
        {"time": 6, "session": "c", "slot": None},
        {"time": 7, "session": "z", "slot": "ollama/qwen3:8b", "local": True},  # not asked for
    ]
    assert live_reader.session_models(records, ["a", "b", "c"], cfg) == {"sessions": {
        "a": {"models": [{"model": "ollama/qwen3:8b", "local": True, "requests": 2},
                         {"model": "groq/llama-3.3-70b", "local": False, "requests": 1}],
              "last": "ollama/qwen3:8b", "local_share": 0.667},
        "b": {"models": [{"model": "ollama/gpt-oss:120b-cloud", "local": False, "requests": 1},
                         {"model": "ollama/qwen3:8b", "local": True, "requests": 1}],
              "last": "ollama/gpt-oss:120b-cloud", "local_share": 0.5}}}


def test_session_ids_are_trimmed_and_kept_once():
    assert live_reader.session_ids(" a , b,a,20260101_120000_abc12f ") == ["a", "b", "20260101_120000_abc12f"]


@pytest.mark.parametrize("text", ["", " , ", ",".join(f"s{i}" for i in range(101)), "a,b c", "a/b", "x" * 129])
def test_bad_session_ids_are_refused(text):
    with pytest.raises(ValueError, match="^ids: "):
        live_reader.session_ids(text)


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
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_tally_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = fastapi.FastAPI()
    app.include_router(module.router, prefix="/api/plugins/polytropos")
    return TestClient(app), home


def test_the_tally_route_serves_this_profile(api):
    client, home = api
    write_tally(paths.state_dir(), str(home), {TODAY.isoformat(): {"requests": 2, "local": 2}}, streak=2)
    write_tally(paths.state_dir(), "/someone/else", {TODAY.isoformat(): {"requests": 9}})
    body = client.get("/api/plugins/polytropos/tally?days=400").json()
    assert body["profile"] == str(home) and body["totals"]["requests"] == 2 and body["streak"] == 2
    assert client.get("/api/plugins/polytropos/tally").json()["since"] == \
        (TODAY - dt.timedelta(days=29)).isoformat()  # 30 days by default
    for days in ("0", "401", "x"):
        assert client.get(f"/api/plugins/polytropos/tally?days={days}").status_code == 422


def test_the_session_models_route_serves_this_profile(api):
    client, home = api
    traces = paths.state_dir() / "router-traces.jsonl"
    traces.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"time": 1, "profile": str(home), "session": "s1", "slot": LOCAL, "local": True},
             {"time": 2, "profile": "/someone/else", "session": "s1", "slot": CLOUD, "local": False}]
    traces.write_text("".join(json.dumps(line) + "\n" for line in lines))
    body = client.get("/api/plugins/polytropos/sessions/models?ids=s1,s2").json()
    assert body == {"sessions": {"s1": {"models": [{"model": LOCAL, "local": True, "requests": 1}], "last": LOCAL,
                                        "local_share": 1.0}}}
    for ids in ("", "a/b", ",".join(f"s{i}" for i in range(101))):
        answer = client.get("/api/plugins/polytropos/sessions/models", params={"ids": ids})
        assert answer.status_code == 400 and answer.json()["detail"].startswith("ids: ")
