"""The Parts and Doctor views' server side (docs/dev/parts.md): the details beyond /parts, whatsapp-human-pace's
settings, the plugin switch, a part's checks run again, stack-canary's verdicts and the notice of old router code."""

import importlib.util
import json
import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from polytropos import actions, board, doctor, jobs, parts, parts_details
from polytropos._shared import canary, paths
from polytropos.state import State, save_state
from test_cli_jobs import wait

ROOT = Path(__file__).resolve().parent.parent
MATRIX = {"schema": 1, "cells": [{"ollama": "0.40.16", "model": "llama3.2:3b", "check": c, "status": "pass"}
                                 for c in canary.TOOL_CHECKS]
          + [{"ollama": "0.40.16", "model": "qwen3:8b", "check": "A1", "status": "fail"},
             {"ollama": "0.40.12", "model": "qwen3:8b", "check": "A1", "status": "pass"}]}


@pytest.fixture
def home(tmp_home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {})  # no program runs
    home = tmp_home / ".hermes"
    (home / "plugins").mkdir(parents=True)
    return home


def plugin(home, name, version="1.0.0"):
    folder = home / "plugins" / name
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(f"name: {name}\nversion: {version}\n")
    return folder


class Lines(list):
    """A stand-in job: its profile, and the lines it says."""

    def __init__(self, home):
        super().__init__()
        self.home = home

    def say(self, line):
        self.append(line)


# --- whatsapp-human-pace [41]


def test_pace_reads_the_plugins_own_state_and_counts_waiting_chats_without_their_text(home):
    assert parts_details.pace(home, {}) is None  # not installed
    folder = plugin(home, "whatsapp-human-pace")
    view = parts_details.pace(home, {})
    assert view["pacing"] is True and (view["min_seconds"], view["max_seconds"], view["delay_from"]) == (300, 600, "default")
    assert view["humanize"] is True and view["disclosure"] is True and view["disclosure_text"] == parts_details.PACE_NOTE
    assert view["waiting"] == {"chats": 0, "messages": 0, "next_due": None}
    (home / ".env").write_text("OPENAI_API_KEY=sk-secret\nHUMAN_PACE_MIN_SECONDS=60\nexport HUMAN_PACE_MAX_SECONDS='120'\n"
                               "HUMAN_PACE_DISABLED=true\n")
    view = parts_details.pace(home, {})
    assert (view["min_seconds"], view["max_seconds"], view["delay_from"]) == (60, 120, ".env")
    assert view["pacing"] is False and view["pacing_from"] == ".env"
    (folder / "settings.json").write_text(json.dumps({"enabled": True, "min_seconds": 30, "max_seconds": 10,
                                                      "humanize": False}))
    (folder / "pending.json").write_text(json.dumps({"|31600111": {"due": 2000.0, "texts": ["hoi", "ben je er?"]},
                                                     "|31700222": {"due": 1000.0, "texts": ["later"]}}))
    cfg = {"plugins": {"entries": {"whatsapp-human-pace": {"disclosure": False, "disclosure_text": "Bot"}}}}
    view = parts_details.pace(home, cfg)
    assert view["pacing"] is True and view["pacing_from"] == "settings"
    assert (view["min_seconds"], view["max_seconds"], view["delay_from"]) == (10, 30, "settings")  # as the plugin reads it
    assert view["humanize"] is False and view["disclosure"] is False and view["disclosure_text"] is None
    assert view["waiting"] == {"chats": 2, "messages": 3, "next_due": 1000.0}
    shown = json.dumps(view)
    assert "hoi" not in shown and "31600111" not in shown and "sk-secret" not in shown


def test_pace_settings_are_checked_and_written_as_pace_writes_them(home):
    with pytest.raises(LookupError):
        parts_details.save_pace(home, {"pacing": False})
    folder = plugin(home, "whatsapp-human-pace")
    (folder / "settings.json").write_text(json.dumps({"enabled": True, "other": 1}))
    for bad in (None, [], {}, {"pacing": "no"}, {"humanize": 1}, {"delay": 5}, {"min_seconds": 5},
                {"min_seconds": 5, "max_seconds": "9"}, {"min_seconds": -1, "max_seconds": 5},
                {"min_seconds": 9, "max_seconds": 5}, {"min_seconds": True, "max_seconds": 5},
                {"min_seconds": float("nan"), "max_seconds": 5}, {"min_seconds": 0, "max_seconds": float("inf")},
                {"min_seconds": 0, "max_seconds": parts_details.PACE_MAX_S + 1}):
        with pytest.raises(ValueError):
            parts_details.save_pace(home, bad)
    assert json.loads((folder / "settings.json").read_text()) == {"enabled": True, "other": 1}  # nothing written
    view = parts_details.save_pace(home, {"pacing": False, "humanize": False, "min_seconds": 60, "max_seconds": 180})
    assert view["pacing"] is False and view["humanize"] is False and (view["min_seconds"], view["max_seconds"]) == (60, 180)
    assert json.loads((folder / "settings.json").read_text()) == {
        "enabled": False, "other": 1, "humanize": False, "min_seconds": 60.0, "max_seconds": 180.0}


# --- the plugin switch [22]


@pytest.fixture
def hermes_switch(monkeypatch):
    """Hermes's dashboard switch, as hermes_cli.plugins_cmd offers it from 0.23.2 on."""
    calls, answers = [], {}

    def switch(name, *, enabled):
        calls.append((name, enabled))
        return answers.get(name, {"ok": True, "name": name, "unchanged": False, "restart_required": not enabled})
    module = type(sys)("hermes_cli.plugins_cmd")
    module.dashboard_set_agent_plugin_enabled = switch
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.plugins_cmd", module)
    return SimpleNamespace(calls=calls, answers=answers)


def test_a_plugin_switches_through_hermess_own_switch(home, hermes_switch):
    on, off = actions.REGISTRY["parts.enable"], actions.REGISTRY["parts.disable"]
    assert actions.why_not(on, home) is None and "until it restarts" in off.confirm
    with pytest.raises(jobs.JobError, match="ponytail is not installed in this profile"):
        on.run({"part": "ponytail"}, Lines(home))
    with pytest.raises(jobs.JobError, match="Name the part to switch"):
        on.run({}, Lines(home))
    (home / "plugins" / "rtk-rewrite").mkdir()
    job = Lines(home)
    said = "rtk-rewrite is off in this profile. A running gateway keeps it until it restarts: hermes gateway restart"
    assert off.run({"part": "rtk"}, job) == {"part": "rtk", "plugin": "rtk-rewrite", "on": False, "unchanged": False,
                                             "restart_required": True, "gateway_reloaded": False, "message": said}
    assert hermes_switch.calls == [("rtk-rewrite", False)] and job[-1] == said  # the card keeps it after the swap
    hermes_switch.answers["polymetis"] = {"ok": True, "unchanged": False, "gateway_reloaded": True,
                                          "restart_required": False}
    plugin(home, "polymetis")
    job = Lines(home)
    assert on.run({"part": "polymetis"}, job)["gateway_reloaded"] is True and job[-1] == (
        "polymetis is on. The running gateway loaded it.")
    hermes_switch.answers["rtk-rewrite"] = {"ok": False, "error": "Plugin 'rtk-rewrite' is not installed or bundled."}
    with pytest.raises(jobs.JobError, match="not installed or bundled"):
        on.run({"part": "rtk"}, Lines(home))
    with pytest.raises(actions.BadArgs):
        actions.check_args(on, {"part": "polytropos"})  # switched on Hermes's Plugins page, not from its own tab


def test_without_hermess_switch_the_actions_say_how_instead(home, monkeypatch):
    monkeypatch.setitem(sys.modules, "hermes_cli.plugins_cmd", None)  # importing it fails
    assert "hermes plugins enable" in actions.why_not(actions.REGISTRY["parts.enable"], home)


# --- the doctor, one part at a time [50]


def test_a_part_checks_again_with_the_checks_that_report_on_it():
    results = [{"id": "programs", "part": "polytropos"}, {"id": "programs.graphify-skill", "part": "graphify"},
               {"id": "plugins.ponytail", "part": "ponytail"}, {"id": "gateway_code", "part": "polytropos-router"}]

    def names(part):
        return [doctor.check_name(c) for c in parts_details.checks_for(part, results)]
    assert names("graphify") == ["programs"]
    assert names("ponytail") == ["plugins", "ponytail"]  # its install record, and its level by default
    assert names("polytropos-router") == ["router", "old_router_section", "gateway_code"]
    assert names("superpowers") == []
    assert {"hermes", "programs", "key_files"} <= set(names("polytropos"))


def test_checking_a_part_again_puts_its_results_in_place_and_keeps_the_runs_time(home, monkeypatch):
    again = actions.REGISTRY["doctor.part"]
    assert actions.why_not(again, home) == "Run the whole doctor first, so there is a run to add to"
    board.save_doctor(home, [
        {"id": "hermes", "part": "polytropos", "status": "ok", "label": "Hermes v0.23.3 (tested)", "detail": "", "fix": ""},
        {"id": "rtk", "part": "rtk", "status": "warn", "label": "rtk's Hermes plugin is not enabled in this profile",
         "detail": "", "fix": "hermes plugins enable rtk-rewrite"},
        {"id": "memory", "part": "holographic", "status": "ok", "label": "Holographic is the memory provider",
         "detail": "", "fix": ""}], now=1000.0)
    assert actions.why_not(again, home) is None
    seen = []

    def check_rtk(ctx):
        seen.append(ctx.hermes_home)
        return [doctor.CheckResult("ok", "rtk's Hermes plugin is enabled and finds rtk")]
    monkeypatch.setattr(doctor, "CHECKS", tuple(check_rtk if c.__name__ == "check_rtk" else c for c in doctor.CHECKS))
    job = Lines(home)
    got = again.run({"part": "rtk"}, job)
    assert seen == [home] and job[0] == "Checking again: rtk"
    assert got["results"] == [{"id": "rtk", "part": "rtk", "status": "ok", "detail": "", "fix": None,
                               "label": "rtk's Hermes plugin is enabled and finds rtk"}]
    last = board.last_doctor(home)
    assert last["time"] == 1000.0 and [r["id"] for r in last["results"]] == ["hermes", "rtk", "memory"]
    assert last["results"][1]["status"] == "ok" and set(last["rechecked"]) == {"rtk"}
    report = parts_details.doctor_report(home, last)
    assert report["counts"] == {"ok": 3} and report["rechecked"] == last["rechecked"]
    assert report["rerun"] == ["holographic", "polytropos", "rtk"]
    with pytest.raises(jobs.JobError, match="The doctor has no checks for superpowers"):
        again.run({"part": "superpowers"}, Lines(home))
    gate = threading.Event()
    started = jobs.start(home, "doctor.run", lambda job: gate.wait(10) and None)
    assert actions.why_not(again, home) == "The doctor is running for this profile. Check a part again when it ends"
    gate.set()
    wait(home, started)
    assert parts_details.doctor_report(home, None) is None


def test_a_part_checked_again_reads_hermess_version_as_the_full_run_does(home, monkeypatch):
    """A git install past its tag says 0.23.3+5.gabc1234, and the full run reads release 0.23.3 from hermes --version:
    the check of a part again must not turn its OK into a warning about an untested Hermes."""
    module = type(sys)("hermes_cli.version_info")
    module.get_version_info = lambda: SimpleNamespace(derived_version="0.23.3+5.gabc1234")
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.version_info", module)
    assert parts_details.hermes_version() == "0.23.3"
    module.get_version_info = lambda: SimpleNamespace(derived_version="0.23.3+?")  # a dirty checkout
    assert parts_details.hermes_version() == "0.23.3"
    monkeypatch.setattr(doctor, "CHECKS", (doctor.check_hermes,))
    board.save_doctor(home, [{"id": "hermes", "part": "polytropos", "status": "ok", "label": "Hermes v0.23.3 (tested)",
                              "detail": "", "fix": ""}], now=1000.0)
    got = actions.REGISTRY["doctor.part"].run({"part": "polytropos"}, Lines(home))
    assert [r["label"].split(" ")[:2] for r in got["results"]] == [["Hermes", "v0.23.3"]]
    assert board.last_doctor(home)["results"][0]["label"] == got["results"][0]["label"]


def test_a_full_run_waits_while_a_part_is_checked_again(api):
    """doctor.part merges into the last run, so a full run that saved meanwhile would be lost."""
    why = "A part is being checked again for this profile. Run the doctor when it ends"
    gate = threading.Event()
    started = api.module.jobs.start(api.home, "doctor.part", lambda job: gate.wait(10) and None)
    try:
        assert api.module.actions.why_not(api.module.actions.REGISTRY["doctor.run"], api.home) == why
        for route, body in (("doctor", None), ("actions/doctor.run", {"args": {}})):
            got = api.client.post("/api/plugins/polytropos/" + route, json=body)
            assert got.status_code == 409 and got.json() == {"detail": why}, route
    finally:
        gate.set()
        wait(api.home, started, module=api.module.jobs)
    assert api.module.actions.why_not(api.module.actions.REGISTRY["doctor.run"], api.home) is None


# --- the gateway [30]


def test_a_gateway_that_started_after_the_old_line_runs_the_new_router(tmp_home):
    home = tmp_home / ".hermes"
    router = plugin(home, "polytropos-router", "0.5.0")
    changed = (router / "plugin.yaml").stat().st_mtime
    traces = paths.state_dir() / "router-traces.jsonl"
    traces.parent.mkdir(parents=True, exist_ok=True)
    traces.write_text(json.dumps({"time": changed + 10, "v": "0.4.0", "profile": str(home)}) + "\n")
    assert doctor.stale_router(home) == ("0.4.0", "0.5.0")
    pid = home / "gateway.pid"
    pid.write_text("{}")
    os.utime(pid, (changed + 5, changed + 5))  # it started before that line, so it wrote it
    assert parts_details.gateway(home) == {"stale": {"running": "0.4.0", "installed": "0.5.0"},
                                           "command": "hermes gateway restart"}
    os.utime(pid, (changed + 20, changed + 20))  # restarted since
    assert doctor.stale_router(home) is None and parts_details.gateway(home)["stale"] is None


# --- stack-canary [34]


def test_the_newest_verdicts_download_now_even_within_the_hour_after_a_failure(tmp_home):
    refresh = actions.REGISTRY["canary.refresh"].run
    path = paths.cache_dir() / "canary-matrix.json"
    stamp = path.with_name(path.name + ".failed")
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()  # a download failed a minute ago
    asked = []
    got = refresh({}, Lines(tmp_home), fetch=lambda url: asked.append(url) or json.dumps(MATRIX).encode())
    assert asked == [canary.MATRIX_URL] and got["cells"] == 8 and not stamp.exists()

    def offline(url):
        raise OSError("offline")
    with pytest.raises(jobs.JobError, match="GitHub did not answer"):
        refresh({}, Lines(tmp_home), fetch=offline)
    assert json.loads(path.read_text()) == MATRIX  # the verdicts stay as they were


def test_canary_verdicts_cover_the_routes_check_by_check(home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {"ollama": "0.40.16", "stack-canary": "5063da2"})

    def up(local, runtime=""):
        return SimpleNamespace(local=local, runtime=runtime)

    def slot(upstream, model):
        return SimpleNamespace(upstream=upstream, model=model)
    cfg = SimpleNamespace(upstreams={"ollama": up(True, "ollama"), "freellmapi": up(False)},
                          routes={"default": [slot("ollama", "llama3.2:3b"), slot("freellmapi", "auto")],
                                  "tools": [slot("ollama", "qwen3:8b"), slot("freellmapi", "auto"),
                                            slot("freellmapi", "gemini-2.5-flash")]})
    monkeypatch.setattr(parts_details, "_router_cfg", lambda home: cfg)
    path = paths.cache_dir() / "canary-matrix.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(MATRIX))
    canary.save_local_results({"freellmapi/auto": "pass", "freellmapi/old": "fail"})
    view = parts_details.canary_view(home, parts._lock())
    assert view["installed"] is True and view["commit"] == "5063da2" and view["tested"] is not None
    assert view["cloud"] == [{"model": "freellmapi/auto", "verdict": "pass"},
                             {"model": "freellmapi/gemini-2.5-flash", "verdict": None}]  # not tested
    assert view["elsewhere"] == [{"model": "freellmapi/old", "verdict": "fail"}]
    llama, qwen = view["local"]
    assert llama["verdict"] == "pass" and [c["status"] for c in llama["checks"]] == ["pass"] * 6
    assert qwen["verdict"] == "fail" and qwen["checks"][:2] == [{"check": "A1", "status": "fail"},
                                                                 {"check": "A2", "status": None}]
    assert view["matrix"]["cells"] == 8 and view["matrix"]["failed"] is None and view["checks"] == list(canary.TOOL_CHECKS)


# --- the optional programs [42] and what is new [140]


def test_the_optional_programs_say_what_they_changed_and_never_show_a_key(home, tmp_home):
    state = State()
    state.profiles[str(home)] = {"integrations": [
        {"ran": ["hermes", "skills", "install", "official/research/qmd"], "added": str(home / "skills" / "research" / "qmd")},
        {"ran": ["npx", "-y", "freellmapi@0.8.4", "setup-opencode"],
         "added": str(tmp_home / ".config" / "opencode" / "opencode.json")}],
        "config_changes": [{"key": "mcp_servers.context7", "old": None, "new": {"command": "context7-mcp"}}]}
    save_state(state)
    models = tmp_home / ".cache" / "qmd" / "models"
    models.mkdir(parents=True)
    (models / "query.gguf").write_bytes(b"x" * 1000)
    cfg = {"mcp_servers": {"context7": {"command": "context7-mcp", "env": {"CONTEXT7_API_KEY": "ctx7sk-secret"}}}}
    view = parts_details.programs_view(home, cfg)
    assert view["qmd"]["added"] == ["skills/research/qmd"] and view["qmd"]["models_bytes"] == 1000
    assert view["opencode"]["added"] == [str(tmp_home / ".config" / "opencode" / "opencode.json")]
    assert "FREELLMAPI_URL" in view["opencode"]["setup_command"] and view["opencode"]["setup_command"].endswith(
        "setup-opencode")
    assert view["context7"]["key"] is True and view["context7"]["added"] == ["config.yaml: mcp_servers.context7"]
    assert "ctx7sk-secret" not in json.dumps(view)
    bare = parts_details.programs_view(home, {"mcp_servers": {"context7": {"command": "context7-mcp"}}})
    assert bare["context7"]["key"] is False and parts_details.programs_view(home, {})["context7"]["key"] is None


def test_opencodes_setup_command_never_carries_what_the_routers_address_hides(home, monkeypatch):
    """A user, password or query in the router's FreeLLMAPI address can hold a key, which the browser never gets."""
    def router(base_url):
        cfg = SimpleNamespace(upstreams={"freellmapi": SimpleNamespace(base_url=base_url)}, routes={})
        monkeypatch.setattr(parts_details, "_router_cfg", lambda home: cfg)
    for base_url in ("https://user:TOKEN1@freellm.lan/v1", "https://freellm.lan/v1?key=TOKEN2&x=1",
                     "https://freellm.lan/v1#TOKEN3"):
        router(base_url)
        opencode = parts_details.programs_view(home, {})["opencode"]
        assert opencode["setup_command"] is None and "setup-opencode with FREELLMAPI_URL" in opencode["setup_note"]
        assert "TOKEN" not in json.dumps(parts_details.view(home)), base_url
    router("http://127.0.0.1:3001/v1")
    opencode = parts_details.programs_view(home, {})["opencode"]
    assert opencode["setup_note"] is None and opencode["setup_command"].endswith(" npx -y freellmapi@" +
                                                                                parts._lock()["freellmapi"]["cli_version"] +
                                                                                " setup-opencode")


def test_a_command_with_an_environment_variable_quotes_it_for_its_shell():
    url, setup = "http://127.0.0.1:3001/free&llm's $(id)", "npx -y freellmapi@0.8.5 setup-opencode"
    posix = parts_details.env_command("FREELLMAPI_URL", url, setup, "linux")
    assert shlex.split(posix) == ["FREELLMAPI_URL=" + url, "npx", "-y", "freellmapi@0.8.5", "setup-opencode"]
    assert parts_details.env_command("FREELLMAPI_URL", "http://127.0.0.1:3001", setup, "darwin") == (
        "FREELLMAPI_URL=http://127.0.0.1:3001 " + setup)  # nothing to quote
    assert parts_details.env_command("FREELLMAPI_URL", url, setup, "win32") == (
        "$env:FREELLMAPI_URL='http://127.0.0.1:3001/free&llm''s $(id)'; " + setup)  # PowerShell: '' is one '


def test_whats_new_links_each_release_to_its_notes(home, monkeypatch):
    monkeypatch.setattr(parts, "updates", lambda now=None: {
        "checked": 5.0, "polytropos": "v9.0.0", "errors": ["qmd: URLError"],
        "parts": {"rtk": {"pinned": "1.3.0", "latest": "v1.4.0", "newer": True},
                  "graphify": {"pinned": "0.9.124", "latest": "0.9.124", "newer": False},
                  "context7": {"pinned": "4.7.3", "latest": "4.8.0", "newer": True},
                  "freellmapi-cli": {"pinned": "0.8.5", "latest": "0.9.0", "newer": True}}})
    got = parts_details.updates(parts._lock())
    assert got["polytropos"]["newer"] is True and got["polytropos"]["latest"] == "v9.0.0"
    assert got["polytropos"]["notes_url"] == "https://github.com/Lil-Clanky/polytropos/releases/tag/v9.0.0"
    rows = {r["name"]: r for r in got["parts"]}
    assert rows["rtk"]["notes_url"] == "https://github.com/rtk-ai/rtk/releases/tag/v1.4.0"
    assert rows["graphify"]["notes_url"] == "https://pypi.org/project/graphifyy/0.9.124/" and not rows["graphify"]["newer"]
    assert rows["context7"]["notes_url"] == "https://www.npmjs.com/package/@upstash/context7-mcp/v/4.8.0"
    assert rows["freellmapi-cli"]["notes_url"] == "https://www.npmjs.com/package/freellmapi/v/0.9.0"
    assert got["errors"] == ["qmd: URLError"] and got["checked"] == 5.0
    monkeypatch.setattr(parts, "updates", lambda now=None: None)
    assert parts_details.updates({}) is None


def test_a_section_that_breaks_says_so_and_the_others_still_show(home, monkeypatch):
    monkeypatch.setattr(parts_details, "canary_view", lambda home, lock: 1 / 0)
    got = parts_details.view(home)
    assert got["canary"] == {"error": "Polytropos could not read this: ZeroDivisionError"}
    assert got["gateway"]["stale"] is None and got["pace"] is None and got["toggles"] == {}


def test_a_card_has_a_switch_only_for_a_plugin_this_profile_has(home):
    plugin(home, "ponytail")
    (home / "plugins" / "rtk-rewrite").mkdir()  # rtk's plugin, as rtk init puts it
    assert parts_details.toggles(home) == {"ponytail": "ponytail", "rtk": "rtk-rewrite"}


def test_the_actions_load_whichever_module_a_process_imports_first(tmp_home):
    for first in ("parts", "parts_details", "actions_parts", "actions"):
        code = (f"import polytropos.{first}; from polytropos import actions; "
                "assert {'parts.enable', 'doctor.part', 'canary.refresh', 'updates.check'} <= set(actions.REGISTRY)")
        ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "plugins", capture_output=True, text=True,
                             timeout=60)
        assert ran.returncode == 0, first + ": " + ran.stderr[-800:]


# --- the routes


@pytest.fixture
def api(tmp_home, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    (home / "plugins").mkdir(parents=True)
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_parts_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.parts, "program_versions", lambda lock: {})
    app = FastAPI()
    app.include_router(module.router, prefix="/api/plugins/polytropos")
    return SimpleNamespace(client=TestClient(app), module=module, home=home)


def test_the_routes_answer_in_their_shape(api):
    url = "/api/plugins/polytropos/"
    got = api.client.get(url + "parts/details").json()
    assert set(got) == {"gateway", "updates", "canary", "pace", "programs", "toggles", "hermes", "time"}
    assert got["pace"] is None and got["gateway"]["stale"] is None and got["toggles"] == {}
    missing = api.client.put(url + "parts/pace", json={"pacing": False})
    assert missing.status_code == 404 and missing.json() == {"detail": "whatsapp-human-pace is not installed in this profile"}
    plugin(api.home, "whatsapp-human-pace")
    bad = api.client.put(url + "parts/pace", json={"pacing": "off"})
    assert bad.status_code == 400 and bad.json() == {"detail": "pacing must be true or false"}
    assert api.client.put(url + "parts/pace", json={"min_seconds": 30, "max_seconds": 90}).json()["max_seconds"] == 90
    assert api.client.get(url + "parts/doctor").json() == {"running": False, "exit_code": None, "job": None,
                                                           "error": None, "lines": [], "report": None}
    api.module.board.save_doctor(api.home, [{"id": "gateway_code", "part": "polytropos-router", "status": "warn",
                                             "label": "old router code", "detail": "", "fix": "hermes gateway restart"}],
                                 now=10.0)
    report = api.client.get(url + "parts/doctor").json()["report"]
    assert report["time"] == 10.0 and report["counts"] == {"warn": 1} and report["rechecked"] == {}
    assert report["results"][0]["fix"] == {"command": "hermes gateway restart"} and report["rerun"] == ["polytropos-router"]
    listed = {a["id"] for a in api.client.get(url + "actions").json()["actions"]}
    assert {"parts.enable", "parts.disable", "doctor.part", "canary.refresh"} <= listed
