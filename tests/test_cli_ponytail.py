"""[25] [127] ponytail as a clone of its pinned commit, recorded in state.json for the doctor, update and uninstall."""

from pathlib import Path

from polytropos import actions, cli, doctor, ponytail
from polytropos.state import State, load_state, save_state
from test_cli import LOCK, SHA_OLD, FakeRun, cloned, no_questions, parse

PIN = LOCK["plugins"]["ponytail"]


def a_clone(home, commit=PIN["commit"]):
    """A clone that install made and recorded at `commit`."""
    cloned([str(home / "plugins" / "ponytail")], commit)
    state = State()
    ponytail.record(state, home, {**PIN, "commit": commit})
    save_state(state)


def test_install_clones_the_pin_checks_it_enables_it_and_records_it(tmp_home, capsys):
    home = tmp_home / ".hermes"
    run = FakeRun(on={("git", "clone"): cloned})
    assert cli.handle(parse("install", "--only", "ponytail"), cli.Effects(run=run, ask=no_questions)) == 0
    clone, checkout, enable = run.commands()
    assert clone[:4] == ["git", "clone", "--quiet", PIN["repo"]] and Path(clone[-1]).parent.name.startswith(".")
    assert checkout[3:] == ["checkout", "--quiet", "--detach", PIN["commit"]]
    assert enable == ["hermes", "plugins", "enable", "ponytail"]
    assert ponytail.head(home / "plugins" / "ponytail") == PIN["commit"]
    assert [p.name for p in (home / "plugins").iterdir()] == ["ponytail"]  # the hidden staging folder is gone
    assert load_state().profiles[str(home)]["ponytail"] == {"repo": PIN["repo"], "commit": PIN["commit"]}
    assert f"ponytail is installed at {PIN['commit'][:7]}" in capsys.readouterr().out


def test_a_clone_at_another_commit_never_reaches_the_plugins_folder(tmp_home, capsys):
    home = tmp_home / ".hermes"
    run = FakeRun(on={("git", "clone"): lambda argv: cloned(argv, SHA_OLD)})
    assert cli.handle(parse("install", "--only", "ponytail"), cli.Effects(run=run, ask=no_questions)) == 1
    assert "the clone is at aaaaaaa, not at the pinned commit" in capsys.readouterr().out
    assert list((home / "plugins").iterdir()) == [] and load_state().profiles == {}
    assert ["hermes", "plugins", "enable", "ponytail"] not in run.commands()


def test_the_doctor_checks_the_recorded_clone_against_the_pin(tmp_home):
    home = tmp_home / ".hermes"
    ctx = doctor.DoctorContext(home, tmp_home, "linux", LOCK, {"plugins": [
        {"repo": PIN["repo"], "ref": PIN["commit"], "name": "ponytail"}]}, FakeRun(), lambda u, h: (0, b""), "0.23.3")
    a_clone(home)
    assert [(r.status, r.label) for r in doctor.check_plugins(ctx)] == [("ok", "plugins: ponytail")]
    (home / "plugins" / "ponytail" / ".git" / "HEAD").write_text(SHA_OLD + "\n")  # moved by hand
    [stale] = doctor.check_plugins(ctx)
    assert stale.status == "warn" and stale.fix == "hermes polytropos install --only ponytail"
    assert actions.fix_of(stale.fix, home)["action"] == "ponytail.install"


def test_install_and_update_move_the_recorded_clone_to_a_new_pin(tmp_home, capsys):
    home = tmp_home / ".hermes"
    a_clone(home, SHA_OLD)
    clone = str(home / "plugins" / "ponytail")
    run = FakeRun(on={("git", "-C", clone, "checkout"): lambda argv: cloned([clone], argv[-1])})
    assert cli.handle(parse("install", "--only", "ponytail"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands() == [["git", "-C", clone, "fetch", "--quiet", "origin", PIN["commit"]],
                              ["git", "-C", clone, "checkout", "--quiet", "--detach", PIN["commit"]]]
    assert f"ponytail moved from aaaaaaa to {PIN['commit'][:7]}" in capsys.readouterr().out
    assert load_state().profiles[str(home)]["ponytail"]["commit"] == PIN["commit"]
    run = FakeRun()  # at the pin: nothing to do
    assert cli.handle(parse("install", "--only", "ponytail"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands() == []


def test_uninstall_removes_the_recorded_clone_through_hermes(tmp_home, capsys):
    home = tmp_home / ".hermes"
    a_clone(home)
    run = FakeRun(fail=[("hermes", "plugins", "remove")])
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=no_questions)) == 1
    assert "Run this command yourself: hermes plugins remove ponytail" in capsys.readouterr().out
    assert "ponytail" in load_state().profiles[str(home)]  # the next uninstall tries again
    run = FakeRun()
    assert cli.handle(parse("uninstall"), cli.Effects(run=run, ask=no_questions)) == 0
    assert ["hermes", "plugins", "remove", "ponytail"] in run.commands() and str(home) not in load_state().profiles


def test_head_follows_a_branch_in_its_own_file_or_in_packed_refs(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "refs" / "heads" / "main").write_text(PIN["commit"] + "\n")
    assert ponytail.head(tmp_path) == PIN["commit"]
    (git / "refs" / "heads" / "main").unlink()
    (git / "packed-refs").write_text(f"# pack-refs with: peeled\n{SHA_OLD} refs/heads/main\n")
    assert ponytail.head(tmp_path) == SHA_OLD
    (git / "HEAD").write_text("not a commit\n")
    assert ponytail.head(tmp_path) is None and ponytail.head(tmp_path / "missing") is None
