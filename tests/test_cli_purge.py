"""[187] hermes polytropos purge, and the routing log's own action: this profile's data goes, the rest stays."""

import hashlib
import json
import os
import stat
import sys
from types import SimpleNamespace

import pytest

from polytropos import actions, cli, purge
from polytropos._shared import paths, tallyfile
from polytropos.state import State, load_state, save_state
from test_cli import no_questions, parse

OTHER = "/elsewhere/.hermes"


def answers(*typed):
    typed = list(typed)
    return lambda question: typed.pop(0)


def data(tmp_home):
    """This profile's plugin-data, two trace files with lines of this profile, another and none, live files, and the
    daily tallies of both profiles with this one's lock file and a broken copy the router set aside."""
    home, state = tmp_home / ".hermes", paths.state_dir()
    (purge.folder(home) / "jobs").mkdir(parents=True)
    (purge.folder(home) / "doctor-last.json").write_text("{}")
    (purge.folder(home) / "achievements.json").write_text("{}")
    (purge.folder(home) / "rtk-history.db").write_bytes(b"")
    for name in purge.KEEP:
        (purge.folder(home) / name).write_text('{"marker": "later"}')
    state.mkdir(parents=True, exist_ok=True)
    for name, profiles in (("router-traces.jsonl", [str(home), OTHER, None]), ("router-traces.jsonl.1", [str(home)])):
        lines = [json.dumps({"profile": p, "time": i} if p else {"time": i}) for i, p in enumerate(profiles)]
        (state / name).write_text("\n".join(lines + ["{cut off"]) + "\n")
    (state / "live").mkdir()
    for profile in (str(home), OTHER):
        (state / "live" / f"{hashlib.sha256(profile.encode()).hexdigest()[:12]}-t1.json").write_text("{}")
        tally = tallyfile.path(profile, state)
        tally.parent.mkdir(exist_ok=True)
        tally.write_text(json.dumps({"v": 1, "profile": profile, "streak": 0, "days": {"2026-12-01": {"requests": 2}}}))
        (state / "glance").mkdir(exist_ok=True)
        (state / "glance" / f"{hashlib.sha256(profile.encode()).hexdigest()[:12]}.json").write_text("{}")
    mine = tallyfile.path(str(home), state)
    mine.with_suffix(".lock").write_text("")
    mine.with_name(mine.name + ".broken-1").write_text("{")
    saved = State()
    saved.profiles[str(home)] = {"config_changes": [{"key": "model.provider", "old": None, "new": "polytropos-router"}]}
    save_state(saved)
    return home, state


def test_purge_deletes_this_profiles_data_after_a_typed_yes(tmp_home, capsys):
    home, state = data(tmp_home)
    assert cli.handle(parse("purge"), cli.Effects(ask=answers("yes"))) == 0
    out = capsys.readouterr().out
    assert sorted(p.name for p in purge.folder(home).iterdir()) == sorted(purge.KEEP)
    assert f"Deleted the use data in {purge.folder(home)}." in out and "the achievements" in out
    assert [p.stem for p in (state / "glance").iterdir()] == [hashlib.sha256(OTHER.encode()).hexdigest()[:12]]
    assert "Deleted the quota glance of the TUI widget." in out and "the welcome's answers in" in out
    assert "Lines deleted from the routing log: 3. Running turns deleted: 1." in out
    assert (state / "router-traces.jsonl").read_text() == json.dumps({"profile": OTHER, "time": 1}) + "\n{cut off\n"
    assert (state / "router-traces.jsonl.1").read_text() == "{cut off\n"
    assert [p.name.split("-")[0] for p in (state / "live").iterdir()] == [hashlib.sha256(OTHER.encode()).hexdigest()[:12]]
    mine, other = tallyfile.path(str(home), state), tallyfile.path(OTHER, state)
    assert f"its daily tally in {state / 'tally'}, so badges" in out and f"Deleted the daily tally {mine}." in out
    # the empty lock file stays, so a router that still holds it keeps writers apart
    assert sorted(p.name for p in mine.parent.iterdir()) == sorted([other.name, f"{mine.stem}.lock"])
    assert load_state().profiles[str(home)]["config_changes"]  # uninstall still puts the model back
    assert "which uninstall needs to put back what Polytropos changed" in out
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(state / "router-traces.jsonl").st_mode) == 0o600


def test_purge_deletes_nothing_without_the_typed_yes_and_needs_no_question_with_yes(tmp_home, capsys):
    home, state = data(tmp_home)
    assert cli.handle(parse("purge"), cli.Effects(ask=answers("y"))) == 0
    assert "Nothing was deleted." in capsys.readouterr().out and purge.folder(home).is_dir()
    assert cli.handle(parse("purge", "--yes"), cli.Effects(ask=no_questions)) == 0
    assert "Type yes to delete them: yes (--yes)" in capsys.readouterr().out
    assert sorted(p.name for p in purge.folder(home).iterdir()) == sorted(purge.KEEP)
    assert cli.handle(parse("purge", "--yes"), cli.Effects(ask=no_questions)) == 0  # again: nothing left, no failure
    out = capsys.readouterr().out
    assert f"Nothing to delete in {purge.folder(home)}." in out and "There was no daily tally." in out
    assert "quota glance" not in out.split("yes (--yes)")[-1]


def test_a_purge_that_cannot_rewrite_the_log_says_so(tmp_home, monkeypatch, capsys):
    data(tmp_home)

    def busy(*args):
        raise PermissionError("the router writes to it")
    monkeypatch.setattr(purge.os, "replace", busy)
    assert cli.handle(parse("purge", "--yes"), cli.Effects(ask=no_questions)) == 1
    assert "Purge stopped: PermissionError" in capsys.readouterr().out
    assert not list(paths.state_dir().glob("*.purge"))  # no half-written copy stays


def test_the_dashboard_clears_the_routing_log_and_keeps_the_job_logs(tmp_home):
    home, state = data(tmp_home)
    a = actions.REGISTRY["traces.clear"]
    assert a.part == "polytropos-router" and a.slow and "other profiles stay" in a.confirm
    lines = []
    assert a.run({}, SimpleNamespace(home=home, say=lines.append)) == {"lines": 3, "turns": 1}
    assert lines == ["Lines deleted from the routing log: 3. Running turns deleted: 1."]
    assert (purge.folder(home) / "jobs").is_dir() and OTHER in (state / "router-traces.jsonl").read_text()
    assert tallyfile.path(str(home), state).is_file()  # only purge deletes the daily tally


@pytest.mark.parametrize("line", [b"", b"[1]", b"not json", b'{"profile": "/elsewhere/.hermes"}'])
def test_only_lines_this_profile_shows_go(line):
    assert purge._shown(line, "/me/.hermes") is False
    assert purge._shown(b'{"profile": "/me/.hermes"}', "/me/.hermes") and purge._shown(b"{}", "/me/.hermes")
