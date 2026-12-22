"""The models local, cloud, simple and complex next to auto ([113]): Hermes's model picker lists them, and each keeps
its promise. local never moves a request to a cloud model, and tells Hermes not to either."""

from dataclasses import replace

import openai
import pytest

import polytropos_router
from polytropos_router import client as client_mod
from polytropos_router.client import LocalOnly, UpstreamDown
from polytropos_router.config import FLOOR, RouterConfig, Slot, Upstream, models, reported_context, window
from test_router_client import (CLS, CRITICAL, MODEL, SIMPLE, WARNING, acted, classified, cloud, config,  # noqa: F401
                                down, fresh_state, hooks, local, router, sent, steps_of, turn)
from test_router_live import fresh_live, traced, turns_in  # noqa: F401

OLLAMA_CLOUD = "gpt-oss:120b-cloud"  # an Ollama model that runs elsewhere
ASKED = dict(status_code=None, error_code="", message="", body={})  # how Hermes calls classify_api_error
NO_FALLBACK = {"reason": "incomplete_response", "retryable": False, "should_fallback": False}


def _verdict(error, model="local"):
    return polytropos_router.classify_api_error(error, model=model, **ASKED)


@pytest.mark.parametrize("error", [ValueError("bad request"), TypeError("bad argument")])
def test_a_local_validation_error_stays_local(error):
    # Hermes moves an "unknown" ValueError or TypeError to its fallback whatever the verdict asks (_unclassified_local)
    assert _verdict(error) == NO_FALLBACK


def test_local_takes_only_models_on_this_machine(local, cloud, tmp_path):
    local.script(MODEL, {"content": "from local"})
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    reply = rc.chat.completions.create(model="local", messages=turn("hoi"))
    assert reply.choices[0].message.content == "from local"
    assert acted(local) == [MODEL] and acted(cloud) == [] and classified(cloud) == []
    assert steps_of(reply.choices[0].message.reasoning_content)[0] == "Model local: models on this machine only"
    (record,) = traced(tmp_path / "traces.jsonl")
    assert (record["model"], record["tier"], record["reason"], record["local"]) == ("local", "complex", "model:local",
                                                                                     True)
    (live_turn,) = turns_in(tmp_path / "live")
    decided = next(s for s in live_turn["steps"] if s["kind"] == "decided")
    assert live_turn["model"] == "local" and decided["detail"] == {"tier": "complex", "reason": "model:local",
                                                                   "model": "local"}


@pytest.mark.parametrize("problem", ["window", "guard", "down", "none", "failed"])
def test_local_never_falls_back_to_the_cloud(local, cloud, problem):
    cfg, kw, text = config(local, cloud), {}, "hoi"
    if problem == "window":
        text = "x" * 40_000  # more than the local window of 8192
    elif problem == "guard":
        kw["guard_read"] = lambda: WARNING
    elif problem == "down":
        cfg = down(cfg, "ollama")
    elif problem == "none":
        cfg = config(local, cloud, simple=(Slot("freellmapi", "auto"),))
    else:
        local.script(MODEL, {"status": 500})
    with pytest.raises(Exception) as caught:
        router(local, cloud, cfg, **kw).chat.completions.create(model="local", messages=turn(text))
    assert acted(cloud) == [] and classified(cloud) == []
    # not to Hermes's fallback providers either, which can be cloud ones
    assert _verdict(caught.value) == NO_FALLBACK
    if problem == "window":
        # Hermes takes no window below FLOOR, so it would compress toward FLOOR in vain: the message ends the turn
        assert isinstance(caught.value, LocalOnly) and not caught.value.overflow
        assert "more than the largest local window (8k)" in str(caught.value)
    if problem in ("guard", "none"):
        assert isinstance(caught.value, LocalOnly) and str(caught.value).startswith("polytropos-router: ")
    if problem == "down":
        assert isinstance(caught.value, UpstreamDown)


def test_local_lets_hermes_compress_when_hermes_knows_the_local_window(local, cloud):
    cfg = config(local, cloud)
    big = replace(cfg, upstreams={**cfg.upstreams, "ollama": replace(cfg.upstreams["ollama"], context_window=FLOOR)})
    with pytest.raises(LocalOnly) as caught:
        router(local, cloud, big).chat.completions.create(model="local", messages=turn("x" * 200_000))
    assert caught.value.overflow and reported_context(big, "local") == FLOOR  # the window Hermes compresses toward
    assert _verdict(caught.value) == {"reason": "context_overflow", "should_compress": True, "should_fallback": False}
    assert acted(local) == acted(cloud) == []


@pytest.mark.parametrize("model, reply, verdict", [
    ("local", {"content": "x", "fail_after": 1}, NO_FALLBACK),  # before any text
    ("local", {"reasoning_content": "thinking", "content": "x", "fail_after": 2}, NO_FALLBACK),  # after reasoning
    ("simple", {"content": "hello world", "fail_after": 2}, None),
], ids=["local-before-text", "local-after-reasoning", "simple"])
def test_a_stream_of_local_that_breaks_off_never_goes_on_to_a_fallback(local, cloud, model, reply, verdict):
    local.script(MODEL, reply)
    stream = router(local, cloud).chat.completions.create(model=model, messages=turn("hoi"), stream=True)
    with pytest.raises(openai.APIConnectionError) as caught:
        list(stream)
    assert acted(cloud) == []
    assert polytropos_router.classify_api_error(caught.value, **ASKED) == verdict  # the error itself says so


def test_an_error_that_hermes_raises_itself_on_local_stays_here_too():
    stale = RuntimeError("the stream went stale")  # Hermes gave up on the stream: the router never saw this error
    assert _verdict(stale) == NO_FALLBACK and _verdict(stale, "auto") is None


def test_other_models_keep_hermess_fallback():
    assert _verdict(UpstreamDown("polytropos-router: no answer"), "auto") == {
        "reason": "unknown", "retryable": False, "should_fallback": True}


def test_cloud_takes_only_models_elsewhere(local, cloud):
    cfg = config(local, cloud, simple=(Slot("ollama", MODEL), Slot("ollama", OLLAMA_CLOUD)))
    cloud.script("auto", {"status": 429})
    local.script(OLLAMA_CLOUD, {"content": "from a cloud model on ollama"})
    reply = router(local, cloud, cfg).chat.completions.create(model="cloud", messages=turn("hoi"))
    assert reply.choices[0].message.content == "from a cloud model on ollama"
    assert acted(cloud) == ["auto"] and acted(local) == [OLLAMA_CLOUD] and classified(cloud) == []


def _ollama_window(cfg, size):
    return replace(cfg, upstreams={**cfg.upstreams, "ollama": replace(cfg.upstreams["ollama"], context_window=size)})


@pytest.mark.parametrize("size", [8192, 0], ids=["local-window", "no-window"])
def test_an_ollama_cloud_model_has_a_cloud_window(local, cloud, size):
    cfg = _ollama_window(config(local, cloud, simple=(Slot("ollama", OLLAMA_CLOUD),)), size)
    local.script(OLLAMA_CLOUD, {"content": "from a cloud model on ollama"})
    reply = router(local, cloud, cfg).chat.completions.create(model="simple", messages=turn("x" * 60_000))
    assert reply.choices[0].message.content == "from a cloud model on ollama" and acted(cloud) == []
    assert (window(cfg, Slot("ollama", OLLAMA_CLOUD)), window(cfg, Slot("ollama", MODEL))) == (128_000, size)


def test_only_ollama_cloud_models_still_report_a_cloud_window():
    ollama = Upstream("ollama", "http://o/v1", local=True, runtime="ollama", context_window=8192)
    cfg = RouterConfig({"ollama": ollama}, {"simple": (Slot("ollama", MODEL),),
                                            "complex": (Slot("ollama", OLLAMA_CLOUD),)}, None)
    assert reported_context(cfg) == reported_context(cfg, "cloud") == reported_context(cfg, "complex") == 128_000
    assert reported_context(cfg, "local") == FLOOR  # 8192, raised to Hermes's minimum


def test_the_memory_guard_leaves_an_ollama_cloud_model_alone(local, cloud, monkeypatch):
    monkeypatch.setattr(client_mod, "WATCHDOG_INTERVAL_S", 0.01)
    unloaded = []
    monkeypatch.setattr(client_mod.guard, "ollama_unload", lambda *args: unloaded.append(args))
    cloud.script("auto", {"status": 429})
    local.script(OLLAMA_CLOUD, {"content": "from a cloud model on ollama", "delay": 0.2})
    cfg = config(local, cloud, simple=(Slot("ollama", MODEL), Slot("ollama", OLLAMA_CLOUD)))
    reply = router(local, cloud, cfg, guard_read=lambda: CRITICAL).chat.completions.create(model="cloud",
                                                                                         messages=turn("hoi"))
    assert reply.choices[0].message.content == "from a cloud model on ollama" and unloaded == []


def test_request_hooks_leave_an_ollama_cloud_model_alone(local, cloud, hooks):
    hooks["test"] = lambda request, slot: {"request": {**request, "messages": turn("small")}, "variant": "none"}
    router(local, cloud, config(local, cloud, simple=(Slot("ollama", OLLAMA_CLOUD),))).chat.completions.create(
        model="simple", messages=turn("the original"))
    assert sent(local, OLLAMA_CLOUD) == ["the original"]


@pytest.mark.parametrize("model, answered", [("simple", MODEL), ("complex", "auto")])
def test_a_route_name_takes_that_route_without_the_classifier(local, cloud, tmp_path, model, answered):
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    rc.chat.completions.create(model=model, messages=turn("hoi"))
    assert classified(cloud) == [] and acted(local) + acted(cloud) == [answered]
    (record,) = traced(tmp_path / "traces.jsonl")
    assert (record["model"], record["tier"], record["reason"]) == (model, model, f"model:{model}")


def test_any_other_name_is_auto(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    rc.chat.completions.create(model="gpt-4o", messages=turn("hoi"))
    assert len(classified(cloud)) == 1 and traced(tmp_path / "traces.jsonl")[0]["model"] == "auto"


def test_another_model_in_the_same_chat_gets_its_own_decision(local, cloud):
    cloud.script(CLS, SIMPLE)
    rc, messages = router(local, cloud), turn("hoi")
    rc.chat.completions.create(model="auto", messages=messages)
    rc.chat.completions.create(model="complex", messages=messages)
    assert acted(local) == [MODEL] and acted(cloud) == ["auto"] and len(classified(cloud)) == 1


def test_each_model_reports_a_window_hermes_accepts():
    upstreams = {"big": Upstream("big", "http://b/v1", context_window=200_000),
                 "small": Upstream("small", "http://s/v1", context_window=100_000),
                 "gpu": Upstream("gpu", "http://g/v1", local=True, context_window=131_072),
                 "tiny": Upstream("tiny", "http://t/v1", local=True, context_window=8192)}
    cfg = RouterConfig(upstreams, {"simple": (Slot("tiny", "a"), Slot("big", "x")), "complex": (Slot("small", "y"),),
                                   "lab": (Slot("gpu", "b"),)}, None)
    assert reported_context(cfg) == reported_context(cfg, "cloud") == 100_000  # the smallest cloud window of all
    assert reported_context(cfg, "simple") == reported_context(cfg, "complex") == 100_000  # simple goes on to complex
    assert reported_context(cfg, "lab") == reported_context(cfg, "local") == 131_072  # the largest local window
    tiny = RouterConfig({"tiny": upstreams["tiny"]}, {"complex": (Slot("tiny", "a"),)}, None)
    assert reported_context(tiny, "local") == reported_context(tiny, "complex") == FLOOR  # never below Hermes's minimum
    assert models(cfg) == ["auto", "local", "cloud", "simple", "complex", "lab"]
