"""The parts list and update center: one entry per part, versions from the pins and from what is installed, and the
one update check that asks the network."""

import json
import sys
from types import SimpleNamespace

import pytest
import yaml

from polytropos import cli, parts
from polytropos._shared import paths
from polytropos.state import State, save_state, set_mode, use_shared
from test_cli import no_questions, parse
from test_freellm import NEW, OLD, SHA, make

posix = pytest.mark.skipif(sys.platform == "win32", reason="a managed release is a symlink")
KEYS = {"id", "name", "kind", "what", "installed", "enabled", "version", "pinned", "update_available", "scope",
        "platform_ok", "where", "actions", "notes"}
LOCK = parts._lock()


@pytest.fixture
def home(tmp_home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {})  # no program runs
    monkeypatch.setattr(parts.rtk_panel, "find_rtk", lambda: None)  # no rtk on this machine's PATH
    monkeypatch.setattr(parts.board, "http_get", lambda url, key, timeout: (None, None))  # no FreeLLMAPI answers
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
    assert got["ponytail"]["installed"] is False and got["ponytail"]["actions"] == ["ponytail.install"]  # [127]
    assert got["ponytail"]["notes"] == ["Polytropos works without it"]
    assert got["freellmapi"]["actions"] == ["install.freellmapi"] and got["qmd"]["actions"] == ["install.qmd"]


def test_update_available_comes_from_the_pins_and_what_is_installed(home, monkeypatch):
    versions = {"rtk": "0.0.1", "graphify": LOCK["graphify"]["version"], "ast-grep": "0.0.1", "stack-canary": "",
                "qmd": "0.0.1"}
    monkeypatch.setattr(parts, "program_versions", lambda lock: versions)
    (home / "plugins" / "rtk-rewrite").mkdir()
    state = State()
    use_shared(state, "rtk", str(home), version="0.0.1", installed_by_us=True)
    use_shared(state, "ast-grep", str(home), version="0.0.1", installed_by_us=False)
    save_state(state)
    got = by_id(home)
    assert got["rtk"]["update_available"] is True and got["rtk"]["pinned"] == LOCK["rtk"]["version"]
    assert got["rtk"]["actions"] == ["update.programs"]
    assert got["graphify"]["update_available"] is False and got["graphify"]["actions"] == []
    assert got["ast-grep"]["update_available"] is True and got["ast-grep"]["actions"] == []  # the user's own
    assert got["ast-grep"]["notes"] == ["It was installed outside Polytropos, which leaves it as it is"]
    assert got["qmd"]["update_available"] is True and got["qmd"]["actions"] == []  # no record: maybe the user's
    assert got["qmd"]["notes"] == ["Polytropos has no record of installing it, so it leaves it as it is"]
    assert got["stack-canary"]["installed"] is True and got["stack-canary"]["update_available"] is None
    assert got["opencode"]["installed"] is False and got["opencode"]["update_available"] is None


def test_an_install_stays_the_action_when_it_also_updates(home, monkeypatch):
    monkeypatch.setattr(parts, "program_versions", lambda lock: {"graphify": "0.0.1"})
    skill = home / "skills" / "graphify"
    skill.mkdir(parents=True)
    (skill / ".graphify_version").write_text("0.0.0\n")
    got = by_id(home)["graphify"]
    assert got["actions"] == ["install.graphify"] and got["notes"] == ["This profile's graphify skill is from graphify 0.0.0"]


def installed_by_hermes(home, **records):
    """Hermes's install records, by plugin folder name."""
    (home / "plugins" / ".install-metadata.json").write_text(json.dumps(
        {name: {"source": f"https://github.com/example/{name}", "revision": "b" * 40, **fields}
         for name, fields in records.items()}))


SUPERPOWERS = LOCK["plugins"]["superpowers"]
BY_PIN = parts.PINNED.format(command=f"hermes plugins install {SUPERPOWERS['repo']} --force --ref {SUPERPOWERS['commit']}")


@pytest.mark.parametrize("record, note", [
    (None, BY_PIN),  # no record: Hermes's update has nothing to follow
    ({"pinned": True}, BY_PIN),  # the pack install pins it, and Hermes's update refuses a pinned plugin
    ({"pinned": False}, parts.HERMES_UPDATES.format(name="superpowers")),
    ({"pinned": True, "catalog": {"name": "superpowers"}}, parts.HERMES_UPDATES.format(name="superpowers")),
])
def test_plugins_are_updated_by_hermes_as_its_install_record_allows(home, record, note):
    plugin(home, "superpowers", "0.0.1")
    if record is not None:
        installed_by_hermes(home, superpowers=record)
    got = by_id(home)["superpowers"]
    assert got["installed"] is True and got["version"] == "0.0.1" and got["update_available"] is True
    assert got["actions"] == [] and got["notes"] == [note] and got["where"] == "/plugins"


def test_a_router_behind_the_pack_says_how_hermes_moves_it(home):
    version = parts.board.plugin_version(parts.Path(parts.__file__).parent)
    plugin(home, "polytropos-router", "0.0.1")
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "polytropos-router"}}))  # no other note
    installed_by_hermes(home, **{"polytropos-router": {"pinned": True}})
    assert by_id(home)["polytropos-router"]["notes"] == [parts.PACK_PINNED.format(release=version)]
    installed_by_hermes(home, **{"polytropos-router": {"pinned": False}})
    assert by_id(home)["polytropos-router"]["notes"] == [parts.HERMES_UPDATES.format(name="polytropos-router")]


def test_a_ponytail_behind_its_pin_moves_through_polytropos_only_as_its_clone(home):
    plugin(home, "ponytail", "0.0.1")
    got = by_id(home)["ponytail"]
    assert got["update_available"] is True and got["actions"] == [] and got["notes"][0] == parts.ponytail.MOVE
    state = State()
    parts.ponytail.record(state, home, LOCK["plugins"]["ponytail"])  # the clone that install made
    save_state(state)
    got = by_id(home)["ponytail"]
    assert got["actions"] == ["ponytail.install"] and parts.ponytail.MOVE not in got["notes"]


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


@posix
def test_freellmapi_offers_updates_only_when_polytropos_runs_it(home, monkeypatch):
    monkeypatch.setattr(parts.sys, "platform", "linux")
    root = paths.data_dir() / "freellmapi"
    (root / "releases" / "v0.16.30").mkdir(parents=True)
    (root / "current").symlink_to(root / "releases" / "v0.16.30")
    for mode, actions in (("managed", ["update.freellmapi", "rollback.freellmapi"]), ("external", [])):
        state = State()
        use_shared(state, "freellmapi", str(home), version="v0.16.30", installed_by_us=mode == "managed")
        set_mode(state, "freellmapi", mode)
        save_state(state)
        got = by_id(home)["freellmapi"]
        assert got["installed"] is True and got["actions"] == actions, mode
        assert got["update_available"] is (True if mode == "managed" else None)
    assert got["notes"] == ["It runs outside Polytropos, so Polytropos leaves its updates to you"]


def test_freellmapi_is_where_it_runs_now(home, monkeypatch):
    monkeypatch.setattr(paths, "freellmapi_port", lambda: 31416)  # the desktop app moved after the router's import
    assert by_id(home)["freellmapi"]["where"] == "http://127.0.0.1:31416"


@posix
def test_freellmapi_shows_the_release_that_runs_after_a_rollback(home, monkeypatch):
    f = make(home.parent)
    f.root = paths.data_dir() / "freellmapi"  # where the parts list looks
    (f.root / "data").mkdir(parents=True)
    (f.root / "data" / "freeapi.db").write_text("old data")
    f.build(OLD)
    f._point(OLD.tag)
    lock = {**LOCK, "freellmapi": {**LOCK["freellmapi"], "tag": NEW.tag, "commit": SHA}}
    monkeypatch.setattr(cli, "_lock", lambda: lock)
    monkeypatch.setattr(parts, "_lock", lambda: lock)
    monkeypatch.setattr(cli, "_canary_check", lambda fx: lambda: True)
    state = State()
    cli._own_freellmapi(state, str(home), OLD.tag)
    save_state(state)

    def freellmapi():
        got = by_id(home)["freellmapi"]
        return got["version"], got["pinned"], got["update_available"]
    assert freellmapi() == (OLD.tag, NEW.tag, True)
    assert cli.handle(parse("update", "freellmapi", "--yes"), cli.Effects(ask=no_questions, freellm=f)) == 0
    assert freellmapi() == (NEW.tag, NEW.tag, False)
    assert cli.handle(parse("rollback", "freellmapi", "--discard-changes"),
                      cli.Effects(ask=no_questions, freellm=f)) == 0
    assert freellmapi() == (OLD.tag, NEW.tag, True)  # the record still names the pin that update reached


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
                     GH + "obra/superpowers/releases/latest": {"tag_name": LOCK["plugins"]["superpowers"]["tag"]},
                     "https://registry.npmjs.org/opencode-ai/latest": {"version": "99.0.0"},
                     "https://registry.npmjs.org/@tobilu/qmd/latest": {"version": LOCK["optional"]["qmd"]["version"]},
                     "https://registry.npmjs.org/@upstash/context7-mcp/latest":
                         {"version": LOCK["optional"]["context7"]["version"]}})
    lines = []
    data = parts.check_updates({}, SimpleNamespace(say=lines.append), fetch=fetch)
    assert data["polytropos"] == "v99.0.0" and fetch.calls.count(GH + "Lil-Clanky/polytropos/releases/latest") == 1
    assert data["parts"]["freellmapi"] == {"pinned": LOCK["freellmapi"]["tag"], "latest": "v0.17.0", "newer": True}
    assert data["parts"]["graphify"]["newer"] is False and "rtk" not in data["parts"]
    assert data["parts"]["opencode"] == {"pinned": LOCK["optional"]["opencode"]["version"], "latest": "99.0.0",
                                         "newer": True}
    assert data["parts"]["qmd"]["newer"] is False and data["parts"]["context7"]["newer"] is False
    assert data["errors"] == ["rtk: OSError"] and "Not checked: rtk: OSError" in lines
    got = parts.view(home)
    assert got["updates_checked"] == data["checked"]
    found = {p["id"]: p for p in got["parts"]}
    # no install record of the pack's plugins: only a pack install moves them
    assert found["polytropos"]["update_available"] is True and found["polytropos"]["notes"] == [
        f"Polytropos v99.0.0 is out. {parts.PACK_PINNED.format(release='v99.0.0')}. Then update the programs here"]
    assert found["ast-grep"]["notes"] == [f"99.0.0 is out upstream, and Polytropos pins {LOCK['ast-grep']['version']}. "
                                          "A Polytropos release moves the pin"]
    installed_by_hermes(home, polytropos={"pinned": True, "catalog": {"name": "polytropos"}})
    assert parts.PACK_UPDATES in by_id(home)["polytropos"]["notes"][0]  # the catalog's update follows its pin
    assert parts.updates(now=data["checked"] + parts.UPDATES_TTL + 1) is None  # a day later it no longer counts


def test_the_update_check_offline_still_answers(home):
    data = parts.check_updates({}, None, fetch=fetcher({}))
    assert data["polytropos"] is None and data["parts"] == {}
    assert data["errors"][0] == "Polytropos: OSError" and len(data["errors"]) == 1 + len(parts.releases.COMPONENTS)
    assert parts.view(home)["updates_checked"] == data["checked"]


def test_rtk_is_read_where_its_hermes_plugin_finds_it(home, monkeypatch):
    brew = "/opt/homebrew/bin/rtk"
    monkeypatch.setattr(parts.rtk_panel, "find_rtk", lambda: brew)
    rtk = next(p for p in parts._programs(LOCK) if p.name == "rtk")
    assert parts._seen(rtk).version_cmd == [brew, "--version"]  # what program_versions runs
    monkeypatch.setattr(parts, "program_versions", lambda lock: {"rtk": "1.2.0"})
    (home / "plugins" / "rtk-rewrite").mkdir()
    state = State()
    use_shared(state, "rtk", str(home), version=LOCK["rtk"]["version"], installed_by_us=True)
    save_state(state)
    got = by_id(home)["rtk"]
    assert got["installed"] is True and got["version"] == "1.2.0" and got["update_available"] is True
    assert got["actions"] == []  # update moves the copy Polytropos installed, not the one earlier on PATH
    assert got["notes"] == ["It was installed outside Polytropos, which leaves it as it is"]


def test_a_freellmapi_that_answers_without_a_record_counts_as_external(home, monkeypatch):
    asked = []
    monkeypatch.setattr(parts.board, "http_get", lambda url, key, timeout: asked.append(url) or (200, {"status": "ok"}))
    got = by_id(home)["freellmapi"]
    assert asked == [f"http://127.0.0.1:{paths.freellmapi_port()}/livez"]
    assert got["installed"] is True and got["actions"] == []  # Install would not build a second one
    assert got["notes"][0].startswith("It runs outside Polytropos, so Polytropos leaves its updates to you")
    monkeypatch.setattr(parts.board, "http_get", lambda url, key, timeout: (200, "<html>"))  # something else
    assert by_id(home)["freellmapi"]["actions"] == ["install.freellmapi"]
