"""The local models package's actions and routes: ollama.add_local, llamacpp.add_local, ollama.pull and
ollama.delete as jobs, canary.run on one model [7], the router taking a test run here over the matrix, Hermes's
llama.cpp key, and the dashboard's routes. No network: Ollama, Hermes and stack-canary are fakes."""

import importlib.util
import plistlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from polytropos import actions, board, cli, localmodels as lm, programs, state
from polytropos import actions_local_models as alm
from polytropos.jobs import JobError
from polytropos_router.config import parse_config
from test_canary_cli import FAKE_CANARY, ROUTER, SECRET, fake_canary  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parent.parent
GB = 1024**3
INFO = {"llama.block_count": 28, "llama.attention.head_count_kv": 8, "llama.embedding_length": 3072,
        "llama.attention.head_count": 24}


class Job:
    def __init__(self, home):
        self.home, self.lines = home, []

    def say(self, line):
        self.lines.append(line)


@pytest.fixture
def hermes(tmp_home, monkeypatch):
    """A profile with Hermes's config functions as stand-ins, and an Ollama that answers with two models."""
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom"}}))
    hc = type(sys)("hermes_cli.config")
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = lambda config: (home / "config.yaml").write_text(yaml.safe_dump(config))
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", hc)
    models = [{"name": "llama3.2:3b", "size": 2 * GB}, {"name": "nomic-embed-text:latest", "size": 274 * 1024**2}]

    def get(url, key=None, timeout=3.0):
        if url.endswith("/api/version"):
            return 200, {"version": "0.40.16"}
        if url.endswith("/api/tags"):
            return 200, {"models": models}
        return (200, {"models": []}) if url.endswith("/api/ps") else (None, None)

    def post(url, body, timeout=3.0):
        caps = ["embedding"] if "embed" in body["model"] else ["completion", "tools"]
        return {"model_info": INFO, "capabilities": caps}
    monkeypatch.setattr(board, "http_get", get)
    monkeypatch.setattr(board, "http_post", post)
    monkeypatch.setattr(lm, "ram", lambda: {"total": 32 * GB, "available": 20 * GB})
    return home


def router_section(home):
    return yaml.safe_load((home / "config.yaml").read_text())["plugins"]["entries"]["polytropos-router"]


def test_the_new_actions_are_registered_with_their_arguments():
    for action_id in ("ollama.add_local", "ollama.pull", "ollama.delete", "llamacpp.add_local", "ollama.start"):
        assert action_id in actions.REGISTRY
    add = actions.REGISTRY["ollama.add_local"]
    assert actions.check_args(add, {"url": "http://127.0.0.1:11434", "window": 32768, "model": "none"})
    for bad in ({"url": "http://192.168.1.5:11434"}, {"window": True}, {"window": 1000}, {"model": "--all"}):
        with pytest.raises(actions.BadArgs):
            actions.check_args(add, bad)
    with pytest.raises(actions.BadArgs, match="such as http://127.0.0.1:11434"):
        actions.check_args(add, {"url": "https://example.com"})
    canary_run = actions.REGISTRY["canary.run"]
    assert actions.check_args(canary_run, {"model": "ollama/qwen3:8b"}) == {"model": "ollama/qwen3:8b"}
    with pytest.raises(actions.BadArgs, match="upstream/model"):
        actions.check_args(canary_run, {"model": "-x"})
    assert actions.REGISTRY["ollama.start"].platforms == ("darwin",)


def test_add_ollama_writes_the_upstream_the_defaults_and_the_best_model(hermes):
    job = Job(hermes)
    result = alm.add_ollama({}, job)
    assert result == {"upstream": "ollama", "url": "http://127.0.0.1:11434", "window": 32768,
                      "slot": "ollama/llama3.2:3b", "changed": ["upstreams", "routes", "classifier"]}
    section = router_section(hermes)
    assert section["upstreams"]["ollama"] == {"base_url": "http://127.0.0.1:11434/v1", "local": True,
                                              "runtime": "ollama", "context_window": 32768}
    assert section["upstreams"]["freellmapi"]["api_key_env"] == "FREELLMAPI_API_KEY"
    assert section["routes"] == {"simple": ["ollama/llama3.2:3b", "freellmapi/auto:fast"],
                                 "complex": ["freellmapi/auto:smart"]}
    assert section["classifier"] == "freellmapi/auto:fast"  # set upstreams and a missing classifier means none
    assert "first on the simple route" in job.lines[-1]
    keys = [c["key"] for c in state.load_state().profiles[str(hermes)]["config_changes"]]
    assert keys == [f"plugins.entries.polytropos-router.{k}" for k in ("upstreams", "routes", "classifier")]
    again = Job(hermes)
    assert alm.add_ollama({"model": "none"}, again)["changed"] == []
    assert again.lines[-1].startswith("Nothing changed")


def test_add_ollama_refuses_a_model_that_is_not_downloaded(hermes):
    with pytest.raises(JobError, match="qwen3:8b is not downloaded"):
        alm.add_ollama({"model": "qwen3:8b"}, Job(hermes))
    assert "plugins" not in yaml.safe_load((hermes / "config.yaml").read_text())


def test_add_ollama_says_how_to_start_or_install_ollama(hermes, monkeypatch):
    monkeypatch.setattr(board, "http_get", lambda url, key=None, timeout=3.0: (None, None))
    with pytest.raises(JobError, match="Nothing answers at http://127.0.0.1:11434. Start Ollama, or install it"):
        alm.add_ollama({}, Job(hermes))


def test_add_local_writes_the_port_freellmapi_uses_now(hermes, monkeypatch):
    """The router module took FreeLLMAPI's port when it was imported; the desktop app may have moved since."""
    monkeypatch.setattr(board.paths, "freellmapi_port", lambda: 31416)
    alm.add_ollama({"model": "none"}, Job(hermes))
    assert router_section(hermes)["upstreams"]["freellmapi"]["base_url"] == "http://127.0.0.1:31416/v1"


def test_add_llamacpp_uses_hermes_server_and_writes_no_key(hermes, monkeypatch):
    monkeypatch.setattr(board.paths, "freellmapi_port", lambda: 31416)
    server = {"url": "http://127.0.0.1:18434", "answers": True,
              "models": [{"id": "qwen3-4b", "state": "loaded", "window": 16384}]}
    monkeypatch.setattr(lm, "hermes_server", lambda: server)
    result = alm.add_llamacpp({}, Job(hermes))
    assert (result["upstream"], result["slot"], result["window"]) == ("llamacpp", "llamacpp/qwen3-4b", 16384)
    up = router_section(hermes)["upstreams"]["llamacpp"]
    assert up == {"base_url": "http://127.0.0.1:18434/v1", "local": True, "runtime": "llamacpp", "context_window": 16384}
    assert router_section(hermes)["upstreams"]["freellmapi"]["base_url"] == "http://127.0.0.1:31416/v1"
    monkeypatch.setattr(lm, "hermes_server", lambda: None)
    with pytest.raises(JobError, match="not running"):
        alm.add_llamacpp({}, Job(hermes))


def test_add_llamacpp_never_gives_more_window_than_hermes_does(hermes, monkeypatch):
    server = {"url": "http://127.0.0.1:18434", "answers": True,
              "models": [{"id": "qwen3-4b", "state": "unloaded", "window": 8192},  # from Hermes's presets
                         {"id": "gemma-3-1b", "state": "unloaded", "window": None}]}
    monkeypatch.setattr(lm, "hermes_server", lambda: server)
    assert alm.add_llamacpp({"window": 32768}, Job(hermes))["window"] == 8192  # a longer prompt would be refused
    assert alm.add_llamacpp({"model": "qwen3-4b", "window": 8192}, Job(hermes))["window"] == 8192
    with pytest.raises(JobError, match="cannot tell which window Hermes gives"):
        alm.add_llamacpp({"model": "gemma-3-1b"}, Job(hermes))
    assert alm.add_llamacpp({"model": "gemma-3-1b", "window": 16384}, Job(hermes))["window"] == 16384  # as asked


def test_pull_stops_before_a_download_that_will_not_fit(hermes, monkeypatch):
    pulled = []
    monkeypatch.setattr(lm, "registry_model", lambda name: {"size": 40 * GB, "info": {}})
    monkeypatch.setattr(lm, "pull", lambda root, name, say: pulled.append(name))
    monkeypatch.setattr(alm.guard, "ollama_loaded", lambda root: [])
    job = Job(hermes)
    with pytest.raises(JobError, match="will not fit this machine at a 32,768-token window, so nothing was"):
        alm.pull({"model": "llama3.3:70b"}, job)
    assert pulled == [] and "42.9 GB to download" in job.lines[0]
    monkeypatch.setattr(lm, "registry_model", lambda name: {"size": 2 * GB, "info": INFO})
    done = alm.pull({"model": "llama3.2:3b"}, Job(hermes))
    assert pulled == ["llama3.2:3b"] and done["verdict"] == "fits" and done["window"] == 32768


def test_pull_counts_the_context_at_the_window_before_the_download(hermes, monkeypatch):
    """The weights fit, their context at the window does not: refused before a byte comes down, with a window that
    fits named, and downloaded at that window [p2-local-models]."""
    pulled = []
    monkeypatch.setattr(lm, "registry_model", lambda name: {"size": 20 * GB, "info": INFO})
    monkeypatch.setattr(lm, "pull", lambda root, name, say: pulled.append(name))
    monkeypatch.setattr(alm.guard, "ollama_loaded", lambda root: [])
    job = Job(hermes)
    with pytest.raises(JobError, match="at a 131,072-token window"):
        alm.pull({"model": "qwen3:32b", "window": 131072}, job)
    assert pulled == [] and "With a window of 65,536 tokens it fits." in job.lines[1]
    done = alm.pull({"model": "qwen3:32b", "window": 65536}, Job(hermes))
    assert pulled == ["qwen3:32b"] and (done["verdict"], done["window"]) == ("tight", 65536)
    with pytest.raises(actions.BadArgs):
        actions.check_args(actions.REGISTRY["ollama.pull"], {"model": "qwen3:32b", "window": 1000})


def test_delete_refuses_a_model_the_routes_the_classifier_or_memory_recall_use(hermes, monkeypatch):
    alm.add_ollama({}, Job(hermes))
    deleted = []
    monkeypatch.setattr(lm, "delete", lambda root, name: deleted.append(name) or True)
    with pytest.raises(JobError, match="simple #1"):
        alm.delete({"model": "llama3.2:3b"}, Job(hermes))
    config = yaml.safe_load((hermes / "config.yaml").read_text())
    config["plugins"]["hermes-memory-store"] = {"embeddings": "on", "embedding_model": "nomic-embed-text"}
    config["plugins"]["entries"]["polytropos-router"]["classifier"] = "ollama/qwen3:8b"
    (hermes / "config.yaml").write_text(yaml.safe_dump(config))
    with pytest.raises(JobError, match="Memory recall searches by meaning with nomic-embed-text:latest"):
        alm.delete({"model": "nomic-embed-text:latest"}, Job(hermes))
    with pytest.raises(JobError, match="classifier runs on qwen3:8b"):
        alm.delete({"model": "qwen3:8b"}, Job(hermes))
    assert deleted == []
    config["plugins"]["hermes-memory-store"]["embeddings"] = "off"  # recall finds facts by their words only
    (hermes / "config.yaml").write_text(yaml.safe_dump(config))
    alm.delete({"model": "nomic-embed-text:latest"}, Job(hermes))
    assert deleted == ["nomic-embed-text:latest"]


def test_delete_says_when_ollama_lacks_the_model_or_fails(hermes, monkeypatch):
    alm.add_ollama({}, Job(hermes))
    monkeypatch.setattr(lm, "delete", lambda root, name: False)
    with pytest.raises(JobError, match="Ollama has no model qwen3:8b"):
        alm.delete({"model": "qwen3:8b"}, Job(hermes))

    def broken(root, name):
        raise RuntimeError("Ollama answered HTTP 500")
    monkeypatch.setattr(lm, "delete", broken)
    with pytest.raises(JobError, match="Ollama could not delete qwen3:8b: Ollama answered HTTP 500"):
        alm.delete({"model": "qwen3:8b"}, Job(hermes))


def test_start_ollama_writes_its_agent_for_the_machine_not_the_profile(hermes, tmp_home, monkeypatch):
    binary = tmp_home / ".local" / "bin" / "ollama"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    ran, answer = [], SimpleNamespace(returncode=0, stderr="")
    monkeypatch.setattr(alm.subprocess, "run", lambda argv, **kw: ran.append(argv) or answer)
    monkeypatch.setattr(alm.os, "getuid", lambda: 501, raising=False)
    job = Job(hermes)
    out = alm.start_ollama({}, job)
    assert out == {"plist": str(programs.ollama_agent())}
    agent = plistlib.loads(programs.ollama_agent().read_bytes())
    assert agent["Label"] == programs.OLLAMA_AGENT and agent["ProgramArguments"] == [str(binary), "serve"]
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] == {"SuccessfulExit": False}
    assert ran == [["launchctl", "bootout", f"gui/501/{programs.OLLAMA_AGENT}"],  # an older one
                   ["launchctl", "bootstrap", "gui/501", out["plist"]]]
    assert job.lines == ["Ollama runs, and starts again at every login."]
    assert str(hermes) not in state.load_state().profiles  # no profile's uninstall deletes what another one uses
    answer.returncode, answer.stderr = 5, "Bootstrap failed: 5: Input/output error"
    with pytest.raises(JobError, match="launchctl could not start Ollama: Bootstrap failed"):
        alm.start_ollama({}, Job(hermes))


# --- canary.run on one model, local ones too [7]

def test_canary_run_tests_a_local_model_not_in_any_route(fake_canary):  # noqa: F811
    results = cli.run_canary(parse_config(ROUTER), slots=["ollama/qwen3:8b"])
    assert results == {"ollama/qwen3:8b": "pass"}
    [call] = fake_canary()
    argv = call["argv"]
    assert argv[argv.index("--openai-endpoint") + 1] == "http://127.0.0.1:43002/v1"
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "--model"] == ["qwen3:8b"]
    assert "--api-key-env" not in argv


def test_canary_run_gives_hermes_llamacpp_server_its_key_through_the_environment(fake_canary, monkeypatch):  # noqa: F811
    from polytropos._shared import hermes_runtime
    monkeypatch.setattr(hermes_runtime, "managed", lambda: ("http://127.0.0.1:43003", "sk-runtime-test-value"))
    cfg = parse_config({**ROUTER, "upstreams": {**ROUTER["upstreams"], "llamacpp": {
        "base_url": "http://127.0.0.1:43003/v1", "local": True, "runtime": "llamacpp"}, "other": {
        "base_url": "http://127.0.0.1:43004/v1", "local": True, "runtime": "llamacpp"}}})
    assert cli.run_canary(cfg, slots=["llamacpp/qwen3-4b", "other/qwen3-4b"]) == {"llamacpp/qwen3-4b": "pass",
                                                                                 "other/qwen3-4b": "pass"}
    own, other = (call["argv"] for call in fake_canary())
    assert own[own.index("--api-key-env") + 1] == "POLYTROPOS_RUNTIME_KEY"
    assert "--api-key-env" not in other  # another llama.cpp server on this machine never gets Hermes's key
    assert "sk-runtime-test-value" not in " ".join(own + other)


def test_the_canary_action_passes_the_model(tmp_home, monkeypatch):
    ran = []
    job = SimpleNamespace(home=tmp_home, cli=lambda argv: ran.append(argv) or 0, say=lambda line: None)
    assert actions.REGISTRY["canary.run"].run({"model": "ollama/qwen3:8b"}, job) == {"exit_code": 0}
    assert actions.REGISTRY["canary.run"].run({}, job) == {"exit_code": 0}
    assert ran == [["canary", "run", "--model", "ollama/qwen3:8b"], ["canary", "run"]]


def test_the_router_takes_a_test_here_over_the_matrix_for_a_local_model():
    from polytropos_router.client import RouterClient, _runtime_key
    from polytropos_router.config import Slot
    cfg = parse_config(ROUTER)
    client = RouterClient(cfg, guard_read=lambda: None, env_lookup={}.get, runtime_version=lambda up: "0.40.16")
    matrix = lambda: SimpleNamespace(verdict=lambda version, model: "pass")  # noqa: E731
    slot = Slot("ollama", "llama3.2:3b")
    assert client._canary_ok(slot, matrix, dict)
    assert not client._canary_ok(slot, matrix, lambda: {"ollama/llama3.2:3b": "fail"})
    failing = lambda: SimpleNamespace(verdict=lambda version, model: "fail")  # noqa: E731
    assert client._canary_ok(slot, failing, lambda: {"ollama/llama3.2:3b": "pass"})
    assert _runtime_key(cfg.upstreams["ollama"]) is None


def test_the_router_asks_hermes_for_its_llamacpp_servers_key(monkeypatch):
    from polytropos_router.client import _runtime_key
    from polytropos_router.config import Upstream
    endpoint = type(sys)("hermes_cli.local_runtime.endpoint")
    endpoint.managed_root = lambda: ("http://127.0.0.1:18434", "sk-managed-test")
    for name in ("hermes_cli", "hermes_cli.local_runtime"):
        monkeypatch.setitem(sys.modules, name, type(sys)(name))
    monkeypatch.setitem(sys.modules, "hermes_cli.local_runtime.endpoint", endpoint)
    for here in ("http://127.0.0.1:18434/v1", "http://127.0.0.1:18434/", "HTTP://127.0.0.1:18434/v1/"):
        assert _runtime_key(Upstream("llamacpp", here, local=True, runtime="llamacpp")) == "sk-managed-test", here
    for elsewhere in ("http://127.0.0.1:18435/v1", "http://192.168.1.9:18434/v1", "https://127.0.0.1:18434/v1",
                      "http://127.0.0.1:18434/v2"):  # any other server, here or on the network, gets none
        assert _runtime_key(Upstream("other", elsewhere, local=True, runtime="llamacpp")) is None, elsewhere
    assert _runtime_key(Upstream("x", "http://127.0.0.1:1/v1", api_key_env="K", runtime="llamacpp")) is None
    endpoint.managed_root = lambda: None  # Hermes runs no local model now
    assert _runtime_key(Upstream("llamacpp", "http://127.0.0.1:18434/v1", local=True, runtime="llamacpp")) is None


# --- the routes

@pytest.fixture
def api(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_local_models",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app = fastapi.FastAPI()
    app.include_router(module.router, prefix="/api")
    return SimpleNamespace(client=TestClient(app), api=module, home=home)


def test_routes_answer_from_the_boards_and_check_the_model_name(api, monkeypatch):
    lmod = api.api.localmodels
    monkeypatch.setattr(lmod, "local_board", lambda cfg, config: {"runtimes": [], "models": [], "problems": []})
    monkeypatch.setattr(lmod, "cloud_board",
                        lambda cfg, key, everything, get, root: {"available": True, "all": everything})
    monkeypatch.setattr(lmod, "machine", lambda home: {"platform": "linux", "home": str(home)})
    monkeypatch.setattr(lmod, "download_advice", lambda home, model, root, window: {"model": model, "window": window})
    assert api.client.get("/api/local-models").json() == {"runtimes": [], "models": [], "problems": []}
    assert api.client.get("/api/cloud-models?all=true").json() == {"available": True, "all": True}
    assert api.client.get("/api/machine").json()["home"] == str(api.home)
    # without a window, the one the router gives Ollama's models; without an Ollama upstream, the one it would get
    assert api.client.get("/api/ollama/advice?model=qwen3:8b").json() == {"model": "qwen3:8b", "window": 32768}
    assert api.client.get("/api/ollama/advice?model=qwen3:8b&window=8192").json()["window"] == 8192
    bad = api.client.get("/api/ollama/advice?model=--rm")
    assert bad.status_code == 400 and "model" in bad.json()["detail"]
    odd = api.client.get("/api/ollama/advice?model=qwen3:8b&window=1000")
    assert odd.status_code == 400 and "window" in odd.json()["detail"]


def test_the_model_boards_start_again_once_config_yaml_changes(api, monkeypatch):
    """A route, a window or memory recall's model saved in Settings, from the Models view or by hand shows at once,
    not after the cache."""
    made = []
    monkeypatch.setattr(api.api.localmodels, "local_board", lambda cfg, config: made.append(config) or len(made))
    (api.home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom"}}))
    assert [api.client.get("/api/local-models").json() for _ in range(2)] == [1, 1]  # the second from the cache
    (api.home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom"}, "plugins": {
        "hermes-memory-store": {"embeddings": "on", "embedding_model": "nomic-embed-text"}}}))
    assert api.client.get("/api/local-models").json() == 2
    assert made[1]["plugins"]["hermes-memory-store"]["embedding_model"] == "nomic-embed-text"
