"""The actions and routes of the rtk and graphify panels (p2-rtk-graphify): every change goes through the file-change
records, so uninstall can put it back, and rtk's config.toml never ends up with a table that rtk ignores."""

import importlib.util
import json
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from polytropos import actions, actions_rtk_graphify as rg, board, filechanges, graphify_panel, rtk_panel
from polytropos import state as st

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def home(tmp_home, monkeypatch):
    h = tmp_home / ".hermes"
    h.mkdir()
    config = tmp_home / "rtk-config" / "config.toml"
    monkeypatch.setattr(rtk_panel, "config_path", lambda env=None: config)
    monkeypatch.setattr(rtk_panel, "find_rtk", lambda: "/fake/rtk")
    monkeypatch.setattr(rg, "_home", lambda: h)
    monkeypatch.setattr(rg.shutil, "which", lambda name: f"/fake/{name}")
    return h


def run(action_id, args=None):
    a = actions.REGISTRY[action_id]
    return a.run(actions.check_args(a, args or {}), None)


def records(home):
    return st.load_state().profiles.get(str(home), {}).get("file_changes", [])


def undo_all(home):
    for record in reversed(records(home)):
        assert filechanges.undo(record) is None


def test_every_action_is_registered_with_a_part():
    mine = [a for a in actions.REGISTRY.values() if a.id.startswith(("rtk.", "graphify."))]
    assert {a.id for a in mine} == {"rtk.ledger.on", "rtk.ledger.off", "rtk.history", "rtk.exclude.add", "rtk.exclude.remove",
                                    "rtk.telemetry.off", "rtk.repair", "graphify.build", "graphify.hook.on", "graphify.hook.off",
                                    "graphify.hint.on", "graphify.hint.off", "graphify.log.on", "graphify.log.off"}
    assert all(a.part in ("rtk", "graphify") for a in mine)
    assert all(a.confirm for a in mine if a.id.endswith(".on") or a.id == "rtk.repair")


@pytest.mark.parametrize("action_id, args, said", [
    ("graphify.build", {"project": "../../etc"}, "a project id from GET /graphify"),
    ("rtk.exclude.add", {"command": "rm -rf /; echo"}, "a command or its first words"),
    ("rtk.history", {"days": 5}, "7, 14, 30"),
    ("rtk.history", {"days": True}, "7, 14, 30"),
])
def test_arguments_outside_the_allow_list(action_id, args, said):
    with pytest.raises(actions.BadArgs, match=said):
        actions.check_args(actions.REGISTRY[action_id], args)


def test_the_ledger_on_and_off(home):
    (home / ".env").write_text("A=1\n")
    result = run("rtk.ledger.on")
    assert result["on"] and "Restart the gateway" in result["note"]
    assert filechanges.read(home / ".env", "RTK_DB_PATH") == str(rtk_panel.ledger_path(home))
    assert rtk_panel.ledger_on(home) and rtk_panel.ledger_path(home).parent.is_dir()
    assert [r["key"] for r in records(home)] == ["RTK_DB_PATH"]
    run("rtk.ledger.off")
    assert (home / ".env").read_text() == "A=1\n" and records(home) == []


def test_the_ledger_off_leaves_a_users_own_value(home):
    (home / ".env").write_text(f"RTK_DB_PATH={rtk_panel.ledger_path(home)}\n")
    with pytest.raises(rg.JobError, match="not set by Polytropos"):
        run("rtk.ledger.off")


def test_history_days_never_leave_tracking_incomplete(home):
    run("rtk.history", {"days": 30})
    path = rtk_panel.config_path()
    data = tomllib.loads(path.read_text())
    assert data["tracking"] == {"enabled": True, "history_days": 30}
    assert rtk_panel.read_config(path)[1] is None
    [record] = records(home)
    assert record["key"] == "tracking.history_days" and record["old"] == 90  # rtk's default went in first, unrecorded
    undo_all(home)
    data, problem = rtk_panel.read_config(path)
    assert problem is None and data["tracking"] == {"enabled": True, "history_days": 90}


def test_a_write_repairs_a_table_that_rtk_ignores(home):
    path = rtk_panel.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("[tracking]\nhistory_days = 60\n\n[hooks]\nexclude_commands = [\"git log\"]\n")
    run("rtk.exclude.add", {"command": "cargo test"})
    data, problem = rtk_panel.read_config(path)
    assert problem is None and data["tracking"] == {"history_days": 60, "enabled": True}
    assert data["hooks"]["exclude_commands"] == ["git log", "cargo test"]
    run("rtk.exclude.remove", {"command": "git log"})
    assert rtk_panel.settings(rtk_panel.read_config(path)[0])["exclude"] == ["cargo test"]
    with pytest.raises(rg.JobError, match="does not exclude"):
        run("rtk.exclude.remove", {"command": "npm test"})
    undo_all(home)
    assert rtk_panel.settings(rtk_panel.read_config(path)[0])["exclude"] == ["git log"]


def test_repair_and_a_file_that_is_no_toml(home):
    path = rtk_panel.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("[telemetry]\nconsent_date = \"2026-01-01\"\n")
    assert run("rtk.repair") == {"repaired": ["telemetry.enabled"]}
    assert rtk_panel.read_config(path)[1] is None and records(home) == []
    assert run("rtk.repair") == {"repaired": []}
    path.write_text("not [ toml")
    with pytest.raises(rg.JobError, match="not valid TOML"):
        run("rtk.history", {"days": 7})
    with pytest.raises(rg.JobError, match="not valid TOML"):
        run("rtk.repair")
    assert path.read_text() == "not [ toml"


def test_repair_completes_every_table_that_rtk_reads_whole(home):
    path = rtk_panel.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("[display]\ncolors = false\n\n[filters]\nignore_dirs = [\"dist\"]\n\n[limits]\ngrep_max_results = 50\n\n"
                    "[hooks]\nexclude_commands = [\"git log\"]\n")
    missing = sorted(rtk_panel.missing_defaults(tomllib.loads(path.read_text())))
    assert "display.emoji" in missing and "limits.passthrough_max_chars" in missing
    assert run("rtk.repair")["repaired"] == missing
    data, problem = rtk_panel.read_config(path)
    assert problem is None and data["display"]["colors"] is False and data["filters"]["ignore_dirs"] == ["dist"]
    assert data["limits"]["grep_max_results"] == 50 and data["limits"]["passthrough_max_chars"] == 2000
    assert data["hooks"]["exclude_commands"] == ["git log"]  # what rtk ignored counts again


@pytest.mark.parametrize("action_id, args", [("rtk.repair", {}), ("rtk.exclude.add", {"command": "git log"}),
                                             ("rtk.history", {"days": 30})])
def test_config_writes_happen_under_the_lock(home, monkeypatch, action_id, args):
    path = rtk_panel.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("[tracking]\nenabled = true\n")

    class Held:
        def __enter__(self):
            raise st.Busy()

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(rg._state, "lock", lambda: Held())
    with pytest.raises(rg.JobError, match="Try again when it ends"):
        run(action_id, args)
    assert path.read_text() == "[tracking]\nenabled = true\n"  # nothing read or written outside the lock


def test_telemetry_off_only_when_on(home):
    assert run("rtk.telemetry.off") == {"telemetry": False}
    assert not rtk_panel.config_path().exists()
    rtk_panel.config_path().parent.mkdir(parents=True)
    rtk_panel.config_path().write_text("[telemetry]\nenabled = true\n")
    run("rtk.telemetry.off")
    assert tomllib.loads(rtk_panel.config_path().read_text())["telemetry"]["enabled"] is False
    undo_all(home)
    assert tomllib.loads(rtk_panel.config_path().read_text())["telemetry"]["enabled"] is True


@pytest.fixture
def project(home, tmp_home, monkeypatch):
    root = tmp_home / "src" / "alpha"
    root.mkdir(parents=True)
    pid = graphify_panel.project_id(root.resolve())
    monkeypatch.setattr(graphify_panel, "find", lambda h, i: root.resolve() if i == pid else None)
    return SimpleNamespace(root=root.resolve(), id=pid)


def test_the_hint_in_a_new_agents_md(home, project):
    run("graphify.hint.on", {"project": project.id})
    text = (project.root / "AGENTS.md").read_text()
    assert text == graphify_panel.HINT and graphify_panel.hint_where(project.root) == "AGENTS.md"
    [record] = records(home)
    assert record["section"] == [graphify_panel.HINT_START, graphify_panel.HINT_END] and record["created"]
    run("graphify.hint.on", {"project": project.id})
    assert (project.root / "AGENTS.md").read_text() == text and len(records(home)) == 1  # once
    run("graphify.hint.off", {"project": project.id})
    assert not (project.root / "AGENTS.md").exists() and records(home) == []


def test_the_hint_keeps_the_users_text(home, project):
    agents = project.root / "AGENTS.md"
    agents.write_text("# Rules\n\nBe brief.\n")
    run("graphify.hint.on", {"project": project.id})
    assert agents.read_text() == "# Rules\n\nBe brief.\n\n" + graphify_panel.HINT
    undo_all(home)  # uninstall
    assert agents.read_text() == "# Rules\n\nBe brief.\n"
    run("graphify.hint.on", {"project": project.id})
    agents.write_text(agents.read_text() + "\nMore of mine.\n")
    run("graphify.hint.off", {"project": project.id})
    assert agents.read_text() == "# Rules\n\nBe brief.\n\nMore of mine.\n" and records(home) == []


def test_uninstall_takes_out_the_hint_after_the_user_edited_the_file(home, project):
    agents = project.root / "AGENTS.md"
    agents.write_text("# Rules\n")
    run("graphify.hint.on", {"project": project.id})
    agents.write_text("# Rules, edited\n\n" + agents.read_text().split("\n", 1)[1] + "\n## Later, mine\n")
    undo_all(home)  # uninstall: a whole-file record would have left the hint in place
    assert agents.read_text() == "# Rules, edited\n\n## Later, mine\n"
    assert graphify_panel.HINT_START not in agents.read_text()


def test_the_hint_goes_where_hermes_reads_and_never_hides_claude_md(home, project):
    claude = project.root / "CLAUDE.md"
    claude.write_text("# House rules\n")
    result = run("graphify.hint.on", {"project": project.id})
    assert result["path"] == str(claude) and not (project.root / "AGENTS.md").exists()
    assert claude.read_text() == "# House rules\n\n" + graphify_panel.HINT
    undo_all(home)
    assert claude.read_text() == "# House rules\n"


def test_hint_off_without_a_record_never_leaves_an_empty_file(home, project):
    agents = project.root / "AGENTS.md"
    agents.write_text(graphify_panel.HINT)  # by hand, or from a backup: no record
    run("graphify.hint.off", {"project": project.id})
    assert not agents.exists()
    agents.write_text("Mine.\n\n" + graphify_panel.HINT + "\n\n")
    run("graphify.hint.off", {"project": project.id})
    assert agents.read_text() == "Mine.\n"
    agents.write_text(graphify_panel.HINT_START + "\nno end mark\n")
    with pytest.raises(rg.JobError, match="lost its end mark"):
        run("graphify.hint.off", {"project": project.id})


def test_fill_sets_only_what_the_file_lacks(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("[tracking]\nenabled = false\n")
    assert filechanges.fill(config, {"tracking.enabled": True, "tracking.history_days": 90})
    assert tomllib.loads(config.read_text()) == {"tracking": {"enabled": False, "history_days": 90}}
    assert not filechanges.fill(config, {"tracking.history_days": 30})
    with pytest.raises(ValueError):
        filechanges.fill(tmp_path / "notes.md", {"a": 1})


@pytest.mark.parametrize("before, gap", [(None, ""), ("", ""), ("Mine.", "\n\n"), ("Mine.\n", "\n"), ("Mine.\n\n", ""),
                                         ("Mine.\r\n", "\r\n"), ("Mine.\r\n\r\n", "")])
def test_a_section_and_its_undo_give_the_file_back(tmp_path, before, gap):
    path, state = tmp_path / "AGENTS.md", st.State()
    if before is not None:
        path.write_bytes(before.encode())  # bytes: every OS checks the same line ends
    body = "<!-- s -->\nhint\n<!-- e -->\n"
    assert filechanges.add_section(state, "p", path, "<!-- s -->", "<!-- e -->", body)
    nl = "\r\n" if "\r\n" in (before or "") else "\n"  # a CRLF file gets a CRLF section
    assert path.read_bytes().decode() == (before or "") + gap + body.replace("\n", nl)
    assert not filechanges.add_section(state, "p", path, "<!-- s -->", "<!-- e -->", body)  # once
    [record] = state.profiles["p"]["file_changes"]
    assert record["gap"] == gap and record.get("created", False) == (before is None)
    assert filechanges.undo(record) is None and filechanges.where(record) == str(path)
    assert (path.read_bytes().decode() if path.exists() else None) == (before or None)  # an empty file is never left
    assert filechanges.undo(record) is None  # already out
    with pytest.raises(ValueError):
        filechanges.add_section(state, "p", path, "<!-- s -->", "<!-- e -->", "hint\n")
    path.write_bytes(b"\xff<!-- s -->")
    assert "no longer UTF-8" in filechanges.cut_section(path, "<!-- s -->", "<!-- e -->")


def test_an_unknown_project_and_no_working_folder(home, monkeypatch):
    with pytest.raises(rg.JobError, match="not a project Hermes knows"):
        run("graphify.hint.on", {"project": "0123456789ab"})
    with pytest.raises(rg.JobError, match="Choose a project"):
        rg._root(home, {})
    (home / "config.yaml").write_text(f"terminal:\n  cwd: {json.dumps(str(home.parent))}\n")
    with pytest.raises(rg.JobError, match="Choose a project"):  # the home folder is no project
        rg._root(home, {})
    monkeypatch.setattr(graphify_panel, "find", lambda h, i: Path.home().resolve())
    with pytest.raises(rg.JobError, match="home folder is no project"):
        rg._root(home, {"project": "0123456789ab"})


class FakeChild:
    def __init__(self, argv, cwd=None, env=None, **kw):
        FakeChild.seen.append((argv, cwd, env))
        self.stdout = iter(["Rebuilt: 217 nodes, 483 edges\n"])

    def wait(self):
        return FakeChild.code


def test_build_and_hooks_run_graphify_without_keys(home, project, monkeypatch):
    FakeChild.seen, FakeChild.code = [], 0
    monkeypatch.setattr(rg.subprocess, "Popen", FakeChild)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    lines = []
    job = SimpleNamespace(home=home, say=lines.append)
    a = actions.REGISTRY["graphify.build"]
    assert a.run(actions.check_args(a, {"project": project.id}), job) == {"project": project.id, "root": str(project.root)}
    argv, cwd, env = FakeChild.seen[0]
    assert argv[1:] == ["update", "."] and cwd == str(project.root) and "OPENAI_API_KEY" not in env
    assert lines[0].startswith("$ graphify update .") and "217 nodes" in lines[1]
    repo = {}
    monkeypatch.setattr(graphify_panel, "_git", lambda root: repo)  # git itself is tested in the panels' tests
    with pytest.raises(rg.JobError, match="not in a git repository"):
        actions.REGISTRY["graphify.hook.on"].run({"project": project.id}, job)
    repo.update(top=project.root.parent, head=None, hook=project.root.parent / ".git" / "hooks" / "post-commit")
    actions.REGISTRY["graphify.hook.on"].run({"project": project.id}, job)  # deeper in a repository with no commit yet
    assert FakeChild.seen[-1][0][1:] == ["hook", "install"]
    FakeChild.code = 1
    with pytest.raises(rg.JobError, match="exit code 1"):
        actions.REGISTRY["graphify.hook.off"].run({"project": project.id}, job)


def test_keep_fresh_on_commit_is_recorded_for_uninstall(home, project, monkeypatch):
    FakeChild.seen, FakeChild.code = [], 0
    monkeypatch.setattr(rg.subprocess, "Popen", FakeChild)
    job = SimpleNamespace(home=home, say=lambda line: None)
    hook = project.root / ".git" / "hooks" / "post-commit"
    monkeypatch.setattr(graphify_panel, "_git", lambda root: {"top": project.root, "head": None, "hook": hook})

    def integrations():
        return st.load_state().profiles.get(str(home), {}).get("integrations", [])
    actions.REGISTRY["graphify.hook.on"].run({"project": project.id}, job)
    actions.REGISTRY["graphify.hook.on"].run({"project": project.id}, job)
    assert integrations() == [{"ran": ["graphify", "hook", "install"], "added": str(project.root)}]  # once
    actions.REGISTRY["graphify.hook.off"].run({"project": project.id}, job)
    assert integrations() == []
    hook.parent.mkdir(parents=True)
    hook.write_text(graphify_panel.HOOK_MARK + "\n", encoding="utf-8")  # on before: the user's, uninstall leaves it
    actions.REGISTRY["graphify.hook.on"].run({"project": project.id}, job)
    assert integrations() == []


def test_the_query_log_switch(home):
    run("graphify.log.on")
    assert graphify_panel.log_on(home) and graphify_panel.log_path(home).parent.is_dir()
    run("graphify.log.off")
    assert not graphify_panel.log_on(home) and records(home) == []


def test_a_held_state_lock_is_a_clear_error(home, monkeypatch):
    class Held:
        def __enter__(self):
            raise st.Busy()

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(rg._state, "lock", lambda: Held())
    with pytest.raises(rg.JobError, match="Try again when it ends"):
        run("rtk.ledger.on")


def test_the_routes(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_rg", ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    monkeypatch.setattr(api.rg_rtk, "find_rtk", lambda: None)
    monkeypatch.setattr(api.rg_rtk, "config_path", lambda env=None: tmp_home / "rtk-config" / "config.toml")
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    client = TestClient(app)
    base = "/api/plugins/polytropos"
    for bad in ("0", "401", "x", "-1", "%C2%B2"):  # the last is "²": a digit to str.isdigit, not to int()
        r = client.get(f"{base}/rtk?days={bad}")
        assert r.status_code == 422 and r.json() == {"error": "days must be a whole number from 1 to 400"}
    view = client.get(f"{base}/rtk?days=7").json()
    assert view["installed"] is False and view["period"]["days"] == 7 and view["scope"] == "machine"
    for bad in ("0", "x", "%C2%B2"):
        r = client.get(f"{base}/rtk/projects?days={bad}")
        assert r.status_code == 422 and r.json() == {"error": "days must be a whole number from 1 to 400"}
    assert client.get(f"{base}/rtk/projects?days=7").json()["projects"] == []
    assert client.get(f"{base}/graphify").json()["projects"] == []
    for route in ("graph", "report", "explain"):
        r = client.get(f"{base}/graphify/{route}?project=../x&node=n0")
        assert r.status_code == 422 and r.json() == {"error": "project must be a project id from GET /graphify"}
        r = client.get(f"{base}/graphify/{route}?project=0123456789ab&node=n0&built=1764676800.5")
        assert r.status_code == 404 and r.json() == {"error": "That is not a project Hermes knows in this profile"}
    for bad in ("", "n%0A0", "x" * 513):
        r = client.get(f"{base}/graphify/explain?project=0123456789ab&node={bad}")
        assert r.status_code == 422 and "node must be" in r.json()["error"]
    root = tmp_home / "src" / "alpha"
    root.mkdir(parents=True)
    monkeypatch.setattr(api.rg_graphify, "find", lambda h, i: root if i == "0123456789ab" else None)
    for route in ("graph", "report", "explain"):  # no graph yet: 409, which the view asks again
        r = client.get(f"{base}/graphify/{route}?project=0123456789ab&node=n0")
        assert r.status_code == 409 and "error" in r.json()
    (root / "graphify-out").mkdir()
    (root / "graphify-out" / "graph.json").write_text(json.dumps({
        "nodes": [{"id": "n0", "label": "a()"}, {"id": "n1", "label": "b()"}],
        "links": [{"source": "n0", "target": "n1", "relation": "calls", "confidence": "EXTRACTED"}]}))
    (root / "graphify-out" / "GRAPH_REPORT.md").write_text("# Graph Report\n\n## Summary\n- 2 nodes\n")
    r = client.get(f"{base}/graphify/explain?project=0123456789ab&node=n0").json()
    assert r["label"] == "a()" and r["connections"][0]["id"] == "n1" and r["project"] == "0123456789ab"
    assert client.get(f"{base}/graphify/report?project=0123456789ab").json()["sections"][0]["title"] == "Summary"
    assert client.get(f"{base}/graphify/graph?project=0123456789ab").json()["name"] == "alpha"
    r = client.get(f"{base}/graphify/explain?project=0123456789ab&node=gone")
    assert r.status_code == 404 and "changed since" in r.json()["error"]
    monkeypatch.setattr(api.rg_graphify, "panel", lambda h: 1 / 0)
    r = client.get(f"{base}/graphify")
    assert r.status_code == 500 and r.json() == {"error": "Polytropos could not read the graphs: ZeroDivisionError"}
