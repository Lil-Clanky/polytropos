"""The /polytropos chat command: FreeLLMAPI health, the guard verdict and the last router decision."""

import json
import os

from . import doctor
from ._shared import guard, paths
from .cli import hermes_home
from .freellm import FreeLLM, api_key
from .settings import shown_url


def _freellmapi() -> str:
    root = doctor.freellmapi_root(hermes_home())  # [139]: the address setup wrote, else the port FreeLLMAPI uses now
    where = shown_url(root).split("://", 1)[-1]
    fl = FreeLLM(url=root)
    found = fl.detect()
    if not found.listening:
        return f"FreeLLMAPI: not running on {where}"
    if not found.is_freellmapi:
        return f"FreeLLMAPI: {where} is used by a program that is not FreeLLMAPI"
    key = api_key()
    if fl.health(key) if key else found.healthy:
        return f"FreeLLMAPI: healthy on {where}"
    return f"FreeLLMAPI: answers on {where}, but /v1/models is not healthy"


def _guard() -> str:
    verdict = guard.judge(guard.read_signals())
    if verdict.allowed:
        return "Memory guard: local models may run"
    return f"Memory guard: local turns are paused because {verdict.reason}"


def _last_decision() -> str | None:
    home = hermes_home()
    cfg, _ = doctor._router().load_config(home)
    if not cfg.save_traces:
        return None
    try:
        with open(paths.state_dir() / "router-traces.jsonl", "rb") as f:
            f.seek(0, os.SEEK_END)
            # the last records are near the end; 1 MB holds this profile's last one also while others are busy
            f.seek(max(0, f.tell() - 1_048_576))
            lines = f.read().splitlines()
    except OSError:
        lines = []
    trace = None
    for line in reversed(lines):  # every profile writes to this file: the newest line of this one
        try:
            record = json.loads(line)
        except ValueError:  # the first line of the chunk is cut off, or a write is under way
            continue
        if isinstance(record, dict) and record.get("profile") in (None, str(home)):
            trace = record
            break
    if trace is None:
        return "Last router decision: none saved yet"
    text = f"Last router decision: {trace.get('tier')} tier ({trace.get('reason')}), {trace.get('slot')}"
    if trace.get("retried"):
        text += ", retried"
    if trace.get("fell_back_from"):
        text += f", fell back from {trace['fell_back_from']}"
    return text


def handle(args: str) -> str:
    lines = [_freellmapi(), _guard()]
    # --- p2-polymetis-ui [103]: Polymetis in one line
    try:
        from .polymetis_panel import status_line
        lines.append(status_line(hermes_home()))
    except Exception:  # a broken Polymetis install never breaks this command
        pass
    # --- end p2-polymetis-ui
    try:
        last = _last_decision()
    except ImportError:  # the router plugin is not installed
        last = None
    return "\n".join(lines + ([last] if last else []))
