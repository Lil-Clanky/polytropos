"""The titles of Hermes's chats for the live views: live_ui.titles and GET /sessions/titles (docs/dev/live-ui.md)."""

import sqlite3
import sys
from pathlib import Path

import pytest

from polytropos import live_ui

ROOT = Path(__file__).resolve().parent.parent


def store(home: Path, rows) -> Path:
    """A session store shaped like Hermes's: more columns than the reader needs."""
    home.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(home / "state.db")
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT, started_at REAL)")
    con.executemany("INSERT INTO sessions VALUES (?, 'cli', ?, 0)", rows)
    con.commit()
    con.close()
    return home


def test_titles_of_the_asked_chats_only(tmp_path):
    home = store(tmp_path / "h", [("a1", "Fix the  build\n now"), ("b2", "Other chat"), ("c3", None), ("d4", "   ")])
    assert live_ui.titles(home, ["a1", "c3", "d4", "zz"]) == {"titles": {"a1": "Fix the build now"}}


def test_a_long_title_is_cut(tmp_path):
    home = store(tmp_path / "h", [("a1", "word " * 100)])
    title = live_ui.titles(home, ["a1"])["titles"]["a1"]
    assert len(title) == live_ui.MAX_TITLE and title.endswith("…")


def test_a_missing_broken_or_strange_store_gives_no_titles(tmp_path):
    assert live_ui.titles(tmp_path / "none", ["a1"]) == {"titles": {}}
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "state.db").write_bytes(b"not a database at all" * 50)
    assert live_ui.titles(broken, ["a1"]) == {"titles": {}}
    other = tmp_path / "other"
    other.mkdir()
    con = sqlite3.connect(other / "state.db")
    con.execute("CREATE TABLE things (id TEXT)")
    con.commit()
    con.close()
    assert live_ui.titles(other, ["a1"]) == {"titles": {}}
    assert live_ui.titles(store(tmp_path / "h", [("a1", "x")]), []) == {"titles": {}}


def test_the_store_is_only_read(tmp_path):
    home = store(tmp_path / "h", [("a1", "Title")])
    before = (home / "state.db").read_bytes()
    live_ui.titles(home, ["a1"])
    assert (home / "state.db").read_bytes() == before
    assert sorted(p.name for p in home.iterdir()) == ["state.db"]


def test_a_store_in_wal_mode_as_hermes_keeps_it(tmp_path):
    home = tmp_path / "h"
    home.mkdir()
    writer = sqlite3.connect(home / "state.db")
    assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    writer.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT NOT NULL, title TEXT, started_at REAL)")
    writer.execute("INSERT INTO sessions VALUES ('a1', 'cli', 'In the log', 0)")
    writer.commit()
    # Hermes runs: the newest title is still in the WAL, not yet in the store's file
    assert live_ui.titles(home, ["a1"]) == {"titles": {"a1": "In the log"}}
    writer.close()
    # Hermes stopped and SQLite took the WAL away: still readable
    assert live_ui.titles(home, ["a1"]) == {"titles": {"a1": "In the log"}}


@pytest.fixture
def client(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    store(home, [("20261202_101500_ab12", "Plan the trip"), ("other", "Elsewhere")])
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    import importlib.util
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_live_ui_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    return TestClient(app)


def test_the_route_serves_the_profiles_titles(client):
    got = client.get("/api/plugins/polytropos/sessions/titles", params={"ids": " 20261202_101500_ab12 ,nope,20261202_101500_ab12"})
    assert got.status_code == 200 and got.json() == {"titles": {"20261202_101500_ab12": "Plan the trip"}}
    assert got.headers["cache-control"] == "no-store"  # chat titles stay out of the browser's cache


@pytest.mark.parametrize("ids", ["", " , ", "a b", "a;DROP TABLE sessions", "x" * 129, ",".join(f"s{i}" for i in range(101))])
def test_the_route_refuses_bad_ids(client, ids):
    got = client.get("/api/plugins/polytropos/sessions/titles", params={"ids": ids})
    assert got.status_code == 400 and set(got.json()) == {"error"} and got.json()["error"].startswith("ids: ")
