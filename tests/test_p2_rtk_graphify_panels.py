"""The rtk and graphify panels (p2-rtk-graphify): rtk's numbers and their scope, whether rtk still rewrites the agent's
commands, rtk's settings, and the graphs of the projects Hermes knows. rtk, graphify and git are faked or skipped:
nothing here starts a real rtk or reaches the network."""

import json
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from polytropos import board, doctor, graphify_panel, rtk_panel

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def home(tmp_home, monkeypatch):
    h = tmp_home / ".hermes"
    h.mkdir()
    monkeypatch.setattr(rtk_panel, "config_path", lambda env=None: tmp_home / "rtk-config" / "config.toml")
    board.forget(*[(k, str(h), ledger) for k in ("rtk-gain", "rtk-live") for ledger in (True, False)])
    board.forget(("graphify-projects", str(h)))
    return h


def day(back: int) -> str:
    return (datetime.fromtimestamp(NOW, timezone.utc).date() - timedelta(days=back)).isoformat()


class FakeRtk:
    """rtk's answers: `gain` prints the daily JSON, `rewrite` rewrites git commands (exit 3) and passes the rest (1)."""

    def __init__(self, daily=None):
        self.daily = daily or []
        self.calls = []

    def __call__(self, argv, env, timeout):
        self.calls.append((argv, env))
        if argv[1] == "gain":
            out = {"summary": {"total_commands": 9, "total_saved": 5000, "total_input": 8000, "avg_savings_pct": 62.5},
                   "daily": self.daily}
            return subprocess.CompletedProcess(argv, 0, json.dumps(out), "")
        if argv[1] == "rewrite":
            command = argv[2]
            if command.startswith("git "):
                return subprocess.CompletedProcess(argv, 3, "rtk " + command + "\n", "")
            return subprocess.CompletedProcess(argv, 1, "", "")
        raise AssertionError(argv)


@pytest.fixture
def fake_rtk(monkeypatch):
    fake = FakeRtk([{"date": day(0), "commands": 4, "input_tokens": 4000, "saved_tokens": 3000},
                    {"date": day(2), "commands": 5, "input_tokens": 4000, "saved_tokens": 2000},
                    {"date": day(40), "commands": 7, "input_tokens": 9000, "saved_tokens": 6000}])
    monkeypatch.setattr(rtk_panel, "_run", fake)
    monkeypatch.setattr(rtk_panel, "find_rtk", lambda: "/fake/rtk")
    return fake


def state_db(home: Path, commands: list[tuple[float, str]]) -> None:
    conn = sqlite3.connect(home / "state.db")
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, started_at REAL)")
    conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT, "
                 "tool_name TEXT, timestamp REAL)")
    for ts, command in commands:
        calls = [{"id": "c", "type": "function", "function": {"name": "terminal", "arguments": json.dumps({"command": command})}}]
        conn.execute("INSERT INTO messages (session_id, role, tool_calls, timestamp) VALUES ('s', 'assistant', ?, ?)",
                     (json.dumps(calls), ts))
    conn.commit()
    conn.close()


def enable_plugin(home: Path) -> None:
    (home / "plugins" / "rtk-rewrite").mkdir(parents=True)
    (home / "config.yaml").write_text("plugins:\n  enabled:\n  - rtk-rewrite\n")


def test_the_numbers_of_a_period_in_utc_days(home, fake_rtk):
    view = rtk_panel.panel(home, days=7, now=NOW)
    assert view["installed"] and view["scope"] == "machine" and view["error"] is None
    p = view["period"]
    assert (p["since"], p["until"], p["saved"], p["commands"], p["input"]) == (day(6), day(0), 5000, 9, 8000)
    assert len(p["series"]) == 7 and p["series"][-1] == {"day": day(0), "saved": 3000, "commands": 4}
    assert view["total"] == {"saved": 5000, "commands": 9, "input": 8000, "pct": 62.5}
    argv, env = fake_rtk.calls[0]
    assert argv[1:] == ["gain", "--daily", "--format", "json"]
    assert "RTK_DB_PATH" not in env and env["RTK_TELEMETRY_DISABLED"] == "1"


def test_the_ledger_counts_this_profile_apart(home, fake_rtk):
    (home / ".env").write_text(f"OTHER=1\nRTK_DB_PATH={rtk_panel.ledger_path(home)}\n")
    view = rtk_panel.panel(home, now=NOW)
    assert view["scope"] == "profile" and view["ledger"] == {"on": True, "path": str(rtk_panel.ledger_path(home)), "started": False}
    assert view["period"]["saved"] == 0  # nothing counted there yet, and rtk was not asked to make the file
    assert all(env.get("RTK_DB_PATH") is None for _, env in fake_rtk.calls)
    board.forget(("rtk-gain", str(home), True))
    rtk_panel.ledger_path(home).parent.mkdir(parents=True)
    rtk_panel.ledger_path(home).write_bytes(b"")
    rtk_panel.panel(home, now=NOW)
    assert any(env.get("RTK_DB_PATH") == str(rtk_panel.ledger_path(home)) for _, env in fake_rtk.calls)


def test_rtk_missing_or_failing(home, monkeypatch):
    monkeypatch.setattr(rtk_panel, "find_rtk", lambda: None)
    view = rtk_panel.panel(home, now=NOW)
    assert not view["installed"] and view["error"] == "rtk is not installed"
    monkeypatch.setattr(rtk_panel, "find_rtk", lambda: "/fake/rtk")
    monkeypatch.setattr(rtk_panel, "_run", lambda argv, env, timeout: subprocess.CompletedProcess(argv, 2, "", "boom"))
    board.forget(("rtk-gain", str(home), False))
    assert rtk_panel.panel(home, now=NOW)["error"] == "rtk gain ended with exit code 2"


@pytest.mark.parametrize("text, problem, missing", [
    ("", None, {}),
    ("[hooks]\nexclude_commands = [\"git log\"]\n", None, {}),
    ("[tracking]\nhistory_days = 30\n", "without enabled and history_days", {"tracking.enabled": True}),
    ("[tracking]\nenabled = true\n", "without enabled and history_days", {"tracking.history_days": 90}),
    ("[telemetry]\nconsent_date = \"x\"\n", "[telemetry] table without enabled", {"telemetry.enabled": False}),
    ("not toml [", "not valid TOML", {}),
])
def test_settings_that_rtk_would_ignore(tmp_path, text, problem, missing):
    path = tmp_path / "config.toml"
    if text:
        path.write_text(text)
    data, found = rtk_panel.read_config(path)
    assert (found is None) if problem is None else problem in found
    assert rtk_panel.missing_defaults(data) == missing


def test_the_settings_and_their_defaults():
    assert rtk_panel.settings({}) == {"tracking": True, "history_days": 90, "exclude": [], "telemetry": False}
    data = {"tracking": {"enabled": False, "history_days": 14}, "hooks": {"exclude_commands": ["git log", 3]},
            "telemetry": {"enabled": True}}
    assert rtk_panel.settings(data) == {"tracking": False, "history_days": 14, "exclude": ["git log"], "telemetry": True}


def test_terminal_commands_from_tool_calls():
    calls = [{"function": {"name": "terminal", "arguments": "{\"command\": \"git status\"}"}},
             {"function": {"name": "read_file", "arguments": "{\"path\": \"x\"}"}},
             {"function": {"name": "terminal", "arguments": "not json"}},
             {"name": "terminal", "arguments": {"command": "ls -la"}}]
    assert rtk_panel.terminal_commands(json.dumps(calls)) == ["git status", "ls -la"]
    assert rtk_panel.terminal_commands(calls[:3]) == ["git status"]
    assert rtk_panel.terminal_commands("nope") == []


def test_a_stop_shows_when_rewritable_commands_left_no_record(home, fake_rtk):
    enable_plugin(home)
    fake_rtk.daily = [{"date": day(3), "commands": 8, "input_tokens": 1, "saved_tokens": 1}]
    state_db(home, [(NOW - 600, "git status"), (NOW - 500, "git diff"), (NOW - 400, "git status"), (NOW - 300, "ls"),
                    (NOW - 200, "rtk git log"), (NOW - 90000, "git log")])
    live = rtk_panel.panel(home, now=NOW)["live"]
    assert live["state"] == "stopped" and live["rewritable"] == 3
    asked = [argv[2] for argv, _ in fake_rtk.calls if argv[1] == "rewrite"]
    assert sorted(asked) == ["git diff", "git status", "ls"]  # each command once, the rtk one not at all


def test_records_on_those_days_mean_it_works(home, fake_rtk):
    enable_plugin(home)
    state_db(home, [(NOW - 600, "git status"), (NOW - 500, "git status"), (NOW - 400, "git diff")])
    live = rtk_panel.panel(home, now=NOW)["live"]
    assert live["state"] == "ok" and live["recorded"] == 4 and "no proof for Hermes" in live["text"]


@pytest.mark.parametrize("commands, state", [
    (None, "unknown"),  # no state.db
    ([], "idle"),
    ([(NOW - 60, "ls"), (NOW - 50, "pwd")], "idle"),  # nothing rtk rewrites
    ([(NOW - 60, "git status")], "unknown"),  # too few to tell
])
def test_what_cannot_show_a_stop(home, fake_rtk, commands, state):
    enable_plugin(home)
    fake_rtk.daily = []
    if commands is not None:
        state_db(home, commands)
    assert rtk_panel.panel(home, now=NOW)["live"]["state"] == state


def test_without_the_plugin_or_tracking_nothing_is_checked(home, fake_rtk):
    state_db(home, [(NOW - 60, "git status")] * 5)
    assert rtk_panel.panel(home, now=NOW)["live"]["state"] == "off"
    enable_plugin(home)
    rtk_panel.config_path().parent.mkdir(parents=True)
    rtk_panel.config_path().write_text("[tracking]\nenabled = false\nhistory_days = 90\n")
    board.forget(("rtk-live", str(home), False))
    live = rtk_panel.panel(home, now=NOW)["live"]
    assert live["state"] == "unknown" and "tracking is off" in live["text"]


def test_the_doctor_fix_for_rtk_off_path(tmp_home):
    hermes = tmp_home / ".hermes"
    (hermes / "plugins" / "rtk-rewrite").mkdir(parents=True)
    (hermes / "config.yaml").write_text("plugins:\n  enabled:\n  - rtk-rewrite\n")
    exe = tmp_home / ".local" / "bin" / "rtk"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    for platform, part in (("linux", ">> ~/.profile"), ("win32", "SetEnvironmentVariable('Path'")):
        ctx = doctor.DoctorContext(hermes_home=hermes, home=tmp_home, platform=platform, lock={}, pack={},
                                   run=lambda *a, **k: None, http_get=lambda *a: (0, ""), hermes_version=None,
                                   which=lambda name: None)
        if platform == "win32":
            (exe.parent / "rtk.exe").write_text("")
        [result] = doctor.check_rtk(ctx)
        assert result.status == "warn" and part in result.fix and str(exe.parent) in result.fix


# --- graphify

def graph_json(root: Path, commit: str | None = None, nodes: int = 4) -> Path:
    out = root / "graphify-out"
    out.mkdir(parents=True, exist_ok=True)
    data = {"directed": False, "multigraph": False, "graph": {"schema_version": 1, "graphify_version": "0.9.124"},
            "built_at_commit": commit, "hyperedges": [],
            "nodes": [{"id": f"n{i}", "label": f"name{i}()", "file_type": "code" if i else "document", "community": i % 2,
                       "community_name": "core" if i % 2 else None, "source_file": "a.py", "source_location": f"L{i}"}
                      for i in range(nodes)],
            "links": [{"source": "n0", "target": f"n{i}", "relation": "calls", "confidence": "INFERRED" if i == 2 else "EXTRACTED",
                       "weight": 1.0} for i in range(1, nodes)]}
    (out / "graph.json").write_text(json.dumps(data))
    return out / "graph.json"


def projects_db(home: Path, folders: list[Path], repos: list[Path] = ()) -> None:
    conn = sqlite3.connect(home / "projects.db")
    conn.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, archived INTEGER NOT NULL DEFAULT 0)")
    conn.execute("CREATE TABLE project_folders (project_id TEXT, path TEXT)")
    conn.execute("CREATE TABLE discovered_repos (root TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO projects VALUES ('p', 0), ('old', 1)")
    for f in folders:
        conn.execute("INSERT INTO project_folders VALUES ('p', ?)", (str(f),))
    conn.execute("INSERT INTO project_folders VALUES ('old', ?)", (str(folders[0].parent / "archived"),))
    for r in repos:
        conn.execute("INSERT INTO discovered_repos VALUES (?)", (str(r),))
    conn.commit()
    conn.close()


def test_the_projects_hermes_knows_and_their_graphs(home, tmp_home):
    with_graph, without, repo, deep = (tmp_home / "src" / n for n in ("alpha", "beta", "gamma", "delta"))
    for p in (with_graph, without, repo, deep / "sub", tmp_home / "src" / "archived"):
        p.mkdir(parents=True)
    graph_json(with_graph)
    graph_json(deep)
    graph_json(tmp_home / "src" / "archived")
    (with_graph / "graphify-out" / "cost.json").write_text(json.dumps({"runs": [{}, {}], "total_input_tokens": 1200, "total_output_tokens": 300}))
    (with_graph / "AGENTS.md").write_text("# Notes\n\n" + graphify_panel.HINT)
    projects_db(home, [with_graph, without], repos=[repo])
    conn = sqlite3.connect(home / "state.db")
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, started_at REAL)")
    conn.execute("INSERT INTO sessions VALUES ('s1', ?, 1.0), ('s2', ?, 2.0)", (str(deep / "sub"), str(tmp_home)))
    conn.commit()
    conn.close()
    view = graphify_panel.panel(home, now=time.time())
    by_name = {p["name"]: p for p in view["projects"]}
    assert set(by_name) == {"alpha", "beta", "delta"}  # gamma has no graph and is no project; the archived one is gone
    alpha = by_name["alpha"]
    assert alpha["graph"]["nodes"] == 4 and alpha["graph"]["edges"] == 3 and alpha["graph"]["communities"] == 2
    assert alpha["graph"]["inferred"] == 1 and alpha["graph"]["version"] == "0.9.124"
    assert alpha["graph"]["cost"] == {"input": 1200, "output": 300, "runs": 2}
    assert alpha["hint"] is True and alpha["git"] is False and alpha["hook"] is None and alpha["graph"]["fresh"] is None
    assert by_name["beta"]["graph"] is None and by_name["beta"]["listed"]
    assert by_name["delta"]["root"] == str(deep.resolve()) and not by_name["delta"]["listed"]  # found above a session's folder
    assert graphify_panel.find(home, alpha["id"]) == with_graph.resolve()
    assert graphify_panel.find(home, "000000000000") is None


def test_the_graph_for_the_dashboard_keeps_the_best_connected(tmp_path):
    graph_json(tmp_path, nodes=6)
    g = graphify_panel.graph(tmp_path, limit=3)
    assert g["total_nodes"] == 6 and g["trimmed"] and [n["id"] for n in g["nodes"]][0] == "n0"
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    assert g["nodes"][0] == {"id": "n0", "label": "name0()", "kind": "document", "group": "community 0", "file": "a.py", "where": "L0"}
    assert graphify_panel.graph(tmp_path / "nothing") is None


def test_the_query_log_counts_without_questions(home, tmp_home):
    root = tmp_home / "src" / "alpha"
    root.mkdir(parents=True)
    graph = graph_json(root)
    projects_db(home, [root])
    (home / ".env").write_text(f"GRAPHIFY_QUERY_LOG={graphify_panel.log_path(home)}\n")
    log = graphify_panel.log_path(home)
    log.parent.mkdir(parents=True)
    stamp = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()  # noqa: E731
    rows = [{"ts": stamp(NOW - 60), "kind": "query", "question": "secret plans", "corpus": str(graph.resolve())},
            {"ts": stamp(NOW - 30), "kind": "explain", "question": "x", "corpus": str(graph.resolve())},
            {"ts": stamp(NOW - 40 * 86400), "kind": "query", "question": "old", "corpus": str(graph.resolve())}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    view = graphify_panel.panel(home, now=NOW)
    assert view["log"]["on"]
    [p] = view["projects"]
    assert p["usage"] == {"queries": 2, "last": NOW - 30, "kinds": {"query": 1, "explain": 1}}
    assert "secret" not in json.dumps(view)


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_freshness_and_the_hook_from_git(home, tmp_home):
    root = tmp_home / "src" / "repo"
    root.mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a],  # noqa: E731
                                    check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    (root / "a.py").write_text("x = 1\n")
    git("add", "a.py")
    git("commit", "-qm", "one")
    graph_json(root, commit=git("rev-parse", "HEAD"))
    projects_db(home, [root])
    [p] = graphify_panel.panel(home)["projects"]
    assert p["git"] and p["graph"]["fresh"] is True and p["graph"]["behind"] == 0 and p["hook"] is False
    (root / "a.py").write_text("x = 2\n")
    git("commit", "-qam", "two")
    hooks = root / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "post-commit").write_text("#!/bin/sh\n" + graphify_panel.HOOK_MARK + "\n")
    graphify_panel.forget(home)
    [p] = graphify_panel.panel(home)["projects"]
    assert p["graph"]["fresh"] is False and p["graph"]["behind"] == 1 and p["hook"] is True
