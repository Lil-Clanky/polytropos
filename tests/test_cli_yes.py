"""--yes on every command, so the dashboard can run them without a terminal: it answers the questions that are safe to
answer so, and a large download, a system program or deleting data still takes its own flag."""

import json

import yaml

from polytropos import board, cli, doctor
from polytropos._shared import paths
from polytropos.freellm import UpdateResult
from polytropos.state import State, load_state, save_state, set_mode, use_shared
from test_cli import (LOCK, FakeInstallFreeLLM, FakeRun, cloned, default_integrations, managed, no_questions,
                      parse)

COMMANDS = [["doctor"], ["setup"], ["default"], ["install"], ["adopt", "--from", "x"], ["update"],
            ["rollback", "freellmapi"], ["canary", "run"], ["status"], ["uninstall"], ["purge"],
            ["service", "logs"], ["vault", "x"]]


def test_every_command_takes_yes():
    assert {argv[0] for argv in COMMANDS} == set(cli._COMMANDS)
    for argv in COMMANDS:
        assert parse(*argv, "--yes").yes is True and parse(*argv).yes is False


def test_yes_answers_the_safe_questions_and_names_the_flag_for_the_others(capsys):
    fx = cli.Effects(ask=no_questions, yes=True)
    assert cli._yes(fx, "Update the programs?") is True
    assert cli._yes(fx, "Install ollama?", needs="--only ollama") is False
    assert cli._answer(fx, "FreeLLMAPI URL [http://127.0.0.1:3001]: ") == ""  # the default
    out = capsys.readouterr().out
    assert "Update the programs? Yes (--yes)." in out
    assert "Install ollama? No: --yes does not answer this. Use --only ollama." in out


@managed
def test_install_with_yes_installs_the_defaults_and_names_the_flag_for_the_rest(tmp_home, capsys):
    default_integrations(tmp_home / ".hermes")
    run = FakeRun(versions={"rtk": LOCK["rtk"]["version"], "graphify": LOCK["graphify"]["version"],
                            "ast-grep": LOCK["ast-grep"]["version"]}, on={("git", "clone"): cloned})
    fl = FakeInstallFreeLLM(tmp_home / "service", writes_service=True, error=None)
    assert cli.handle(parse("install", "--yes"), cli.Effects(run=run, ask=no_questions, freellm=fl)) == 0
    assert len(fl.pins) == 1 and load_state().shared["freellmapi"]["mode"] == "managed"
    cmds = run.commands()
    assert ["uv", "tool", "install", f"git+{LOCK['stack-canary']['repo']}@{LOCK['stack-canary']['ref']}"] in cmds
    assert not [c for c in cmds if c[:3] == ["npm", "install", "-g"] or c[0] == "ollama"]  # no optional program
    assert not [c for c in cmds if c[:4] == ["hermes", "plugins", "install", "holographic"]]  # no memory
    out = capsys.readouterr().out
    for name in ("opencode", "qmd", "context7", "ollama"):
        assert f"Install {name}? No: --yes does not answer this. Use --only {name} or --all-optional." in out
    assert "Set up memory (Holographic, local embeddings, a notes folder)? No: --yes does not answer this. " \
           "Use --only memory." in out


def test_install_only_an_optional_program_with_yes_asks_nothing(tmp_home):
    run = FakeRun()
    assert cli.handle(parse("install", "--only", "qmd", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands()[0] == ["npm", "install", "-g", f"{LOCK['optional']['qmd']['package']}@"
                                                         f"{LOCK['optional']['qmd']['version']}"]


def test_update_with_yes_leaves_the_programs_the_user_installed(tmp_home, capsys):
    home = tmp_home / ".hermes"
    state = State()
    use_shared(state, "stack-canary", str(home), version=LOCK["stack-canary"]["ref"][:7], installed_by_us=True)
    use_shared(state, "graphify", str(home), version="0.0.1", installed_by_us=True)
    use_shared(state, "ast-grep", str(home), version="0.0.1", installed_by_us=False)
    save_state(state)
    run = FakeRun(versions={"rtk": LOCK["rtk"]["version"], "graphify": "0.0.1", "ast-grep": "0.0.1", "canary": ""})
    assert cli.handle(parse("update", "programs", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands() == [["uv", "tool", "install", f"{LOCK['graphify']['package']}=={LOCK['graphify']['version']}"]]
    out = capsys.readouterr().out
    assert "Update the programs to the versions Polytropos pins? Yes (--yes)." in out
    assert "ast-grep was installed outside Polytropos, so update leaves it as it is." in out


class FakeRollback:
    def __init__(self):
        self.calls = 0

    def rollback(self):
        self.calls += 1
        return UpdateResult(True, "v0.16.40", "v0.16.36", True, "FreeLLMAPI is back on v0.16.36.")


def test_rollback_takes_discard_changes_and_never_yes_alone(tmp_home, capsys):
    fl = FakeRollback()
    assert cli.handle(parse("rollback", "freellmapi", "--yes"), cli.Effects(ask=no_questions, freellm=fl)) == 0
    out = capsys.readouterr().out
    assert fl.calls == 0 and "No: --yes does not answer this. Use --discard-changes." in out and "Nothing changed." in out
    assert cli.handle(parse("rollback", "freellmapi", "--discard-changes"), cli.Effects(ask=no_questions, freellm=fl)) == 0
    assert fl.calls == 1 and "FreeLLMAPI is back on v0.16.36." in capsys.readouterr().out


def test_uninstall_deletes_the_embedding_model_only_with_its_flag(tmp_home, monkeypatch, capsys):
    home = tmp_home / ".hermes"
    model = LOCK["memory"]["embedding_model"]
    deleted = []
    monkeypatch.setattr(cli, "_ollama", lambda root, path, body=None, **kw: deleted.append((path, body)) or {})

    def pulled():
        state = State()
        state.shared["embedding-model"] = {"installed_by_us": True, "profiles": [str(home)], "version": model,
                                           "ollama": "http://127.0.0.1:9"}
        save_state(state)

    pulled()
    assert cli.handle(parse("uninstall", "--yes"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0
    out = capsys.readouterr().out
    assert deleted == [] and "Use --remove-embedding-model." in out and f"{model} stays in Ollama" in out
    pulled()
    assert cli.handle(parse("uninstall", "--remove-embedding-model"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0
    assert deleted == [("/api/delete", {"model": model})]


def test_purge_data_with_yes_deletes_without_the_typed_word(tmp_home, capsys):
    state = State()
    use_shared(state, "freellmapi", str(tmp_home / ".hermes"), version="v0.16.36", installed_by_us=True)
    set_mode(state, "freellmapi", "managed")
    save_state(state)
    root = paths.data_dir() / "freellmapi"
    (root / "data").mkdir(parents=True)
    assert cli.handle(parse("uninstall", "--yes"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0
    assert (root / "data").is_dir()  # --yes alone deletes no data
    assert "To delete it, run hermes polytropos uninstall --purge-data." in capsys.readouterr().out
    assert cli.handle(parse("uninstall", "--purge-data", "--yes"), cli.Effects(run=FakeRun(), ask=no_questions)) == 0
    assert not root.exists() and f"Deleted {root}." in capsys.readouterr().out


def test_setup_with_yes_makes_the_router_the_default_model(tmp_home, monkeypatch):
    (tmp_home / ".hermes").mkdir()
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("setup", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    assert ["hermes", "config", "set", "model.provider", "polytropos-router"] in run.commands()


def check_sample(ctx):
    return [doctor.CheckResult("warn", "memory is not set up", "Holographic keeps facts across sessions",
                               "hermes polytropos install --only memory"),
            doctor.CheckResult("warn", "chats run old router code", "", "hermes gateway restart", id="gateway",
                               part="polytropos-router"),
            doctor.CheckResult("ok", "the rest is fine")]


def test_doctor_json_prints_structured_results_and_asks_nothing(tmp_home, monkeypatch, capsys):
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setattr(doctor, "CHECKS", (check_sample,))
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")  # a clean run would offer the router as default model
    run = FakeRun()
    assert cli.handle(parse("doctor", "--json"), cli.Effects(run=run, ask=no_questions)) == 0
    report = json.loads(capsys.readouterr().out)  # nothing but JSON on stdout
    assert set(report) == {"time", "counts", "results"} and report["counts"] == {"warn": 2, "ok": 1}
    assert report["results"] == [
        {"id": "sample", "part": "polytropos", "status": "warn", "label": "memory is not set up",
         "detail": "Holographic keeps facts across sessions", "fix": {"action": "install.memory", "label": "Set up memory"}},
        {"id": "sample.gateway", "part": "polytropos-router", "status": "warn", "label": "chats run old router code",
         "detail": "", "fix": {"command": "hermes gateway restart"}},
        {"id": "sample.2", "part": "polytropos", "status": "ok", "label": "the rest is fine", "detail": "", "fix": None}]
    assert run.commands() == []
    saved = board.last_doctor(home)["results"]  # the dashboard's doctor card shows the fix as the text it is
    assert saved[0]["fix"] == "hermes polytropos install --only memory" and saved[0]["id"] == "sample"
    monkeypatch.setattr(doctor, "CHECKS", (lambda ctx: [doctor.CheckResult("fail", "broken")],))
    assert cli.handle(parse("doctor", "--json"), cli.Effects(run=run, ask=no_questions)) == 1
    assert json.loads(capsys.readouterr().out)["counts"] == {"fail": 1}


def test_doctor_with_yes_changes_no_model(tmp_home, monkeypatch, capsys):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom", "default": "free-model"}}))
    monkeypatch.setattr(doctor, "CHECKS", (lambda ctx: [doctor.CheckResult("ok", "fine")],))
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-test-key")
    run = FakeRun()
    assert cli.handle(parse("doctor", "--yes"), cli.Effects(run=run, ask=no_questions)) == 0
    assert run.commands() == []
    assert "No: --yes does not answer this. Use hermes polytropos default." in capsys.readouterr().out
