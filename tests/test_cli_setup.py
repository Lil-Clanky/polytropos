"""setup keeps the routes and classifier a user chose, and `default` makes the router the default model on its own."""

import json

import pytest
import yaml

from polytropos import actions, cli, localmodels, parts
from polytropos.freellm import PORT
from polytropos.state import State, config_changes, load_state, save_state, set_mode, use_shared
from test_cli import R, UPSTREAM, FakeRun, no_questions, parse
from test_guard import Fake as FakeOllama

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


def external_home(tmp_home, monkeypatch, base_url: str):
    """A profile whose FreeLLMAPI runs outside Polytropos, at the address an earlier setup wrote."""
    router = {"upstreams": {"freellmapi": {**UPSTREAM, "base_url": base_url}, "ollama": OLLAMA}, "routes": ROUTES,
              "classifier": "ollama/qwen3:4b"}
    home = home_with(tmp_home, router, model={"provider": "polytropos-router", "default": "auto"})
    state = State()
    use_shared(state, "freellmapi", str(home), version="", installed_by_us=False)
    set_mode(state, "freellmapi", "external")
    save_state(state)
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    return home


@pytest.mark.parametrize("address, app", [("http://127.0.0.1:31415", False), ("http://192.0.2.5:3001", True)])
def test_setup_again_keeps_the_address_of_an_external_freellmapi(tmp_home, monkeypatch, capsys, address, app):
    """The Windows app seen from WSL, Docker or another host: Enter and --yes keep the address setup wrote before."""
    external_home(tmp_home, monkeypatch, f"{address}/v1")
    monkeypatch.setattr(cli.paths, "freellmapi_desktop_configs", lambda: [tmp_home / "config.json"] * app)
    asked, run = [], FakeRun()
    assert cli.handle(parse("setup"), cli.Effects(run=run, ask=lambda q: asked.append(q) or "")) == 0
    assert asked[0] == f"FreeLLMAPI URL [{address}]: "
    assert cli.handle(parse("setup", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    assert f"FreeLLMAPI URL [{address}]: (--yes: the default)" in capsys.readouterr().out
    assert run.commands() == []


def test_setup_again_follows_a_desktop_app_on_this_machine_that_moved(tmp_home, monkeypatch):
    external_home(tmp_home, monkeypatch, "http://127.0.0.1:31415/v1")
    monkeypatch.setattr(cli.paths, "freellmapi_desktop_configs", lambda: [tmp_home / "config.json"])
    monkeypatch.setattr(cli, "PORT", 31416)  # the port the app saved after 31415 was taken
    run = FakeRun()
    assert cli.handle(parse("setup"), cli.Effects(run=run, ask=lambda q: "")) == 0
    assert run.commands() == [["hermes", "config", "set", R + "upstreams.freellmapi.base_url",
                               "http://127.0.0.1:31416/v1"]]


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
    monkeypatch.setattr(parts.board, "http_get", lambda url, key, timeout: (None, None))  # no FreeLLMAPI answers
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


@pytest.mark.parametrize("platform, tray", [("linux", ""), ("win32", ", or click the tray icon of its desktop app")])
def test_setup_without_the_key_names_freellmapis_dashboard(tmp_home, monkeypatch, capsys, platform, tray):
    monkeypatch.setattr(cli.sys, "platform", platform)
    home_with(tmp_home)
    monkeypatch.delenv("FREELLMAPI_API_KEY", raising=False)
    assert cli.handle(parse("setup"), cli.Effects(run=FakeRun(), ask=no_questions)) == 1
    assert f"FreeLLMAPI's dashboard at http://127.0.0.1:{PORT}{tray}, copy" in capsys.readouterr().out  # [133]


def test_status_points_to_the_tab_but_not_with_yes(tmp_home, monkeypatch, capsys):
    from polytropos import slash
    monkeypatch.setattr(slash, "handle", lambda args: "FreeLLMAPI: healthy on 127.0.0.1:3001")
    assert cli.handle(parse("status"), cli.Effects(run=FakeRun())) == 0
    assert capsys.readouterr().out.rstrip().endswith(cli.DASHBOARD_NEXT)  # [133]
    assert cli.handle(parse("status"), cli.Effects(run=FakeRun(), yes=True)) == 0
    assert cli.DASHBOARD_NEXT not in capsys.readouterr().out  # the tab runs commands with --yes


def local_ollama(monkeypatch):
    """An Ollama that answers at the default address, with llama3.2:3b downloaded."""
    fake = FakeOllama({("GET", "/api/version"): (200, {"version": "0.12.0"}),
                       ("GET", "/api/tags"): (200, {"models": [{"name": "llama3.2:3b", "size": 2_000_000_000}]}),
                       ("GET", "/api/ps"): (200, {"models": []}),
                       ("POST", "/api/show"): (200, {"capabilities": ["completion", "tools"]})})
    monkeypatch.setattr(cli, "OLLAMA_HERE", fake.url)
    monkeypatch.setattr(cli, "_ollama_here", lambda: "0.12.0")
    monkeypatch.setattr(localmodels, "ram", lambda: {"total": None, "available": None})
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    return fake


def setup_sets(answer=None, *flags):
    asked, run = [], FakeRun()
    ask = lambda q: asked.append(q) or (answer if q.startswith("Ollama") else "n")  # noqa: E731
    assert cli.handle(parse("setup", *flags), cli.Effects(run=run, ask=no_questions if flags else ask)) == 0
    return [c[3] for c in run.commands() if c[:3] == ["hermes", "config", "set"]], run, asked


@pytest.mark.parametrize("answer", ["y", "n"])
def test_setup_offers_the_ollama_that_runs_here_to_the_router(tmp_home, monkeypatch, capsys, answer):  # [124]
    home_with(tmp_home)
    with local_ollama(monkeypatch) as ollama:
        keys, run, asked = setup_sets(answer)
    assert "Ollama 0.12.0 runs on this machine. Add it to the router, with its best downloaded model first on the " \
           "simple route? [y/N] " in asked
    out = capsys.readouterr().out
    if answer == "n":
        assert R + "upstreams.ollama" not in keys and "Use local Ollama models" in out
        return
    values = {c[3]: c[4] for c in run.commands() if c[:3] == ["hermes", "config", "set"]}
    assert json.loads(values[R + "upstreams.ollama"]) == {"base_url": f"{ollama.url}/v1", "local": True,
                                                         "runtime": "ollama", "context_window": 32768}
    assert keys.index(R + "upstreams.ollama") < len(keys) - 1 and keys[-1] == R + "routes.simple"  # upstream first
    assert json.loads(values[R + "routes.simple"])[0] == "ollama/llama3.2:3b"
    assert "with ollama/llama3.2:3b first on the simple route" in out


def test_setup_with_yes_leaves_the_ollama_here_out_and_asks_nothing_when_the_router_has_one(tmp_home, monkeypatch,
                                                                                           capsys):
    home_with(tmp_home)
    with local_ollama(monkeypatch):
        keys, _, _ = setup_sets(None, "--yes")
        assert R + "upstreams.ollama" not in keys and "--yes does not answer this" in capsys.readouterr().out
        (tmp_home / ".hermes" / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos-router": {
            "upstreams": {"freellmapi": UPSTREAM, "ollama": OLLAMA}, "routes": ROUTES}}}}))
        keys, _, asked = setup_sets("y")
    assert not [q for q in asked if q.startswith("Ollama")] and R + "upstreams.ollama" not in keys
