"""P2-memory-ui: memory.reindex, the Memory view's "Index the notes again". It says why it cannot run, runs qmd for the
profile's notes index with qmd's output as the job's log, and fails with the exit code when qmd fails."""

import subprocess
import sys

from polytropos import actions, actions_memory_ui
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
