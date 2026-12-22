"""Jobs: one per profile and action at a time, their logs and state on disk, and the environment of their commands."""

import contextvars
import json
import os
import re
import sys
import threading
import time
import types

import pytest

from polytropos import jobs


def wait(home, job_id, timeout=10.0, module=jobs):
    """The job's view once it ended and gave its action free again. module: the dashboard's own copy of jobs.py."""
    deadline = time.monotonic() + timeout
    while True:
        view = module.get(home, job_id)
        with module._lock:
            running = job_id in module._running.values()
        if view["state"] != "running" and not running:
            return view
        assert time.monotonic() < deadline, view
        time.sleep(0.01)


def test_a_job_runs_once_per_profile_and_action_at_a_time(tmp_path):
    home, said, gate = tmp_path / "p1", threading.Event(), threading.Event()

    def work(job):
        job.say("working")
        said.set()
        gate.wait(10)
        return {"ok": True}

    first = jobs.start(home, "test.slow", work)
    assert re.fullmatch(r"[0-9a-f]{32}", first)
    with pytest.raises(jobs.Busy):
        jobs.start(home, "test.slow", work)
    other = jobs.start(tmp_path / "p2", "test.slow", lambda job: None)  # another profile is not held up
    assert other != first and said.wait(10)
    running = jobs.get(home, first)
    assert running["state"] == "running" and running["ended"] is None and running["lines"] == ["working"]
    gate.set()
    view = wait(home, first)
    assert view == {"id": first, "action": "test.slow", "state": "done", "started": view["started"],
                    "ended": view["ended"], "lines": ["working"], "result": {"ok": True}, "error": None}
    assert view["ended"] >= view["started"]
    wait(tmp_path / "p2", other)
    wait(home, jobs.start(home, "test.slow", lambda job: None))  # free again


def test_a_job_keeps_the_context_of_the_request_that_started_it(tmp_path):
    profile = contextvars.ContextVar("profile", default=None)  # Hermes binds the request's profile in one
    token = profile.set("work")
    try:
        job_id = jobs.start(tmp_path, "test.context", lambda job: {"profile": profile.get()})
    finally:
        profile.reset(token)
    assert wait(tmp_path, job_id)["result"] == {"profile": "work"}


def test_a_failed_job_says_why(tmp_path):
    def broken(job):
        raise RuntimeError("the disk is full")

    def refused(job):
        raise jobs.JobError("FreeLLMAPI did not answer")

    view = wait(tmp_path, jobs.start(tmp_path, "test.broken", broken))
    assert view["state"] == "failed" and view["error"] == "RuntimeError: the disk is full"
    assert view["lines"] == ["RuntimeError: the disk is full"] and view["result"] is None
    view = wait(tmp_path, jobs.start(tmp_path, "test.refused", refused))
    assert view["error"] == "FreeLLMAPI did not answer"  # in the words the action chose


def test_job_ids_are_checked_and_jobs_stay_in_their_profile(tmp_path):
    home = tmp_path / "p1"
    for bad in ("", "../../../etc/passwd", "A" * 32, "0" * 31, "0" * 33, "g" * 32, None, 5):
        with pytest.raises(ValueError):
            jobs.get(home, bad)
    job_id = jobs.start(home, "test.mine", lambda job: None)
    wait(home, job_id)
    assert jobs.get(tmp_path / "p2", job_id) is None
    assert jobs.get(home, "0" * 32) is None
    assert jobs.latest(home, "test.mine").id == job_id and jobs.latest(tmp_path / "p2", "test.mine") is None


def test_a_job_still_shows_after_a_restart_and_a_running_one_shows_as_failed(tmp_path, monkeypatch):
    job_id = jobs.start(tmp_path, "test.restart", lambda job: job.say("line one") or {"n": 1})
    wait(tmp_path, job_id)
    monkeypatch.delitem(jobs._jobs, job_id)  # as after the dashboard restarted
    view = jobs.get(tmp_path, job_id)
    assert view["state"] == "done" and view["result"] == {"n": 1} and view["lines"] == ["line one"]
    state = jobs.folder(tmp_path) / f"{job_id}.json"
    state.write_text(json.dumps({**json.loads(state.read_text()), "state": "running", "ended": None}))
    view = jobs.get(tmp_path, job_id)
    assert view["state"] == "failed" and view["error"] == "The dashboard stopped while this job ran"
    state.write_text("[1, 2]")
    assert jobs.get(tmp_path, job_id) is None


def test_a_job_serves_its_last_200_lines_and_its_log_stops_growing(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_LOG", 1000)

    def chatty(job):
        for i in range(500):
            job.say(f"line {i}\n")

    job_id = jobs.start(tmp_path, "test.chatty", chatty)
    view = wait(tmp_path, job_id)
    assert view["lines"] == [f"line {i}" for i in range(300, 500)]
    log = (jobs.folder(tmp_path) / f"{job_id}.log").read_text().splitlines()
    gap = next(i for i, text in enumerate(log) if text.startswith("["))
    assert log[:gap] == [f"line {i}" for i in range(gap)]  # written until the log reached MAX_LOG
    assert sum(len(text) + 1 for text in log[:gap]) >= 1000 > sum(len(text) + 1 for text in log[:gap - 1])
    assert log[gap] == f"[{300 - gap} lines left out]" and log[gap + 1:] == view["lines"]
    monkeypatch.delitem(jobs._jobs, job_id)
    assert jobs.get(tmp_path, job_id)["lines"] == view["lines"]  # the same lines after a restart


def test_a_long_line_is_cut(tmp_path):
    view = wait(tmp_path, jobs.start(tmp_path, "test.long", lambda job: job.say("x" * 5000)))
    assert view["lines"] == ["x" * jobs.MAX_LINE]


def test_jobs_older_than_a_day_go(tmp_path, monkeypatch):
    old = jobs.start(tmp_path, "test.old", lambda job: job.say("old"))
    wait(tmp_path, old)
    day_ago = time.time() - jobs.KEEP_S - 60
    for suffix in (".log", ".json"):
        os.utime(jobs.folder(tmp_path) / f"{old}{suffix}", (day_ago, day_ago))
    monkeypatch.setattr(jobs._jobs[old], "ended", day_ago)
    new = jobs.start(tmp_path, "test.new", lambda job: None)
    wait(tmp_path, new)
    assert old not in jobs._jobs and jobs.get(tmp_path, old) is None
    assert sorted(p.name for p in jobs.folder(tmp_path).iterdir()) == [f"{new}.json"]  # it said nothing: no log


CHILD = """import os, sys
print("home=" + os.environ.get("HERMES_HOME", ""))
print("launch=" + os.environ.get("LAUNCH_PROFILE_KEY", "none"))
print("own=" + os.environ.get("PROFILE_KEY", "none"))
print("input=" + repr(sys.stdin.read()))
print("argv=" + " ".join(sys.argv[1:]))
sys.exit(3)
"""


def command_job(home, monkeypatch):
    monkeypatch.setattr(jobs, "hermes_command", lambda argv: [sys.executable, "-c", CHILD, *argv])
    monkeypatch.setenv("LAUNCH_PROFILE_KEY", "sk-launch-profile")  # the dashboard's own environment
    view = wait(home, jobs.start(home, "test.cli", lambda job: {"code": job.cli(["doctor"])}))
    assert view["lines"][0] == "$ hermes polytropos doctor --yes"
    assert f"home={home}" in view["lines"] and "input=''" in view["lines"]  # no input: no question can wait
    assert "argv=polytropos doctor --yes" in view["lines"] and view["result"] == {"code": 3}
    assert jobs.latest(home, "test.cli").code == 3
    return view["lines"]


def test_a_command_gets_this_profiles_environment_from_hermes(tmp_path, monkeypatch):
    seen = {}

    def served_profile_child_env(base=None, *, target_home=None, inherit_credentials=False):
        seen.update(target_home=target_home, inherit_credentials=inherit_credentials)
        return {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                "PROFILE_KEY": "sk-this-profile"}

    for name in ("tools", "tools.environments", "tools.environments.local"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["tools.environments.local"].served_profile_child_env = served_profile_child_env
    lines = command_job(tmp_path, monkeypatch)
    assert seen == {"target_home": str(tmp_path), "inherit_credentials": True}
    assert "own=sk-this-profile" in lines and "launch=none" in lines


def test_a_command_outside_hermes_gets_no_keys(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "tools", None)  # no Hermes helper to import
    lines = command_job(tmp_path, monkeypatch)
    assert "launch=none" in lines and "own=none" in lines


def test_a_command_that_cannot_start_fails_its_job_plainly(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "hermes_command", lambda argv: [str(tmp_path / "no-such-program")])
    view = wait(tmp_path, jobs.start(tmp_path, "test.missing", lambda job: job.cli(["update", "programs"])))
    assert view["state"] == "failed"
    assert view["error"] == "hermes polytropos update could not start: FileNotFoundError"
