"""What the router does while a turn runs: the live turn files, the Desktop's session events and the /live route
(docs/dev/live.md)."""

import json
import os
import stat
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import ANY

import openai
import pytest
import yaml

from polytropos_router import client as client_mod
from polytropos_router import live
from polytropos_router._shared import bridge, livefiles
from polytropos_router._shared.bridge import TurnInfo, remember_turn
from polytropos_router.client import UpstreamDown
from polytropos_router.config import Slot
from polytropos_router.streams import GuardedStream
from test_router_client import (CLS, CRITICAL, MODEL, NORMAL, SIMPLE, TOOL_STEP, TOOLS, acted, cloud,  # noqa: F401
                                config, down, fresh_state, local, router, steps_of, text_of, turn)

ROOT = Path(__file__).resolve().parent.parent
IDENTITY = {"X-Polytropos-Session": "s1", "X-Polytropos-Turn": "t1", "X-Polytropos-Platform": "desktop"}
PRESSURE = "memory pressure is critical"


@pytest.fixture(autouse=True)
def fresh_live(monkeypatch):
    monkeypatch.setattr(live, "_turns", {})
    monkeypatch.setattr(live, "_mute", {})
    monkeypatch.setattr(live, "_pruned", [0.0])
    monkeypatch.setattr(bridge._store(), "emitters", {}, raising=False)


def turns_in(folder: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]


def kinds(turn_: dict) -> list[str]:
    return [s["kind"] for s in turn_["steps"]]


def traced(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


# --- the phases

def test_a_streamed_turn_goes_through_its_phases_in_order(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"reasoning_content": "hmm", "content": "from local"})
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl", profile="/p")
    assert text_of(rc.chat.completions.create(model="auto", messages=turn("secret words"), stream=True)) == \
        "from local"
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t) == ["started", "classifying", "decided", "trying", "thinking", "answering", "done"]
    assert {k: t[k] for k in ("profile", "phase", "running", "tier", "reason", "slot", "local")} == {
        "profile": "/p", "phase": "done", "running": False, "tier": "simple", "reason": "classifier",
        "slot": "ollama/llama3.2:3b", "local": True}
    steps = {s["kind"]: s for s in t["steps"]}
    assert (steps["classifying"]["slot"], steps["classifying"]["local"]) == ("freellmapi/router-classifier", False)
    assert steps["decided"]["detail"] == {"tier": "simple", "reason": "classifier", "classifier_ms": ANY}
    assert steps["trying"] == {"t_ms": ANY, "kind": "trying", "slot": "ollama/llama3.2:3b", "local": True,
                               "why": None, "detail": None}
    done = steps["done"]["detail"]
    assert done["end"] is True and done["duration_ms"] >= done["ttft_ms"] >= done["thinking_ms"] >= 0
    times = [s["t_ms"] for s in t["steps"]]
    assert times == sorted(times) and all(isinstance(ms, int) for ms in times)  # from the turn's start
    assert t["duration_ms"] >= t["ttft_ms"] >= 0 and t["thinking_ms"] >= 0
    assert "secret" not in json.dumps(t)  # no message text, as in the traces
    (record,) = traced(tmp_path / "traces.jsonl")
    assert record["ended"] == "done" and record["ttft_ms"] >= record["thinking_ms"] >= 0


def test_a_skipped_local_model_and_the_cloud_model_that_answers(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("x" * 40_000))
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t) == ["started", "classifying", "decided", "skip", "trying", "done"]
    skip, trying = t["steps"][3:5]
    assert (skip["slot"], skip["local"], skip["why"]) == ("ollama/llama3.2:3b", True, "window")
    assert skip["detail"] == {"need": ANY, "window": 8192} and skip["detail"]["need"] > 8192
    assert (trying["slot"], trying["local"]) == (t["slot"], t["local"]) == ("freellmapi/auto", False)


def test_a_cloud_model_that_gets_no_stored_memories_says_so(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    recalled = "hoi\n\n<memory-context>\n[System note: The following is recalled memory context, NOT new user " \
               "input.]\n\n- lives in Utrecht\n</memory-context>"
    cfg = config(local, cloud, simple=(Slot("freellmapi", "auto"),))
    router(local, cloud, cfg, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn(recalled))
    (t,) = turns_in(tmp_path / "live")
    assert [s["detail"] for s in t["steps"] if s["kind"] == "trying"] == [{"memory": "stripped"}]


def test_a_failed_model_and_the_next_one(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"status": 500})
    router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(model="auto", messages=turn("hoi"))
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t) == ["started", "classifying", "decided", "trying", "failed", "trying", "done"]
    failed = t["steps"][4]
    assert (failed["slot"], failed["local"], failed["why"]) == ("ollama/llama3.2:3b", True, "HTTP 500")
    assert failed["detail"] == {"will_retry": True, "ms": ANY}


def test_an_upstream_that_refuses_gets_a_wait_and_one_more_try(local, cloud, tmp_path):
    cfg = down(config(local, cloud, classifier=None, simple=(Slot("freellmapi", "auto"),)), "freellmapi")
    waits = []
    rc = router(local, cloud, cfg, trace_path=tmp_path / "t.jsonl", sleep=waits.append)
    with pytest.raises(UpstreamDown):
        rc.chat.completions.create(model="auto", messages=turn("hoi"))
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t) == ["started", "decided", "trying", "failed", "waiting", "trying", "failed", "failed"]
    assert [s["detail"].get("will_retry") for s in t["steps"] if s["kind"] == "failed"] == [True, False, None]
    assert t["steps"][4]["detail"] == {"seconds": 2.0} and waits == [2.0]
    end = t["steps"][-1]
    assert (end["slot"], end["why"], end["detail"]["end"]) == (None, "UpstreamDown", True)
    assert (t["phase"], t["running"]) == ("failed", False)
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["error"], record["slot"]) == ("failed", "UpstreamDown", None)


def test_a_stream_that_breaks_off_after_text_went_out_is_cut(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "hello world", "fail_after": 2})
    stream = router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("hoi"), stream=True)
    with pytest.raises(openai.APIConnectionError):
        list(stream)
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t)[-2:] == ["answering", "cut"] and t["steps"][-1]["why"] == "APIConnectionError"
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["ended_why"], record["slot"]) == ("cut", "APIConnectionError", "ollama/llama3.2:3b")
    assert "error" not in record  # a model answered, if not all of it


def test_a_stream_without_a_finish_reason_is_cut(local, cloud, tmp_path):
    chunks = [{"choices": [{"index": 0, "delta": {"content": "half an ans"}, "finish_reason": None}]}]
    upstream = NS(chat=NS(completions=NS(create=lambda **kw: iter(chunks))))
    rc = router(local, cloud, config(local, cloud, classifier=None), trace_path=tmp_path / "t.jsonl",
                openai_factory=lambda **kw: upstream)
    assert list(rc.chat.completions.create(model="auto", messages=turn("hoi"), stream=True))
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t)[-2:] == ["answering", "cut"] and t["steps"][-1]["why"] == "no finish reason"
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["ended_why"]) == ("cut", "no finish reason")


def test_a_stream_the_user_stops_ends_as_stopped(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "a long answer that takes a while", "delay": 0.05})
    stream = router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("hoi"), stream=True)
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            break
    stream.close()  # what Hermes does when the user stops the turn
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t)[-2:] == ["answering", "stopped"] and (t["phase"], t["running"]) == ("stopped", False)
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["slot"]) == ("stopped", "ollama/llama3.2:3b") and "error" not in record


def test_a_turn_stopped_before_any_answer_is_no_failure(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "slow", "delay": 3})
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl")
    errors = []

    def work():
        try:
            rc.chat.completions.create(model="auto", messages=turn("hoi"))
        except Exception as error:
            errors.append(error)
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    deadline = time.monotonic() + 2
    while not acted(local) and time.monotonic() < deadline:
        time.sleep(0.01)
    rc.close()  # the user stops the turn while the local model has not answered yet
    worker.join(2)
    assert isinstance(errors[0], openai.APIConnectionError)
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["slot"]) == ("stopped", None) and "error" not in record  # the board counts errors
    (t,) = turns_in(tmp_path / "live")
    assert (t["phase"], t["steps"][-1]["why"]) == ("stopped", None)


def test_a_tool_call_is_answering_from_its_first_part():
    def chunk(delta, finish=None):
        return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

    def call(arguments):
        return [chunk({"role": "assistant", "content": ""}),
                chunk({"tool_calls": [{"index": 0, "function": {"name": "write_file", "arguments": ""}}]}),
                chunk({"tool_calls": [{"index": 0, "function": {"arguments": arguments}}]}), chunk({}, "tool_calls")]
    pulled, phases = [], []

    def upstream(chunks):
        for c in chunks:
            pulled.append(c)
            yield c

    def on_phase(kind):
        phases.append((kind, len(pulled)))

    def retry():
        return upstream([chunk({"content": "ok"}), chunk({}, "stop")])
    assert len(list(GuardedStream(upstream(call('{"path": "a"}')), tools=TOOLS, retry=None, on_phase=on_phase))) == 4
    assert phases == [("answering", 2)]  # at its first part, not once the held call goes out at the end
    phases.clear()
    assert len(list(GuardedStream(upstream(call("{bad")), tools=TOOLS, retry=retry, on_phase=on_phase))) == 2
    assert [kind for kind, _ in phases] == ["answering", "answering"]  # the next model answers anew


@pytest.mark.parametrize("reply, why, words", [({"status": 429}, "HTTP 429", "failed: HTTP 429"),
                                               ({"content": "maybe"}, "ambiguous", "gave no clear answer")])
def test_a_classifier_failure_says_why(local, cloud, tmp_path, reply, why, words):
    cloud.script(CLS, reply)
    message = router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("hoi")).choices[0].message
    (t,) = turns_in(tmp_path / "live")
    decided = next(s for s in t["steps"] if s["kind"] == "decided")
    assert decided["why"] == why and decided["detail"]["reason"] == "classifier_error"
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["reason"], record["classifier_why"]) == ("classifier_error", why)
    assert steps_of(message.reasoning_content)[0].startswith(f"Classifier freellmapi/router-classifier {words} (")


def test_the_guard_stopping_a_local_model_is_a_step(local, cloud, tmp_path, monkeypatch):
    monkeypatch.setattr(client_mod, "WATCHDOG_INTERVAL_S", 0.05)
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "too slow", "delay": 3})
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", guard_read=lambda: CRITICAL if acted(local) else NORMAL)
    assert rc.chat.completions.create(model="auto", messages=turn("hoi")).choices[0].message.content == "ok"
    (t,) = turns_in(tmp_path / "live")
    assert kinds(t) == ["started", "classifying", "decided", "trying", "failed", "trying", "done"]
    failed = t["steps"][4]
    assert (failed["slot"], failed["why"]) == ("ollama/llama3.2:3b", "guard_stop")
    assert failed["detail"] == {"will_retry": True, "ms": ANY, "pressure": PRESSURE}
    (record,) = traced(tmp_path / "t.jsonl")
    assert record["failed"] == [{"slot": "ollama/llama3.2:3b", "why": "guard_stop", "t": ANY, "ms": ANY,
                                 "pressure": PRESSURE}]


def test_a_stream_that_breaks_off_before_any_text_is_in_the_traces_failed_list(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "lost", "fail_after": 1})  # the role chunk, then the connection drops
    stream = router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("hoi"), stream=True)
    assert text_of(stream) == "ok"
    (t,) = turns_in(tmp_path / "live")
    failed = next(s for s in t["steps"] if s["kind"] == "failed")
    (record,) = traced(tmp_path / "t.jsonl")
    assert record["failed"] == [{"slot": "ollama/llama3.2:3b", "why": failed["why"], "t": ANY,
                                 "ms": failed["detail"]["ms"]}]
    assert (record["slot"], record["retried"], record["ended"]) == ("freellmapi/auto", True, "done")


def test_the_guard_stopping_a_local_stream_before_any_text_is_traced(local, cloud, tmp_path, monkeypatch):
    monkeypatch.setattr(client_mod, "WATCHDOG_INTERVAL_S", 0.01)
    hot, tripped = threading.Event(), threading.Event()
    trip = client_mod.RouterClient._trip
    monkeypatch.setattr(client_mod.RouterClient, "_trip", lambda self, *a: (trip(self, *a), tripped.set()))

    def chunk(delta, finish=None):
        return {"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "m",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

    def stalls(**kw):  # the headers and the role chunk, then nothing until the watchdog stops the model
        yield chunk({"role": "assistant", "content": ""})
        hot.set()
        assert tripped.wait(5)
        raise ConnectionResetError("aborted")

    streams = {local.base_url: stalls, cloud.base_url: lambda **kw: iter([chunk({"content": "ok"}), chunk({}, "stop")])}
    rc = router(local, cloud, config(local, cloud, classifier=None, default_route="simple"),
                trace_path=tmp_path / "t.jsonl", guard_read=lambda: CRITICAL if hot.is_set() else NORMAL,
                openai_factory=lambda base_url, **kw: NS(chat=NS(completions=NS(create=streams[base_url]))))
    assert list(rc.chat.completions.create(model="auto", messages=turn("hoi"), stream=True))
    (record,) = traced(tmp_path / "t.jsonl")
    assert record["failed"] == [{"slot": "ollama/llama3.2:3b", "why": "guard_stop", "t": ANY, "ms": ANY,
                                 "pressure": PRESSURE}]
    assert (record["slot"], record["ended"]) == ("freellmapi/auto", "done")


@pytest.mark.parametrize("stream", [False, True])
def test_a_broken_tool_call_is_in_the_traces_failed_list(local, cloud, tmp_path, stream):
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"tool_calls": [{"name": "write_file", "arguments": "{bad"}]})
    reply = router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(
        model="auto", messages=turn("save"), tools=TOOLS, stream=stream)
    if stream:
        list(reply)
    (record,) = traced(tmp_path / "t.jsonl")
    assert record["failed"] == [{"slot": "ollama/llama3.2:3b", "why": "broken tool call", "t": ANY, "ms": ANY}]
    (t,) = turns_in(tmp_path / "live")
    failed = next(s for s in t["steps"] if s["kind"] == "failed")
    assert (failed["why"], failed["detail"]) == ("broken tool call", {"will_retry": True, "ms": ANY})


def test_the_guard_cutting_a_local_stream_says_so(local, cloud, tmp_path, monkeypatch):
    monkeypatch.setattr(client_mod, "WATCHDOG_INTERVAL_S", 0.05)
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "too slow", "stall_after": 2})  # "too", then nothing until the guard cuts it
    hot = []
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", guard_read=lambda: CRITICAL if hot else NORMAL)
    with pytest.raises(openai.APIConnectionError):
        for chunk in rc.chat.completions.create(model="auto", messages=turn("hoi"), stream=True):
            if chunk.choices and chunk.choices[0].delta.content:
                hot.append(True)
    (t,) = turns_in(tmp_path / "live")
    end = t["steps"][-1]
    assert (end["kind"], end["why"], end["detail"]["pressure"]) == ("cut", "guard_stop", PRESSURE)
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["ended"], record["ended_why"], record["pressure"]) == ("cut", "guard_stop", PRESSURE)


def test_the_requests_of_one_turn_share_its_file(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", profile="/p")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=IDENTITY)
    rc.chat.completions.create(model="auto", messages=turn("hoi") + TOOL_STEP, extra_headers=IDENTITY)
    (t,) = turns_in(tmp_path / "live")  # the second request reuses the turn's decision
    assert kinds(t) == ["started", "classifying", "decided", "trying", "done", "started", "trying", "done"]
    assert (t["turn"], t["session"], t["platform"], t["running"]) == ("t1", "s1", "desktop", False)
    assert t["usage"] == {"in": 2, "out": 2}


# --- identity

def test_the_plugin_headers_name_the_turn_and_never_leave_the_router(local, cloud, tmp_path):
    remember_turn(TurnInfo("other-chat", "telegram", "hoi", time.time(), "t-9"))  # what the text alone would say
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers={**IDENTITY, "X-Other": "kept"})
    sent = [r["_headers"] for r in local.requests + cloud.requests if r["_path"].endswith("/chat/completions")]
    assert len(sent) == 2 and not [k for h in sent for k in h if k.startswith("x-polytropos")]
    assert [r["_headers"].get("x-other") for r in local.requests] == ["kept"]
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["session"], record["turn"], record["platform"]) == ("s1", "t1", "desktop")


def test_a_long_hermes_turn_id_is_kept_whole(local, cloud, tmp_path):
    sid = "local-" + "a" * 64  # a CLI or Desktop session; Hermes's turn id is <session>:<task>:<8 hex>
    ids = [f"{sid}:{sid}:{tail}" for tail in ("1111aaaa", "2222bbbb")]  # 150 characters each
    cloud.script(CLS, SIMPLE, CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", profile="/p")
    for i, tid in enumerate(ids):
        rc.chat.completions.create(model="auto", messages=turn(f"hoi {i}"), extra_headers={
            "X-Polytropos-Session": sid, "X-Polytropos-Turn": tid, "X-Polytropos-Platform": "cli"})
    assert [r["turn"] for r in traced(tmp_path / "t.jsonl")] == ids  # Polymetis hashes the whole id
    assert sorted(t["turn"] for t in turns_in(tmp_path / "live")) == ids  # two turns, two live files


def test_a_channel_hint_follows_the_exact_platform(local, cloud, tmp_path):
    remember_turn(TurnInfo("other-chat", "telegram", "hoi", time.time(), "t-9"))
    cfg = config(local, cloud, channel_hints={"desktop": "complex"})
    rc = router(local, cloud, cfg, trace_path=tmp_path / "t.jsonl")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=IDENTITY)
    (t,) = turns_in(tmp_path / "live")
    assert (t["tier"], t["reason"], acted(cloud)) == ("complex", "hint:desktop", ["auto"])


def test_a_request_without_the_headers_in_a_turn_the_hooks_named_is_a_turn_of_its_own(local, cloud, tmp_path):
    remember_turn(TurnInfo("s1", "desktop", "hoi", time.time(), "t1"))  # hooks that name turns add the headers too
    cfg = config(local, cloud, channel_hints={"desktop": "simple"})
    rc = router(local, cloud, cfg, trace_path=tmp_path / "t.jsonl", profile="/p")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=IDENTITY)
    rc.chat.completions.create(model="auto", messages=turn("hoi"))  # Hermes's title call: the same text, no headers
    chat, title = sorted(turns_in(tmp_path / "live"), key=lambda t: t["session"] is None)
    assert (chat["session"], chat["turn"], kinds(chat).count("started")) == ("s1", "t1", 1)
    assert (title["session"], title["turn"][0], title["reason"]) == (None, "r", "hint:desktop")  # the chat's hint
    assert [(r["session"], r["turn"]) for r in traced(tmp_path / "t.jsonl")] == [("s1", "t1"), (None, None)]


def test_a_turn_from_an_older_copy_of_the_bridge_still_gets_its_file(local, cloud, tmp_path):
    class Old:  # what the other plugin's older copy of bridge.py makes: no turn_id
        session_id, platform, user_text, created = "s1", "cli", "hoi", time.time()
    bridge.remember_turn(Old())
    cloud.script(CLS, SIMPLE)
    router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(model="auto", messages=turn("hoi"))
    (t,) = turns_in(tmp_path / "live")
    assert (t["session"], t["turn"][0], t["phase"]) == ("s1", "m", "done")


def test_the_middleware_names_router_requests_only():
    from polytropos import hooks
    request = {"model": "auto", "messages": [], "extra_headers": {"X-Other": "1"}}
    sent = []

    def next_call(payload=None):
        sent.append(payload)
        return "reply"
    assert hooks.on_llm_execution(request, next_call, provider="polytropos-router", session_id="s1", turn_id="t1",
                                  platform="desktop", api_request_id="r1") == "reply"
    assert sent[0]["extra_headers"] == {"X-Other": "1", **IDENTITY} and sent[0]["messages"] is request["messages"]
    assert request["extra_headers"] == {"X-Other": "1"}  # Hermes's own request stays as it was
    hooks.on_llm_execution(request, next_call, provider="openrouter", session_id="s1", turn_id="t1")
    hooks.on_llm_execution(request, next_call, provider="polytropos-router", session_id="", turn_id="t1")
    assert sent[1:] == [None, None]  # the request as it came


def test_the_middleware_and_the_router_fit_together(local, cloud, tmp_path):
    from polytropos import hooks
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl")
    request = {"model": "auto", "messages": turn("hoi")}
    hooks.on_llm_execution(request, lambda payload=None: rc.chat.completions.create(**(payload or request)),
                           provider="polytropos-router", session_id="s1", turn_id="t1", platform="desktop")
    (record,) = traced(tmp_path / "t.jsonl")
    assert (record["session"], record["turn"], record["platform"]) == ("s1", "t1", "desktop")
    assert not [k for r in local.requests + cloud.requests for k in r["_headers"] if k.startswith("x-polytropos")]


def test_the_plugin_hands_the_router_its_middleware_and_session_events(tmp_home, monkeypatch):
    import polytropos
    from polytropos import hooks
    monkeypatch.setattr(hooks, "_get_config", hooks._get_config)  # register() configures the hooks
    registered = []
    ctx = NS(register_cli_command=lambda *a, **k: None, register_command=lambda *a, **k: None,
             register_hook=lambda *a, **k: None, get_config=lambda key, default=None: default,
             register_middleware=lambda kind, cb: registered.append((kind, cb)),
             emit_to_session=lambda session, event, payload=None: True)
    polytropos.register(ctx)
    assert registered == [("llm_execution", hooks.on_llm_execution)]
    assert bridge.emitter(str(hooks.hermes_home())) is ctx.emit_to_session
    ctx.register_middleware = lambda kind, cb: 1 / 0
    polytropos.register(ctx)  # a Hermes that refuses the middleware still gets the rest of the plugin
    manifest = yaml.safe_load((ROOT / "plugins" / "polytropos" / "plugin.yaml").read_text())
    assert manifest["provides_middleware"] == ["llm_execution"]  # Hermes's checks want what a plugin registers


# --- the Desktop's session events

def test_the_desktop_gets_each_state_of_the_turn(local, cloud, tmp_path):
    events = []
    bridge.set_emitter("/p", lambda session, event, payload: events.append((session, event, payload)))
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", profile="/p")
    text_of(rc.chat.completions.create(model="auto", messages=turn("hoi"), stream=True, extra_headers=IDENTITY))
    assert {(session, event) for session, event, _ in events} == {("s1", "route")}
    assert events[-1][2] == turns_in(tmp_path / "live")[0]  # the same object as the file
    phases = [payload["phase"] for _, _, payload in events]
    assert phases[-3:] == ["trying", "answering", "done"] and "decided" in phases


def test_an_emitter_that_raises_changes_nothing(local, cloud, tmp_path):
    calls = []

    def emit(session, event, payload):
        calls.append(event)
        raise RuntimeError("no gateway in this process")
    bridge.set_emitter("/p", emit)
    cloud.script(CLS, SIMPLE)
    local.script(MODEL, {"content": "from local"})
    rc = router(local, cloud, trace_path=tmp_path / "t.jsonl", profile="/p")
    reply = rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=IDENTITY)
    assert reply.choices[0].message.content == "from local" and calls == ["route"]  # tried once, then left alone
    (t,) = turns_in(tmp_path / "live")
    assert (t["phase"], t["session"]) == ("done", "s1")


@pytest.mark.parametrize("problem, again", [(TimeoutError("the gateway is busy"), True),
                                            (ImportError("no gateway in this process"), False)])
def test_an_emitter_that_raised_is_tried_again_after_a_while(tmp_path, problem, again):
    calls = []

    def emit(session, event, payload):
        calls.append(payload["phase"])
        raise problem
    bridge.set_emitter("/p", emit)
    request = live.begin(tmp_path, "/p", TurnInfo("s1", "desktop", "", time.time(), "t1"))
    request.step("trying", "freellmapi/auto", False)
    assert calls == ["started"]  # left alone for a while
    live._mute[id(emit)] -= live.MUTE_S + 1  # as if that while has passed
    request.step("answering", "freellmapi/auto", False)
    assert calls == (["started", "answering"] if again else ["started"])  # without a gateway: never again


def test_without_traces_no_file_is_written_but_the_desktop_still_hears(local, cloud, tmp_path):
    phases = []
    bridge.set_emitter("/p", lambda session, event, payload: phases.append(payload["phase"]))
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, config(local, cloud, save_traces=False), trace_path=tmp_path / "t.jsonl", profile="/p")
    rc.chat.completions.create(model="auto", messages=turn("hoi"), extra_headers=IDENTITY)
    assert not (tmp_path / "live").exists() and phases[-1] == "done"


# --- the files

def test_a_turn_file_is_replaced_whole(tmp_path):
    path = tmp_path / "live" / "a.json"
    big = {"steps": ["x" * 1000] * 200}
    live._replace(path, json.dumps(big))
    seen, stop = [], threading.Event()

    def read():  # livefiles.read gives {} for both, so read here: only a JSON error is half a file
        while not stop.is_set():
            try:
                with open(path, "rb") as handle:
                    text = handle.read()
            except OSError:  # Windows: open() fails for a moment while os.replace swaps the file; readers try again
                continue
            try:
                seen.append(bool(json.loads(text).get("steps")))  # a flag, not the 200 KB object
            except ValueError:
                seen.append(False)
    reader = threading.Thread(target=read, daemon=True)  # a failed write never keeps pytest from exiting
    reader.start()
    try:
        for n in range(200):
            try:
                live._replace(path, json.dumps({**big, "n": n}))
            except PermissionError:  # Windows: the reader held the file through every retry; the router drops it too
                if sys.platform != "win32":
                    raise
    finally:
        stop.set()
        reader.join()
    assert seen and all(seen)  # never half a file
    assert [p.name for p in path.parent.iterdir()] == ["a.json"]  # and no temp file left behind
    assert sys.platform == "win32" or stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("busy, written", [(2, True), (3, False)])
def test_a_replace_tries_three_times_while_the_file_is_open(tmp_path, monkeypatch, busy, written):
    path, calls, replace = tmp_path / "a.json", [], live.os.replace
    path.write_text('{"old": true}')

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) <= busy:
            raise PermissionError(13, "Access is denied")  # Windows: a reader has the file open
        replace(src, dst)
    monkeypatch.setattr(live.os, "replace", flaky)
    if written:
        live._replace(path, '{"new": true}')
    else:
        with pytest.raises(PermissionError):
            live._replace(path, '{"new": true}')
    assert len(calls) == min(busy + 1, 3)
    assert json.loads(path.read_text()) == ({"new": True} if written else {"old": True})
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]  # no temp file left behind


def test_steps_close_together_are_written_together(tmp_path, monkeypatch):
    writes = []
    replace = live._replace
    monkeypatch.setattr(live, "_replace", lambda path, text: (writes.append(json.loads(text)), replace(path, text)))
    request = live.begin(tmp_path, "/p", None)
    for i in range(50):
        request.step("skip", f"ollama/m{i}", True, "window")
    assert len(writes) <= 2  # 'started' went out at once; the skips wait for the next write
    request.step("trying", "freellmapi/auto", False)
    request.end("done", "freellmapi/auto", False)
    assert kinds(writes[-1]) == ["started"] + ["skip"] * 50 + ["trying", "done"] and len(writes) <= 4


def test_a_long_turn_keeps_its_newest_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "MAX_STEPS", 5)
    request = live.begin(tmp_path, "/p", None)
    for i in range(10):
        request.step("trying", f"ollama/m{i}", True)
    request.end("done")
    (t,) = turns_in(tmp_path)
    assert [s["slot"] for s in t["steps"]] == ["ollama/m6", "ollama/m7", "ollama/m8", "ollama/m9", None]


def test_old_turns_go_and_no_more_than_200_files_stay(tmp_path):
    folder = tmp_path / "live"
    folder.mkdir()
    now = time.time()

    def put(name, age, running=False):
        path = folder / name
        path.write_text(json.dumps({"updated": now - age, "running": running}))
        os.utime(path, (now - age, now - age))
        return path
    finished, recent, busy, dead = (put("a.json", 700), put("b.json", 60), put("c.json", 700, True),
                                    put("d.json", 2000, True))
    temp = put(".e.json.1.2.tmp", 700)
    live._prune(folder)
    assert [p.exists() for p in (finished, recent, busy, dead, temp)] == [False, True, True, False, False]
    for i in range(205):
        put(f"n{i:03}.json", 300 - i)  # n204 is the newest
    live._pruned[0] = 0.0
    live._prune(folder)
    left = sorted(p.name for p in folder.glob("*.json"))
    assert len(left) == livefiles.MAX_FILES and "n000.json" not in left and "n204.json" in left


def test_the_end_of_a_request_clears_old_files(local, cloud, tmp_path):
    folder = tmp_path / "live"
    folder.mkdir()
    old = folder / "old.json"
    old.write_text(json.dumps({"updated": 0, "running": False}))
    os.utime(old, (0, 0))
    cloud.script(CLS, SIMPLE)
    router(local, cloud, trace_path=tmp_path / "t.jsonl").chat.completions.create(model="auto", messages=turn("hoi"))
    assert not old.exists() and len(turns_in(folder)) == 1
