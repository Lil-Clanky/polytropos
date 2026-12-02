"""The ponytail card of the Ponytail view [44] [49] [50]: ponytail's install against its pin, its default level and
where that comes from, what it adds to a turn per level, the platforms it reached, its commands, its published
benchmark, the turns the router kept its rules from local models, and the doctor's ponytail findings with their fixes.
docs/dev/ponytail.md is the contract. The level switch itself is the action ponytail.set_level (actions_ponytail.py)."""

import json
import os
import re
import sys
from pathlib import Path

from . import board, doctor, filechanges, ponytail, ponytail_board, programs
from .state import load_state

LEVELS = doctor.PONYTAIL_MODES  # off, lite, full, ultra
DEFAULT = "full"
ENV = "PONYTAIL_DEFAULT_MODE"
MEANINGS = {  # ponytail's own words for its levels (its README and skills/ponytail/SKILL.md)
    "off": "No rules: Hermes answers as it would without ponytail.",
    "lite": "Builds what was asked, and names the smaller option in one line.",
    "full": "The smallest complete change, a check where the logic needs one, and a reply that names what was skipped "
            "and any risk.",
    "ultra": "Also questions the request, and pushes back before it builds.",
}
COMMANDS = (  # ponytail 5.3.3's commands, as its __init__.py registers them
    ("ponytail", "[lite|full|ultra|off]", "Set Ponytail lazy senior dev mode: lite, full, ultra, or off."),
    ("ponytail-review", "[target or notes]",
     "Review the current diff or provided target: bugs, security, load, missing tests, speed, and what to cut."),
    ("ponytail-audit", "[target or notes]",
     "Audit the whole repo: bugs, security, load, missing tests, speed, and what to cut."),
    ("ponytail-debt", "[target or notes]", "List every deliberate `shortcut:` comment and its upgrade path."),
    ("ponytail-gain", "[target or notes]", "Show the measured-impact scoreboard (less code, less cost, more speed)."),
    ("ponytail-help", "[target or notes]", "Show the Ponytail command reference."),
)
BENCHMARK = {  # ponytail's README, "Numbers": Ponytail 5 against the same agent without the skill
    "label": "Published benchmark, Claude Code + Opus 5.5",
    "method": "39 tasks, including a real FastAPI and React repo, 5 runs each",
    "rows": [{"measure": "Lines of code", "share": 47}, {"measure": "Output tokens", "share": 55},
             {"measure": "Cost", "share": 74}, {"measure": "Time", "share": 59}],
    "checks": [{"measure": "Hidden checks passed", "with": 97, "without": 96},
               {"measure": "Tests where needed", "with": 98, "without": 68}],
    "local": "On a local llama3.2 3B (Q4, through Ollama) it gave no stable gain and was about 10 to 15% slower.",
    "url": "https://github.com/DietrichGebert/ponytail#numbers",
}
SCOPE = ("The default level is kept per user of this computer, in ponytail's config.json, so it also changes ponytail "
         "in Claude Code, in Codex and in every Hermes profile.")
APPLIES = ("Chats pick it up from their next turn, without a restart. A Hermes process where someone typed /ponytail "
           "<level> keeps that level for all its chats until it restarts.")
_FRONTMATTER = re.compile(r"^---[\s\S]*?---\s*")
_TABLE_LABEL = re.compile(r"^\|\s*\*\*(.+?)\*\*\s*\|")
_EXAMPLE_LABEL = re.compile(r'^-\s*([^:]+):\s*"')


def _norm(value) -> str | None:
    """A level as ponytail reads one, or None."""
    value = value.strip().lower() if isinstance(value, str) else None
    return value if value in LEVELS else None


def _env_text(raw: str) -> str:
    """A .env value as a shell sets it: without its quotes, or without a comment after it."""
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    return raw.split(" #", 1)[0].strip()


def env_override(hermes_home: Path, environ=os.environ) -> dict | None:
    """PONYTAIL_DEFAULT_MODE where this profile's chats see it: the profile's .env, which Hermes loads for the gateway,
    or, for the profile this process runs for, the environment it runs in. A valid value wins over config.json; an
    invalid one counts for nothing."""
    try:
        raw = filechanges.read(Path(hermes_home) / ".env", ENV)
    except (OSError, ValueError):
        raw = None
    if isinstance(raw, str) and (mode := _norm(_env_text(raw))):
        return {"mode": mode, "where": "the profile's .env"}
    # one dashboard serves every profile, and its environment is the one of the profile it started in
    if _same(hermes_home, _process_home()) and (mode := _norm(environ.get(ENV))):
        return {"mode": mode, "where": "the environment Hermes runs in"}
    return None


def config_path(platform: str = sys.platform, environ=os.environ, home: Path | None = None) -> Path:
    return doctor.ponytail_config(platform, environ, home or Path.home())


def level(hermes_home: Path, platform: str = sys.platform, environ=os.environ, home: Path | None = None) -> dict:
    """ponytail's default level for new turns: {mode, source (env, file or default), env, file, default}."""
    path = config_path(platform, environ, home)
    file = {"path": str(path), "exists": False, "mode": None, "problem": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")  # as ponytail reads it
        file["exists"] = True
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        file["mode"] = _norm(data.get("defaultMode"))
        if data.get("defaultMode") is not None and file["mode"] is None:
            file["problem"] = "Its defaultMode is not off, lite, full or ultra, so ponytail uses full"
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as error:
        file["exists"] = path.exists()
        file["problem"] = f"ponytail cannot read it ({type(error).__name__}), so it uses full"
    env = env_override(hermes_home, environ)
    if env:
        mode, source = env["mode"], "env"
    else:
        mode, source = (file["mode"], "file") if file["mode"] else (DEFAULT, "default")
    return {"mode": mode, "source": source, "env": env, "file": file, "default": DEFAULT, "applies": APPLIES,
            "scope": SCOPE}


def filter_for(body: str, mode: str) -> str:
    """ponytail's _filter_skill_body_for_mode, ported: its rules without the other levels' table rows and examples."""
    lines = []
    for line in re.split(r"\r?\n", _FRONTMATTER.sub("", body or "", count=1)):
        label = _TABLE_LABEL.match(line) or _EXAMPLE_LABEL.match(line)
        if label and _norm(label.group(1)) not in (None, mode):
            continue
        lines.append(line)
    return "\n".join(lines)


def injected(hermes_home: Path, mode: str) -> dict | None:
    """What ponytail adds to a turn at a level, measured on its installed SKILL.md: characters, and tokens at about
    four characters each. None when its SKILL.md cannot be read."""
    if mode == "off":
        return {"chars": 0, "tokens": 0}
    try:
        body = (ponytail.folder(Path(hermes_home)) / "skills" / "ponytail" / "SKILL.md").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None
    text = f"PONYTAIL MODE ACTIVE — level: {mode}\n\n{filter_for(body, mode)}"
    return {"chars": len(text), "tokens": round(len(text) / 4)}


def _lock() -> dict:
    from .cli import _repo_file  # not at import: actions loads this module while it loads
    path = _repo_file("versions.lock")
    try:
        return programs.load_lock(path) if path else {}
    except (OSError, ValueError):
        return {}


def _process_home() -> Path:
    """The profile of the dashboard's own process. Hermes's plugin switch (POST /api/dashboard/agent-plugins/<name>/
    enable) writes that profile's config.yaml, whichever profile the page shows."""
    try:
        from hermes_constants import get_process_hermes_home
        return Path(get_process_hermes_home())
    except Exception:  # outside Hermes, or a Hermes without it: the process's own HERMES_HOME
        from ._shared import paths
        return paths.hermes_home()


def _same(a: Path, b: Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def profile_name(hermes_home: Path) -> str:
    """The name `hermes -p` takes for a profile's home."""
    # shortcut: a home outside <root>/profiles/ counts as the default profile; a custom HERMES_HOME is not named.
    home = Path(hermes_home)
    return home.name if home.parent.name == "profiles" else "default"


def install(hermes_home: Path, lock: dict | None = None) -> dict:
    """ponytail in this profile against the pin: its version and commit, and who installed it (polytropos for the
    clone Polytropos made and recorded, hermes for Hermes's installer, unrecorded for neither); whether Hermes loads it
    here (enabled), whether Hermes's own plugin switch writes this profile (switch), and the command that turns it on or
    off for this profile."""
    home = Path(hermes_home)
    pin = ((_lock() if lock is None else lock).get("plugins") or {}).get(ponytail.NAME) or {}
    folder = ponytail.folder(home)
    out = {"installed": folder.is_dir(), "version": None, "commit": None, "how": None, "enabled": None,
           "switch": None, "command": None, "pin": {"tag": pin.get("tag"), "commit": pin.get("commit")},
           "at_pin": None}
    if not out["installed"]:
        return out
    out["version"] = board.plugin_version(folder)
    try:
        record = doctor.install_records(home).get(doctor._repo_subdir(str(pin.get("repo") or ""), ""))
    except (OSError, ValueError):
        record = None
    if ponytail.recorded(load_state(), home):
        out["how"], out["commit"] = "polytropos", ponytail.head(folder)
    elif record:
        out["how"], out["commit"] = "hermes", str(record[1].get("revision") or "").lower() or ponytail.head(folder)
    else:
        out["how"], out["commit"] = "unrecorded", ponytail.head(folder)
    pinned = str(pin.get("commit") or "").lower()
    out["at_pin"] = out["commit"] == pinned if out["commit"] and pinned else None
    out["enabled"] = ponytail_board.enabled(home)
    out["switch"] = _same(home, _process_home())
    out["command"] = f"hermes -p {profile_name(home)} plugins {'disable' if out['enabled'] else 'enable'} ponytail"
    return out


def local(hermes_home: Path) -> dict:
    """[49] The router's ponytail_local setting, and the requests to a local model today that went without ponytail's
    rules: a turn with tool calls makes several."""
    from . import tally
    home = Path(hermes_home)
    installed = board._plugin_folder(home, "polytropos-router") is not None
    cfg = board.router_config(home) if installed else None
    try:
        stripped = int(tally.tally(str(hermes_home), 1)["totals"].get("ponytail_stripped") or 0)
    except Exception:  # no tally to read: the count says unknown
        stripped = None
    return {"router": installed, "setting": getattr(cfg, "ponytail_local", None),
            "traces": bool(cfg is not None and cfg.save_traces), "stripped_today": stripped}


def findings(hermes_home: Path, hermes_version: str | None, lock: dict | None = None) -> list[dict]:
    """The doctor's ponytail results, each with its fix as an action or a command [50]."""
    from . import actions, cli  # not at import: actions loads this module while it loads
    ctx = cli.doctor_context(Path(hermes_home), _lock() if lock is None else lock, cli.Effects(), hermes_version)
    results = doctor.run_checks(ctx, (doctor.check_plugins, doctor.check_ponytail))
    return [actions.structured(vars(r), Path(hermes_home)) for r in results if r.part == "ponytail"]


def platforms(hermes_home: Path) -> dict:
    try:
        return {"rows": ponytail_board.platforms(Path(hermes_home)), "problem": None, "days": 30}
    except ponytail_board.StoreError as error:
        return {"rows": [], "problem": str(error), "days": 30}


def card(hermes_home: Path, hermes_version: str | None) -> dict:
    """GET /ponytail/card."""
    home = Path(hermes_home)
    lock = _lock()
    return {"install": install(home, lock), "level": level(home),
            "levels": [{"id": mode, "meaning": MEANINGS[mode], "injected": injected(home, mode)} for mode in LEVELS],
            "commands": [{"name": name, "args": args, "description": text} for name, args, text in COMMANDS],
            "benchmark": BENCHMARK, "local": local(home), "platforms": platforms(home),
            "findings": findings(home, hermes_version, lock)}
