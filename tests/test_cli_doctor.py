"""The structured doctor: ids and parts on every result, and the checks for rtk, graphify's skill and a gateway that
still runs old router code."""

import json
import os
from types import SimpleNamespace

from polytropos import doctor
from polytropos._shared import paths


def only(results):
    assert len(results) == 1, results
    return results[0]


def test_every_result_gets_an_id_and_a_part():
    def check_rtk(ctx):
        return [doctor.CheckResult("warn", "a"), doctor.CheckResult("warn", "b")]

    def check_programs(ctx):
        return [doctor.CheckResult("warn", "c", id="qmd", part="qmd"), doctor.CheckResult("warn", "d", id="qmd")]

    def check_custom(ctx):
        raise RuntimeError("boom")

    got = doctor.run_checks(None, (check_rtk, check_programs, check_custom))
    assert [(r.id, r.part) for r in got] == [("rtk", "rtk"), ("rtk.2", "rtk"), ("programs.qmd", "qmd"),
                                             ("programs.qmd.2", "polytropos"), ("custom", "polytropos")]
    assert got[-1].status == "fail" and got[-1].label == "check custom failed" and got[-1].detail == "RuntimeError: boom"


def test_the_quick_checks_are_doctor_checks():
    assert set(doctor.QUICK) <= set(doctor.CHECKS)
    assert set(doctor.PARTS) <= {doctor.check_name(c) for c in doctor.CHECKS}


def test_rtk_is_checked_from_its_program_to_its_enabled_plugin(tmp_path):
    hermes = tmp_path / ".hermes"
    hermes.mkdir()
    ctx = SimpleNamespace(home=tmp_path, hermes_home=hermes, platform="linux", which=lambda name: None)
    assert doctor.check_rtk(ctx) == []  # no rtk: the programs check says so
    ctx.which = lambda name: "/usr/local/bin/rtk"
    r = only(doctor.check_rtk(ctx))
    assert r.status == "warn" and r.fix == "hermes polytropos install --only rtk"
    (hermes / "plugins" / "rtk-rewrite").mkdir(parents=True)
    for config in ("", "plugins:\n  enabled: [rtk-rewrite]\n  disabled: [rtk-rewrite]\n"):
        (hermes / "config.yaml").write_text(config)
        r = only(doctor.check_rtk(ctx))
        assert r.status == "warn" and r.fix == "hermes plugins enable rtk-rewrite" and "plugins.enabled" in r.detail
    (hermes / "config.yaml").write_text("plugins:\n  enabled: [rtk-rewrite]\n")
    assert only(doctor.check_rtk(ctx)).status == "ok"
    ctx.which = lambda name: None  # installed in ~/.local/bin, which the gateway's PATH lacks
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    (tmp_path / ".local" / "bin" / "rtk").write_text("")
    r = only(doctor.check_rtk(ctx))
    assert r.status == "warn" and "PATH" in r.label and str(tmp_path / ".local" / "bin") in r.detail
    assert str(tmp_path / ".local" / "bin") in r.fix  # p2-rtk-graphify: the finding has a fix now, the PATH line


def test_graphify_skill_names_an_old_copy(tmp_path):
    assert doctor.graphify_skill(tmp_path, "0.9.112") is None
    skill = tmp_path / "skills" / "graphify"
    skill.mkdir(parents=True)
    (skill / ".graphify_version").write_text("0.9.100\n")
    assert doctor.graphify_skill(tmp_path, "0.9.112") == "0.9.100"
    assert doctor.graphify_skill(tmp_path, "0.9.100") is None


def test_a_gateway_that_runs_an_older_build_of_the_same_version_is_found(tmp_home):
    home = tmp_home / ".hermes"
    router = home / "plugins" / "polytropos-router"
    router.mkdir(parents=True)
    (router / "plugin.yaml").write_text("name: polytropos-router\nversion: 0.4.0\n")
    (router / "client.py").write_text("PHASES = ('answering',)\n")
    (router / "__pycache__").mkdir()
    (router / "__pycache__" / "client.cpython-313.pyc").write_bytes(b"compiled")
    build, changed = paths.build_id(router)
    (router / "__pycache__" / "client.cpython-313.pyc").write_bytes(b"compiled again")  # not code that counts
    assert paths.build_id(router) == (build, changed) and len(build) == 12
    traces = paths.state_dir() / "router-traces.jsonl"
    traces.parent.mkdir(parents=True, exist_ok=True)
    stamps = iter(range(1, 100))

    def last(**line):
        traces.write_text(json.dumps({"time": changed + 10, "v": "0.4.0", "profile": str(home), **line}) + "\n")
        stamp = int(changed * 1e9) + next(stamps) * 10**6  # the reader caches by size and time
        os.utime(traces, ns=(stamp, stamp))
        return doctor.stale_router(home)

    assert last(build="000000000000") == ("0.4.0 (build 000000000000)", f"0.4.0 (build {build})")
    assert last(build=build) is None
    assert last() is None  # a line from before the build stamp: the versions decide
    assert last(build="000000000000", v="0.3.2") == ("0.3.2", "0.4.0")
    (home / "gateway.pid").write_text("1")
    os.utime(home / "gateway.pid", (changed + 20, changed + 20))  # a gateway that started after the line
    assert last(build="000000000000") is None


def test_a_gateway_that_runs_old_router_code_is_found_in_the_traces(tmp_home):
    home = tmp_home / ".hermes"
    router = home / "plugins" / "polytropos-router"
    router.mkdir(parents=True)
    (router / "plugin.yaml").write_text("name: polytropos-router\nversion: 0.5.0\n")
    changed = (router / "plugin.yaml").stat().st_mtime
    traces = paths.state_dir() / "router-traces.jsonl"
    traces.parent.mkdir(parents=True, exist_ok=True)

    stamps = iter(range(1, 100))

    def write(*records):
        traces.write_text("".join(json.dumps(r) + "\n" for r in records))
        stamp = int(changed * 1e9) + next(stamps) * 10**6  # a new time for each file: the reader caches by size and time
        os.utime(traces, ns=(stamp, stamp))

    ctx = SimpleNamespace(hermes_home=home)
    assert doctor.stale_router(home) is None and doctor.check_gateway_code(ctx) == []  # no traces: nothing to say
    write({"time": changed - 10, "v": "0.4.0", "profile": str(home)})  # from before the update
    assert doctor.stale_router(home) is None
    write({"time": changed + 10, "v": "0.4.0", "profile": str(home)})
    assert doctor.stale_router(home) == ("0.4.0", "0.5.0")
    r = only(doctor.check_gateway_code(ctx))
    assert r.status == "warn" and r.label == "chats still run router 0.4.0, and 0.5.0 is installed"
    assert r.fix == "hermes gateway restart"
    write({"time": changed + 10, "v": "0.4.0", "profile": str(home)},
          {"time": changed + 20, "v": "0.5.0", "profile": str(home)})  # after a restart
    assert doctor.stale_router(home) is None
    write({"time": changed + 10, "v": "0.4.0", "profile": str(tmp_home / "other")})  # another profile's chats
    assert doctor.stale_router(home) is None
