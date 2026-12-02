"""The commands that change Polytropos's record in state.json, the programs or the FreeLLMAPI service run one at a time
on this machine, whether a terminal or the dashboard starts them."""

import os
import subprocess
import sys
from pathlib import Path

from polytropos import cli
from test_cli import parse

ROOT = Path(__file__).resolve().parent.parent
HOLD = """import sys
from polytropos import state
with state.lock():
    print("held", flush=True)
    sys.stdin.read()
"""


def test_a_command_that_changes_the_machine_runs_while_no_other_does(tmp_home, monkeypatch, capsys):
    ran = []
    monkeypatch.setitem(cli._COMMANDS, "install", lambda args, fx: ran.append(args.only) or 0)
    monkeypatch.setitem(cli._COMMANDS, "status", lambda args, fx: ran.append("status") or 0)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(ROOT / sub) for sub in ("shared", "plugins"))}
    holder = subprocess.Popen([sys.executable, "-c", HOLD], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True)
    try:
        assert holder.stdout.readline() == "held\n"  # another command, in a terminal or a dashboard job
        assert cli.handle(parse("install", "--only", "qmd", "--yes")) == 1
        assert cli.BUSY in capsys.readouterr().out
        assert cli.handle(parse("status")) == 0  # it reads only, so it runs meanwhile
    finally:
        holder.stdin.close()
        holder.wait(10)
    assert cli.handle(parse("install", "--only", "qmd", "--yes")) == 0
    assert ran == ["status", ["qmd"]]
