"""P2-memory-ui: the Memory view's answers to Holographic's questions. A fact that no longer holds ends through
Holographic's own end_fact; a merge question is checked against a fresh export before merge_facts runs; and the two
routes check what they are sent and answer in JSON a person can act on."""

import copy

import pytest

from polytropos import memory_answers, recall
from test_memory_graph import SNAP, home_with_store
from test_memory_view import client_for, holo


def answering(monkeypatch, module=recall, snap=SNAP):
    """holo()'s Holographic, with the two calls the answers use."""
    state = holo(monkeypatch, module, snap)
    store = module.holographic("store").MemoryStore

    def end_fact(self, fact_id, *, valid_to=None):
        if fact_id == 5:
            raise ValueError("fact #5 already ended (2026-12-01)")
        if fact_id not in (2, 3, 4):
            raise state.NotFound(f"fact_id {fact_id} not found")
        state.done.append(("end", fact_id, valid_to))
        return {"fact_id": fact_id, "status": "ended", "valid_to": "2026-12-02", "exact": False}

    def merge_facts(self, keep, from_ids, *, tags=None, expect=None, session_only=None):
        state.done.append(("merge", keep, list(from_ids), tags, expect))
        return {"merged": list(from_ids), "into": keep, "already": [], "counts_added": {}}

    monkeypatch.setattr(store, "end_fact", end_fact, raising=False)
    monkeypatch.setattr(store, "merge_facts", merge_facts, raising=False)
    return state


def test_a_fact_that_no_longer_holds_ends_and_its_store_is_read_again(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    state = answering(monkeypatch)
    recall.export(home, config, home / "memory_store.db")
    assert memory_answers.end(home, config, "memory_store.db", 3) == {"status": "ended", "to": "2026-12-02"}
    assert ("end", 3, None) in state.done and state.done[-1] == ("close",)
    recall.export(home, config, home / "memory_store.db")
    assert len(state.exports) == 2  # the export cached before the change is not served after it
    with pytest.raises(LookupError, match="no such current fact"):
        memory_answers.end(home, config, "memory_store.db", 404)
    with pytest.raises(ValueError, match="already ended"):
        memory_answers.end(home, config, "memory_store.db", 5)
    with pytest.raises(LookupError, match="no such store"):
        memory_answers.end(home, config, "other.db", 3)


def test_a_merge_runs_only_for_the_question_holographic_asks_now(tmp_path, monkeypatch):
    home, config = home_with_store(tmp_path)
    state = answering(monkeypatch)
    assert memory_answers.merge(home, config, "memory_store.db", "D-1", 2, 4) == {"into": 2, "merged": [4]}
    assert ("merge", 2, [4], None, None) in state.done  # keep's own keywords; no union the screen has not seen
    for question, keep, copy_id in (("D-2", 2, 4), ("D-1", 4, 2), ("D-1", 2, 3)):
        with pytest.raises(LookupError, match="no longer asks"):
            memory_answers.merge(home, config, "memory_store.db", question, keep, copy_id)
    changed = copy.deepcopy(SNAP)
    changed["PENDING"][1]["current"] = False  # a side changed since the night asked
    tmp = tmp_path / "second"
    tmp.mkdir()
    home2, config2 = home_with_store(tmp)
    answering(monkeypatch, snap=changed)
    with pytest.raises(ValueError, match="changed since Holographic asked"):
        memory_answers.merge(home2, config2, "memory_store.db", "D-1", 2, 4)


def test_the_answer_routes_check_what_they_are_sent(tmp_home, monkeypatch):
    home, _ = home_with_store(tmp_home)
    api, client = client_for(home, monkeypatch, "polytropos_plugin_api_p2_memory_ui_test")
    url = "/api/plugins/polytropos/memory"
    state = answering(monkeypatch, api.recall)
    for body in ({"store": "memory_store.db", "id": "3"}, {"store": "memory_store.db", "id": True}, {"store": 3, "id": 3},
                 {"id": 3}):
        assert client.post(f"{url}/end", json=body).status_code == 400
    api.board.cached(("status", str(home)), lambda: "old", ttl=3600)
    assert client.post(f"{url}/end", json={"store": "memory_store.db", "id": 3}).json() == {"status": "ended",
                                                                                          "to": "2026-12-02"}
    assert api.board.cached(("status", str(home)), lambda: "new", ttl=3600) == "new"  # the fact count changed
    missing = client.post(f"{url}/end", json={"store": "memory_store.db", "id": 404})
    assert missing.status_code == 404 and "no such current fact" in missing.json()["detail"]
    assert client.post(f"{url}/end", json={"store": "memory_store.db", "id": 5}).status_code == 409
    assert client.post(f"{url}/end", json={"store": "gone.db", "id": 3}).status_code == 404
    good = {"store": "memory_store.db", "question": "D-1", "keep": 2, "copy": 4}
    for bad in ({"question": "C1"}, {"question": "D-1; drop"}, {"question": 1}, {"keep": 4}, {"copy": "4"},
                {"keep": True}, {"store": None}):
        assert client.post(f"{url}/merge", json={**good, **bad}).status_code == 400
    assert client.post(f"{url}/merge", json=good).json() == {"into": 2, "merged": [4]}
    assert ("merge", 2, [4], None, None) in state.done
    assert client.post(f"{url}/merge", json={**good, "question": "D-7"}).status_code == 404


def test_an_answer_that_fails_another_way_answers_with_the_kind_of_error_only(tmp_home, monkeypatch):
    home, _ = home_with_store(tmp_home)
    api, client = client_for(home, monkeypatch, "polytropos_plugin_api_p2_memory_ui_errors_test")
    url = "/api/plugins/polytropos/memory"

    def fail(*args, **kw):
        raise TypeError("C:/Users/me/memory_store.db is odd")
    monkeypatch.setattr(api.memory_answers, "end", fail)
    monkeypatch.setattr(api.memory_answers, "merge", fail)
    for name, body in (("end", {"store": "memory_store.db", "id": 3}),
                       ("merge", {"store": "memory_store.db", "question": "D-1", "keep": 2, "copy": 4})):
        answer = client.post(f"{url}/{name}", json=body)
        assert answer.status_code == 500 and "TypeError" in answer.json()["detail"] and "C:/Users" not in answer.text
