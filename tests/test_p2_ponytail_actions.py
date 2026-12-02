"""[44] [59] ponytail.set_level: the level switch writes defaultMode into ponytail's config.json as a recorded file
change, keeps the file's other keys, and uninstall puts the old level back."""

import json

import pytest

from polytropos import actions, filechanges, ponytail, ponytail_card, state
from polytropos.state import load_state


@pytest.fixture
def home(tmp_home, monkeypatch):
    for name in ("PONYTAIL_DEFAULT_MODE", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_home / ".hermes"
    ponytail.folder(path).mkdir(parents=True)
    return path


def config(tmp_home):
    return ponytail_card.config_path()  # where the switch writes on this platform, under tmp_home


def entry(home):
    return next(a for a in actions.listing(home)["actions"] if a["id"] == "ponytail.set_level")


def test_the_switch_writes_the_level_and_keeps_the_other_keys(home, tmp_home):
    path = config(tmp_home)
    path.parent.mkdir(parents=True)
    path.write_text(chr(0xFEFF) + '{"defaultMode": "full", "statusline": true}\r\n', encoding="utf-8")
    assert entry(home)["available"] is True and entry(home)["part"] == "ponytail"
    got = actions.start("ponytail.set_level", {"level": "lite"}, home)
    assert got == {"result": {"level": "lite", "previous": "full", "path": str(path)}}
    text = path.read_bytes().decode("utf-8")  # read_text would turn CRLF into LF
    assert text.startswith(chr(0xFEFF)) and text.endswith("}\r\n")  # the file stays as Windows wrote it
    assert json.loads(text[1:]) == {"defaultMode": "lite", "statusline": True}
    (record,) = load_state().profiles[str(home)]["file_changes"]
    assert (record["key"], record["old"], record["new"]) == ("defaultMode", "full", "lite")
    actions.start("ponytail.set_level", {"level": "off"}, home)
    (record,) = load_state().profiles[str(home)]["file_changes"]  # one record: uninstall restores the first level
    assert filechanges.undo(record) is None
    assert json.loads(path.read_text(encoding="utf-8")[1:]) == {"defaultMode": "full", "statusline": True}


def test_a_new_config_file_goes_again_at_uninstall(home, tmp_home):
    actions.start("ponytail.set_level", {"level": "ultra"}, home)
    path = config(tmp_home)
    assert json.loads(path.read_text(encoding="utf-8")) == {"defaultMode": "ultra"}
    (record,) = load_state().profiles[str(home)]["file_changes"]
    assert record.get("created") is True and filechanges.undo(record) is None and not path.exists()


def test_bad_arguments_and_states_are_refused(home, tmp_home):
    with pytest.raises(actions.BadArgs):
        actions.start("ponytail.set_level", {"level": "max"}, home)
    with pytest.raises(actions.BadArgs):
        actions.start("ponytail.set_level", {}, home)
    with state.lock(), pytest.raises(actions.jobs.JobError, match="another command"):
        actions.start("ponytail.set_level", {"level": "lite"}, home)
    path = config(tmp_home)
    path.parent.mkdir(parents=True)
    path.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(actions.jobs.JobError, match="could not be changed"):
        actions.start("ponytail.set_level", {"level": "lite"}, home)
    assert path.read_text(encoding="utf-8") == "[1, 2]"


def test_the_environment_or_a_missing_ponytail_turns_the_switch_off(home, tmp_home, monkeypatch):
    monkeypatch.setenv("PONYTAIL_DEFAULT_MODE", "ultra")
    why = entry(home)["why"]
    assert entry(home)["available"] is False and why.startswith("PONYTAIL_DEFAULT_MODE=ultra in the environment")
    with pytest.raises(actions.Unavailable):
        actions.start("ponytail.set_level", {"level": "lite"}, home)
    assert not config(tmp_home).exists()
    monkeypatch.delenv("PONYTAIL_DEFAULT_MODE")
    ponytail.folder(home).rmdir()
    assert entry(home)["why"] == "ponytail is not installed in this profile"
