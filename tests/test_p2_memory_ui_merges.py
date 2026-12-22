"""P2-memory-ui: the copies Holographic merged into its facts (GET /memory/merges), for the graph's merged lines. They
come from the store's cached export, the store named or else the first, with each text cut as a fact node's is."""

import copy

from polytropos import memory_answers, recall
from test_memory_graph import SNAP, home_with_store
from test_memory_view import client_for, holo


def test_the_merged_copies_come_from_the_export_of_the_store_named(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    holo(monkeypatch, recall)
    want = {"store": "memory_store.db", "merges": [{"from": 9, "into": 1, "d": "2026-11-30", "text": None, "cut": False}],
            "problem": None}
    assert memory_answers.merges(home, config, "memory_store.db") == want
    assert memory_answers.merges(home, config, "gone.db") == want  # a store no longer listed: the first, as the graph


def test_a_copy_keeps_only_what_the_page_can_use(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    snap = copy.deepcopy(SNAP)
    snap["MERGES"] = [{"from": 9, "into": 1, "d": "2026-11-30", "text": "Project Lisbon starts in May. " * 20},
                      {"from": True, "into": 1}, {"from": "8", "into": 1}, "odd", {"from": 6},
                      {"from": 7, "into": 2, "d": 5, "text": None, "prop": "extra"}]
    holo(monkeypatch, recall, snap)
    found = memory_answers.merges(home, config)["merges"]
    assert [(m["from"], m["into"], m["d"], m["cut"]) for m in found] == [(9, 1, "2026-11-30", True), (7, 2, None, False)]
    assert found[0]["text"].endswith("…") and len(found[0]["text"]) < 200
    assert found[1] == {"from": 7, "into": 2, "d": None, "text": None, "cut": False}  # a screened text stays hidden


def test_no_store_or_a_store_holographic_cannot_read_lists_none(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    holo(monkeypatch, recall)

    def busy(*args, **kw):
        raise recall.Unavailable("The memory store is busy. Try again in a moment.")
    monkeypatch.setattr(recall, "export", busy)
    assert memory_answers.merges(home, config, "memory_store.db") == {
        "store": "memory_store.db", "merges": [], "problem": "The memory store is busy. Try again in a moment."}
    (home / "memory_store.db").unlink()
    assert memory_answers.merges(home, config) == {"store": None, "merges": [], "problem": None}


def test_the_merges_route_answers_with_the_copies_and_checks_the_store(tmp_home, monkeypatch):
    home, _ = home_with_store(tmp_home)
    api, client = client_for(home, monkeypatch, "polytropos_plugin_api_p2_memory_ui_merges_test")
    holo(monkeypatch, api.recall)
    url = "/api/plugins/polytropos/memory/merges"
    answer = client.get(url, params={"store": "memory_store.db"})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.json()["merges"] == [{"from": 9, "into": 1, "d": "2026-11-30", "text": None, "cut": False}]
    assert client.get(url).json()["store"] == "memory_store.db"
    assert client.get(url, params={"store": "x" * 501}).status_code == 422
