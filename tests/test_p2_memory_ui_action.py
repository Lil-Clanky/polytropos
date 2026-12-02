"""P2-memory-ui: memory.reindex, the Memory view's "Index the notes again". It says why it cannot run, runs qmd for the
profile's notes index with qmd's output as the job's log, and fails with the exit code when qmd fails. memory.vault
takes only the id of a vault Obsidian lists, and the list is read from Obsidian's own obsidian.json."""

import json
import re
import subprocess
import sys

import pytest

from polytropos import actions, actions_memory_ui, jobs, vault
from test_cli_jobs import wait
from test_memory_graph import home_with_store


def fake_qmd(monkeypatch, code):
    """qmd as a short Python program that prints two lines and ends with `code`; records what was started."""
    started, real = [], subprocess.Popen

    def popen(argv, **kw):
        started.append(argv)
        script = f"print('Indexing 3 notes'); print('Updated 2 of them'); raise SystemExit({code})"
        return real([sys.executable, "-c", script], **kw)
    monkeypatch.setattr(actions_memory_ui.subprocess, "Popen", popen)
    monkeypatch.setattr(actions_memory_ui.shutil, "which", lambda name: "/usr/bin/qmd" if name == "qmd" else None)
    return started


def test_reindex_says_why_it_cannot_run(tmp_path, monkeypatch):
    a = actions.REGISTRY["memory.reindex"]
    assert a.part == "qmd" and a.slow and not a.args
    home, _ = home_with_store(tmp_path)
    assert actions.why_not(a, home) == "This profile has no notes folder"
    other = tmp_path / "other"
    other.mkdir()
    home, _ = home_with_store(other, vault_index="polytropos-abc")
    monkeypatch.setattr(actions_memory_ui.shutil, "which", lambda name: None)
    assert actions.why_not(a, home) == "qmd is not installed"
    monkeypatch.setattr(actions_memory_ui.shutil, "which", lambda name: "/usr/bin/qmd")
    assert actions.why_not(a, home) is None


def test_reindex_runs_qmd_with_its_output_as_the_log(tmp_path, monkeypatch):
    home, _ = home_with_store(tmp_path, vault_index="polytropos-abc")
    started = fake_qmd(monkeypatch, 0)
    view = wait(home, actions.start("memory.reindex", {}, home)["job"])
    assert started == [["/usr/bin/qmd", "--index", "polytropos-abc", "update"]]
    assert view["state"] == "done" and view["result"] == {"index": "polytropos-abc"}
    assert view["lines"] == ["$ qmd --index polytropos-abc update", "Indexing 3 notes", "Updated 2 of them"]


def test_a_failed_reindex_names_its_exit_code(tmp_path, monkeypatch):
    home, _ = home_with_store(tmp_path, vault_index="polytropos-abc")
    fake_qmd(monkeypatch, 3)
    view = wait(home, actions.start("memory.reindex", {}, home)["job"])
    assert view["state"] == "failed" and view["error"] == "qmd ended with exit code 3. The lines above say why."
    assert "Updated 2 of them" in view["lines"]


def registry(place, content):
    place.mkdir(parents=True, exist_ok=True)
    (place / "obsidian.json").write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def test_the_notes_folders_are_the_vaults_obsidian_lists(tmp_home):
    life, work = tmp_home / "Life", tmp_home / "Work notes"
    life.mkdir()
    work.mkdir()
    registry(tmp_home / "Library" / "Application Support" / "obsidian", {"vaults": {
        "a1": {"path": str(life), "ts": 1}, "a2": {"path": str(tmp_home / "gone")}, "a3": "no vault",
        "a4": {"path": "relative/notes"}, "a5": {"path": 7}}})
    registry(tmp_home / "roaming" / "obsidian", {"vaults": {"b1": {"path": str(work)}, "b2": {"path": str(life)}}})
    registry(tmp_home / "xdg" / "obsidian", "{not json")
    registry(tmp_home / ".var" / "app" / "md.obsidian.Obsidian" / "config" / "obsidian", "[]")
    found = vault.obsidian_vaults({"APPDATA": str(tmp_home / "roaming"), "XDG_CONFIG_HOME": str(tmp_home / "xdg")})
    assert found == [{"id": vault.folder_id(life.resolve()), "path": str(life.resolve()), "name": "Life"},
                     {"id": vault.folder_id(work.resolve()), "path": str(work.resolve()), "name": "Work notes"}]
    assert all(re.fullmatch(r"[0-9a-f]{12}", f["id"]) for f in found)
    assert [f["name"] for f in vault.obsidian_vaults({})] == ["Life"]  # Windows and XDG at their defaults: none there


def test_memory_vault_takes_only_the_id_of_a_vault_obsidian_lists(tmp_path, monkeypatch):
    a = actions.REGISTRY["memory.vault"]
    assert a.part == "qmd" and a.slow and a.alone
    for folder in ("../x", "/Users/me/notes", "0123456789AB"):
        with pytest.raises(actions.BadArgs):
            actions.check_args(a, {"folder": folder})
    home, _ = home_with_store(tmp_path)
    monkeypatch.setattr(actions_memory_ui.shutil, "which", lambda name: None)
    assert actions.why_not(a, home) == "qmd is not installed"
    monkeypatch.setattr(actions_memory_ui.shutil, "which", lambda name: "/usr/bin/qmd")
    assert actions.why_not(a, home) is None
    listed = {"id": "0123456789ab", "path": str(tmp_path / "Life"), "name": "Life"}
    monkeypatch.setattr(actions_memory_ui.vault, "obsidian_vaults", lambda: [listed])
    ran = []
    monkeypatch.setattr(jobs.Job, "cli", lambda self, argv: ran.append(argv) or 0)
    view = wait(home, actions.start("memory.vault", {"folder": "ba9876543210"}, home)["job"])
    assert view["state"] == "failed" and ran == []
    assert view["error"] == "That folder is not a vault Obsidian lists on this machine"
    view = wait(home, actions.start("memory.vault", {"folder": "0123456789ab"}, home)["job"])
    assert view["state"] == "done" and view["result"] == {"folder": listed["path"]}
    assert ran == [["vault", listed["path"]]]
