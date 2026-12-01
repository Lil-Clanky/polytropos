"""The memory part: Holographic, local embeddings and a notes folder, its doctor checks, and the notes tools."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from polytropos import cli, doctor, vault
from polytropos.state import State, load_state, save_state
from test_cli import LOCK, FakeRun, parse
from test_guard import Fake as FakeOllama

ROOT = Path(__file__).resolve().parent.parent

MODEL = LOCK["memory"]["embedding_model"]
SET = ["hermes", "config", "set"]


def home_with(tmp_home, router_version="0.4.0", ollama=None, **config):
    home = tmp_home / ".hermes"
    (home / "plugins" / "polytropos-router").mkdir(parents=True)
    (home / "plugins" / "polytropos-router" / "plugin.yaml").write_text(
        f"name: polytropos-router\nversion: {router_version}\n")
    router = {"upstreams": {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1"}},
              "routes": {"complex": ["freellmapi/auto"]}}
    if ollama:
        router["upstreams"]["ollama"] = {"base_url": f"{ollama}/v1", "local": True, "runtime": "ollama",
                                         "context_window": 8192}
        router["routes"]["simple"] = ["ollama/llama3.2:3b", "freellmapi/auto"]
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos-router": router}}, **config}))
    return home


def holographic_installed(home):
    def install(argv):
        (home / "plugins" / "holographic").mkdir(parents=True, exist_ok=True)
        (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\nversion: 0.28.0\n")
    return install


def sets(run):
    return {c[3]: c[4] for c in run.commands() if c[:3] == SET}


def test_memory_needs_the_router_that_strips_memories(tmp_home, capsys):
    home_with(tmp_home, router_version="0.3.2")
    run = FakeRun()
    assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 1
    assert "needs the Polytropos router 0.4.0" in capsys.readouterr().out and run.commands() == []


def test_memory_leaves_another_provider_alone(tmp_home, capsys):
    home_with(tmp_home, memory={"provider": "honcho"})
    run = FakeRun()
    assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 1
    assert "uses the memory provider honcho" in capsys.readouterr().out and run.commands() == []


def test_memory_sets_up_holographic_with_embeddings_from_the_local_ollama(tmp_home):
    with FakeOllama({("GET", "/api/tags"): (200, {"models": [{"name": MODEL}]})}) as ollama:
        home = home_with(tmp_home, ollama=ollama.url)
        run = FakeRun(on={("hermes", "plugins", "install"): holographic_installed(home)})
        assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert run.commands()[0] == ["hermes", "plugins", "install", "holographic"]
    assert sets(run) == {"memory.provider": "holographic", "plugins.hermes-memory-store.prefetch_max_tokens": "500",
                         "plugins.hermes-memory-store.embeddings": "true",
                         "plugins.hermes-memory-store.embedding_url": f"{ollama.url}/v1",
                         "plugins.hermes-memory-store.embedding_model": MODEL,
                         "plugins.hermes-memory-store.embedding_key_env": cli.NO_KEY_VAR}
    state = load_state()
    assert state.shared["embedding-model"]["installed_by_us"] is False  # it was there: uninstall never deletes it
    assert {"ran": ["hermes", "plugins", "install", "holographic"],
            "added": str(home / "plugins" / "holographic")} in state.profiles[str(home)]["integrations"]
    assert ollama.posts == []  # no pull for a model that is there


def test_memory_pulls_the_embedding_model_and_falls_back_to_words_when_that_fails(tmp_home, monkeypatch, capsys):
    with FakeOllama({("POST", "/api/pull"): (200, {"status": "success"})}) as ollama:
        home = home_with(tmp_home, ollama=ollama.url)
        answers = iter([False, True])
        monkeypatch.setattr(cli, "_ollama_has", lambda root, model: next(answers))
        run = FakeRun(on={("hermes", "plugins", "install"): holographic_installed(home)})
        assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
        assert ollama.posts == [("/api/pull", {"model": MODEL, "stream": False})]
        assert load_state().shared["embedding-model"]["installed_by_us"] is True
        monkeypatch.setattr(cli, "_ollama_has", lambda root, model: False)  # a pull that did not take
        run = FakeRun()
        assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert "finds facts by their words only" in capsys.readouterr().out


def test_memory_without_a_local_ollama_uses_words_only(tmp_home):
    home = home_with(tmp_home)
    run = FakeRun(on={("hermes", "plugins", "install"): holographic_installed(home)})
    assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert "plugins.hermes-memory-store.embeddings" not in sets(run)


def test_memory_is_never_part_of_all_optional_and_asks_otherwise(tmp_home, monkeypatch):
    home_with(tmp_home)
    asked = []
    monkeypatch.setattr(cli, "_install_memory", lambda *a: asked.append("installed") or True)
    monkeypatch.setattr(cli, "_install_program", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_ponytail", lambda *a, **k: None)
    monkeypatch.setattr(cli.sys, "platform", "win32")  # FreeLLMAPI is the desktop app: nothing to build
    monkeypatch.setattr(cli.platform, "machine", lambda: "AMD64")
    cli.handle(parse("install", "--all-optional"), cli.Effects(run=FakeRun(), ask=lambda q: asked.append(q) or "n"))
    assert "installed" not in asked and any("Set up memory" in q for q in asked if q != "installed")


def test_a_vault_is_indexed_in_this_profiles_own_qmd_index(tmp_home, monkeypatch):
    home = home_with(tmp_home, memory={"provider": "holographic"})
    (home / "plugins" / "holographic").mkdir(parents=True)
    (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\n")
    notes = tmp_home / "notes"
    notes.mkdir()
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/bin/qmd" if name == "qmd" else None)
    run = FakeRun()
    assert cli.handle(parse("install", "--only", "memory", "--vault", str(notes)),
                      cli.Effects(run=run, ask=lambda q: "n")) == 0
    index = vault.index_name(home)
    qmd = [c for c in run.commands() if c[0] == "qmd"]
    assert qmd == [["qmd", "--index", index, "collection", "list"],
                   ["qmd", "--index", index, "collection", "add", str(notes.resolve()), "--name", "obsidian",
                    "--mask", "**/*.md"],
                   ["qmd", "--index", index, "update"]]
    assert sets(run)["plugins.entries.polytropos.settings.vault_index"] == index
    assert any(i["ran"][:1] == ["qmd"] for i in load_state().profiles[str(home)]["integrations"])
    assert vault.index_name(tmp_home / "other") != index  # another profile gets another index


def test_install_asks_for_the_notes_folder_when_none_is_named(tmp_home, monkeypatch):
    home = home_with(tmp_home, memory={"provider": "holographic"})
    (home / "plugins" / "holographic").mkdir(parents=True)
    (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\n")
    notes = tmp_home / "notes"
    notes.mkdir()
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/bin/qmd" if name == "qmd" else None)
    run = FakeRun()
    answer = lambda q: str(notes) if "folder of Markdown notes" in q else "n"  # noqa: E731
    assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=answer)) == 0
    assert sets(run)["plugins.entries.polytropos.settings.vault"] == str(notes.resolve())


def test_uninstall_removes_holographic_and_the_collection_but_keeps_the_facts(tmp_home, capsys):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    state = State()
    state.profiles[str(home)] = {"integrations": [
        {"ran": ["hermes", "plugins", "install", "holographic"], "added": str(home / "plugins" / "holographic")},
        {"ran": ["qmd", "--index", "polytropos-abc", "collection", "add", "/n", "--name", "obsidian"],
         "added": "qmd:polytropos-abc:obsidian"}]}
    state.shared["embedding-model"] = {"installed_by_us": True, "profiles": [str(home)], "version": MODEL,
                                       "ollama": "http://127.0.0.1:9"}
    save_state(state)
    run = FakeRun()
    asked = []
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=lambda q: asked.append(q) or "n")) == 0
    assert ["hermes", "plugins", "remove", "holographic"] in run.commands()
    assert ["qmd", "--index", "polytropos-abc", "collection", "remove", "obsidian"] in run.commands()
    out = capsys.readouterr().out
    assert "memory_store.db" in out and "polytropos-abc.sqlite" in out
    assert asked == [f"Delete the embedding model {MODEL} from Ollama? [y/N] "] and "stays in Ollama" in out


def ctx(home, http=lambda url, headers: (None, b"")):
    return SimpleNamespace(hermes_home=home, http_get=http)


def test_the_doctor_warns_about_a_secret_in_the_built_in_memory_by_file_name_only(tmp_path, monkeypatch):
    (tmp_path / "memories").mkdir()
    (tmp_path / "memories" / "MEMORY.md").write_text("my key is sk-live-1234567890")
    (tmp_path / "memories" / "USER.md").write_text("likes tea")
    monkeypatch.setattr(doctor, "_redact", lambda: lambda text: text.replace("sk-live-1234567890", "[REDACTED]"))
    results = doctor.check_memory(ctx(tmp_path))
    assert [r.label for r in results] == ["MEMORY.md may hold a secret, and it goes to every model with each turn"]
    assert "sk-live" not in json.dumps([vars(r) for r in results])
    monkeypatch.setattr(doctor, "_redact", lambda: None)  # outside Hermes: no finder, no claim
    assert doctor.check_memory(ctx(tmp_path)) == []


def test_the_doctor_checks_holographic_and_its_embedding_model(tmp_path):
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({"memory": {"provider": "holographic"}, "plugins": {
        "hermes-memory-store": {"embeddings": "on", "embedding_model": MODEL,
                                "embedding_url": "http://127.0.0.1:11434/v1"}}}))
    tags = json.dumps({"models": [{"name": "llama3.2:3b"}]}).encode()
    labels = [r.label for r in doctor.check_memory(ctx(tmp_path, lambda url, h: (200, tags)))]
    assert labels == ["memory.provider is holographic, but the Holographic plugin is not installed",
                      f"the embedding model {MODEL} is not in Ollama"]
    assert doctor.check_memory in doctor.CHECKS


def test_the_notes_tools_search_and_read_through_qmd(monkeypatch):
    calls = []

    def fake(args, timeout=30):
        calls.append(args)
        if args[2] == "search":
            hits = [{"file": "qmd://obsidian/projects/lisbon.md?index=x", "title": "Trip plan",
                     "snippet": "@@ -1,3 @@ (0 before)\n# Trip plan\nLisbon in May"}]
            return SimpleNamespace(returncode=0, stdout=json.dumps(hits))
        return SimpleNamespace(returncode=0, stdout="qmd://obsidian/projects/lisbon.md  #c7\n---\n\n1: # Trip plan\n2: Lisbon\n")

    monkeypatch.setattr(vault, "qmd", fake)
    found = json.loads(vault.search("idx", "lisbon"))
    assert found == {"results": [{"path": "projects/lisbon.md", "title": "Trip plan",
                                  "excerpt": "# Trip plan\nLisbon in May"}]}
    assert calls[0] == ["--index", "idx", "search", "lisbon", "-c", "obsidian", "-n", "8", "--json"]
    note = json.loads(vault.read("idx", "projects/lisbon.md"))
    assert note == {"path": "projects/lisbon.md", "text": "# Trip plan\nLisbon", "cut": False}
    assert "error" in json.loads(vault.read("idx", "../../etc/passwd"))
    assert "error" in json.loads(vault.search("idx", "  "))


def test_the_router_withholds_the_notes_tools_from_cloud_models():
    from polytropos_router import memory
    assert {"notes_search", "notes_read"} <= memory.TOOLS


def test_the_tools_exist_only_with_a_vault(monkeypatch):
    import polytropos
    registered = []
    ctx_ = SimpleNamespace(register_cli_command=lambda *a, **k: None, register_command=lambda *a, **k: None,
                           register_hook=lambda *a, **k: None, register_tool=lambda **k: registered.append(k["name"]),
                           get_config=lambda key, default=None: None)
    polytropos.register(ctx_)
    assert registered == []
    ctx_.get_config = lambda key, default=None: "polytropos-abc" if key == "vault_index" else default
    polytropos.register(ctx_)
    assert registered == ["notes_search", "notes_read"]


def test_the_tab_indexes_the_notes_again_in_its_own_process(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    import importlib.util
    import sys
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location(
        "polytropos_plugin_api_memory_test", ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    assert client.post("/memory/reindex").status_code == 404  # no notes folder in this profile
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos": {"settings": {
        "vault_index": "polytropos-abc"}}}}}))
    monkeypatch.setattr(api.shutil, "which", lambda name: None)
    assert client.post("/memory/reindex").status_code == 409
    started = []
    monkeypatch.setattr(api.shutil, "which", lambda name: "/usr/bin/qmd")
    monkeypatch.setattr(api.subprocess, "Popen", lambda argv, **kw: started.append(argv) or SimpleNamespace(
        poll=lambda: None))
    assert client.post("/memory/reindex").json() == {"reindexing": True}
    assert started == [["/usr/bin/qmd", "--index", "polytropos-abc", "update"]]
    assert client.post("/memory/reindex").status_code == 409  # one run per profile at a time
