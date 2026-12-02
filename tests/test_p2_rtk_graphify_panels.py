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
    monkeypatch.delenv("RTK_TELEMETRY_DISABLED", raising=False)
    board.forget(*[(k, str(h), ledger) for k in ("rtk-gain", "rtk-live") for ledger in (True, False)])
    board.forget(("graphify-projects", str(h)), ("graphify-version",))
    return h


def day(back: int) -> str:
    return (datetime.fromtimestamp(NOW, timezone.utc).date() - timedelta(days=back)).isoformat()


class FakeRtk:
    """rtk's answers: `gain` prints the daily JSON (per folder with --project), `rewrite` rewrites git commands (exit
    3) and passes the rest (1)."""

    def __init__(self, daily=None):
        self.daily = daily or []
        self.by_folder = {}
        self.calls = []

    def __call__(self, argv, env, timeout, cwd=None):
        self.calls.append((argv, env))
        if argv[1] == "gain":
            daily = self.by_folder.get(str(cwd), []) if "--project" in argv else self.daily
            out = {"summary": {"total_commands": 9, "total_saved": 5000, "total_input": 8000, "avg_savings_pct": 62.5,
                               "total_time_ms": 4200, "avg_time_ms": 466.7},
                   "daily": daily}
            return subprocess.CompletedProcess(argv, 0, json.dumps(out), "")
        if argv[1] == "rewrite":
            command = argv[2]
            if command.startswith("git "):
                return subprocess.CompletedProcess(argv, 3, "rtk " + command + "\n", "")
            return subprocess.CompletedProcess(argv, 1, "", "")
        raise AssertionError(argv)


@pytest.fixture
def fake_rtk(monkeypatch):
    fake = FakeRtk([{"date": day(0), "commands": 4, "input_tokens": 4000, "saved_tokens": 3000, "total_time_ms": 1200},
                    {"date": day(2), "commands": 5, "input_tokens": 4000, "saved_tokens": 2000, "total_time_ms": 800},
                    {"date": day(40), "commands": 7, "input_tokens": 9000, "saved_tokens": 6000, "total_time_ms": 900}])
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
    assert view["installed"] and view["scope"] == "machine" and view["error"] is None and view["profile"] == "default"
    p = view["period"]
    assert (p["since"], p["until"], p["saved"], p["commands"], p["input"]) == (day(6), day(0), 5000, 9, 8000)
    assert p["time_ms"] == 2000  # the two days in the period, not the one 40 days back
    assert len(p["series"]) == 7 and p["series"][-1] == {"day": day(0), "saved": 3000, "commands": 4}
    assert view["total"] == {"saved": 5000, "commands": 9, "input": 8000, "time_ms": 4200, "avg_ms": 466.7, "pct": 62.5}
    argv, env = fake_rtk.calls[0]
    assert argv[1:] == ["gain", "--daily", "--format", "json"]
    assert "RTK_DB_PATH" not in env and env["RTK_TELEMETRY_DISABLED"] == "1"


def test_the_profile_name_for_hermes_p(tmp_path):
    assert rtk_panel.profile_name(tmp_path / ".hermes") == "default"
    assert rtk_panel.profile_name(tmp_path / ".hermes" / "profiles" / "work") == "work"


def test_numbers_per_project_folder(home, fake_rtk, tmp_home, monkeypatch):
    alpha, beta, idle = (tmp_home / "src" / n for n in ("alpha", "beta", "idle"))
    for p in (alpha, beta, idle):
        p.mkdir(parents=True)
    projects_db(home, [alpha, beta, idle])
    (home / "config.yaml").write_text(f"terminal:\n  cwd: {json.dumps(str(tmp_home))}\n")  # the home folder: never counted
    fake_rtk.by_folder = {str(alpha.resolve()): [{"date": day(1), "commands": 3, "input_tokens": 900, "saved_tokens": 600,
                                                  "total_time_ms": 90}],
                          str(beta.resolve()): [{"date": day(0), "commands": 8, "input_tokens": 4000, "saved_tokens": 3000}]}
    view = rtk_panel.projects(home, days=7, now=NOW)
    assert view["scope"] == "machine" and view["error"] is None
    assert [(p["name"], p["saved"], p["commands"]) for p in view["projects"]] == [("beta", 3000, 8), ("alpha", 600, 3)]
    assert view["projects"][1]["pct"] == 66.7 and view["projects"][1]["time_ms"] == 90
    asked = [argv for argv, _ in fake_rtk.calls if "--project" in argv]
    assert len(asked) == 3 and all(argv[1:] == ["gain", "--project", "--daily", "--format", "json"] for argv in asked)
    board.forget(*[("rtk-gain-project", str(home), False, str(p.resolve())) for p in (alpha, beta, idle)])
    monkeypatch.setattr(rtk_panel, "PROJECTS_BUDGET", -1.0)  # a slow rtk: past the budget, no folder more is asked
    slow = rtk_panel.projects(home, days=7, now=NOW)
    assert slow["projects"] == [] and slow["more"] == 3 and len([a for a, _ in fake_rtk.calls if "--project" in a]) == 3


def test_numbers_per_project_without_rtk(home, monkeypatch):
    monkeypatch.setattr(rtk_panel, "find_rtk", lambda: None)
    assert rtk_panel.projects(home, now=NOW)["error"] == "rtk is not installed"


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
    monkeypatch.setattr(rtk_panel, "_run", lambda argv, env, timeout, cwd=None: subprocess.CompletedProcess(argv, 2, "", "boom"))
    board.forget(("rtk-gain", str(home), False))
    assert rtk_panel.panel(home, now=NOW)["error"] == "rtk gain ended with exit code 2"


@pytest.mark.parametrize("text, problem, missing", [
    ("", None, {}),
    ("[hooks]\nexclude_commands = [\"git log\"]\n\n[retriever]\n\n[whatever]\nx = 1\n", None, {}),  # rtk reads these
    ("[tracking]\nhistory_days = 30\n", "[tracking] table without enabled,", {"tracking.enabled": True}),
    ("[tracking]\nenabled = true\n", "[tracking] table without history_days,", {"tracking.history_days": 90}),
    ("[telemetry]\nconsent_date = \"x\"\n", "[telemetry] table without enabled,", {"telemetry.enabled": False}),
    ("[display]\ncolors = false\n", "[display] table without emoji and max_width,", {"display.emoji": True, "display.max_width": 120}),
    ("[filters]\nignore_dirs = [\".git\"]\n", "[filters] table without ignore_files,",
     {"filters.ignore_files": ["*.lock", "*.min.js", "*.min.css"]}),
    ("[limits]\ngrep_max_results = 100\n", "[limits] table without grep_max_per_file",
     {"limits.grep_max_per_file": 25, "limits.status_max_files": 15, "limits.status_max_untracked": 10,
      "limits.passthrough_max_chars": 2000}),
    ("display = 3\n", "sets display to a value that is not a table", {}),
    ("not toml [", "not valid TOML", {}),
])
def test_settings_that_rtk_would_ignore(tmp_path, text, problem, missing):
    path = tmp_path / "config.toml"
    if text:
        path.write_text(text)
    data, found = rtk_panel.read_config(path)
    assert (found is None) if problem is None else problem in found
    assert rtk_panel.missing_defaults(data) == missing


def test_complete_tables_are_read():
    full = {table: dict(keys) for table, keys in rtk_panel.REQUIRED.items()}
    assert rtk_panel.missing_defaults(full) == {}


def test_the_settings_and_their_defaults():
    assert rtk_panel.settings({}) == {"tracking": True, "history_days": 90, "exclude": [], "telemetry": False, "consent": False}
    data = {"tracking": {"enabled": False, "history_days": 14}, "hooks": {"exclude_commands": ["git log", 3]},
            "telemetry": {"enabled": True, "consent_given": True}}
    assert rtk_panel.settings(data) == {"tracking": False, "history_days": 14, "exclude": ["git log"], "telemetry": True,
                                        "consent": True}


@pytest.mark.parametrize("toml, env, dotenv, sending, env_off", [
    ("[telemetry]\nenabled = true\nconsent_given = true\n", None, None, True, False),
    ("[telemetry]\nenabled = true\n", None, None, False, False),  # no consent: rtk sends nothing
    ("[telemetry]\nenabled = true\nconsent_given = true\n", "1", None, False, True),
    ("[telemetry]\nenabled = true\nconsent_given = true\n", None, "RTK_TELEMETRY_DISABLED=1\n", False, True),  # the profile's .env
    ("[telemetry]\nenabled = true\nconsent_given = true\n", "yes", None, True, False),  # rtk takes 1 only
])
def test_whether_rtk_sends_telemetry(home, fake_rtk, monkeypatch, toml, env, dotenv, sending, env_off):
    rtk_panel.config_path().parent.mkdir(parents=True)
    rtk_panel.config_path().write_text(toml)
    if env is not None:
        monkeypatch.setenv("RTK_TELEMETRY_DISABLED", env)
    if dotenv:
        (home / ".env").write_text(dotenv)
    s = rtk_panel.panel(home, now=NOW)["settings"]
    assert (s["telemetry_sending"], s["telemetry_env_off"], s["telemetry"]) == (sending, env_off, True)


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
    assert live["cause"] in live["text"]


def test_a_command_with_a_key_is_never_asked_of_rtk(home, fake_rtk):
    enable_plugin(home)
    secret = "curl -H 'Authorization: Bearer sk-abcdefghijklmnop' https://example.invalid"
    state_db(home, [(NOW - 600, secret), (NOW - 500, "git status")])
    rtk_panel.liveness(home, "/fake/rtk", {}, True, False, NOW)
    asked = [argv[2] for argv, _ in fake_rtk.calls if argv[1] == "rewrite"]
    assert asked == ["git status"] and not any("sk-abcdefghijklmnop" in " ".join(argv) for argv, _ in fake_rtk.calls)


def test_the_likely_cause_of_a_stop(monkeypatch):
    monkeypatch.setattr(rtk_panel.shutil, "which", lambda name: None)
    assert "rtk is not on PATH here" in rtk_panel.stop_cause()
    monkeypatch.setattr(rtk_panel.shutil, "which", lambda name: "/usr/bin/rtk")
    cause = rtk_panel.stop_cause()
    assert "has not restarted" in cause and "5 seconds" in cause and "RTK_HERMES_TIMEOUT" in cause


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


def doctor_ctx(tmp_home, platform="linux", which=lambda name: None):
    hermes = tmp_home / ".hermes"
    (hermes / "plugins" / "rtk-rewrite").mkdir(parents=True, exist_ok=True)
    (hermes / "config.yaml").write_text("plugins:\n  enabled:\n  - rtk-rewrite\n")
    exe = tmp_home / ".local" / "bin" / ("rtk.exe" if platform == "win32" else "rtk")
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text("")
    return doctor.DoctorContext(hermes_home=hermes, home=tmp_home, platform=platform, lock={}, pack={},
                                run=lambda *a, **k: None, http_get=lambda *a: (0, ""), hermes_version=None, which=which)


@pytest.mark.parametrize("platform, parts, then", [
    ("linux", ["grep -qsF", "|| printf", ">> ~/.profile"], "systemd service gets it when it restarts"),
    ("darwin", ["grep -qsF", ">> ~/.zprofile"], "hermes gateway install --force"),
    ("win32", ["OpenSubKey('Environment',$true)", "'DoNotExpandEnvironmentNames'", "'ExpandString'"], "scheduled task"),
])
def test_the_doctor_fix_for_rtk_off_path(tmp_home, platform, parts, then):
    ctx = doctor_ctx(tmp_home, platform)
    [result] = doctor.check_rtk(ctx)
    assert result.status == "warn" and all(p in result.fix for p in parts) and then in result.detail
    assert str(tmp_home / ".local" / "bin") in result.fix
    assert "SetEnvironmentVariable" not in result.fix  # its round trip writes the expanded Path back as REG_SZ


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX shell")
def test_the_unix_path_fix_adds_the_line_once(tmp_home, monkeypatch):
    folder = tmp_home / "it's bin"  # a quote in the name must survive the shell
    fix, _ = doctor._path_fix("linux", folder)
    monkeypatch.setenv("HOME", str(tmp_home))
    for _ in range(2):
        subprocess.run(["sh", "-c", fix], check=True, env={"HOME": str(tmp_home), "PATH": "/usr/bin:/bin"})
    assert (tmp_home / ".profile").read_text() == f'export PATH="{folder}:$PATH"\n'


@pytest.mark.parametrize("state, status, fix", [
    ("stopped", "warn", "hermes gateway restart"), ("ok", "ok", ""), ("unknown", "info", ""), ("idle", None, None),
])
def test_the_doctor_tells_whether_rtk_rewrites(tmp_home, monkeypatch, state, status, fix):
    ctx = doctor_ctx(tmp_home, which=lambda name: "/usr/bin/" + name)
    seen = []
    monkeypatch.setattr(rtk_panel, "live_status", lambda home, exe=None, now=None: seen.append((home, exe)) or {"state": state, "text": "why"})
    results = doctor.run_checks(ctx, (doctor.check_rtk_live,))
    assert seen == [(ctx.hermes_home, "/usr/bin/rtk")]
    if status is None:
        assert results == []
    else:
        [r] = results
        assert (r.status, r.fix, r.detail, r.part, r.id) == (status, fix, "why", "rtk", "rtk_live")


def test_the_doctor_checks_no_liveness_without_the_plugin(tmp_home, monkeypatch):
    monkeypatch.setattr(rtk_panel, "live_status", lambda *a, **k: pytest.fail("rtk ran"))
    assert doctor.check_rtk_live(doctor_ctx(tmp_home)) == []  # rtk is not on PATH: check_rtk warns about that
    assert doctor.check_rtk_live in doctor.CHECKS and doctor.check_rtk_live not in doctor.QUICK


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
    assert (alpha["graph"]["extracted"], alpha["graph"]["ambiguous"], alpha["graph"]["needs_update"]) == (2, 0, False)
    assert alpha["graph"]["cost"] == {"input": 1200, "output": 300, "runs": 2}
    assert alpha["hint"] is True and alpha["hint_file"] == "AGENTS.md"
    assert alpha["git"] is False and alpha["hook"] is None and alpha["graph"]["fresh"] is None
    assert by_name["beta"]["graph"] is None and by_name["beta"]["listed"]
    assert by_name["delta"]["root"] == str(deep.resolve()) and not by_name["delta"]["listed"]  # found above a session's folder
    assert graphify_panel.find(home, alpha["id"]) == with_graph.resolve()
    assert graphify_panel.find(home, "000000000000") is None


def test_git_runs_with_the_short_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("FREELLMAPI_API_KEY", "k")
    seen = {}

    def run(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(graphify_panel.subprocess, "run", run)
    monkeypatch.setattr(graphify_panel.shutil, "which", lambda name: "/fake/git")
    graphify_panel._git_run(tmp_path, "rev-parse")
    assert "FREELLMAPI_API_KEY" not in seen["env"] and "PATH" in seen["env"]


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
    corpus = str(graph.resolve())
    rows = [{"ts": stamp(NOW - 60), "kind": "query", "question": "secret plans", "corpus": corpus, "nodes_returned": 12,
             "duration_ms": 80},
            {"ts": stamp(NOW - 86400), "kind": "query", "question": "y", "corpus": corpus, "nodes_returned": 4,
             "duration_ms": 41.5},
            {"ts": stamp(NOW - 30), "kind": "explain", "question": "x", "corpus": corpus, "nodes_returned": True},
            {"ts": stamp(NOW - 40 * 86400), "kind": "query", "question": "old", "corpus": corpus}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    view = graphify_panel.panel(home, now=NOW)
    assert view["log"] == {"on": True, "path": str(log), "days": 30}
    [p] = view["projects"]
    u = p["usage"]
    assert (u["queries"], u["last"], u["kinds"]) == (3, NOW - 30, {"query": 2, "explain": 1})
    query, explain = u["per_kind"]["query"], u["per_kind"]["explain"]
    assert (query["count"], query["nodes"], query["ms"], query["per_day"]) == (2, 8.0, 60.8, 0.07)
    assert len(query["series"]) == 30 and query["series"][-2:] == [1, 1] and sum(query["series"]) == 2
    assert (explain["count"], explain["nodes"], explain["ms"]) == (1, None, None)  # a true is no count of nodes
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


def git_repo(root: Path, commit: bool = True):
    root.mkdir(parents=True, exist_ok=True)
    git = lambda *a: subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a],  # noqa: E731
                                    check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    if commit:
        (root / "a.py").write_text("x = 1\n")
        git("add", "a.py")
        git("commit", "-qm", "one")
    return git


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_project_deep_in_a_repository_and_one_without_commits(tmp_home):
    repo = tmp_home / "mono"
    git = git_repo(repo)
    app = repo / "apps" / "web"
    app.mkdir(parents=True)
    graph_json(app, commit=git("rev-parse", "HEAD"))
    p = graphify_panel.project(app.resolve(), True, time.time())
    assert p["git"] and p["commits"] and p["repo"] == str(repo.resolve()) and p["graph"]["fresh"] is True
    assert p["hook"] is False  # graphify writes it into the repository's hooks, not the folder's
    (repo / ".git" / "hooks" / "post-commit").write_text(graphify_panel.HOOK_MARK + "\n")
    assert graphify_panel.project(app.resolve(), True, time.time())["hook"] is True
    empty = tmp_home / "fresh"
    git_repo(empty, commit=False)
    q = graphify_panel.project(empty.resolve(), True, time.time())
    assert q["git"] and not q["commits"] and q["hook"] is False


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
@pytest.mark.parametrize("hooks_path, where", [
    (".husky/_", ".husky"),  # Husky's wrappers: graphify uses the folder above
    ("githooks", "githooks"),
    ("OUTSIDE", ".git/hooks"),  # outside the repository: graphify refuses it and uses git's own folder
])
def test_the_hook_where_graphify_writes_it(tmp_home, hooks_path, where):
    repo = tmp_home / "repo"
    git = git_repo(repo)
    if hooks_path == "OUTSIDE":
        hooks_path = str(tmp_home / "elsewhere")
    git("config", "core.hooksPath", hooks_path)
    assert graphify_panel._git(repo.resolve())["hook"] == (repo / where / "post-commit").resolve()


def test_a_graph_in_the_home_folder_makes_no_project(home, tmp_home):
    graph_json(tmp_home)  # ~/graphify-out/graph.json, from a graphify run in the home folder
    alpha, notes = tmp_home / "src" / "alpha", tmp_home / "notes"
    alpha.mkdir(parents=True)
    notes.mkdir()
    projects_db(home, [alpha], repos=[notes])
    view = graphify_panel.panel(home, now=NOW)
    assert [(p["name"], p["graph"]) for p in view["projects"]] == [("alpha", None)]  # neither alpha nor notes is home's
    assert graphify_panel.find(home, graphify_panel.project_id(tmp_home.resolve())) is None


def test_a_commit_that_is_no_commit_id_never_reaches_git(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(graphify_panel, "_git_run", lambda root, *args: ran.append(args) or "3\n")
    graph = graph_json(tmp_path, commit="--output=/tmp/owned")
    assert graphify_panel._contents(graph)["commit"] is None
    assert graphify_panel._behind(tmp_path, "--output=/tmp/owned", "a" * 40) is None and ran == []
    assert graphify_panel._behind(tmp_path, "abc1234", "a" * 40) == 3
    assert ran == [("rev-list", "--count", "--end-of-options", "abc1234.." + "a" * 40)]
    assert graphify_panel._behind(tmp_path, "abc1234", "abc1234" + "0" * 33) == 0


def test_documents_that_need_a_model_and_the_hint_file(tmp_path):
    graph_json(tmp_path)
    (tmp_path / "graphify-out" / "needs_update").write_text("1")
    assert graphify_panel.project(tmp_path, True, NOW)["graph"]["needs_update"] is True
    assert graphify_panel.hint_file(tmp_path).name == "AGENTS.md"
    (tmp_path / ".cursor" / "rules").mkdir(parents=True)
    (tmp_path / ".cursor" / "rules" / "style.mdc").write_text("Be brief.")
    assert graphify_panel.hint_file(tmp_path).name == ".cursorrules"  # a new AGENTS.md would hide those rules
    (tmp_path / "CLAUDE.md").write_text("# Mine\n")
    assert graphify_panel.hint_file(tmp_path).name == "CLAUDE.md"
    (tmp_path / "AGENTS.md").write_text("")  # an empty one: Hermes skips it
    assert graphify_panel.hint_file(tmp_path).name == "CLAUDE.md"
    (tmp_path / ".hermes.md").write_text("rules")
    assert graphify_panel.hint_file(tmp_path).name == ".hermes.md"
    assert graphify_panel.hint_where(tmp_path) is None
    (tmp_path / "CLAUDE.md").write_text("# Mine\n\n" + graphify_panel.HINT)
    assert graphify_panel.hint_where(tmp_path) == "CLAUDE.md"


REPORT = """# Graph Report - polytropos  (2026-12-02)

## Summary
- 2170 nodes · 4833 edges · 41 communities
- Extraction: 88% EXTRACTED · 11% INFERRED · 1% AMBIGUOUS

## God Nodes (most connected - your core abstractions)
1. `status()` - 89 edges
2. `config()` - 61 edges

## Surprising Connections (you probably didn't know these)
- `board_status` --calls--> `[[_COMMUNITY_core|core]]`  [INFERRED 0.82]
  board.py → [docs](docs/x.md)  _a guess_
- **bold** and snake_case_name stay readable

### Community 3 - "Router"
Cohesion: 0.41
```
<script>not html</script>
```
"""


def test_the_report_in_sections(tmp_path):
    assert graphify_panel.report(tmp_path) is None
    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "GRAPH_REPORT.md").write_text(REPORT, encoding="utf-8")
    r = graphify_panel.report(tmp_path)
    assert r["title"] == "Graph Report - polytropos  (2026-12-02)" and not r["truncated"]
    assert [s["title"] for s in r["sections"]] == ["Summary", "God Nodes (most connected - your core abstractions)",
                                                  "Surprising Connections (you probably didn't know these)"]
    gods = r["sections"][1]["items"]
    assert gods[0] == {"type": "ol", "n": 1, "text": "status() - 89 edges"}
    surprise = r["sections"][2]["items"]
    assert surprise[0] == {"type": "li", "text": "board_status --calls--> core  [INFERRED 0.82]", "sub": "board.py → docs  a guess"}
    assert surprise[1]["text"] == "bold and snake_case_name stay readable"
    assert surprise[2] == {"type": "h3", "text": "Community 3 - \"Router\""}
    assert {"type": "p", "text": "<script>not html</script>"} in surprise  # text: the browser never renders it


def test_explain_a_node_from_the_graph(tmp_path):
    graph_json(tmp_path, nodes=5)
    e = graphify_panel.explain(tmp_path, "n0")
    assert e["found"] and e["label"] == "name0()" and e["kind"] == "document" and e["degree"] == 4 and e["more"] == 0
    assert e["connections"][0] == {"id": "n1", "label": "name1()", "relation": "calls", "confidence": "EXTRACTED",
                                   "way": "out", "file": "a.py"}
    assert {c["confidence"] for c in e["connections"]} == {"EXTRACTED", "INFERRED"}
    one = graphify_panel.explain(tmp_path, "n3", limit=0)
    assert one["degree"] == 1 and one["more"] == 1 and one["connections"] == []
    assert graphify_panel.explain(tmp_path, "nope") == {"found": False}
    assert graphify_panel.explain(tmp_path / "none", "n0") is None


def test_the_skill_and_the_version_against_the_pin(home, monkeypatch):
    assert graphify_panel.skill(home) == {"present": False, "version": None, "uses": None, "last": None}
    folder = home / "skills" / "graphify"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: graphify\n---\n")
    (folder / ".graphify_version").write_text("0.9.120\n")
    (home / "skills" / ".usage.json").write_text(json.dumps({"graphify": {"use_count": 7, "last_used_at": "2026-12-01T10:00:00+00:00"}}))
    s = graphify_panel.skill(home)
    assert (s["present"], s["version"], s["uses"]) == (True, "0.9.120", 7)
    assert s["last"] == datetime(2026, 12, 1, 10, tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(graphify_panel.shutil, "which", lambda name: "/fake/graphify")
    monkeypatch.setattr(graphify_panel.programs, "installed_version", lambda p, run=None: "0.9.124" if p.version_cmd == ["graphify", "--version"] else None)
    board.forget(("graphify-version",))
    v = graphify_panel.versions()
    assert v["installed"] == "0.9.124" and v["pinned"] == graphify_panel.programs.load_lock(graphify_panel.LOCK)["graphify"]["version"]
    board.forget(("graphify-version",))
