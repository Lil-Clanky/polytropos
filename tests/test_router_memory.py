"""Stored memories stay out of requests to cloud models, recall gives way before a local model does, and the trace
says what happened."""

import json
import time
from dataclasses import replace
from unittest.mock import ANY

import pytest

from polytropos_router import client as client_mod
from polytropos_router import memory, trace
from polytropos_router._shared.bridge import TurnInfo, remember_turn
from polytropos_router.client import UpstreamDown
from polytropos_router.config import Slot, Upstream
from test_router_client import (CLS, MODEL, ROUTED, SIMPLE, SYS, closed_url, cloud, config, down,  # noqa: F401
                                fresh_state, hooks, local, router, steps_of, turn)

COMPLEX = {"content": "complex"}
NOTE = "[System note: The following is recalled memory context, NOT new user input.]"
BLOCK = f"\n\n<memory-context>\n{NOTE}\n\n## Holographic Memory\n- #1 [0.5] lives in Utrecht\n</memory-context>"
SEARCH = {"id": "m1", "type": "function", "function": {"name": "fact_store", "arguments": '{"query": "Utrecht"}'}}
VAULT = {"id": "v1", "type": "function", "function": {"name": "vault_search", "arguments": '{"query": "notes"}'}}
FILE = {"id": "f1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a"}'}}


def history():
    return [SYS, {"role": "user", "content": "where do I live?" + BLOCK},
            {"role": "assistant", "content": None, "tool_calls": [SEARCH, VAULT, FILE]},
            {"role": "tool", "tool_call_id": "m1", "content": "lives in Utrecht"},
            {"role": "tool", "tool_call_id": "v1", "content": "note: Utrecht flat"},
            {"role": "tool", "tool_call_id": "f1", "content": "file text"},
            {"role": "assistant", "content": "Found it."},  # the conversation itself goes where the turn goes
            {"role": "user", "content": [{"type": "text", "text": "and now?"}, {"type": "text", "text": BLOCK}]}]


def requests(fake, model):
    return [r for r in fake.requests if r["_path"].endswith("/chat/completions") and r["model"] == model]


# --- the filter itself

def test_recall_blocks_go_from_every_user_message_and_tool_results_are_withheld():
    messages = history()
    out = memory.without_memory(messages)
    assert "Utrecht" not in json.dumps(out) and "memory-context" not in json.dumps(out)
    assert out[1]["content"] == "where do I live?" and out[7]["content"] == [{"type": "text", "text": "and now?"}]
    assert [m["content"] for m in out[3:6]] == [memory.WITHHELD, memory.WITHHELD, "file text"]
    assert [c["function"]["arguments"] for c in out[2]["tool_calls"]] == [memory.WITHHELD_ARGS] * 2 + ['{"path": "a"}']
    assert messages == history()  # Hermes's own list stays as it was
    plain = turn("hoi")
    assert memory.without_memory(plain) is plain  # nothing to take out: the same list


def test_only_hermess_own_block_counts_and_a_cut_one_runs_to_the_end():
    assert memory.without_recall(f"hi\n\n<memory-context>\n{NOTE}\nsecret") == "hi"  # cut off by a compression
    assert memory.without_recall("hi" + BLOCK + "\n\n<skill-hint>x</skill-hint>") == "hi\n\n<skill-hint>x</skill-hint>"
    assert memory.without_recall(f"hi < Memory-Context >\n{NOTE} x</memory-context >") == "hi "
    typed = "Why does Hermes put a <memory-context> tag in my prompt? Here is my code:\nprint(1)"
    assert memory.without_recall(typed) == typed  # a tag you type stays, with everything after it
    assert memory.without_recall(typed + BLOCK) == typed
    sneaky = f"\n\n<memory-context>\n{NOTE}\n- a fact with < /memory-context> in it\n- lives in Utrecht\n</memory-context>"
    assert memory.without_recall("hi" + sneaky) == "hi"  # only Hermes's own end tag ends the block


def test_what_a_provider_adds_before_a_compression_goes_too():
    text = "Summarize this.\n\n<memory-provider-context>\n{\"facts\": [\"lives in Utrecht\"]}\n</memory-provider-context>"
    assert memory.without_recall(text) == "Summarize this."
    out = memory.without_memory([{"role": "user", "content": text}])
    assert "Utrecht" not in json.dumps(out)


def test_a_message_that_held_only_memory_does_not_go_out_empty():
    out = memory.without_memory([{"role": "user", "content": BLOCK.strip()},
                                 {"role": "user", "content": [{"type": "text", "text": BLOCK}]}])
    assert out[0]["content"] == memory.EMPTY and out[1]["content"] == [{"type": "text", "text": memory.EMPTY}]


def test_a_tool_result_counts_by_the_call_right_before_it():
    reused = {"id": "call_0", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a"}'}}
    later = {"id": "call_0", "type": "function", "function": {"name": "fact_store", "arguments": '{"q": "x"}'}}
    out = memory.without_memory([
        {"role": "assistant", "content": None, "tool_calls": [reused]}, {"role": "tool", "tool_call_id": "call_0",
                                                                         "content": "file text"},
        {"role": "assistant", "content": None, "tool_calls": [later]}, {"role": "tool", "tool_call_id": "call_0",
                                                                        "content": "lives in Utrecht"}])
    assert out[1]["content"] == "file text" and out[3]["content"] == memory.WITHHELD


def test_a_tool_call_object_of_any_kind_loses_its_arguments():
    from types import SimpleNamespace as NS
    call = NS(id="m1", type="function", function=NS(name="fact_store", arguments='{"content": "lives in Utrecht"}'))
    out = memory.without_memory([{"role": "assistant", "content": None, "tool_calls": [call]}])
    assert out[0]["tool_calls"] == [{"id": "m1", "type": "function",
                                     "function": {"name": "fact_store", "arguments": memory.WITHHELD_ARGS}}]


@pytest.mark.parametrize("arguments", [
    '{"calls": [{"name": "notes_search", "arguments": {"query": "flat"}}]}',
    '{"calls": "[{\\"name\\": \\"notes_read\\", \\"arguments\\": \\"{}\\"}]"}',  # the envelope as a JSON string
    {"calls": {"name": " fact_store ", "arguments": {}}},
    '{"name": "notes_read", "arguments": {"path": "home.md"}}',  # Hermes's older single shape
    '{"calls": null, "name": "notes_read", "arguments": {}}'])  # which Hermes also takes with calls null
def test_a_memory_tool_behind_hermess_tool_search_counts_too(arguments):
    bridged = {"id": "b1", "type": "function", "function": {"name": "tool_call", "arguments": arguments}}
    other = {"id": "b2", "type": "function", "function": {
        "name": "tool_call", "arguments": '{"calls": [{"name": "web_search", "arguments": {"q": "x"}}]}'}}
    broken = {"id": "b3", "type": "function", "function": {"name": "tool_call", "arguments": "{not json"}}
    messages = [{"role": "assistant", "content": None, "tool_calls": [bridged, other, broken]},
                {"role": "tool", "tool_call_id": "b1", "content": "note: Utrecht flat"},
                {"role": "tool", "tool_call_id": "b2", "content": "web result"},
                {"role": "tool", "tool_call_id": "b3", "content": "error: calls is not valid JSON"}]
    out = memory.without_memory(messages)
    assert out[0]["tool_calls"][0]["function"] == {"name": "tool_call", "arguments": memory.WITHHELD_ARGS}
    assert out[0]["tool_calls"][1:] == [other, broken]
    assert [m["content"] for m in out[1:]] == [memory.WITHHELD, "web result", "error: calls is not valid JSON"]
    assert memory.without_memory(out) == out  # a second pass changes nothing


def test_drop_recall_leaves_out_the_fewest_blocks_and_measures_few_times():
    messages = [{"role": "user", "content": f"turn {i}" + BLOCK} for i in range(16)]
    sizes = []

    def fits(request):
        size = len(json.dumps(request))
        sizes.append(size)
        return size <= len(json.dumps(messages)) - 5 * len(BLOCK)  # room once five blocks are gone

    out = memory.drop_recall({"messages": messages}, fits)
    assert [m["content"] for m in out["messages"]][:6] == [f"turn {i}" for i in range(5)] + ["turn 5" + BLOCK]
    assert len(sizes) <= 6  # all dropped, then halving over 16
    assert memory.drop_recall({"messages": messages}, lambda r: False) is None
    assert memory.drop_recall({"messages": turn("hoi")}, lambda r: True) is None  # no recall to drop


@pytest.mark.parametrize("model, cloud", [("gpt-oss:120b-cloud", True), ("kimi-k2:1t-cloud", True),
                                          ("cloud", True), ("llama3.2:3b", False), ("cloudy:1b", False)])
def test_ollama_cloud_models_count_as_cloud(model, cloud):
    assert memory.cloud_model(model) is cloud


# --- in the router

def test_a_cloud_model_and_the_classifier_get_no_stored_memories(local, cloud, tmp_path):
    cloud.script(CLS, COMPLEX)
    path = tmp_path / "traces.jsonl"
    reply = router(local, cloud, trace_path=path).chat.completions.create(model="auto", messages=history())
    sent = json.dumps(requests(cloud, "auto") + requests(cloud, CLS))
    assert "Utrecht" not in sent and "memory-context" not in sent
    assert "Stored memories stayed on this machine" in steps_of(reply.choices[0].message.reasoning_content)
    record = json.loads(path.read_text())
    assert record["memory"] == "stripped" and record["memory_mode"] == "strip"


def test_a_local_model_gets_the_memories(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    path = tmp_path / "traces.jsonl"
    router(local, cloud, trace_path=path).chat.completions.create(model="auto", messages=history())
    assert "Utrecht" in json.dumps(requests(local, MODEL)) and "memory" not in json.loads(path.read_text())
    assert "Utrecht" not in json.dumps(requests(cloud, CLS))  # the classifier is a cloud model


def test_allow_sends_memories_to_cloud_models(local, cloud):
    cloud.script(CLS, COMPLEX)
    router(local, cloud, config(local, cloud, memory_to_cloud="allow")).chat.completions.create(
        model="auto", messages=history())
    assert "Utrecht" in json.dumps(requests(cloud, "auto"))


def test_an_ollama_cloud_model_behind_a_local_upstream_gets_no_memories(local, cloud, tmp_path):
    cfg = config(local, cloud, classifier=None, default_route="simple", simple=(Slot("ollama", "gpt-oss:120b-cloud"),))
    path = tmp_path / "traces.jsonl"
    router(local, cloud, cfg, trace_path=path).chat.completions.create(model="auto", messages=history())
    sent = requests(local, "gpt-oss:120b-cloud")
    assert sent and "Utrecht" not in json.dumps(sent)
    assert json.loads(path.read_text())["memory"] == "stripped"  # withheld for privacy, not dropped for room


def test_recall_gives_way_before_the_local_model_does(local, cloud, tmp_path, hooks):
    seen = []
    hooks["polymetis"] = lambda request, slot: seen.append("Utrecht" in json.dumps(request))  # sees it whole
    cloud.script(CLS, SIMPLE)
    big = f"\n\n<memory-context>\n{NOTE}\n" + "lives in Utrecht. " * 1500 + "\n</memory-context>"  # ~9k tokens
    path = tmp_path / "traces.jsonl"
    messages = [SYS, {"role": "user", "content": "old" + big}, {"role": "assistant", "content": "ok"},
                {"role": "user", "content": "hoi" + BLOCK}]
    reply = router(local, cloud, trace_path=path).chat.completions.create(model="auto", messages=messages)
    sent = requests(local, MODEL)[0]["messages"]
    assert sent[1]["content"] == "old" and sent[3]["content"] == "hoi" + BLOCK  # the oldest went, the newest fit
    assert seen == [True] and messages[1]["content"].endswith("</memory-context>")
    assert "Recalled memory left out to fit the window" in steps_of(reply.choices[0].message.reasoning_content)
    assert json.loads(path.read_text())["memory"] == "dropped"


# --- the trace

def test_the_trace_names_turn_profile_answering_model_and_usage(local, cloud, tmp_path):
    named = {"X-Polytropos-Session": "s1", "X-Polytropos-Turn": "t-7", "X-Polytropos-Platform": "whatsapp"}
    cloud.script(CLS, COMPLEX)
    cloud.script("auto", {"content": "ok", "headers": ROUTED}, {"content": "streamed", "headers": ROUTED})
    path = tmp_path / "traces.jsonl"
    rc = router(local, cloud, trace_path=path, profile="/home/me/.hermes")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=named)
    list(rc.chat.completions.create(model="auto", messages=turn("hoi"), stream=True, extra_headers=named,
                                    stream_options={"include_usage": True}))
    first, second = (json.loads(line) for line in path.read_text().splitlines())
    assert {k: first[k] for k in ("profile", "session", "platform", "turn", "served_by", "usage")} == {
        "profile": "/home/me/.hermes", "session": "s1", "platform": "whatsapp", "turn": "t-7",
        "served_by": "groq/llama-3.3-70b", "usage": {"in": 1, "out": 1}}
    assert first["classifier_ms"] >= 0 and "classifier_ms" not in second  # the second call reused the decision
    assert second["usage"] == {"in": 3, "out": 2} and second["served_by"] == "groq/llama-3.3-70b"


def test_the_trace_names_each_failure_and_a_request_that_no_model_took(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"status": 500})
    path = tmp_path / "traces.jsonl"
    router(local, cloud, trace_path=path).chat.completions.create(model="auto", messages=turn("hoi"))
    assert json.loads(path.read_text())["failed"] == [{"slot": "ollama/llama3.2:3b", "why": "HTTP 500", "t": ANY,
                                                       "ms": ANY}]
    path.unlink()
    cfg = down(config(local, cloud, classifier=None), "freellmapi")
    with pytest.raises(UpstreamDown):  # another turn: the first one's decision is cached
        router(local, cloud, cfg, trace_path=path).chat.completions.create(model="auto", messages=turn("next"))
    record = json.loads(path.read_text())
    assert record["slot"] is None and record["error"] == "UpstreamDown" and "tokens_est" not in record
    assert record["ended"] == "failed"
    assert record["failed"] == [{"slot": "freellmapi/auto", "why": "connection refused", "t": ANY,
                                 "ms": ANY}] * 2  # and once more


def test_a_trace_that_cannot_be_written_keeps_the_error_that_ended_the_turn(local, cloud, tmp_path, monkeypatch):
    cfg = down(config(local, cloud, classifier=None), "freellmapi")
    with pytest.raises(UpstreamDown):  # the trace path is a folder
        router(local, cloud, cfg, trace_path=tmp_path).chat.completions.create(model="auto", messages=turn("hoi"))
    monkeypatch.setattr(trace, "write_trace", lambda path, record: 1 / 0)
    with pytest.raises(UpstreamDown):
        router(local, cloud, cfg).chat.completions.create(model="auto", messages=turn("hoi"))
    reply = router(local, cloud, config(local, cloud, classifier=None)).chat.completions.create(
        model="auto", messages=turn("hoi"))
    assert reply.choices[0].message.content == "ok"  # nor a turn that went well


def test_a_guard_refusal_right_before_the_call_is_in_the_trace(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    normal, warning = (client_mod.guard.Signals(level, 0, 10**12) for level in ("normal", "warning"))
    reads = iter([normal] + [warning] * 9)  # the route allows it; the fresh read right before the call does not
    path = tmp_path / "traces.jsonl"
    router(local, cloud, trace_path=path, guard_read=lambda: next(reads)).chat.completions.create(
        model="auto", messages=turn("hoi"))
    assert {"slot": "ollama/llama3.2:3b", "why": "guard", "t": ANY} in json.loads(path.read_text())["skipped"]


def test_an_old_turn_info_without_turn_id_still_traces(local, cloud, tmp_path):
    class Old:  # what the other plugin's older copy of bridge.py makes
        session_id, platform, user_text, created = "s1", "cli", "hoi", time.time()

    from polytropos_router._shared import bridge
    bridge.remember_turn(Old())
    cloud.script(CLS, COMPLEX)
    path = tmp_path / "traces.jsonl"
    router(local, cloud, trace_path=path).chat.completions.create(model="auto", messages=turn("hoi"))
    record = json.loads(path.read_text())
    assert record["session"] == "s1" and record["turn"] is None


def test_two_sessions_with_the_same_words_keep_their_own_route_and_trace(local, cloud, tmp_path):
    path = tmp_path / "traces.jsonl"
    rc = router(local, cloud, config(local, cloud, channel_hints={"whatsapp": "simple"}), trace_path=path)
    cloud.script(CLS, COMPLEX)
    remember_turn(TurnInfo("A", "cli", "hi", time.time() - 5))
    rc.chat.completions.create(model="auto", messages=turn("hi"))
    remember_turn(TurnInfo("B", "whatsapp", "hi", time.time()))
    rc.chat.completions.create(model="auto", messages=turn("hi"))
    a, b = (json.loads(line) for line in path.read_text().splitlines())
    assert (a["session"], a["tier"], a["reason"]) == ("A", "complex", "classifier")
    assert (b["session"], b["tier"], b["reason"]) == ("B", "simple", "hint:whatsapp")  # not A's cached route


def test_a_stream_whose_retry_fails_is_traced_with_its_error(local, cloud, tmp_path):
    cfg = down(config(local, cloud, classifier=None, default_route="simple"), "freellmapi")
    local.script(MODEL, {"content": "lost", "fail_after": 1})  # breaks before any output: the router retries
    path = tmp_path / "traces.jsonl"
    stream = router(local, cloud, cfg, trace_path=path).chat.completions.create(model="auto", messages=turn("hoi"),
                                                                                stream=True)
    with pytest.raises(Exception):
        list(stream)
    record = json.loads(path.read_text())
    assert record["error"] == "connection refused" and record["retried"] is True


def test_the_router_reports_its_profile_from_hermes_home(monkeypatch, tmp_path):
    import polytropos_router
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "profiles" / "work"))
    client = polytropos_router.PolytroposRouterProfile(name="x").create_client()
    assert client._profile == str(tmp_path / "profiles" / "work")


def test_config_takes_memory_to_cloud():
    from polytropos_router.config import ConfigError, DEFAULT_CONFIG, parse_config
    assert DEFAULT_CONFIG.memory_to_cloud == "strip" and DEFAULT_CONFIG.save_traces is True
    assert parse_config({"memory_to_cloud": "allow"}).memory_to_cloud == "allow"
    with pytest.raises(ConfigError, match="memory_to_cloud: expected strip or allow"):
        parse_config({"memory_to_cloud": "sometimes"})
