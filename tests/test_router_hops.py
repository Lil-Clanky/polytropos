"""FreeLLMAPI's own fallback before its answer ([156] [77]), as its headers tell it (server/src/lib/fallback-loop.ts,
setFallbackHeaders), and the router naming itself to FreeLLMAPI (server/src/lib/client-classifier.ts)."""

import re

import pytest

from polytropos_router.client import MAX_HOPS, TRAIL_CAP, USER_AGENT, _hops
from test_router_client import CLS, SIMPLE, cloud, fresh_state, local, router, steps_of, text_of, turn  # noqa: F401
from test_router_live import fresh_live, kinds, traced, turns_in  # noqa: F401

TRAIL = "groq/llama-3.3-70b key1=rate_limited; cerebras/qwen-3-32b key2=timeout"
DETAIL = ("groq/llama-3.3-70b key1=rate_limited t=0+412ms msg=429 Too Many Requests, retry in 2s; "
          "cerebras/qwen-3-32b key2=timeout t=412+30001ms")
GROQ, CEREBRAS = ({"model": "groq/llama-3.3-70b", "key": 1, "why": "rate_limited"},
                  {"model": "cerebras/qwen-3-32b", "key": 2, "why": "timeout"})
HEADERS = {"X-Routed-Via": "mistral/mistral-large", "X-Fallback-Attempts": "4", "X-Fallback-Trail": TRAIL}


def test_the_trail_names_each_failed_attempt():
    assert _hops({"x-fallback-attempts": "2", "x-fallback-trail": TRAIL}) == ([GROQ, CEREBRAS], 2)


def test_the_detail_adds_its_timings_and_never_the_message():
    hops, total = _hops({"x-fallback-attempts": "2", "x-fallback-trail": TRAIL, "x-fallback-detail": DETAIL})
    assert (hops, total) == ([{**GROQ, "t": 0, "ms": 412}, {**CEREBRAS, "t": 412, "ms": 30001}], 2)
    assert "Many" not in repr(hops)  # the provider's message stays out of traces and live turns


@pytest.mark.parametrize("headers, expected", [
    ({}, (None, None)),
    ({"x-fallback-attempts": "two"}, (None, None)),
    ({"x-fallback-attempts": "1234567"}, (None, None)),
    ({"x-fallback-trail": "noise; groq/x key1=timeout; +3 more"}, ([{"model": "groq/x", "key": 1, "why": "timeout"}],
                                                                   None)),
    ({"x-fallback-trail": "groq/x key1: timeout"}, (None, None)),  # the shape of its error messages, not the header
    ({"x-fallback-detail": "groq/x key1=timeout t=0+"}, (None, None)),  # cut before its timing
    ({"x-fallback-detail": "groq/x key1=timeout t=0+", "x-fallback-trail": "groq/x key1=timeout"},
     ([{"model": "groq/x", "key": 1, "why": "timeout"}], None)),  # then the trail tells it
], ids=["none", "words", "too-long", "noise", "colon", "cut-detail", "cut-detail-and-trail"])
def test_odd_headers_give_what_they_can(headers, expected):
    assert _hops(headers) == expected


def test_a_trail_cut_at_its_cap_loses_its_last_attempt_only():
    first = "groq/" + "m" * 984 + " key1=timeout"
    cut = first + "; groq/b key2=rate_lim"  # rate_limited, cut off at the cap
    assert len(cut) == TRAIL_CAP
    assert _hops({"x-fallback-trail": cut})[0] == [{"model": first[:100], "key": 1, "why": "timeout"}]
    assert len(_hops({"x-fallback-trail": "groq/a key1=timeout; groq/b key2=rate_lim"})[0]) == 2  # not cut: whole


def test_at_most_ten_attempts():
    trail = "; ".join(f"groq/m{i} key1=timeout" for i in range(12))
    assert len(_hops({"x-fallback-trail": trail})[0]) == MAX_HOPS


def test_the_hops_show_in_the_steps_the_trace_and_the_live_turn(local, cloud, tmp_path):
    cloud.script("auto", {"content": "from cloud", "headers": HEADERS})
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    message = rc.chat.completions.create(model="complex", messages=turn("hoi")).choices[0].message
    assert steps_of(message.reasoning_content)[1:] == [
        "FreeLLMAPI tried first: groq/llama-3.3-70b rate_limited, cerebras/qwen-3-32b timeout and 2 more",
        "Model: freellmapi/auto → mistral/mistral-large"]
    (record,) = traced(tmp_path / "traces.jsonl")
    assert (record["served_by"], record["hops"], record["hops_total"]) == ("mistral/mistral-large", [GROQ, CEREBRAS],
                                                                            4)
    (live_turn,) = turns_in(tmp_path / "live")
    routed = next(s for s in live_turn["steps"] if s["kind"] == "routed")
    assert routed["slot"] == "freellmapi/auto" and routed["detail"] == {
        "via": "mistral/mistral-large", "hops": [GROQ, CEREBRAS], "hops_total": 4}
    assert live_turn["via"] == "mistral/mistral-large"


def test_an_answer_at_the_first_try_has_no_hops(local, cloud, tmp_path):
    cloud.script("auto", {"content": "from cloud", "headers": {"X-Routed-Via": "groq/llama-3.3-70b"}})
    router(local, cloud, trace_path=tmp_path / "traces.jsonl").chat.completions.create(model="complex",
                                                                                        messages=turn("hoi"))
    (record,) = traced(tmp_path / "traces.jsonl")
    assert "hops" not in record and "hops_total" not in record
    (live_turn,) = turns_in(tmp_path / "live")
    assert next(s for s in live_turn["steps"] if s["kind"] == "routed")["detail"] == {"via": "groq/llama-3.3-70b"}


def test_in_a_stream_the_hops_come_before_the_answer(local, cloud, tmp_path):
    cloud.script("auto", {"content": "from cloud", "headers": HEADERS})
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    assert text_of(rc.chat.completions.create(model="complex", messages=turn("hoi"), stream=True)) == "from cloud"
    (live_turn,) = turns_in(tmp_path / "live")
    assert kinds(live_turn) == ["started", "decided", "trying", "routed", "answering", "done"]


def test_the_router_names_itself_to_freellmapi_and_to_no_one_else(local, cloud):
    cloud.script(CLS, SIMPLE)
    router(local, cloud).chat.completions.create(model="auto", messages=turn("hoi"))
    assert {r["_headers"]["user-agent"] for r in cloud.requests} == {USER_AGENT}  # the classifier's call too
    assert re.search(r"hermes[- ]?agent|\bhermes-cli\b", USER_AGENT)  # what FreeLLMAPI's classifier looks for
    assert local.requests and all("polytropos" not in r["_headers"]["user-agent"] for r in local.requests)
