"""The settings that the dashboard tab edits: what it shows, what a save writes, and what it refuses."""

import copy

import pytest

from polytropos import settings
from polytropos.settings import Invalid

ROUTER = {"upstreams": {"freellmapi": {"base_url": "http://user:pw@127.0.0.1:3001/v1?token=x",
                                       "api_key_env": "FREELLMAPI_API_KEY"},
                        "ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama",
                                   "context_window": 8192}},
          "routes": {"simple": ["ollama/llama3.2:3b", "freellmapi/auto"], "complex": ["freellmapi/auto"]},
          "classifier": "freellmapi/auto"}


def config(router=None, **more):
    return {"plugins": {"entries": {"polytropos-router": router if router is not None else copy.deepcopy(ROUTER)}}, **more}


def test_the_view_shows_what_the_plugins_use_with_defaults_and_no_secrets():
    view = settings.view(config(), models=["freellmapi/groq/x"], polymetis_skills=["pdf"], polymetis_installed=True,
                         memory_provider=None)
    r = view["router"]["values"]
    assert r["routes"]["simple"] == ["ollama/llama3.2:3b", "freellmapi/auto"] and r["default_route"] == "complex"
    assert r["classifier"] == {"model": "freellmapi/auto", "max_tokens": 16, "timeout_s": 8.0}
    assert r["save_traces"] is True and r["memory_to_cloud"] == "strip" and r["context_windows"]["ollama"] == 8192
    shown = {u["name"]: u["base_url"] for u in view["router"]["upstreams"]}
    assert shown["freellmapi"] == "http://127.0.0.1:3001/v1"  # no user info, no query
    assert "freellmapi/groq/x" in view["router"]["slots"] and view["router"]["custom_upstreams"]
    assert view["polytropos"]["values"] == {"guard_hook": True, "awake": True}
    assert view["polymetis"]["values"]["max_tips"] == 2 and view["polymetis"]["skills"] == ["pdf"]


def test_a_broken_router_section_is_shown_with_its_problem():
    view = settings.view(config({"routes": {"simple": ["nowhere/x"]}}), models=[], polymetis_skills=[],
                         polymetis_installed=False, memory_provider=None)
    assert view["router"]["problem"].startswith("routes")


def test_a_save_writes_only_what_changed():
    planned = settings.changes("router", config(), {"routes": {"simple": ["freellmapi/auto", "ollama/llama3.2:3b"],
                                                               "complex": ["freellmapi/auto"]},
                                                    "default_route": "complex", "show_steps": False})
    assert [(k, new) for k, _, new in planned] == [
        ("plugins.entries.polytropos-router.routes", {"simple": ["freellmapi/auto", "ollama/llama3.2:3b"],
                                                      "complex": ["freellmapi/auto"]}),
        ("plugins.entries.polytropos-router.default_route", "complex"),  # the file did not name it yet
        ("plugins.entries.polytropos-router.show_steps", False)]
    assert planned[0][1] == ROUTER["routes"]
    assert settings.changes("router", config(), {"routes": ROUTER["routes"]}) == []  # the same value: nothing


def test_the_classifier_can_be_turned_off_and_a_window_set():
    planned = dict((k, new) for k, _, new in settings.changes(
        "router", config(), {"classifier": None, "context_windows": {"ollama": 16384, "freellmapi": 0}}))
    assert planned == {"plugins.entries.polytropos-router.classifier": None,  # freellmapi had no window: stays so
                       "plugins.entries.polytropos-router.upstreams.ollama.context_window": 16384}
    data = config()
    for key, value in planned.items():
        settings.put(data, key, value)
    section = data["plugins"]["entries"]["polytropos-router"]
    assert section["classifier"] is None and section["upstreams"]["ollama"]["context_window"] == 16384


@pytest.mark.parametrize("section, values, field", [
    ("router", {"upstreams": {"evil": {"base_url": "http://evil.example"}}}, "upstreams"),  # never where keys go
    ("router", {"default_route": "nowhere"}, "default_route"),
    ("router", {"routes": {"simple": ["ghost/x"]}}, "routes.simple[0]"),
    ("router", {"save_traces": "yes"}, "save_traces"),
    ("router", {"context_windows": {"ollama": -1}}, "upstreams.ollama.context_window"),
    ("router", {"memory_to_cloud": "maybe"}, "memory_to_cloud"),
    ("router", {"cloud_window_default": 32_000}, "cloud_window_default"),  # Hermes refuses less than 64,000
    ("router", {"classifier": {"model": "freellmapi/auto", "timeout_s": -1}}, "classifier.timeout_s"),
    ("router", {"classifier": {"model": "freellmapi/auto", "max_tokens": 0}}, "classifier.max_tokens"),
    ("router", {"classifier": {"model": "freellmapi/auto", "evil": 1}}, "classifier"),
    ("router", {"channel_hints": {"bad name;rm -rf": "simple"}}, "channel_hints"),
    ("polytropos", {"guard_hook": 1}, "guard_hook"),
    ("polytropos", {"model": {"api_key": "x"}}, "model"),
    ("polymetis", {"max_tips": 9}, "max_tips"),
    ("polymetis", {"apply": ["everything"]}, "apply"),
    ("polymetis", {"pin": ["bad name;rm -rf"]}, "pin"),
    ("polymetis", {"platform_levels": {"cli": "max"}}, "platform_levels"),
    ("polymetis", {"ablation": {"share": 2}}, "ablation.share"),
    ("polymetis", {"ablation": {"share": 0.5, "until": "2026-02-30"}}, "ablation.until"),  # no such day
    ("memory", {"prefetch_max_tokens": -5}, "prefetch_max_tokens"),
    ("nope", {}, "section"),
])
def test_a_wrong_value_is_refused_without_repeating_it(section, values, field):
    with pytest.raises(Invalid) as error:
        settings.changes(section, config(), values)
    assert error.value.field == field and "evil" not in str(error.value) and "rm -rf" not in str(error.value)


def test_the_default_upstream_has_no_window_to_set():
    with pytest.raises(Invalid, match="set upstreams in config.yaml first"):
        settings.changes("router", config({}), {"context_windows": {"freellmapi": 32000}})
    assert settings.changes("router", config({}), {"context_windows": {"freellmapi": 0}}) == []


def test_polymetis_and_memory_values_are_written_where_their_plugins_read_them():
    planned = dict((k, new) for k, _, new in settings.changes("polymetis", config(), {
        "apply": ["tips", "tips"], "pin": ["pdf"], "platform_levels": {"WhatsApp": "none"},
        "ablation": {"share": 0.5, "until": "2026-12-31"}}))
    assert planned == {"plugins.entries.polymetis.settings.apply": ["tips"],
                       "plugins.entries.polymetis.settings.pin": ["pdf"],
                       "plugins.entries.polymetis.settings.platform_levels": {"whatsapp": "none"},
                       "plugins.entries.polymetis.settings.ablation": {"share": 0.5, "until": "2026-12-31"}}
    memory = dict((k, new) for k, _, new in settings.changes("memory", config(), {"memory_to_cloud": "allow",
                                                                                 "prefetch_max_tokens": 500}))
    assert memory == {"plugins.entries.polytropos-router.memory_to_cloud": "allow",
                      "plugins.hermes-memory-store.prefetch_max_tokens": 500}


def test_uninstall_puts_back_polytropos_keys_but_not_polymetis_ones():
    assert settings.recorded("plugins.entries.polytropos-router.routes")
    assert settings.recorded("plugins.entries.polytropos.settings.awake")
    assert settings.recorded("plugins.hermes-memory-store.prefetch_max_tokens")
    assert not settings.recorded("plugins.entries.polymetis.settings.pin")
    assert not settings.recorded("model.provider")


def test_without_the_router_the_view_says_so_and_a_router_save_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "_parser", lambda: None)  # the profile has no router, or got it after the start
    data = config({"memory_to_cloud": "allow"})
    data["plugins"]["entries"]["polymetis"] = {"settings": {"pin": "pdf", "max_tips": 3}}
    view = settings.view(data, models=[], polymetis_skills=[], polymetis_installed=True, memory_provider=None)
    assert view["router"]["values"] is None and view["router"]["problem"] == settings.NO_ROUTER
    assert view["memory"]["values"]["memory_to_cloud"] == "allow" and view["polytropos"]["values"]["awake"] is True
    assert view["polymetis"]["values"]["pin"] == [] and view["polymetis"]["values"]["max_tips"] == 3  # a list only
    with pytest.raises(Invalid) as error:
        settings.changes("router", config(), {"show_steps": False})
    assert error.value.field == "router"
    assert settings.changes("polytropos", config(), {"awake": False})  # the other sections still save
