"""[54] A file change outside config.yaml, recorded in state.json: uninstall puts back exactly what was there, and
leaves a value that changed since."""

import json
import tomllib

import pytest

from polytropos import cli, filechanges
from polytropos.state import State, load_state, save_state
from test_cli import FakeRun, no_questions, parse

RTK = '# rtk\n[hooks]\nexclude_commands = ["ls"]\n\n[tracking]\nhistory_days = 90\n'


def changed(tmp_home, *changes):
    """Make the changes for the default profile as an agent would, and save the record."""
    state, profile = State(), str(tmp_home / ".hermes")
    for path, new, key in changes:
        filechanges.change(state, profile, path, new, key)
    save_state(state)
    return profile


def uninstall(capsys, code=0):
    assert cli.handle(parse("uninstall"), cli.Effects(run=FakeRun(), ask=no_questions)) == code
    return capsys.readouterr().out


def test_a_json_key_comes_and_goes_with_its_file(tmp_home, capsys):
    config = tmp_home / ".config" / "ponytail" / "config.json"
    profile = changed(tmp_home, (config, "lite", "defaultMode"))
    assert json.loads(config.read_text()) == {"defaultMode": "lite"}
    [record] = load_state().profiles[profile]["file_changes"]
    assert record == {"path": str(config), "key": "defaultMode", "created": True, "new": "lite"}  # no old: none was there
    uninstall(capsys)
    assert not config.exists() and profile not in load_state().profiles


def test_keys_go_back_to_their_old_values_and_the_rest_stays(tmp_home, capsys):
    config, rtk, env = (tmp_home / "config.json", tmp_home / "config.toml", tmp_home / ".hermes" / ".env")
    config.write_text('{"defaultMode": "full", "other": 1}\n')
    rtk.write_text(RTK)
    env.parent.mkdir()
    env.write_text("FREELLMAPI_API_KEY=not-a-real-key\nRTK_DB_PATH=/old.db\n")
    changed(tmp_home, (config, "ultra", "defaultMode"), (rtk, 30, "tracking.history_days"),
            (rtk, ["ls", "cat"], "hooks.exclude_commands"), (rtk, False, "telemetry.enabled"),
            (env, "/profile/rtk.db", "RTK_DB_PATH"), (env, "/q.log", "GRAPHIFY_QUERY_LOG"),
            (config, "lite", "defaultMode"))  # a second change: the first old value stays
    assert tomllib.loads(rtk.read_text()) == {"hooks": {"exclude_commands": ["ls", "cat"]},
                                              "tracking": {"history_days": 30}, "telemetry": {"enabled": False}}
    assert env.read_text() == "FREELLMAPI_API_KEY=not-a-real-key\nRTK_DB_PATH=/profile/rtk.db\nGRAPHIFY_QUERY_LOG=/q.log\n"
    assert "not-a-real-key" not in json.dumps(load_state().profiles)  # no other key's value is recorded
    uninstall(capsys)
    assert json.loads(config.read_text()) == {"defaultMode": "full", "other": 1}
    assert tomllib.loads(rtk.read_text()) == {**tomllib.loads(RTK), "telemetry": {}}  # an added table stays, empty
    assert env.read_text() == "FREELLMAPI_API_KEY=not-a-real-key\nRTK_DB_PATH=/old.db\n"


def test_a_key_change_touches_only_its_line(tmp_home, capsys):
    env, rtk, config = tmp_home / ".hermes" / ".env", tmp_home / "config.toml", tmp_home / "config.json"
    env.parent.mkdir()
    before = b"export RTK_DB_PATH=/first.db\r\n# the user's\r\nexport RTK_DB_PATH=/old.db"  # CRLF, no final line end
    env.write_bytes(before)
    rtk.write_bytes(b"[tracking]\r\n  history_days = 90  # three months\r\n")
    config.write_bytes(b'{"defaultMode": "full"}\r\n')
    changed(tmp_home, (env, "/profile/rtk.db", "RTK_DB_PATH"), (env, "/q.log", "GRAPHIFY_QUERY_LOG"),
            (rtk, 30, "tracking.history_days"), (config, "lite", "defaultMode"))
    # the last definition counts, as in a shell, so only it changes; the earlier one and the export prefix stay
    assert env.read_bytes() == (b"export RTK_DB_PATH=/first.db\r\n# the user's\r\nexport RTK_DB_PATH=/profile/rtk.db\r\n"
                                b"GRAPHIFY_QUERY_LOG=/q.log")
    assert rtk.read_bytes() == b"[tracking]\r\n  history_days = 30  # three months\r\n"
    assert config.read_bytes() == b'{\r\n  "defaultMode": "lite"\r\n}\r\n'
    uninstall(capsys)
    assert env.read_bytes() == before and rtk.read_bytes() == b"[tracking]\r\n  history_days = 90  # three months\r\n"
    assert config.read_bytes() == b'{\r\n  "defaultMode": "full"\r\n}\r\n'  # JSON is written anew, in its line ends


def test_removing_the_line_polytropos_added_leaves_the_users_own(tmp_home, capsys):
    env = tmp_home / ".hermes" / ".env"
    env.parent.mkdir()
    changed(tmp_home, (env, "/q.log", "GRAPHIFY_QUERY_LOG"))
    env.write_text("GRAPHIFY_QUERY_LOG=/mine.log\n" + env.read_text())  # an earlier definition, added since
    assert "GRAPHIFY_QUERY_LOG" not in uninstall(capsys)  # restored, so nothing to say
    assert env.read_text() == "GRAPHIFY_QUERY_LOG=/mine.log\n"


def test_a_value_written_anew_in_another_form_stays(tmp_home, capsys):
    rtk = tmp_home / "config.toml"
    rtk.write_text(RTK)
    changed(tmp_home, (rtk, ["ls", "cat"], "hooks.exclude_commands"))
    rtk.write_text(rtk.read_text().replace('["ls", "cat"]', '[\n  "ls",\n  "cat",\n]'))  # the same value on 4 lines
    assert f"hooks.exclude_commands in {rtk} no longer reads as Polytropos wrote it" in uninstall(capsys)
    assert tomllib.loads(rtk.read_text())["hooks"]["exclude_commands"] == ["ls", "cat"]


def test_a_whole_file_comes_back_byte_for_byte_or_goes(tmp_home, capsys):
    kept, added = tmp_home / "AGENTS.md", tmp_home / ".graphifyrc.json"
    kept.write_bytes(b"# Agents\r\nkeep these line ends\r\n")
    changed(tmp_home, (kept, "# Agents\n<!-- polytropos -->\n", None), (added, "{}\n", None))
    uninstall(capsys)
    assert kept.read_bytes() == b"# Agents\r\nkeep these line ends\r\n" and not added.exists()


def test_a_value_changed_since_stays_and_uninstall_says_so(tmp_home, capsys):
    config = tmp_home / "config.json"
    profile = changed(tmp_home, (config, "lite", "defaultMode"))
    config.write_text('{"defaultMode": "off"}\n')  # the user's own choice since
    out = uninstall(capsys)
    assert f"defaultMode in {config} was changed after Polytropos changed it" in out
    assert json.loads(config.read_text()) == {"defaultMode": "off"} and profile not in load_state().profiles


def test_a_failed_restore_keeps_its_record_for_the_next_uninstall(tmp_home, monkeypatch, capsys):
    config = tmp_home / "config.json"
    config.write_text('{"defaultMode": "full"}\n')
    profile, write = changed(tmp_home, (config, "lite", "defaultMode")), filechanges._write

    def locked(path, text):
        raise PermissionError("locked")
    monkeypatch.setattr(filechanges, "_write", locked)
    out = uninstall(capsys, code=1)
    assert f"Restoring defaultMode in {config} failed: PermissionError" in out
    assert load_state().profiles[profile]["file_changes"][0]["old"] == "full"
    monkeypatch.setattr(filechanges, "_write", write)
    uninstall(capsys)
    assert json.loads(config.read_text()) == {"defaultMode": "full"}


def test_secrets_and_what_cannot_be_written_are_refused(tmp_home):
    env, rtk = tmp_home / ".env", tmp_home / "config.toml"
    rtk.write_text('[hooks]\nexclude_commands = [\n  "ls",\n]\n')
    state = State()
    for path, new, key in ((env, "x", "FREELLMAPI_API_KEY"), (env, "A=1\n", None), (rtk, ["cat"], "hooks.exclude_commands"),
                           (rtk, {"a": 1}, "hooks.table"), (env, "two\nlines", "RTK_DB_PATH"),
                           (tmp_home / "notes.yaml", "x", "theme")):
        with pytest.raises(ValueError):
            filechanges.change(state, "p", path, new, key)
    assert state.profiles == {} and not env.exists() and rtk.read_text().count("ls") == 1
