"""The demo's memory (scripts/dashboard_demo.py): a notes folder the Memory view draws as a graph and shows in its Notes
folder card, also without Holographic, and a home made before it gets the folder while keeping its own settings."""

import os

import pytest
import yaml

import dashboard_demo as demo
from polytropos import memgraph, notes, recall, vault

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the demo links the plugins and stops with os.killpg")


def config(home):
    return yaml.safe_load((home / "config.yaml").read_text())


def settings(home):
    return config(home)["plugins"]["entries"]["polytropos"]["settings"]


def make_home(tmp_path):
    (tmp_path / "pm").mkdir(exist_ok=True)
    return demo.make_home(tmp_path, "http://127.0.0.1:1", "http://127.0.0.1:2", tmp_path / "pm")


def test_the_demo_home_has_a_notes_folder_the_graph_draws(tmp_path):
    home = make_home(tmp_path)
    mine = settings(home)
    assert mine["vault_index"] == vault.index_name(home)  # what install --only memory --vault would write
    scan = notes.read(home, mine["vault"])
    assert scan["count"] == len(demo.NOTES)
    kinds = [n["kind"] for n in memgraph.build({}, limit=300, scan=scan)["nodes"]]
    assert set(kinds) == {"note", "ghost", "tag"} and kinds.count("ghost") == 5
    assert recall.vault_view(home, config(home))["notes"] == len(demo.NOTES)  # the Notes folder card shows
    (tmp_path / "notes" / "Inbox.md").write_text("Edited in the demo.\n", encoding="utf-8")
    make_home(tmp_path)  # a restart writes the notes only once: an edit stays
    assert (tmp_path / "notes" / "Inbox.md").read_text(encoding="utf-8") == "Edited in the demo.\n"


def test_an_older_demo_home_gets_the_notes_and_keeps_its_settings(tmp_path):
    (tmp_path / "hermes").mkdir()
    (tmp_path / "hermes" / "config.yaml").write_text(yaml.safe_dump(
        {"plugins": {"entries": {"polytropos": {"settings": {"awake": True, "vault": "/x"}}}}}))
    home = make_home(tmp_path)
    assert settings(home) == {"awake": True, "vault": "/x", "vault_index": vault.index_name(home)}


@pytest.mark.parametrize("numpy, reinstalled", [(True, False), (False, True)])
def test_an_older_demo_home_gets_holographics_packages(tmp_path, monkeypatch, numpy, reinstalled):
    home, hermes = tmp_path / "hermes", tmp_path / "bin" / "hermes"
    (home / "plugins" / "holographic").mkdir(parents=True)
    (home / "plugins" / "holographic" / "plugin.yaml").write_text("name: holographic\n")
    (home / "memory_store.db").write_text("")  # seeded before: only the packages are in question
    hermes.parent.mkdir()
    (hermes.parent / "python").write_text("")
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return demo.subprocess.CompletedProcess(command, 0 if numpy or command[0] == str(hermes) else 1, "", "")
    monkeypatch.setattr(demo.subprocess, "run", run)
    demo.seed_memory(home, {}, hermes)
    assert calls[0][-1] == demo.NUMPY
    install = [str(hermes), "plugins", "install", "holographic", "--force", "--enable", "--yes-deps"]
    assert calls[1:] == ([install] if reinstalled else [])
