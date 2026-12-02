"""The memory part: Holographic, local embeddings and a notes folder, its doctor checks, and the notes tools."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from polytropos import cli, doctor, vault
from polytropos.state import State, config_changes, load_state, record_config_change, save_state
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
    assert run.commands()[0] == ["hermes", "plugins", "install", "holographic", "--enable"]
    assert sets(run) == {"memory.provider": "holographic", "plugins.hermes-memory-store.prefetch_max_tokens": "500",
                         "plugins.hermes-memory-store.embeddings": "true",
                         "plugins.hermes-memory-store.embedding_url": f"{ollama.url}/v1",
                         "plugins.hermes-memory-store.embedding_model": MODEL,
                         "plugins.hermes-memory-store.embedding_key_env": cli.NO_KEY_VAR}
    assert list(sets(run))[-1] == cli.EMBEDDINGS_ON  # on only once the local address and the empty key are set
    state = load_state()
    assert state.shared["embedding-model"]["installed_by_us"] is False  # it was there: uninstall never deletes it
    assert {"ran": ["hermes", "plugins", "install", "holographic", "--enable"],
            "added": str(home / "plugins" / "holographic")} in state.profiles[str(home)]["integrations"]
    assert ollama.posts == []  # no pull for a model that is there


def test_memory_says_yes_to_holographics_packages_only_when_the_user_did(tmp_home):
    """Hermes prepares a memory provider's Python packages only with --enable, and without a terminal only with
    --yes-deps; Holographic's search by meaning needs numpy."""
    home = home_with(tmp_home)
    for yes, command in ((True, ["hermes", "plugins", "install", "holographic", "--enable", "--yes-deps"]),
                         (False, ["hermes", "plugins", "install", "holographic", "--enable"])):
        run = FakeRun(on={("hermes", "plugins", "install"): holographic_installed(home)})
        cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n", yes=yes))
        assert run.commands()[0] == command
        (home / "plugins" / "holographic" / "plugin.yaml").unlink()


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


def test_memory_takes_its_embeddings_from_the_ollama_that_answers_here(tmp_home, monkeypatch):  # [124]
    with FakeOllama({("GET", "/api/tags"): (200, {"models": [{"name": MODEL}]})}) as ollama:
        home = home_with(tmp_home)  # the router has no Ollama
        monkeypatch.setattr(cli, "OLLAMA_HERE", ollama.url)
        monkeypatch.setattr(cli, "_ollama_here", lambda: "0.12.0")
        run = FakeRun(on={("hermes", "plugins", "install"): holographic_installed(home)})
        assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert sets(run)["plugins.hermes-memory-store.embedding_url"] == f"{ollama.url}/v1"
    assert sets(run)[cli.EMBEDDINGS_ON] == "true" and load_state().shared["embedding-model"]["ollama"] == ollama.url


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
    assert qmd == [["qmd", "--index", index, "collection", "show", "obsidian"],
                   ["qmd", "--index", index, "collection", "add", str(notes.resolve()), "--name", "obsidian",
                    "--mask", "**/*.md"],
                   ["qmd", "--index", index, "update"]]
    assert sets(run)["plugins.entries.polytropos.settings.vault_index"] == index
    assert any(i["ran"][:1] == ["qmd"] for i in load_state().profiles[str(home)]["integrations"])
    assert vault.index_name(tmp_home / "other") != index  # another profile gets another index


def test_vault_sets_only_the_notes_folder(tmp_home, monkeypatch, capsys):
    home = home_with(tmp_home, memory={"provider": "holographic"})
    notes = tmp_home / "notes"
    notes.mkdir()
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/bin/qmd" if name == "qmd" else None)
    run = FakeRun()
    assert cli.handle(parse("vault", str(notes), "--yes"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    index = vault.index_name(home)
    assert [c for c in run.commands() if c[0] == "qmd"] == [
        ["qmd", "--index", index, "collection", "show", "obsidian"],
        ["qmd", "--index", index, "collection", "add", str(notes.resolve()), "--name", "obsidian", "--mask", "**/*.md"],
        ["qmd", "--index", index, "update"]]
    # not Holographic, its recall budget or the embedding model: only the folder and its index
    assert sets(run) == {"plugins.entries.polytropos.settings.vault": str(notes.resolve()),
                         "plugins.entries.polytropos.settings.vault_index": index}
    assert not any(c[:3] == ["hermes", "plugins", "install"] for c in run.commands())
    assert any(i["ran"][:1] == ["qmd"] for i in load_state().profiles[str(home)]["integrations"])
    assert "hermes gateway restart" in capsys.readouterr().out


def test_vault_needs_the_router_that_strips_memories(tmp_home, capsys):
    home_with(tmp_home, router_version="0.3.2")
    run = FakeRun()
    assert cli.handle(parse("vault", str(tmp_home)), cli.Effects(run=run, ask=lambda q: "n")) == 1
    assert "needs the Polytropos router 0.4.0" in capsys.readouterr().out and run.commands() == []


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
    (home / "memory_store.db").write_bytes(b"")  # the facts, which stay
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
    assert str(home / "memory_store.db") in out and "polytropos-abc.sqlite stays without them" in out
    assert (home / "memory_store.db").exists()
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
    ollama = lambda url, h: (200, b'{"version": "0.12.6"}' if url.endswith("/api/version") else tags)  # noqa: E731
    labels = [r.label for r in doctor.check_memory(ctx(tmp_path, ollama))]
    assert labels == ["memory.provider is holographic, but the Holographic plugin is not installed",
                      f"the embedding model {MODEL} is not in Ollama"]
    other = lambda url, h: (404, b"not found")  # noqa: E731 - an embeddings server that is not Ollama
    assert doctor.check_memory(ctx(tmp_path, other))[-1].status == "info"
    assert "does not answer" in doctor.check_memory(ctx(tmp_path, lambda url, h: (0, b"")))[-1].label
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
    assert calls[0] == ["--index", "idx", "search", "-c", "obsidian", "-n", "8", "--json", "--", "lisbon"]
    vault.search("idx", "-n")  # a query that looks like an option stays a query
    assert calls[-1][-2:] == ["--", "-n"]
    note = json.loads(vault.read("idx", "projects/lisbon.md"))
    assert note == {"path": "projects/lisbon.md", "text": "# Trip plan\nLisbon", "cut": False}
    assert calls[-1] == ["--index", "idx", "get", "qmd://obsidian/projects/lisbon.md"]
    asked = len(calls)
    for path in ("../../etc/passwd", "b.md?index=polytropos-bbbb", "qmd://private/secret.md", "/abs.md",
                 "//host/x.md", "a/qmd://private/x.md", "C:\\notes\\x.md"):  # another index or collection, or a disk path
        assert "error" in json.loads(vault.read("idx", path)), path
    assert len(calls) == asked  # none of them reached qmd
    for name in ("C# notes.md", "10:00 standup.md"):  # names Obsidian allows
        assert "error" not in json.loads(vault.read("idx", name)) and calls[-1][-1] == f"qmd://obsidian/{name}"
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


def test_uninstall_switches_embeddings_off_before_their_address_and_key(tmp_home):
    home = home_with(tmp_home)
    keys = [("embedding_url", "http://127.0.0.1:11434/v1"), ("embedding_model", MODEL),
            ("embedding_key_env", cli.NO_KEY_VAR), ("embeddings", True)]
    state = State()
    for key, value in keys:
        record_config_change(state, str(home), cli.MEMORY_STORE + key, None, value)
    save_state(state)
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"hermes-memory-store": dict(keys)}}))
    unsets = lambda run: [c[3] for c in run.commands() if c[:3] == ["hermes", "config", "unset"]]  # noqa: E731
    run = FakeRun(fail=[("hermes", "config", "unset", cli.EMBEDDINGS_ON)])
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=lambda q: "n")) == 1
    assert unsets(run) == [cli.EMBEDDINGS_ON]  # without the address and key, Holographic would turn to OpenAI
    assert len(config_changes(load_state(), str(home))) == 4  # the next uninstall tries all four again
    run = FakeRun()
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert unsets(run)[0] == cli.EMBEDDINGS_ON and len(unsets(run)) == 4


def test_embeddings_that_were_on_never_pair_openais_key_with_the_local_address(tmp_home):
    with FakeOllama({("GET", "/api/tags"): (200, {"models": [{"name": MODEL}]})}) as ollama:
        own = {"embeddings": True, "embedding_url": "https://api.openai.com/v1",
               "embedding_model": "text-embedding-3-small", "embedding_key_env": "OPENAI_API_KEY"}
        home = home_with(tmp_home, ollama=ollama.url, memory={"provider": "holographic"})
        config = yaml.safe_load((home / "config.yaml").read_text())
        config["plugins"]["hermes-memory-store"] = dict(own)  # next to the router's settings
        (home / "config.yaml").write_text(yaml.safe_dump(config))
        (home / "plugins" / "holographic").mkdir(parents=True)
        (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\n")
        run = FakeRun()
        assert cli.handle(parse("install", "--only", "memory"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    written = [k for k in sets(run) if k.startswith(cli.MEMORY_STORE + "embedding")]
    assert written == [cli.MEMORY_STORE + k for k in ("embedding_key_env", "embedding_url", "embedding_model")]
    store = yaml.safe_load((home / "config.yaml").read_text())
    store["plugins"]["hermes-memory-store"].update(embedding_key_env=cli.NO_KEY_VAR, embedding_url=f"{ollama.url}/v1",
                                                    embedding_model=MODEL)  # as the writes left it
    (home / "config.yaml").write_text(yaml.safe_dump(store))
    run = FakeRun()
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=lambda q: "n")) == 0
    restored = [c[3] for c in run.commands() if c[:3] == SET and c[3].startswith(cli.MEMORY_STORE + "embedding")]
    assert restored[-1] == cli.MEMORY_STORE + "embedding_key_env"  # OPENAI_API_KEY only once OpenAI's address is back


def test_forget_names_the_store_and_opens_it_with_holographics_settings(tmp_path, monkeypatch):
    from polytropos import recall
    home = tmp_path / "home"
    chats = home / "holographic-chats"
    chats.mkdir(parents=True)
    for name in ("memory_store.db", "holographic-chats/telegram-200.db"):
        (home / name).write_bytes(b"")
    opened = []

    class Store:
        def __init__(self, path, **kw):
            opened.append((path, kw))

        def forget_fact(self, fact):
            return {"forgotten": True, "scrub": None}

        def close(self):
            pass

    monkeypatch.setattr(recall, "holographic", lambda sub: SimpleNamespace(MemoryStore=Store))
    config = {"plugins": {"hermes-memory-store": {"scope": "chat", "hrr_dim": 2048}}}
    assert recall.names(home, recall.stores(home, config)) == ["memory_store.db", "holographic-chats/telegram-200.db"]
    (chats / "discord-5.db").write_bytes(b"")  # a new chat sorts before telegram: the name still finds it
    recall.forget(home, config, "holographic-chats/telegram-200.db", 7)
    assert opened == [(str(chats / "telegram-200.db"), {"default_trust": 0.5, "hrr_dim": 2048})]
    with pytest.raises(LookupError):
        recall.forget(home, config, "holographic-chats/gone.db", 7)
    with pytest.raises(ValueError):  # Holographic opens no store with this either
        recall.forget(home, {"plugins": {"hermes-memory-store": {"hrr_dim": "big"}}}, "memory_store.db", 7)


def test_the_view_names_entities_and_counts_every_fact(tmp_path, monkeypatch):
    from polytropos import recall
    home = tmp_path / "home"
    home.mkdir()
    (home / "memory_store.db").write_bytes(b"")
    snapshot = {"schema_version": 1, "SNAP": {"limits": {"facts": {"total": 1500, "shown": 1000}}},
                "ENT": [{"id": 3, "name": "Utrecht"}], "FACTS": [{"id": 1, "text": "lives in Utrecht", "ents": [3]}],
                "HIDDEN": []}
    monkeypatch.setattr(recall, "holographic", lambda sub: SimpleNamespace(export_map=lambda *a, **k: snapshot))
    view = recall.view(home, {"memory": {"provider": "holographic"}}, query="utrecht")
    assert view["total"] == 1500 and view["searched"] == 1000 and view["store"] == "memory_store.db"
    assert [(f["id"], f["text"], f["ents"], f["status"]) for f in view["facts"]] == [
        (1, "lives in Utrecht", ["Utrecht"], None)]


@pytest.mark.parametrize("before, commands", [
    ("same", ["show", "update"]),  # set up already: indexed again only
    ("other", ["show", "remove", "add", "update"]),  # another folder before: qmd lets go of it first
])
def test_a_second_vault_replaces_the_folder_qmd_indexes(tmp_home, monkeypatch, before, commands):
    home = home_with(tmp_home, memory={"provider": "holographic"})
    (home / "plugins" / "holographic").mkdir(parents=True)
    (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\n")
    notes = (tmp_home / "notes").resolve()
    notes.mkdir()
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/bin/qmd" if name == "qmd" else None)
    earlier = notes if before == "same" else tmp_home / "old-notes"
    fake = FakeRun()

    def run(argv, **kw):
        done = fake(argv, **kw)
        if argv[3:5] == ["collection", "show"]:
            return SimpleNamespace(returncode=0, stdout=f"Collection: obsidian\n  Path:     {earlier}\n", stderr="")
        return done

    assert cli.handle(parse("install", "--only", "memory", "--vault", str(notes)),
                      cli.Effects(run=run, ask=lambda q: "n")) == 0
    assert [c[4] if c[3] == "collection" else c[3] for c in fake.commands() if c[0] == "qmd"] == commands
