"""The post_tool_call ledger behind tests after the last change and reuse % (docs/dev/ponytail.md): ponytail's band
rules, ported, and a hook that stores no command output and no file content."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from polytropos import ponytail_ledger as pl

git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def test_the_ported_rules():
    assert pl.is_code("src/app.py") and pl.is_code("web/x.tsx") and not pl.is_code("README.md")
    assert pl.is_source("src/app.py") and not pl.is_source("tests/test_app.py") and not pl.is_source("a/b.test.ts")
    assert not pl.is_source("node_modules/x/index.js") and not pl.is_source("src/types.d.ts")
    assert pl.defs_in("a.py", "def run():\nasync def fetch_all():\nclass Store:\n    def inner():") == {
        "run", "fetch_all", "Store"}
    assert pl.defs_in("a.ts", "export const useThing = 1\nfunction helper() {}\n") == {"useThing", "helper"}
    assert pl.known_defs("src/a.py:1:def load_rows():\ntests/test_a.py:3:def test_x():\nsrc/b.go:9:func Parse() {") == {
        "load_rows", "Parse"}
    assert pl.calls_in("x = load_rows(path)\nrun()\nmine()", {"load_rows", "run", "mine"}, {"mine"}) == {"load_rows"}
    assert pl.added_lines("a\nb", "a\nc\nd") == "c\nd"
    assert pl.percent(1, 1) is None and pl.percent(2, 1) == 67 and pl.percent(0, 3) == 0


@pytest.mark.parametrize("command, hit", [("pytest -q", True), ("python -m pytest tests", True), ("npm test", True),
                                          ("npm run test", True), ("go test ./...", True), ("cargo test", True),
                                          ("ls tests", False), ("echo pytester", False), ("git status", False)])
def test_test_commands(command, hit):
    assert bool(pl.TEST_CMD.search(command)) is hit


def test_test_counts():
    assert pl.test_counts("===== 12 passed, 1 failed in 0.4s =====") == {"passed": 12, "failed": 1}
    assert pl.test_counts("  14 passing (2s)\n  2 failing") == {"passed": 14, "failed": 2}
    assert pl.test_counts("ℹ pass 9\nℹ fail 0") == {"passed": 9, "failed": 0}
    assert pl.test_counts("ok") == {"passed": None, "failed": None}


def test_tests_after_the_last_change_per_chat():
    rows = [{"t": 1, "s": "a", "k": "edit", "new": ["x"], "used": []},
            {"t": 2, "s": "a", "k": "test", "ok": False, "passed": 3, "failed": 1},
            {"t": 3, "s": "b", "k": "test", "ok": True, "passed": 5, "failed": None},
            {"t": 4, "s": "b", "k": "edit", "new": [], "used": ["y", "z", "x"]},
            {"t": 5, "s": "c", "k": "edit", "new": ["q"], "used": ["q"]}]
    got = pl.by_chat(rows)
    assert got["a"]["tests"] == {"state": "fail", "passed": 3, "failed": 1, "time": 2}
    assert got["b"]["tests"]["state"] == "stale" and got["b"]["reused"] == 3 and got["b"]["reuse"] == 100
    assert got["c"]["tests"]["state"] == "none" and got["c"]["reused"] == 0  # its own name is no reuse
    assert set(pl.by_chat(rows, {"a": "chat", "b": None}.get)) == {"chat"}


def test_a_v4a_patch_gives_each_files_before_and_after():
    patch = "\n".join(["*** Begin Patch", "*** Update File: src/a.py", "@@ def run", " def run():", "-    return 1",
                       "+    return load_rows()", "*** Add File: src/b.py", "+def fresh():", "+    pass",
                       "*** Delete File: src/c.py", "*** Update File: src/d.py", "*** Move to: src/e.py", "+x = 1",
                       "*** End Patch"])
    assert pl.v4a_files(patch) == [("src/a.py", "def run():\n    return 1", "def run():\n    return load_rows()"),
                                   ("src/b.py", "", "def fresh():\n    pass"), ("src/e.py", "", "x = 1")]


def test_a_test_run_is_counted_without_its_output(tmp_home):
    home = tmp_home / ".hermes"
    home.mkdir()
    secret_output = "SECRET-LINE in the output\n===== 4 passed in 0.1s ====="
    pl.on_post_tool_call(tool_name="terminal", args={"command": "pytest -q"}, session_id="s1", status="ok",
                         result=json.dumps({"output": secret_output, "exit_code": 0, "error": None}))
    pl.on_post_tool_call(tool_name="terminal", args={"command": "pytest &"}, session_id="s1",
                         result=json.dumps({"output": "", "exit_code": None}))  # in the background: no result yet
    pl.on_post_tool_call(tool_name="terminal", args={"command": "ls"}, session_id="s1",
                         result=json.dumps({"output": "", "exit_code": 0}))
    text = pl.ledger_path(home).read_text(encoding="utf-8")
    assert "SECRET" not in text and "pytest" not in text
    (row,) = pl.read(home)
    assert row["s"] == "s1" and row["k"] == "test" and row["ok"] is True and row["passed"] == 4


@pytest.mark.parametrize("answer", [
    {"output": "", "exit_code": -1, "error": "Command denied by the user", "status": "blocked"},
    {"output": "", "exit_code": -1, "error": "Waiting for approval", "status": "pending_approval", "approval_pending": True},
    {"output": "", "exit_code": -1, "error": "The terminal is turned off", "status": "disabled"},
    {"output": "", "exit_code": -1, "error": "No terminal backend", "status": "error"},
    {"output": "", "exit_code": -1, "status": "degraded"},
    {"output": "", "exit_code": None, "status": "yielded_to_background"},
])
def test_a_test_command_that_did_not_run_is_no_test_run(tmp_home, answer):
    """Denied, waiting for approval or refused by the terminal: those answers carry exit code -1, not a failed run."""
    home = tmp_home / ".hermes"
    home.mkdir()
    pl.on_post_tool_call(tool_name="terminal", args={"command": "pytest -q"}, session_id="s1", result=json.dumps(answer))
    pl.on_post_tool_call(tool_name="terminal", args={"command": "pytest -q"}, session_id="s1", status="blocked",
                         result=json.dumps({"output": "1 passed", "exit_code": 0}))
    assert pl.read(home) == []


def test_the_hook_never_raises():
    pl.on_post_tool_call(tool_name="terminal", args="not a dict", session_id="s")
    pl.on_post_tool_call(tool_name="patch", args={"mode": "patch", "patch": 7}, session_id="s")
    pl.on_post_tool_call()


@git
def test_a_change_records_hashed_names_only(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    repo = tmp_home / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "lib.py").write_text("def load_rows():\n    return []\n", encoding="utf-8")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "HOME": str(tmp_home), "PATH": __import__("os").environ["PATH"]}
    for argv in (["init", "-q"], ["add", "."], ["commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(repo), *argv], check=True, env=env)
    content = "def load_rows():\n    return []\n\ndef count_rows():\n    return len(load_rows())  # PRIVATE-TEXT\n"
    pl.on_post_tool_call(tool_name="write_file", session_id="s2", status="ok", task_id="t",
                         args={"path": str(repo / "src" / "lib.py"), "content": content},
                         result=json.dumps({"bytes_written": len(content)}))
    pl.on_post_tool_call(tool_name="write_file", session_id="s2", status="error",
                         args={"path": str(repo / "src" / "x.py"), "content": "def nope(): pass"})
    pl.wait()
    text = pl.ledger_path(home).read_text(encoding="utf-8")
    assert "PRIVATE" not in text and "count_rows" not in text and "load_rows" not in text
    (row,) = pl.read(home)
    assert row["k"] == "edit" and row["new"] == [pl.digest("count_rows")] and row["used"] == []
    # load_rows is the file's own definition, so calling it is no reuse; a new file that calls it reuses it
    other = "from src.lib import load_rows\n\ndef report():\n    return load_rows()\n"
    pl.on_post_tool_call(tool_name="write_file", session_id="s2", status="ok", task_id="t",
                         args={"path": str(repo / "src" / "report.py"), "content": other})
    pl.wait()
    last = pl.read(home)[-1]
    assert last["new"] == [pl.digest("report")] and last["used"] == [pl.digest("load_rows")]
    got = pl.by_chat(pl.read(home))["s2"]
    assert (got["created"], got["reused"]) == (2, 1)


@git
def test_calls_left_open_to_a_removed_definition(tmp_home):
    """ponytail's callers left open: a chat renames a definition another file still calls, a call site per line;
    fixing the caller closes them. Only names count, never the code."""
    home = tmp_home / ".hermes"
    home.mkdir()
    repo = tmp_home / "repo"
    (repo / "src").mkdir(parents=True)
    lib, report = repo / "src" / "lib.py", repo / "src" / "report.py"
    lib.write_text("def load_rows():\n    return []\n", encoding="utf-8")
    report.write_text("from src.lib import load_rows\n\ndef report():\n    rows = load_rows()\n    return rows + load_rows()\n",
                      encoding="utf-8")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "HOME": str(tmp_home), "PATH": __import__("os").environ["PATH"]}
    for argv in (["init", "-q"], ["add", "."], ["commit", "-qm", "start"]):
        subprocess.run(["git", "-C", str(repo), *argv], check=True, env=env)
    pl._removed.clear()
    for path, content in ((lib, "def read_rows():\n    return []\n"),
                          (report, "from src.lib import read_rows\n\ndef report():\n    return read_rows()\n")):
        path.write_text(content, encoding="utf-8")  # the tool wrote the file; its hook runs after
        pl.on_post_tool_call(tool_name="write_file", session_id="s-open", status="ok", task_id="t",
                             args={"path": str(path), "content": content})
        pl.wait()
    renamed, fixed = pl.read(home)
    assert renamed["open"] == 2 and fixed["open"] == 0
    assert "load_rows" not in pl.ledger_path(home).read_text(encoding="utf-8")
    assert pl.by_chat([renamed])["s-open"]["open"] == 2 and pl.by_chat([renamed, fixed])["s-open"]["open"] == 0
    assert pl.by_chat([{"t": 1, "s": "x", "k": "edit", "new": [], "used": []}])["x"]["open"] is None  # before any count


def test_the_ledger_rotates(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setattr(pl, "MAX_BYTES", 200)
    for i in range(20):
        pl._append(home, {"t": i, "s": "s", "k": "test", "ok": True})
    assert pl.ledger_path(home).with_name(pl.LEDGER + ".1").is_file() and len(pl.read(home)) <= 20
    assert [r["t"] for r in pl.read(home)] == sorted(r["t"] for r in pl.read(home))


def test_the_ported_rules_carry_ponytails_license():
    notices = (Path(__file__).resolve().parent.parent / "THIRD_PARTY_NOTICES").read_text(encoding="utf-8")
    assert "https://github.com/DietrichGebert/ponytail" in notices and "Copyright (c) 2026 DietrichGebert" in notices
