"""setup keeps the routes and classifier a user chose, and `default` makes the router the default model on its own."""

import yaml

from polytropos import actions, cli, parts
from polytropos.freellm import PORT
from polytropos.state import config_changes, load_state
from test_cli import R, UPSTREAM, FakeRun, no_questions, parse

ROUTES = {"complex": ["ollama/qwen3:4b", "freellmapi/auto"], "simple": ["ollama/qwen3:4b"]}
OLLAMA = {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama", "context_window": 8192}


def home_with(tmp_home, router: dict | None = None, model: dict | None = None):
    home = tmp_home / ".hermes"
    home.mkdir()
    data = {"model": model or {"provider": "openrouter", "default": "some/model"}}
    if router is not None:
        data["plugins"] = {"entries": {"polytropos-router": router}}
    (home / "config.yaml").write_text(yaml.safe_dump(data))
    return home


def router_plugin(home):
    (home / "plugins" / "polytropos-router").mkdir(parents=True)
    (home / "plugins" / "polytropos-router" / "plugin.yaml").write_text("name: polytropos-router\n")


def test_setup_keeps_routes_and_a_classifier_and_moves_only_the_address(tmp_home, monkeypatch, capsys):
    upstream = {**UPSTREAM, "base_url": "http://127.0.0.1:9999/v1", "context_window": 131072}
    home = home_with(tmp_home, {"upstreams": {"freellmapi": upstream, "ollama": OLLAMA}, "routes": ROUTES,
                                "classifier": "ollama/qwen3:4b"})
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("setup"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert run.commands() == [["hermes", "config", "set", R + "upstreams.freellmapi.base_url",
                               f"http://127.0.0.1:{PORT}/v1"]]
    assert config_changes(load_state(), str(home)) == [
        {"key": R + "upstreams.freellmapi.base_url", "old": "http://127.0.0.1:9999/v1",
         "new": f"http://127.0.0.1:{PORT}/v1"}]
    out = capsys.readouterr().out
    assert "setup left them and the classifier as they are" in out
    assert out.rstrip().endswith(cli.DASHBOARD_NEXT)
    assert "run: hermes polytropos default" in out


def test_setup_keeps_a_classifier_that_is_off(tmp_home, monkeypatch):
    home_with(tmp_home, {"classifier": None})
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("setup"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert [c[3] for c in run.commands()] == [R + "routes.complex", R + "routes.simple", R + "upstreams.freellmapi"]


def test_setup_writes_the_classifier_the_router_used_when_it_adds_the_upstream(tmp_home, monkeypatch):
    """Routes without upstreams run on the router's default classifier. Once setup writes the upstream, a missing
    classifier would mean none, so setup writes the default one and the turns go on as before."""
    home_with(tmp_home, {"routes": {"complex": ["freellmapi/auto"], "simple": ["freellmapi/auto"]}})
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("setup"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert [c[3:] for c in run.commands()] == [[R + "classifier", "freellmapi/auto:fast"],
                                               [R + "upstreams.freellmapi", cli._value(UPSTREAM)]]


def test_default_makes_the_router_the_default_model_and_uninstall_restores_the_old_one(tmp_home, monkeypatch, capsys):
    home = home_with(tmp_home, {"routes": ROUTES}, model={"provider": "openrouter", "default": "some/model",
                                                          "context_length": 65536})
    router_plugin(home)
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("default"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands() == [["hermes", "config", "set", "model.provider", "polytropos-router"],
                              ["hermes", "config", "set", "model.default", "auto"],
                              ["hermes", "config", "unset", "model.context_length"]]
    assert [c["key"] for c in config_changes(load_state(), str(home))] == [
        "model.provider", "model.default", "model.context_length"]
    assert "The Polytropos router is now the default model." in capsys.readouterr().out
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "polytropos-router", "default": "auto"}}))
    run = FakeRun()
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=no_questions)) == 0
    assert ["hermes", "config", "set", "model.provider", "openrouter"] in run.commands()
    assert cli.handle(parse("default"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0
    assert "the default model already" in capsys.readouterr().out


def test_default_refuses_without_the_router_plugin_or_the_key(tmp_home, monkeypatch, capsys):
    home = home_with(tmp_home)
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("default"), cli.Effects(run=run, ask=no_questions)) == 1
    assert "polytropos-router plugin is not installed" in capsys.readouterr().out
    router_plugin(home)
    monkeypatch.delenv("FREELLMAPI_API_KEY")
    assert cli.handle(parse("default"), cli.Effects(run=run, ask=no_questions)) == 1
    assert "hermes config set FREELLMAPI_API_KEY <key>" in capsys.readouterr().out
    assert run.commands() == [] and load_state().profiles == {}


def test_the_make_default_action_stands_for_hermes_polytropos_default(tmp_home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {})  # no program runs
    home = home_with(tmp_home)
    a = actions.REGISTRY["router.make_default"]
    assert a.command == ("default",) and a.slow and a.confirm
    assert actions.why_not(a, home) == "The polytropos-router plugin is not installed in this profile"
    router_plugin(home)
    assert actions.why_not(a, home) is None
    assert actions.fix_of("hermes polytropos default", home) == {"action": "router.make_default",
                                                                 "label": "Make the router the default model"}
    router = next(p for p in parts.view(home)["parts"] if p["id"] == "polytropos-router")
    assert router["actions"] == ["router.make_default"] and "hermes polytropos default" in router["notes"][0]
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "polytropos-router"}}))
    assert actions.why_not(a, home) == "The router is the default model already"


def test_setup_without_the_key_names_freellmapis_dashboard(tmp_home, monkeypatch, capsys):
    home_with(tmp_home)
    monkeypatch.delenv("FREELLMAPI_API_KEY", raising=False)
    assert cli.handle(parse("setup"), cli.Effects(run=FakeRun(), ask=no_questions)) == 1
    assert f"FreeLLMAPI's dashboard at http://127.0.0.1:{PORT}, copy" in capsys.readouterr().out  # [133]


def test_status_points_to_the_tab_but_not_with_yes(tmp_home, monkeypatch, capsys):
    from polytropos import slash
    monkeypatch.setattr(slash, "handle", lambda args: "FreeLLMAPI: healthy on 127.0.0.1:3001")
    assert cli.handle(parse("status"), cli.Effects(run=FakeRun())) == 0
    assert capsys.readouterr().out.rstrip().endswith(cli.DASHBOARD_NEXT)  # [133]
    assert cli.handle(parse("status"), cli.Effects(run=FakeRun(), yes=True)) == 0
    assert cli.DASHBOARD_NEXT not in capsys.readouterr().out  # the tab runs commands with --yes
