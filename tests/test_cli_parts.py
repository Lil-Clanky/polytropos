"""The parts list and update center: one entry per part, versions from the pins and from what is installed, and the
one update check that asks the network."""

import json
from types import SimpleNamespace

import pytest
import yaml

from polytropos import parts
from polytropos.state import State, save_state, set_mode, use_shared

KEYS = {"id", "name", "kind", "what", "installed", "enabled", "version", "pinned", "update_available", "scope",
        "platform_ok", "where", "actions", "notes"}
LOCK = parts._lock()


@pytest.fixture
def home(tmp_home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {})  # no program runs
    (tmp_home / ".hermes" / "plugins").mkdir(parents=True)
    return tmp_home / ".hermes"


def by_id(home):
    return {p["id"]: p for p in parts.view(home)["parts"]}


def plugin(home, name, version):
    (home / "plugins" / name).mkdir(parents=True)
    (home / "plugins" / name / "plugin.yaml").write_text(f"name: {name}\nversion: {version}\n")


def test_every_part_has_one_entry_in_the_contracts_shape(home):
    view = parts.view(home)
    assert set(view) == {"parts", "updates_checked"} and view["updates_checked"] is None
    assert [p["id"] for p in view["parts"]] == list(parts.PARTS)
    for p in view["parts"]:
        assert set(p) == KEYS, p["id"]
    got = {p["id"]: p for p in view["parts"]}
    assert got["polytropos"]["installed"] is True
    assert got["polytropos"]["actions"] == ["doctor.run", "updates.check", "update.programs"]
    assert got["ponytail"]["installed"] is False and got["ponytail"]["actions"] == []  # no button that cannot work
    assert "does not accept ponytail's plugin.json" in got["ponytail"]["notes"][0]
    assert got["freellmapi"]["actions"] == ["install.freellmapi"] and got["qmd"]["actions"] == ["install.qmd"]


def test_update_available_comes_from_the_pins_and_what_is_installed(home, monkeypatch):
    versions = {"rtk": "0.0.1", "graphify": LOCK["graphify"]["version"], "ast-grep": "0.0.1", "stack-canary": ""}
    monkeypatch.setattr(parts, "program_versions", lambda lock: versions)
    (home / "plugins" / "rtk-rewrite").mkdir()
    state = State()
    use_shared(state, "ast-grep", str(home), version="0.0.1", installed_by_us=False)
    save_state(state)
    got = by_id(home)
    assert got["rtk"]["update_available"] is True and got["rtk"]["pinned"] == LOCK["rtk"]["version"]
    assert got["rtk"]["actions"] == ["update.programs"]
    assert got["graphify"]["update_available"] is False and got["graphify"]["actions"] == []
    assert got["ast-grep"]["update_available"] is True and got["ast-grep"]["actions"] == []  # the user's own
    assert got["ast-grep"]["notes"] == ["It was installed outside Polytropos, which leaves it as it is"]
    assert got["stack-canary"]["installed"] is True and got["stack-canary"]["update_available"] is None
    assert got["qmd"]["installed"] is False and got["qmd"]["update_available"] is None


def test_an_install_stays_the_action_when_it_also_updates(home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {"graphify": "0.0.1"})
    skill = home / "skills" / "graphify"
    skill.mkdir(parents=True)
    (skill / ".graphify_version").write_text("0.0.0\n")
    got = by_id(home)["graphify"]
    assert got["actions"] == ["install.graphify"] and got["notes"] == ["This profile's graphify skill is from graphify 0.0.0"]


def test_plugins_are_updated_by_hermes(home):
    old = "0.0.1"
    plugin(home, "superpowers", old)
    got = by_id(home)["superpowers"]
    assert got["installed"] is True and got["version"] == old and got["update_available"] is True
    assert got["actions"] == [] and got["notes"] == [parts.HERMES_UPDATES.format(name="superpowers")]
    assert got["where"] == "/plugins"


def test_rtk_counts_as_enabled_only_through_its_plugin(home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {"rtk": LOCK["rtk"]["version"]})
    assert by_id(home)["rtk"]["enabled"] is False
    (home / "plugins" / "rtk-rewrite").mkdir()
    for plugins, enabled in (({}, False), ({"enabled": ["rtk-rewrite"]}, True),
                             ({"enabled": ["rtk-rewrite"], "disabled": ["rtk-rewrite"]}, False)):
        (home / "config.yaml").write_text(yaml.safe_dump({"plugins": plugins}))
        assert by_id(home)["rtk"]["enabled"] is enabled, plugins


def test_ponytail_says_its_level_and_what_it_costs(home, monkeypatch):
    plugin(home, "ponytail", LOCK["plugins"]["ponytail"]["tag"].lstrip("v"))
    monkeypatch.setenv("PONYTAIL_DEFAULT_MODE", "lite")
    assert by_id(home)["ponytail"]["notes"] == ["Level lite: it adds about 700 tokens to each turn"]
    monkeypatch.setenv("PONYTAIL_DEFAULT_MODE", "off")
    assert by_id(home)["ponytail"]["notes"] == ["Level off: it adds nothing to the turns"]


def test_freellmapi_offers_updates_only_when_polytropos_runs_it(home, monkeypatch):
    monkeypatch.setattr(parts.sys, "platform", "linux")
    for mode, actions in (("managed", ["update.freellmapi", "rollback.freellmapi"]), ("external", [])):
        state = State()
        use_shared(state, "freellmapi", str(home), version="v0.16.30", installed_by_us=mode == "managed")
        set_mode(state, "freellmapi", mode)
        save_state(state)
        got = by_id(home)["freellmapi"]
        assert got["installed"] is True and got["actions"] == actions, mode
        assert got["update_available"] is (True if mode == "managed" else None)
    assert got["notes"] == ["It runs outside Polytropos, so Polytropos leaves its updates to you"]


def fetcher(answers):
    """GitHub, PyPI and npm as answers by URL; any other URL fails as offline."""
    calls = []

    def fetch(url):
        calls.append(url)
        if url not in answers:
            raise OSError("offline")
        return json.dumps(answers[url]).encode()
    fetch.calls = calls
    return fetch


GH = "https://api.github.com/repos/"


def test_the_update_check_asks_each_source_once_and_tolerates_failures(home):
    fetch = fetcher({GH + "Lil-Clanky/polytropos/releases/latest": {"tag_name": "v99.0.0"},
                     GH + "tashfeenahmed/freellmapi/releases/latest": {"tag_name": "v0.17.0"},
                     "https://registry.npmjs.org/freellmapi/latest": {"version": LOCK["freellmapi"]["cli_version"]},
                     "https://pypi.org/pypi/graphifyy/json": {"info": {"version": LOCK["graphify"]["version"]}},
                     "https://pypi.org/pypi/ast-grep-cli/json": {"info": {"version": "99.0.0"}},
                     GH + "DietrichGebert/ponytail/releases/latest": {"tag_name": LOCK["plugins"]["ponytail"]["tag"]},
                     GH + "obra/superpowers/releases/latest": {"tag_name": LOCK["plugins"]["superpowers"]["tag"]}})
    lines = []
    data = parts.check_updates({}, SimpleNamespace(say=lines.append), fetch=fetch)
    assert data["polytropos"] == "v99.0.0" and fetch.calls.count(GH + "Lil-Clanky/polytropos/releases/latest") == 1
    assert data["parts"]["freellmapi"] == {"pinned": LOCK["freellmapi"]["tag"], "latest": "v0.17.0", "newer": True}
    assert data["parts"]["graphify"]["newer"] is False and "rtk" not in data["parts"]
    assert data["errors"] == ["rtk: OSError"] and "Not checked: rtk: OSError" in lines
    got = parts.view(home)
    assert got["updates_checked"] == data["checked"]
    found = {p["id"]: p for p in got["parts"]}
    assert found["polytropos"]["update_available"] is True and "hermes plugins update polytropos" in \
        found["polytropos"]["notes"][0]
    assert found["ast-grep"]["notes"] == [f"99.0.0 is out upstream, and Polytropos pins {LOCK['ast-grep']['version']}. "
                                          "A Polytropos release moves the pin"]
    assert parts.updates(now=data["checked"] + parts.UPDATES_TTL + 1) is None  # a day later it no longer counts


def test_the_update_check_offline_still_answers(home):
    data = parts.check_updates({}, None, fetch=fetcher({}))
    assert data["polytropos"] is None and data["parts"] == {}
    assert data["errors"][0] == "Polytropos: OSError" and len(data["errors"]) == 1 + len(parts.releases.COMPONENTS)
    assert parts.view(home)["updates_checked"] == data["checked"]
