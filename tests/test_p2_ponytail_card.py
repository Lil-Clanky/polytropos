"""The ponytail card of the Ponytail view [44] [49] [50]: the level and where it comes from, the size per level, the
install against the pin, the router's ponytail_local count, and the doctor's ponytail findings with a fix each."""

import json

import pytest

from polytropos import actions, doctor, ponytail, ponytail_card as pc
from polytropos.state import State, save_state
from test_cli import LOCK, SHA_OLD, cloned

PIN = LOCK["plugins"]["ponytail"]
SKILL = "\n".join(["---", "name: ponytail", "---", "# Ponytail", "Rules for every level.", "| Level | Behavior |",
                   "|---|---|", "| **lite** | Lite rules |", "| **full** | Full rules |", "| **ultra** | Ultra rules |",
                   '- lite: "a lite example"', '- full: "a full example"', '- Not a level: "kept"'])


@pytest.fixture
def home(tmp_home, monkeypatch):
    for name in ("PONYTAIL_DEFAULT_MODE", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_home / ".hermes"
    (path / "plugins").mkdir(parents=True)
    return path


def config_file(tmp_home):
    return tmp_home / ".config" / "ponytail" / "config.json"


def test_the_level_comes_from_the_environment_then_the_file_then_full(home, tmp_home):
    got = pc.level(home, "linux", environ={}, home=tmp_home)
    assert (got["mode"], got["source"], got["file"]["exists"]) == ("full", "default", False)
    assert "every Hermes profile" in got["scope"] and "without a restart" in got["applies"]
    path = config_file(tmp_home)
    path.parent.mkdir(parents=True)
    path.write_text(chr(0xFEFF) + json.dumps({"defaultMode": "Lite", "other": 1}), encoding="utf-8")  # as PowerShell 5.1
    got = pc.level(home, "linux", environ={}, home=tmp_home)
    assert (got["mode"], got["source"], got["file"]["path"]) == ("lite", "file", str(path))
    path.write_text('{"defaultMode": "max"}', encoding="utf-8")
    got = pc.level(home, "linux", environ={}, home=tmp_home)
    assert got["mode"] == "full" and "not off, lite, full or ultra" in got["file"]["problem"]
    path.write_text("not json", encoding="utf-8")
    assert "cannot read it" in pc.level(home, "linux", environ={}, home=tmp_home)["file"]["problem"]
    got = pc.level(home, "linux", environ={"PONYTAIL_DEFAULT_MODE": " ULTRA "}, home=tmp_home)
    assert (got["mode"], got["source"]) == ("ultra", "env") and got["env"]["where"] == "the environment Hermes runs in"
    path.write_text('{"defaultMode": "lite"}', encoding="utf-8")
    assert pc.level(home, "linux", environ={"PONYTAIL_DEFAULT_MODE": "loud"}, home=tmp_home)["source"] == "file"


def test_the_profiles_env_file_wins_as_the_gateway_loads_it(home, tmp_home):
    (home / ".env").write_text('OTHER=1\nexport PONYTAIL_DEFAULT_MODE="off"  # quiet\n', encoding="utf-8")
    got = pc.level(home, "linux", environ={"PONYTAIL_DEFAULT_MODE": "ultra"}, home=tmp_home)
    assert (got["mode"], got["source"]) == ("off", "env") and got["env"]["where"] == "the profile's .env"
    (home / ".env").write_text("PONYTAIL_DEFAULT_MODE=lite # a comment\n", encoding="utf-8")
    assert pc.env_override(home, {}) == {"mode": "lite", "where": "the profile's .env"}


def test_the_process_environment_counts_only_for_the_profile_it_runs_for(home, tmp_home):
    """One dashboard serves every profile, and its environment is the launch profile's: another profile counts only
    its own .env, then config.json."""
    assert pc._same(home, pc._process_home())  # tmp_home's HERMES_HOME
    work = home / "profiles" / "work"
    work.mkdir(parents=True)
    assert pc.env_override(work, {"PONYTAIL_DEFAULT_MODE": "lite"}) is None
    assert pc.level(work, "linux", environ={"PONYTAIL_DEFAULT_MODE": "lite"}, home=tmp_home)["source"] == "default"
    assert pc.env_override(home, {"PONYTAIL_DEFAULT_MODE": "lite"})["where"] == "the environment Hermes runs in"
    (work / ".env").write_text("PONYTAIL_DEFAULT_MODE=ultra\n", encoding="utf-8")
    assert pc.env_override(work, {"PONYTAIL_DEFAULT_MODE": "lite"}) == {"mode": "ultra", "where": "the profile's .env"}


def test_the_rules_of_one_level_as_ponytail_filters_them(home):
    text = pc.filter_for(SKILL, "full")
    assert "name: ponytail" not in text and "Full rules" in text and "a full example" in text and '"kept"' in text
    assert "Lite rules" not in text and "Ultra rules" not in text and "a lite example" not in text
    assert pc.injected(home, "full") is None and pc.injected(home, "off") == {"chars": 0, "tokens": 0}
    skill = ponytail.folder(home) / "skills" / "ponytail" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(SKILL, encoding="utf-8")
    full = pc.injected(home, "full")
    expected = len("PONYTAIL MODE ACTIVE — level: full\n\n" + pc.filter_for(SKILL, "full"))
    assert full == {"chars": expected, "tokens": round(expected / 4)}
    assert pc.injected(home, "ultra")["chars"] != full["chars"]


def test_the_install_against_the_pin_and_who_made_it(home):
    assert pc.install(home, LOCK)["installed"] is False
    cloned([str(ponytail.folder(home))], SHA_OLD)
    got = pc.install(home, LOCK)
    assert (got["how"], got["commit"], got["at_pin"]) == ("unrecorded", SHA_OLD, False)
    assert got["pin"] == {"tag": PIN["tag"], "commit": PIN["commit"]}
    state = State()
    ponytail.record(state, home, PIN)
    save_state(state)
    cloned([str(ponytail.folder(home))], PIN["commit"])
    assert (pc.install(home, LOCK)["how"], pc.install(home, LOCK)["at_pin"]) == ("polytropos", True)
    save_state(State())
    meta = {"ponytail": {"source": PIN["repo"], "revision": SHA_OLD.upper()}}
    (home / "plugins" / ".install-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    got = pc.install(home, LOCK)
    assert (got["how"], got["commit"], got["at_pin"]) == ("hermes", SHA_OLD, False)
    (home / "config.yaml").write_text("plugins:\n  enabled: [ponytail]\n", encoding="utf-8")
    assert pc.install(home, LOCK)["enabled"] is True


def test_on_and_off_through_hermess_switch_or_its_command(home, tmp_home, monkeypatch):
    """[44] Hermes's plugin switch writes the profile the dashboard was started with, so the card offers it for that
    profile only; for any other it gives the command that turns ponytail on or off there."""
    cloned([str(ponytail.folder(home))], SHA_OLD)
    monkeypatch.setattr(pc, "_process_home", lambda: home)
    got = pc.install(home, LOCK)
    assert (got["enabled"], got["switch"], got["command"]) == (False, True, "hermes -p default plugins enable ponytail")
    (home / "config.yaml").write_text("plugins:\n  enabled: [ponytail]\n", encoding="utf-8")
    assert pc.install(home, LOCK)["command"] == "hermes -p default plugins disable ponytail"
    work = home / "profiles" / "work"
    cloned([str(ponytail.folder(work))], SHA_OLD)
    got = pc.install(work, LOCK)
    assert (got["enabled"], got["switch"], got["command"]) == (False, False, "hermes -p work plugins enable ponytail")
    assert pc.install(tmp_home / "nothing", LOCK)["command"] is None  # not installed: nothing to turn on


def test_the_doctor_reads_the_level_as_the_card_does(home, tmp_home):
    """[50] One reading of the level: the profile's .env, the environment, ponytail's config.json, then full."""
    assert doctor.ponytail_mode("linux", {}, tmp_home, home) == ("full", "ponytail's default")
    path = config_file(tmp_home)
    path.parent.mkdir(parents=True)
    path.write_text('{"defaultMode": "lite"}', encoding="utf-8")
    assert doctor.ponytail_mode("linux", {}, tmp_home, home) == ("lite", str(path))
    assert doctor.ponytail_mode("linux", {"PONYTAIL_DEFAULT_MODE": "ultra"}, tmp_home, home) == (
        "ultra", "PONYTAIL_DEFAULT_MODE")
    (home / ".env").write_text("PONYTAIL_DEFAULT_MODE=off\n", encoding="utf-8")
    assert doctor.ponytail_mode("linux", {"PONYTAIL_DEFAULT_MODE": "ultra"}, tmp_home, home) == (
        "off", "PONYTAIL_DEFAULT_MODE")


def test_turns_left_without_the_rules_today(home, monkeypatch):
    from polytropos import tally
    monkeypatch.setattr(tally, "tally", lambda profile, days: {"totals": {"ponytail_stripped": 4}})
    assert pc.local(home) == {"router": False, "setting": None, "traces": False, "stripped_today": 4}
    router = home / "plugins" / "polytropos-router"
    router.mkdir()
    (router / "plugin.yaml").write_text("name: polytropos-router\n", encoding="utf-8")
    (home / "config.yaml").write_text("plugins:\n  entries:\n    polytropos-router:\n      ponytail_local: keep\n",
                                      encoding="utf-8")
    assert pc.local(home) == {"router": True, "setting": "keep", "traces": True, "stripped_today": 4}
    monkeypatch.setattr(tally, "tally", lambda profile, days: 1 / 0)
    assert pc.local(home)["stripped_today"] is None  # no count to read: unknown, never 0


def test_every_ponytail_finding_has_a_fix(home, monkeypatch):
    """[50] a missing ponytail installs; an unrecorded clone and a Hermes-recorded wrong revision are removed first."""
    cloned([str(ponytail.folder(home))], SHA_OLD)
    found = {f["id"]: f for f in pc.findings(home, "0.23.3", LOCK)}
    clone = found["plugins.ponytail"]
    assert clone["status"] == "info" and "remove it, then run hermes polytropos install --only ponytail" in clone["detail"]
    assert clone["fix"] == {"command": "hermes plugins remove ponytail"}
    assert found["ponytail"]["part"] == "ponytail" and "about 700 tokens" in found["ponytail"]["label"]
    meta = {"ponytail": {"source": PIN["repo"], "revision": SHA_OLD}}
    (home / "plugins" / ".install-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    moved = {f["id"]: f for f in pc.findings(home, "0.23.3", LOCK)}["plugins.ponytail"]
    assert moved["status"] == "warn" and moved["detail"] == ponytail.MOVE
    assert moved["fix"] == {"command": "hermes plugins remove ponytail"}
    (home / "plugins" / ".install-metadata.json").unlink()
    _remove(ponytail.folder(home))
    missing = {f["id"]: f for f in pc.findings(home, "0.23.3", LOCK)}["plugins.ponytail"]
    assert missing["fix"] == actions.fix_of("hermes polytropos install --only ponytail", home)


def _remove(tree):
    import shutil
    shutil.rmtree(tree)


def test_the_doctors_info_line_says_where_the_level_comes_from(home, tmp_home, monkeypatch):
    ctx = doctor.DoctorContext(home, tmp_home, "linux", LOCK, {"plugins": []}, lambda *a, **k: None,
                               lambda u, h: (0, b""), "0.23.3")
    ponytail.folder(home).mkdir()
    (line,) = doctor.check_ponytail(ctx)
    assert "about 700 tokens" in line.label and "level full" in line.label
    assert "level switch in the dashboard's Ponytail view" in line.detail and "overrides that file" in line.detail
    monkeypatch.setenv("PONYTAIL_DEFAULT_MODE", "off")
    (line,) = doctor.check_ponytail(ctx)
    assert line.label == "ponytail is off, so it adds nothing to the turns"
    assert "PONYTAIL_DEFAULT_MODE=off in the environment Hermes runs in sets the level" in line.detail
    assert "switch in the dashboard's Ponytail view is off" in line.detail


def test_the_card_holds_every_part(home, monkeypatch):
    monkeypatch.setattr(pc, "findings", lambda *a, **k: [])
    card = pc.card(home, "0.23.3")
    assert [lvl["id"] for lvl in card["levels"]] == ["off", "lite", "full", "ultra"]
    assert [c["name"] for c in card["commands"]] == ["ponytail", "ponytail-review", "ponytail-audit", "ponytail-debt",
                                                    "ponytail-gain", "ponytail-help"]
    assert card["benchmark"]["label"] == "Published benchmark, Claude Code + Opus 5.5"
    assert card["platforms"] == {"rows": [], "problem": None, "days": 30} and card["install"]["installed"] is False
