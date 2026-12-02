"""Smarter defaults ([70] [131]). FreeLLMAPI ranks its models per request with the suffixes :fast and :smart, in the
pinned v0.16.36 and in v0.16.57 alike (GLOBAL_SORT_ALIASES in server/src/services/router.ts). The router skips the
classifier when its answer cannot change the model that gets the turn."""

import pytest

from polytropos_router._shared.bridge import TurnInfo
from polytropos_router.config import DEFAULT_CONFIG, RouterConfig, Slot, Upstream, parse_config
from polytropos_router.decisions import SAME_ROUTES, decide, same_routes
from test_router_client import (acted, classified, cloud, config, fresh_state, local, router,  # noqa: F401
                                steps_of, turn)
from test_router_live import fresh_live, kinds, traced, turns_in  # noqa: F401

FAST, SMART, AUTO = Slot("freellmapi", "auto:fast"), Slot("freellmapi", "auto:smart"), Slot("freellmapi", "auto")
QWEN, OSS = Slot("ollama", "qwen3:8b"), Slot("ollama", "gpt-oss:120b-cloud")


def test_the_defaults_rank_by_speed_and_by_intelligence():
    assert DEFAULT_CONFIG.routes == {"simple": (FAST,), "complex": (SMART,)}
    assert DEFAULT_CONFIG.classifier == FAST  # 16 tokens within 8 seconds
    assert parse_config({}).routes == DEFAULT_CONFIG.routes and parse_config({}).classifier == FAST
    assert not same_routes(DEFAULT_CONFIG)  # two different models, so the classifier's answer counts


def _config(simple, complex_, default_route="complex", hints=None):
    upstreams = {"freellmapi": Upstream("freellmapi", "http://x/v1"),
                 "ollama": Upstream("ollama", "http://y/v1", local=True, context_window=8192)}
    return RouterConfig(upstreams, {"simple": simple, "complex": complex_}, FAST, default_route=default_route,
                        channel_hints=hints or {})


@pytest.mark.parametrize("simple, complex_, same", [
    ((AUTO,), (AUTO,), True),  # the old default: one model either way
    ((AUTO, FAST), (AUTO,), True),  # the same first model; only the fallback differs
    ((FAST,), (SMART,), False),
    ((QWEN, AUTO), (AUTO,), False),  # a local model can take the turn: the answer counts
    ((AUTO, QWEN), (AUTO,), False),  # also further down the chain
    ((OSS, FAST), (OSS,), True),  # an Ollama cloud model runs elsewhere: nothing here can skip it
], ids=["one-model", "same-first", "fast-smart", "local-first", "local-later", "ollama-cloud"])
def test_the_classifier_is_skipped_only_when_its_answer_cannot_change_the_model(simple, complex_, same):
    cfg = _config(simple, complex_)
    asked = []
    decision = decide(cfg, turn("hoi"), classify_fn=lambda text: asked.append(text) or "simple")
    assert same_routes(cfg) is same
    expected = ("complex", "default", SAME_ROUTES, []) if same else ("simple", "classifier", None, ["hoi"])
    assert (decision.tier, decision.reason, decision.why, asked) == expected


def test_a_channel_hint_still_wins():
    cfg = _config((AUTO,), (AUTO,), hints={"whatsapp": "simple"})
    decision = decide(cfg, turn("hoi"), classify_fn=lambda text: "complex",
                      turn=TurnInfo("s", "whatsapp", "", 0.0, "t"))
    assert (decision.tier, decision.reason, decision.why) == ("simple", "hint:whatsapp", None)


def test_a_skipped_classifier_shows_in_the_steps_the_trace_and_the_live_turn(local, cloud, tmp_path):
    same = config(local, cloud, simple=(AUTO,))  # both routes: freellmapi/auto
    rc = router(local, cloud, same, trace_path=tmp_path / "traces.jsonl")
    message = rc.chat.completions.create(model="auto", messages=turn("hoi")).choices[0].message
    assert classified(cloud) == [] and acted(cloud) == ["auto"]
    assert steps_of(message.reasoning_content)[0] == \
        "Classifier skipped: routes identical, so the default route: complex"
    (record,) = traced(tmp_path / "traces.jsonl")
    assert (record["reason"], record["classifier_why"]) == ("default", SAME_ROUTES) and "classifier_ms" not in record
    (live_turn,) = turns_in(tmp_path / "live")
    decided = next(s for s in live_turn["steps"] if s["kind"] == "decided")
    assert decided["why"] == SAME_ROUTES and decided["detail"] == {"tier": "complex", "reason": "default"}
    assert "classifying" not in kinds(live_turn)
