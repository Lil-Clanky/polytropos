"""[43] A machine without an rtk build, and [135] Ollama on Linux and Windows: said once, never a failure."""

from pathlib import Path

from polytropos import cli, doctor, programs
from polytropos.state import load_state
from test_cli import LOCK, FakeRun, no_questions, parse

ROOT = Path(__file__).resolve().parent.parent
PINNED = {"graphify": LOCK["graphify"]["version"], "ast-grep": LOCK["ast-grep"]["version"]}


def no_rtk_build(monkeypatch):
    monkeypatch.setattr(cli.platform, "machine", lambda: "mips")


def test_install_update_and_uninstall_carry_on_without_an_rtk_build(tmp_home, monkeypatch, capsys):
    no_rtk_build(monkeypatch)
    run = FakeRun(versions=PINNED)
    assert cli.handle(parse("install", "--only", "rtk"), cli.Effects(run=run, ask=no_questions)) == 0
    assert "rtk has no release for this machine" in capsys.readouterr().out and run.commands() == []
    assert cli.handle(parse("update", "programs", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    out = capsys.readouterr().out
    assert "rtk has no release for this machine" in out and "rtk was not" not in out
    assert not [c for c in run.commands() if "rtk" in Path(c[0]).name]
    assert cli.handle(parse("uninstall"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0


def test_the_doctor_says_rtk_has_no_build_here(tmp_home):
    home = tmp_home / ".hermes"
    ctx = doctor.DoctorContext(home, tmp_home, "win32", programs.load_lock(ROOT / "versions.lock"), {},
                               FakeRun(), lambda url, headers: (0, b""), "0.23.3", machine="ARM64")
    results = doctor.check_programs(ctx)
    rtk = next(r for r in results if r.id == "rtk")
    assert rtk.status == "info" and "(win32 on ARM64)" in rtk.detail and not rtk.fix
    assert all("rtk" not in r.label for r in results if r.id != "rtk")


def test_saying_yes_to_ollama_on_linux_and_windows_is_no_failure(tmp_home, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_programs", lambda lock: programs.programs(lock, platform="linux", machine="x86_64"))
    run = FakeRun()
    assert cli.handle(parse("install", "--only", "ollama"), cli.Effects(run=run, ask=no_questions)) == 0
    out = capsys.readouterr().out
    assert "Polytropos installs Ollama on macOS only. Install it" in out and "Some parts were not installed" not in out
    run = FakeRun(versions={"ollama": "0.40.16"})
    assert cli.handle(parse("install", "--only", "ollama"), cli.Effects(run=run, ask=no_questions)) == 0
    out = capsys.readouterr().out
    assert "Ollama 0.40.16 is installed. To give the router a local model" in out and "docs/reference.md#router" in out
    assert run.commands() == [] and "ollama" not in load_state().shared  # nothing to remove at uninstall


def test_ollama_on_macos_says_how_to_keep_it_running_and_give_it_to_the_router(tmp_home, monkeypatch, capsys):  # [37]
    monkeypatch.setattr(cli, "_programs", lambda lock: programs.programs(lock, platform="darwin", machine="arm64"))
    run = FakeRun(versions={"ollama": "0.40.16"})  # installed already: no download
    assert cli.handle(parse("install", "--only", "ollama"), cli.Effects(run=run, ask=no_questions)) == 0
    out = capsys.readouterr().out
    assert "Ollama does not answer yet." in out and "Start Ollama and keep it running" in out
    assert "Use local Ollama models" in out and "installs Ollama on macOS only" not in out
    monkeypatch.setattr(cli, "_ollama_here", lambda: "0.40.16")
    assert cli.handle(parse("install", "--only", "ollama"), cli.Effects(run=run, ask=no_questions)) == 0
    assert "does not answer yet" not in capsys.readouterr().out
