"""What needs attention: the doctor's quick checks, run at most every 15 seconds, and what only the last full doctor
run saw."""

import pytest

from polytropos import attention, board, cli, doctor
from test_cli import FakeRun

Effects = cli.Effects


@pytest.fixture
def home(tmp_home, monkeypatch):
    refused = lambda url, headers: (0, b"")  # noqa: E731
    monkeypatch.setattr(attention.cli, "Effects", lambda: Effects(run=FakeRun(), http_get=refused))
    (tmp_home / ".hermes").mkdir()
    return tmp_home / ".hermes"


def test_the_quick_checks_run_at_most_every_15_seconds(home, monkeypatch):
    runs = []

    def check_rtk(ctx):
        runs.append(ctx.hermes_home)
        return [doctor.CheckResult("warn", "rtk's Hermes plugin is not enabled in this profile", "Why",
                                   "hermes plugins enable rtk-rewrite"), doctor.CheckResult("ok", "fine")]

    monkeypatch.setattr(doctor, "QUICK", (check_rtk,))
    clock = [100.0]
    view = attention.view(home, "0.23.2", now=lambda: clock[0])
    assert view["items"] == [{"id": "rtk", "part": "rtk", "level": "warn",
                              "title": "rtk's Hermes plugin is not enabled in this profile", "detail": "Why",
                              "fix": {"command": "hermes plugins enable rtk-rewrite"}}]
    assert isinstance(view["checked_at"], float) and view["doctor_at"] is None and runs == [home]
    clock[0] = 114.0
    assert attention.view(home, "0.23.2", now=lambda: clock[0])["checked_at"] == view["checked_at"]
    assert len(runs) == 1
    clock[0] = 115.5
    attention.view(home, "0.23.2", now=lambda: clock[0])
    assert len(runs) == 2


def test_the_last_full_run_adds_what_only_it_sees(home, monkeypatch):
    def check_rtk(ctx):
        return [doctor.CheckResult("warn", "rtk is not on PATH, so its Hermes plugin rewrites nothing")]

    monkeypatch.setattr(doctor, "QUICK", (check_rtk,))
    board.save_doctor(home, [
        {"id": "router", "part": "polytropos-router", "status": "fail", "label": "router config", "detail": "bad",
         "fix": ""},
        {"id": "rtk", "part": "rtk", "status": "warn", "label": "an older rtk result", "detail": "", "fix": ""},
        {"id": "programs.qmd", "part": "qmd", "status": "warn", "label": "qmd 1.0 differs from pinned 2.9.0",
         "detail": "", "fix": "hermes polytropos install --only qmd"},
        {"id": "ponytail", "part": "ponytail", "status": "info", "label": "ponytail adds about 700 tokens"},
        {"status": "fail", "label": "FreeLLMAPI is not running", "detail": "", "fix": ""},  # a run before 0.4.0
        "not a result"], now=50.0)
    view = attention.view(home, "0.23.2")
    assert [(i["id"], i["level"]) for i in view["items"]] == [("router", "fail"), ("rtk", "warn"),
                                                              ("programs.qmd", "warn")]
    assert view["items"][1]["title"] == "rtk is not on PATH, so its Hermes plugin rewrites nothing"  # the newer one
    assert view["doctor_at"] == 50.0


def test_without_a_hermes_version_the_hermes_check_stays_out(home, monkeypatch):
    monkeypatch.setattr(doctor, "QUICK", (doctor.check_hermes,))
    assert attention.view(home, None)["items"] == []  # not "Hermes was not found" on every poll
    board.forget(("attention", str(home)))
    assert [i["id"] for i in attention.view(home, "0.99.0")["items"]] == ["hermes"]


def test_the_real_quick_checks_stay_on_this_machine(home, monkeypatch):
    hosts = []

    def http_get(url, headers):
        hosts.append(url.split("/")[2].rsplit(":", 1)[0])
        return 0, b""

    monkeypatch.setattr(attention.cli, "Effects", lambda: Effects(run=FakeRun(), http_get=http_get))
    view = attention.view(home, "0.23.2")
    assert set(hosts) <= {"127.0.0.1", "localhost"} and hosts
    assert {i["id"].split(".")[0] for i in view["items"]} <= {doctor.check_name(c) for c in doctor.QUICK}
