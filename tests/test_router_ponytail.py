"""Ponytail's rules stay out of requests to local models ([49]). The blocks here have ponytail's shape, not its text."""

import pytest

from polytropos_router import ponytail
from polytropos_router.config import ConfigError, Slot, parse_config
from test_router_client import (CLS, MODEL, SIMPLE, acted, classified, cloud, config, fresh_state, local,  # noqa: F401
                                router, steps_of, turn)
from test_router_live import fresh_live, traced, turns_in  # noqa: F401

RULES = ("PONYTAIL MODE ACTIVE — level: full\n\n# Ponytail\n\nKeep it short.\n\n## Levels\n\n"
         "| Level | Behavior |\n|-------|----------|\n| **full** | The rules above. Default. |\n")
FALLBACK = ("PONYTAIL MODE ACTIVE — level: lite\n\n"
            "You are a lazy senior developer. Keep it short, do anything asked for.")
OFF = "PONYTAIL MODE OFF"


def user(content):
    return {"role": "user", "content": content}


@pytest.mark.parametrize("block", [RULES, FALLBACK, OFF], ids=["skill", "fallback", "off"])
def test_the_block_goes_and_what_is_around_it_stays(block):
    text = "fix the bug\n\n<memory-context>recalled</memory-context>\n\n" + block + "\n\n<skill-hint>tdd</skill-hint>"
    kwargs = {"model": "m", "messages": [{"role": "system", "content": RULES}, user(text)]}
    out = ponytail.strip(kwargs)
    assert out["messages"][1] == user("fix the bug\n\n<memory-context>recalled</memory-context>\n\n"
                                      "<skill-hint>tdd</skill-hint>")
    assert out["messages"][0] is kwargs["messages"][0]  # only user messages
    assert kwargs["messages"][1] == user(text)  # Hermes keeps its own messages as they were


def test_every_user_message_loses_it_also_the_early_one_that_hermes_replays():
    messages = [user("first\n\n" + RULES), {"role": "assistant", "content": "ok"}, user("second")]
    out = ponytail.strip({"messages": messages})["messages"]
    assert out == [user("first"), {"role": "assistant", "content": "ok"}, user("second")]
    assert out[1] is messages[1] and out[2] is messages[2]


@pytest.mark.parametrize("content", [
    "I typed PONYTAIL MODE here myself",
    "hoi\n\n" + RULES.replace("**full**", "**lite**"),  # the block's end is not where the level says: leave it whole
    OFF,  # nothing would be left
], ids=["mention", "no-end", "blank"])
def test_nothing_changes_without_a_whole_block(content):
    kwargs = {"messages": [user(content)]}
    assert ponytail.strip(kwargs) is kwargs


def test_an_image_message_loses_the_text_part_that_holds_the_block():
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
    message = user([{"type": "text", "text": "what is this"}, image, {"type": "text", "text": RULES}])
    out = ponytail.strip({"messages": [message]})
    assert out["messages"][0]["content"] == [{"type": "text", "text": "what is this"}, image]


def test_the_setting_is_strip_or_keep():
    assert parse_config({}).ponytail_local == "strip" and parse_config({"ponytail_local": "keep"}).ponytail_local == \
        "keep"
    for bad in ("off", True):
        with pytest.raises(ConfigError, match="ponytail_local"):
            parse_config({"ponytail_local": bad})


def test_local_models_get_the_turn_without_ponytail_and_it_shows(local, cloud, tmp_path):
    cloud.script(CLS, SIMPLE)
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    reply = rc.chat.completions.create(model="auto", messages=turn("fix it\n\n" + RULES))
    (sent,) = [r for r in local.requests if r.get("model") == MODEL]
    assert sent["messages"][-1]["content"] == "fix it"
    assert "Ponytail rules left out for the local model" in steps_of(reply.choices[0].message.reasoning_content)
    (record,) = traced(tmp_path / "traces.jsonl")
    assert record["ponytail"] == "stripped" and record["local"] is True
    (live_turn,) = turns_in(tmp_path / "live")
    trying = next(s for s in live_turn["steps"] if s["kind"] == "trying")
    assert trying["detail"] == {"ponytail": "stripped"}


@pytest.mark.parametrize("setting, classifier", [("strip", "freellmapi"), ("keep", "freellmapi"), ("strip", "ollama")],
                         ids=["strip", "keep", "local-classifier"])
def test_the_classifier_never_gets_ponytails_rules(local, cloud, setting, classifier):
    local.script(CLS, SIMPLE)
    cloud.script(CLS, SIMPLE)
    cfg = config(local, cloud, ponytail_local=setting, classifier=Slot(classifier, CLS))
    router(local, cloud, cfg).chat.completions.create(model="auto", messages=turn("hi\n\n" + RULES))
    (asked,) = classified(local) + classified(cloud)
    assert asked["messages"][-1]["content"] == "hi"  # they say nothing about the tier, whatever ponytail_local says


def test_cloud_models_get_ponytail_as_hermes_sent_it(local, cloud, tmp_path):
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")
    rc.chat.completions.create(model="complex", messages=turn("fix it\n\n" + RULES))
    assert [r for r in cloud.requests if r.get("model") == "auto"][0]["messages"][-1]["content"] == "fix it\n\n" + RULES
    assert "ponytail" not in traced(tmp_path / "traces.jsonl")[0]


def test_the_window_fit_counts_the_request_without_ponytail(local, cloud):
    big = RULES.replace("Keep it short.", "Keep it short. " * 2_000)  # about 10k tokens: too much for 8192
    local.script(MODEL, {"content": "fits now"})
    reply = router(local, cloud).chat.completions.create(model="simple", messages=turn("fix it\n\n" + big))
    assert reply.choices[0].message.content == "fits now" and acted(cloud) == []


def test_keep_sends_ponytail_to_local_models_too(local, cloud):
    rc = router(local, cloud, config(local, cloud, ponytail_local="keep"))
    rc.chat.completions.create(model="simple", messages=turn("fix it\n\n" + RULES))
    assert local.requests[-1]["messages"][-1]["content"] == "fix it\n\n" + RULES


def test_an_ollama_cloud_model_keeps_ponytail(local, cloud):
    rc = router(local, cloud, config(local, cloud, simple=(Slot("ollama", "gpt-oss:120b-cloud"),)))
    rc.chat.completions.create(model="simple", messages=turn("fix it\n\n" + RULES))
    assert local.requests[-1]["messages"][-1]["content"] == "fix it\n\n" + RULES
