"""The memory graph: Holographic's entities and facts as nodes and edges, the notes folder beside them, and the route."""

import copy
import importlib.util
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from polytropos import memgraph, notes, recall

ROOT = Path(__file__).resolve().parent.parent


def fact(fid, text, ents, status="current", **more):
    return {"id": fid, "text": text, "ents": ents, "status": status, "cat": "general", "origin": "said",
            "trust": 0.5, "trust_level": "normal", "rec": "2026-11-30", "first": "2026-11-30", "recalls": 0,
            "weak": [], "mergedFrom": [], **more}


SNAP = {
    "schema_version": 1,
    "SNAP": {"made": "2026-12-02T10:00:00+01:00", "counts": {"current": 4, "ended": 1},
             "limits": {"facts": {"max": 10000, "total": 5, "shown": 5}}},
    "ENT": [{"id": 1, "name": "Project Lisbon", "type": "topic", "aliases": ["Lisboa trip"], "text_aliases": [],
             "standing": "established", "stale": False, "facts": 4},
            {"id": 2, "name": "Ana", "type": "person", "aliases": [], "text_aliases": [], "standing": "provisional",
             "stale": True, "facts": 3},
            {"id": 3, "name": "Budget", "type": None, "aliases": [], "text_aliases": [], "standing": "established",
             "stale": False, "facts": 1}],
    "FACTS": [fact(1, "Project Lisbon starts in May", [1], mergedFrom=[9]),
              fact(2, "Ana leads Project Lisbon", [1, 2], weak=["low_trust"]),
              fact(3, "Ana does not lead Project Lisbon", [1, 2]),
              fact(4, "Ana leads project Lisbon", [2, 1], dup_of=2, weak=["near_duplicate"]),
              fact(5, "The budget was 10k", [3], status="ended")],
    "CONFLICTS": [{"id": "C1", "a": 2, "b": 3, "score": 0.91, "shared": [1, 2], "since": "2026-11-30",
                   "differ": {"a": [], "b": ["not"], "negation": True}, "relies": {"on": 2, "why": "weight"}}],
    "PENDING": [{"kind": "conflict", "id": "C1", "a": 2, "b": 3, "status": "open"},
                {"kind": "merge", "id": "D-1", "keep": 2, "copy": 4, "current": True, "status": "open"},
                {"kind": "queue", "id": "Q", "records": 1, "writes": 2, "status": "open"}],
    "MERGES": [{"from": 9, "into": 1, "d": "2026-11-30"}],
    "HIDDEN": [{"id": 7, "why": "credential"}, {"id": 8, "why": "credential"}, {"id": 6, "why": "instruction"}],
    "TOMBS": [], "FEED": [{"d": "2026-12-01", "k": "new", "f": 4}, {"d": "2026-12-01", "k": "del", "id": 11}]}


def by_id(items):
    return {item["id"]: item for item in items}


def test_the_graph_holds_entities_facts_and_every_kind_of_edge():
    graph = memgraph.build(SNAP, limit=300)
    nodes = by_id(graph["nodes"])
    assert [n["id"] for n in graph["nodes"]] == ["e:1", "e:2", "e:3", "f:4", "f:3", "f:2", "f:1", "f:5"]
    assert nodes["e:1"] == {"id": "e:1", "kind": "entity", "entity": 1, "name": "Project Lisbon", "type": "topic",
                            "standing": "established", "stale": False, "aliases": ["Lisboa trip"], "facts": 4,
                            "degree": 1, "hub": False}
    assert nodes["f:2"]["questions"] == ["C1", "D-1"] and nodes["f:2"]["weak"] == ["low_trust"]
    assert nodes["f:1"]["merged"] == 1 and nodes["f:5"]["status"] == "ended" and nodes["f:4"]["dup_of"] == 2
    edges = {(e["source"], e["target"], e["kind"]): e for e in graph["edges"]}
    assert edges[("e:1", "e:2", "co")]["weight"] == 3  # three current facts name both; the ended one counts not
    assert ("f:5", "e:3", "about") in edges and ("e:1", "e:3", "co") not in edges
    assert edges[("f:2", "f:3", "contradicts")] == {"source": "f:2", "target": "f:3", "kind": "contradicts",
                                                    "id": "C1", "score": 0.91, "relies": "f:2", "why": "weight"}
    assert ("f:4", "f:2", "duplicate") in edges
    assert edges[("f:4", "f:2", "merge_question")]["id"] == "D-1"
    assert graph["hidden"] == 3 and graph["hidden_why"] == {"credential": 2, "instruction": 1}
    assert graph["limits"]["entities"] == {"shown": 3, "total": 3}
    assert graph["limits"]["facts"] == {"shown": 5, "exported": 5, "total": 5}
    assert not any(n["id"] in ("f:6", "f:7", "f:8") for n in graph["nodes"])  # hidden facts are only counted
    assert len(edges) == len(graph["edges"])  # source, target and kind name one edge


def test_a_limit_keeps_the_facts_with_questions_and_their_entities():
    graph = memgraph.build(SNAP, limit=1)
    assert [n["id"] for n in graph["nodes"]] == ["e:1", "f:4"]
    assert graph["edges"] == [{"source": "f:4", "target": "e:1", "kind": "about"}]
    assert graph["limits"]["entities"] == {"shown": 1, "total": 3}
    assert graph["limits"]["facts"] == {"shown": 1, "exported": 5, "total": 5}


@pytest.mark.parametrize("partners, hub", [(40, False), (41, True)])
def test_an_entity_with_more_than_forty_partners_is_a_hub(partners, hub):
    snap = {"ENT": [{"id": i, "name": f"n{i}", "facts": 1} for i in range(partners + 1)],
            "FACTS": [fact(1, "everyone", list(range(partners + 1)))]}
    node = memgraph.build(snap, limit=300)["nodes"][0]
    assert node["degree"] == partners and node["hub"] is hub


def test_a_long_fact_is_cut_at_a_word():
    text, cut = memgraph.brief("word " * 50)
    assert cut and text.endswith("word…") and len(text) <= memgraph.TEXT
    assert memgraph.brief("short\n text") == ("short text", False)


def test_entities_bridge_to_notes_by_name_and_alias(tmp_path):
    root = tmp_path / "vault"
    root.mkdir()
    (root / "project-lisbon.md").write_text("[[Budget]]", encoding="utf-8")
    (root / "people.md").write_text("---\naliases: [Ana]\n---\n", encoding="utf-8")
    (root / "Budget.md").write_text("", encoding="utf-8")
    (root / "other.md").write_text("", encoding="utf-8")
    graph = memgraph.build(SNAP, limit=300, scan=notes.read(tmp_path / "home", root))
    bridges = sorted((e["source"], e["target"], e["by"]) for e in graph["edges"] if e["kind"] == "bridge")
    assert bridges == [("e:1", "n:project-lisbon.md", "name"), ("e:2", "n:people.md", "alias"),
                       ("e:3", "n:Budget.md", "name")]
    small = memgraph.build(SNAP, limit=3, scan=notes.read(tmp_path / "home", root))
    assert sorted(n["id"] for n in small["nodes"] if n["kind"] == "note") == [
        "n:Budget.md", "n:people.md", "n:project-lisbon.md"]  # the bridged notes first, other.md left out
    assert small["limits"]["notes"] == {"shown": 3, "total": 4, "truncated": False}


def home_with_store(tmp_path, holographic="0.33.4", **settings):
    home = tmp_path / "home"
    (home / "plugins" / "holographic").mkdir(parents=True)
    (home / "plugins" / "holographic" / "plugin.yaml").write_text(f"name: holographic\nversion: {holographic}\n")
    (home / "memory_store.db").write_bytes(b"one")
    config = {"memory": {"provider": "holographic"}, "plugins": {"entries": {"polytropos": {"settings": settings}}}}
    (home / "config.yaml").write_text(yaml.safe_dump(config))
    return home, config


def counting(monkeypatch, module, snap=SNAP):
    calls = []

    def export_map(store_path, **kw):
        calls.append(kw)
        return copy.deepcopy(snap)
    monkeypatch.setattr(module, "holographic", lambda sub: SimpleNamespace(export_map=export_map))
    return calls


def test_one_export_serves_the_graph_until_the_store_changes(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    calls = counting(monkeypatch, recall)
    first = recall.graph(home, config)
    assert first["store"] == "memory_store.db" and first["problem"] is None and len(first["nodes"]) == 8
    recall.graph(home, config, limit=2)
    recall.view(home, config, query="ana")
    assert len(calls) == 1  # the graph, another limit and a search read one export
    assert calls[0]["max_facts"] == recall.EXPORT_FACTS and calls[0]["max_entities"] is None
    (home / "memory_store.db-wal").write_bytes(b"a write")
    recall.graph(home, config)
    assert len(calls) == 2
    (home / "cache").mkdir()
    (home / "cache" / "dream-proposals.json").write_text("{}")  # the night asked a question
    recall.view(home, config)
    assert len(calls) == 3


def test_an_export_made_during_a_write_of_the_tab_is_not_served_after_it(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    calls = counting(monkeypatch, recall)
    made = recall._export

    def during(*args):
        data = made(*args)
        recall.drop(home / "memory_store.db")  # a forget lands while this export runs; the file times stay the same
        return data
    monkeypatch.setattr(recall, "_export", during)
    recall.view(home, config)
    monkeypatch.setattr(recall, "_export", made)
    recall.view(home, config)
    assert len(calls) == 2  # the export from before the write is made again, not served


def test_the_hub_mark_counts_the_edges_holographics_recall_counts(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    (home / "memory_store.db").unlink()
    with closing(sqlite3.connect(home / "memory_store.db")) as db:  # its graph table: edges of every fact it holds
        db.execute("CREATE TABLE entity_relations (src_entity_id INTEGER, dst_entity_id INTEGER, relation TEXT)")
        db.executemany("INSERT INTO entity_relations VALUES (?, ?, 'co_occurs')", [(1, n) for n in range(2, 44)])
        db.commit()
    counting(monkeypatch, recall)
    nodes = by_id(recall.graph(home, config)["nodes"])
    assert nodes["e:1"]["degree"] == 42 and nodes["e:1"]["hub"]  # one partner in the export, 42 edges to recall
    assert nodes["e:2"]["degree"] == 1 and not nodes["e:2"]["hub"]


def test_the_graph_route_serves_the_profiles_memory_and_notes(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    vault = tmp_home / "vault"
    vault.mkdir()
    (vault / "Ana.md").write_text("#person", encoding="utf-8")
    home, _ = home_with_store(tmp_home, vault=str(vault))
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_graph_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    client = TestClient(app)
    counting(monkeypatch, api.recall)
    answer = client.get("/api/plugins/polytropos/memory/graph?limit=50")
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    graph = answer.json()
    assert {"e:2", "f:2", "n:Ana.md", "t:person"} <= {n["id"] for n in graph["nodes"]}
    assert {"source": "e:2", "target": "n:Ana.md", "kind": "bridge", "by": "name"} in graph["edges"]
    assert str(vault) not in json.dumps(graph)  # notes are named by their path in the folder only
    assert client.get("/api/plugins/polytropos/memory/graph?notes=false").json()["notes"] is None
    assert client.get("/api/plugins/polytropos/memory/graph?limit=0").status_code == 422
    assert client.get("/api/plugins/polytropos/memory/note?path=Ana.md").json() == {"path": "Ana.md",
                                                                                    "text": "#person"}
    assert client.get("/api/plugins/polytropos/memory/note?path=../x.md").status_code == 409
    assert client.get("/api/plugins/polytropos/memory/note?path=Bob.md").status_code == 404

    def missing(sub):
        raise ImportError(sub)
    monkeypatch.setattr(api.recall, "holographic", missing)
    (home / "plugins" / "holographic" / "plugin.yaml").unlink()
    (home / "memory_store.db").write_bytes(b"changed")  # a new stamp: the next request exports again
    graph = client.get("/api/plugins/polytropos/memory/graph").json()
    assert graph["problem"] == recall.NOT_INSTALLED and [n["kind"] for n in graph["nodes"]] == ["note", "tag"]
