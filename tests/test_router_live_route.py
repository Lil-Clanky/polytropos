"""The dashboard's view of the router's live turns: GET /api/plugins/polytropos/live (docs/dev/live.md)."""

import json
import sys
import time
from pathlib import Path

import pytest

from polytropos import live as reader
from polytropos_router import live
from polytropos_router._shared import livefiles
from test_router_client import CLS, SIMPLE, cloud, fresh_state, local, router, turn  # noqa: F401
from test_router_live import fresh_live, kinds  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def test_each_profile_reads_only_its_own_turns(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE, SIMPLE)
    for profile in ("/home/a/.hermes", "/home/b/.hermes"):
        router(local, cloud, trace_path=tmp_path / "t.jsonl", profile=profile).chat.completions.create(
            model="auto", messages=turn(f"hoi {profile}"))
    folder = tmp_path / "live"
    assert sorted(p.name.split("-")[0] for p in folder.glob("*.json")) == sorted(
        livefiles.prefix(p) for p in ("/home/a/.hermes", "/home/b/.hermes"))
    forged = folder / livefiles.name("/home/a/.hermes", "s", "x")  # a's name, b's turn
    forged.write_text(json.dumps({"profile": "/home/b/.hermes", "updated": time.time(), "running": True}))
    view = reader.turns("/home/a/.hermes", folder)
    assert [t["profile"] for t in view["turns"]] == ["/home/a/.hermes"] and view["now"] > 0


def test_live_lists_running_turns_first_then_the_newest(tmp_path):
    now = time.time()
    for key, started, running in (("old", now - 60, False), ("new", now - 5, False), ("busy", now - 100, True),
                                  ("gone", now - 900, False)):
        live._replace(tmp_path / livefiles.name("/p", "s", key), json.dumps(
            {"turn": key, "profile": "/p", "started": started, "updated": started + 1, "running": running}))
    assert [t["turn"] for t in reader.turns("/p", tmp_path, now)["turns"]] == ["busy", "new", "old"]
    assert reader.turns("/p", tmp_path / "nothing", now) == {"turns": [], "now": now}


def test_the_live_route_serves_this_profile(tmp_home, monkeypatch, local, cloud):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    import importlib.util
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_live_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    cloud.script(CLS, SIMPLE, SIMPLE)
    router(local, cloud, profile=str(home)).chat.completions.create(model="auto", messages=turn("mine"))
    router(local, cloud, profile="/someone/else").chat.completions.create(model="auto", messages=turn("theirs"))
    body = TestClient(app).get("/api/plugins/polytropos/live").json()
    assert [t["profile"] for t in body["turns"]] == [str(home)] and body["now"] > 0
    assert kinds(body["turns"][0])[-1] == "done"
