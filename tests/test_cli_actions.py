"""The actions registry and its routes: what the dashboard may run for a profile, with which arguments, and the doctor's
fixes as actions."""

import importlib.util
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from polytropos import actions, board, jobs, parts
from test_cli_jobs import wait

ROOT = Path(__file__).resolve().parent.parent


def test_every_action_belongs_to_a_part_and_has_a_label():
    assert "updates.check" in actions.REGISTRY  # from parts.py, through MODULES
    for a in actions.REGISTRY.values():
        assert a.part in parts.PARTS and a.label and "/" not in a.id, a.id  # the id is a path segment
    confirms = {a.id: a.confirm for a in actions.REGISTRY.values()}
    assert "274 MB" in confirms["install.memory"] and "lost" in confirms["rollback.freellmapi"]


def test_an_action_is_registered_once(monkeypatch):
    monkeypatch.setattr(actions, "REGISTRY", dict(actions.REGISTRY))
    with pytest.raises(ValueError):
        actions.action("doctor.run", "Run it again", "polytropos")(lambda args, job: None)


def test_arguments_must_be_allow_listed():
    a = actions.Action("test.args", "Test", "polytropos", lambda args, job: args,
                       args={"days": (1, 7), "level": ("lite", "full")})
    assert actions.check_args(a, {}) == {}
    assert actions.check_args(a, {"days": 7, "level": "lite"}) == {"days": 7, "level": "lite"}
    for bad in ([], "days", None, {"other": 1}, {"days": 3}, {"days": True}, {"days": "7"}, {"days": 7.0},
                {"level": ["lite"]}, {"level": None}):
        with pytest.raises(actions.BadArgs):
            actions.check_args(a, bad)


def test_why_an_action_cannot_run(tmp_path, monkeypatch):
    mac = actions.Action("test.mac", "Test", "ollama", lambda args, job: None, platforms=("darwin",))
    monkeypatch.setattr(actions.sys, "platform", "linux")
    assert actions.why_not(mac, tmp_path) == "This runs on macOS only"
    monkeypatch.setattr(actions.sys, "platform", "darwin")
    assert actions.why_not(mac, tmp_path) is None
    broken = actions.Action("test.broken", "Test", "polytropos", lambda args, job: None, available=lambda home: 1 / 0)
    assert actions.why_not(broken, tmp_path) == "Polytropos could not check whether this can run: ZeroDivisionError"


def test_the_listing_has_the_contracts_shape(tmp_path):
    listed = actions.listing(tmp_path)
    assert list(listed) == ["actions"] and [a["id"] for a in listed["actions"]] == list(actions.REGISTRY)
    for a in listed["actions"]:
        assert set(a) == {"id", "label", "part", "confirm", "available", "why"}
        assert a["available"] is (a["why"] is None)


@pytest.fixture
def registry(monkeypatch):
    """An empty registry, for the actions of a test."""
    monkeypatch.setattr(actions, "REGISTRY", {})
    return actions.REGISTRY


def test_an_instant_action_answers_and_a_slow_one_starts_a_job(tmp_path, registry):
    actions.action("test.now", "Now", "polytropos", slow=False, args={"n": (1, 2)})(
        lambda args, job: {"args": args, "job": job})
    actions.action("test.later", "Later", "polytropos")(lambda args, job: job.say("hi") or {"done": True})
    actions.action("test.never", "Never", "polytropos", available=lambda home: "It cannot run here")(
        lambda args, job: pytest.fail("ran"))
    board.cached(("attention", str(tmp_path)), lambda: "old", ttl=3600)
    assert actions.start("test.now", {"n": 2}, tmp_path) == {"result": {"args": {"n": 2}, "job": None}}
    assert board.cached(("attention", str(tmp_path)), lambda: "new", ttl=3600) == "new"  # an action drops what it changed
    view = wait(tmp_path, actions.start("test.later", {}, tmp_path)["job"])
    assert view["result"] == {"done": True} and view["lines"] == ["hi"] and view["action"] == "test.later"
    with pytest.raises(LookupError):
        actions.start("test.nope", {}, tmp_path)
    with pytest.raises(actions.BadArgs):
        actions.start("test.now", {"n": 3}, tmp_path)
    with pytest.raises(actions.Unavailable, match="It cannot run here"):
        actions.start("test.never", {}, tmp_path)


def test_a_command_action_runs_with_yes_and_names_a_failing_exit_code():
    argv = []
    run = actions.REGISTRY["rollback.freellmapi"].run
    assert run({}, SimpleNamespace(cli=lambda a: argv.append(a) or 0)) == {"exit_code": 0}
    assert argv == [["rollback", "freellmapi", "--discard-changes"]]  # the dashboard asked first, with its confirm
    with pytest.raises(jobs.JobError, match="hermes polytropos update programs ended with exit code 2. The lines"):
        actions.REGISTRY["update.programs"].run({}, SimpleNamespace(cli=lambda a: 2))


def test_doctor_fixes_become_actions_or_commands(tmp_path, monkeypatch):
    assert actions.fix_of("", tmp_path) is None
    assert actions.fix_of("hermes polytropos install --only memory", tmp_path) == {"action": "install.memory",
                                                                                  "label": "Set up memory"}
    for command in ("hermes gateway restart", "hermes polytropos install --only memory --vault <folder>",
                    "echo 'unbalanced", "sudo pmset -a sleep 0"):
        assert actions.fix_of(command, tmp_path) == {"command": command}
    monkeypatch.setattr(actions.shutil, "which", lambda name: None)  # no npm: the command, to run once npm is there
    assert actions.fix_of("hermes polytropos install --only qmd", tmp_path) == {
        "command": "hermes polytropos install --only qmd"}
    monkeypatch.setattr(actions.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert actions.fix_of("hermes polytropos install --only qmd", tmp_path) == {"action": "install.qmd",
                                                                               "label": "Install qmd"}


def test_a_doctor_report_counts_and_structures_its_results(tmp_path):
    results = [{"id": "rtk", "part": "rtk", "status": "warn", "label": "rtk's plugin is off", "detail": "Why",
                "fix": "hermes plugins enable rtk-rewrite"}, {"status": "ok", "label": "fine"}]
    assert actions.report(tmp_path, results, when=5.0) == {"time": 5.0, "counts": {"warn": 1, "ok": 1}, "results": [
        {"id": "rtk", "part": "rtk", "status": "warn", "label": "rtk's plugin is off", "detail": "Why",
         "fix": {"command": "hermes plugins enable rtk-rewrite"}},
        {"id": "", "part": "polytropos", "status": "ok", "label": "fine", "detail": "", "fix": None}]}


def test_the_doctor_action_returns_its_saved_run_or_says_it_saved_none(tmp_path):
    result = {"id": "gateway_code", "part": "polytropos-router", "status": "warn", "label": "old router code",
              "detail": "", "fix": "hermes gateway restart"}

    def doctor(argv):
        board.save_doctor(tmp_path, [result])
        return 0

    run = actions.REGISTRY["doctor.run"].run
    got = run({}, SimpleNamespace(home=tmp_path, cli=doctor))
    assert got["exit_code"] == 0 and got["counts"] == {"warn": 1}
    assert got["results"][0]["fix"] == {"command": "hermes gateway restart"}
    board.save_doctor(tmp_path, [result], now=1.0)  # an old run: not this one's
    with pytest.raises(jobs.JobError, match=r"The doctor stopped before it saved results \(exit code 2\)"):
        run({}, SimpleNamespace(home=tmp_path, cli=lambda argv: 2))


# --- the routes


@pytest.fixture
def api(tmp_home, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_actions_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.actions, "REGISTRY", dict(module.actions.REGISTRY))
    app = FastAPI()
    app.include_router(module.router, prefix="/api/plugins/polytropos")
    return SimpleNamespace(client=TestClient(app), module=module, home=home)


def finished(api, job_id):
    """The job as GET /jobs/<id> shows it once it ended."""
    view = wait(api.home, job_id, module=api.module.jobs)
    assert api.client.get(f"/api/plugins/polytropos/jobs/{job_id}").json() == view
    return view


def test_the_action_routes_answer_as_the_contract_says(api):
    url, act, gate = "/api/plugins/polytropos/", api.module.actions, threading.Event()
    act.action("test.slow", "Slow", "polytropos", args={"level": ("lite", "full")})(
        lambda args, job: gate.wait(10) and {"level": args.get("level")})
    act.action("test.now", "Now", "polytropos", slow=False)(lambda args, job: {"answer": 42})
    act.action("test.never", "Never", "polytropos", available=lambda home: "Not on this machine")(
        lambda args, job: None)
    listed = {a["id"]: a for a in api.client.get(url + "actions").json()["actions"]}
    assert listed["test.never"] == {"id": "test.never", "label": "Never", "part": "polytropos", "confirm": None,
                                    "available": False, "why": "Not on this machine"}
    assert api.client.post(url + "actions/test.now", json={"args": {}}).json() == {"result": {"answer": 42}}
    assert api.client.post(url + "actions/test.now").json() == {"result": {"answer": 42}}  # no body: no args
    nope = api.client.post(url + "actions/test.nope", json={})
    assert nope.status_code == 404 and nope.json() == {"detail": "There is no such action"}
    for body in ({"args": {"level": "ultra"}}, {"args": {"other": 1}}, {"args": "lite"}, [1], {"args": {}, "x": 1}):
        assert api.client.post(url + "actions/test.slow", json=body).status_code == 400, body
    never = api.client.post(url + "actions/test.never", json={})
    assert never.status_code == 409 and never.json() == {"detail": "Not on this machine"}
    started = api.client.post(url + "actions/test.slow", json={"args": {"level": "lite"}}).json()
    assert list(started) == ["job"]
    again = api.client.post(url + "actions/test.slow", json={"args": {"level": "full"}})
    assert again.status_code == 409 and again.json() == {"detail": "This action is already running for this profile"}
    running = api.client.get(url + f"jobs/{started['job']}").json()
    assert set(running) == {"id", "action", "state", "started", "ended", "lines", "result", "error"}
    assert running["state"] == "running" and running["action"] == "test.slow"
    gate.set()
    assert finished(api, started["job"])["result"] == {"level": "lite"}
    assert api.client.get(url + "jobs/not-a-job").status_code == 400
    missing = api.client.get(url + "jobs/" + "0" * 32)
    assert missing.status_code == 404 and missing.json() == {"detail": "This profile has no such job"}


def test_commands_that_change_the_machine_run_one_at_a_time_for_every_profile(api, tmp_home, monkeypatch):
    url, gate, hermes = "/api/plugins/polytropos/", threading.Event(), sys.modules["hermes_constants"]
    monkeypatch.setattr(api.module.jobs.Job, "cli", lambda job, argv: gate.wait(10) and 0)
    monkeypatch.setattr(api.module.actions.shutil, "which", lambda name: f"/usr/bin/{name}")
    first = api.client.post(url + "actions/install.graphify", json={}).json()["job"]
    other = tmp_home / "profiles" / "work"
    other.mkdir(parents=True)
    hermes.get_hermes_home = lambda: other  # the same dashboard, another profile
    busy = api.client.post(url + "actions/install.ast-grep", json={})
    assert busy.status_code == 409 and busy.json() == {
        "detail": "Install graphify is running. Polytropos runs its commands one at a time, so start this one when it ends"}
    doctor = api.client.post(url + "doctor").json()["job"]  # it changes nothing, so it runs meanwhile
    gate.set()
    wait(other, doctor, module=api.module.jobs)
    hermes.get_hermes_home = lambda: api.home
    assert finished(api, first)["state"] == "done"
    hermes.get_hermes_home = lambda: other
    assert wait(other, api.client.post(url + "actions/install.ast-grep", json={}).json()["job"],
                module=api.module.jobs)["state"] == "done"  # free again


def test_a_failed_doctor_run_shows_why_and_its_output(api):
    url, act, gate = "/api/plugins/polytropos/", api.module.actions, threading.Event()

    def doctor(args, job):
        job.say("Traceback (most recent call last): ...")
        gate.wait(10)
        raise api.module.jobs.JobError("The doctor stopped before it saved results (exit code 1)")

    act.REGISTRY["doctor.run"] = act.Action("doctor.run", "Run the doctor", "polytropos", doctor, command=("doctor",))
    started = api.client.post(url + "doctor").json()
    assert started["running"] is True and len(started["job"]) == 32
    busy = api.client.post(url + "doctor")
    assert busy.status_code == 409 and busy.json() == {"detail": "The doctor is already running for this profile"}
    gate.set()
    finished(api, started["job"])
    assert api.client.get(url + "doctor").json() == {
        "running": False, "exit_code": None, "last": None, "job": started["job"],
        "error": "The doctor stopped before it saved results (exit code 1)",
        "lines": ["Traceback (most recent call last): ...",
                  "The doctor stopped before it saved results (exit code 1)"]}


def test_attention_and_parts_answer_in_their_shape(api, monkeypatch):
    url = "/api/plugins/polytropos/"
    monkeypatch.setattr(api.module.attention, "quick", lambda home, version: [
        {"id": "rtk", "part": "rtk", "status": "warn", "label": "rtk's plugin is off", "detail": "",
         "fix": "hermes plugins enable rtk-rewrite"}])
    monkeypatch.setattr(api.module.fl, "freellmapi_attention", lambda status: [])
    got = api.client.get(url + "attention").json()
    assert set(got) == {"items", "checked_at", "doctor_at"} and got["doctor_at"] is None
    assert got["items"] == [{"id": "rtk", "part": "rtk", "level": "warn", "title": "rtk's plugin is off", "detail": "",
                             "fix": {"command": "hermes plugins enable rtk-rewrite"}}]
    monkeypatch.setattr(api.module.parts, "program_versions", lambda lock: {})
    got = api.client.get(url + "parts").json()
    assert set(got) == {"parts", "updates_checked"} and [p["id"] for p in got["parts"]] == list(parts.PARTS)
