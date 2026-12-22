"""What the dashboard's Parts and Doctor views show beyond GET /parts (docs/dev/parts.md): whether the gateway still runs
older router code [30], stack-canary's verdicts [34], whatsapp-human-pace's settings and waiting chats [41], what the
optional programs need and change [42], the newest releases with their notes [140], and the doctor's last run with each
fix as an action or a command [50] [10]. File reads only: no network, and no process beyond the program versions that
parts.py keeps for a while."""

import json
import os
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

from . import actions, actions_parts, board, doctor, parts, releases
from ._shared import canary, paths
from .settings import shown_url
from .state import load_state

GATEWAY_RESTART = "hermes gateway restart"
PACE = "whatsapp-human-pace"
PACE_MAX_S = 24 * 3600
PACE_NOTE = "Replies in this chat come from an assistant."  # the plugin's own default
PACE_KEYS = ("pacing", "humanize", "min_seconds", "max_seconds")
_TRUE = {"1", "true", "yes", "on"}

# What installing an optional program changes beyond the program itself [42], from programs.py and cli.py.
PROGRAM_NOTES = {
    "graphify": "Install copies graphify's skill into this profile, so the agent knows how to use it.",
    "ast-grep": "Install adds Hermes's ast-grep skill to this profile.",
    "qmd": ("qmd runs three local models through node-llama-cpp. It downloads them on first use and keeps them loaded "
            "while it runs; the query expansion model alone is about 1.1 GB. The memory guard does not count them. The "
            "notes search Polytropos sets up uses keywords only, so no qmd model runs for it. Install also adds "
            "Hermes's qmd skill to this profile."),
    "opencode": ("FreeLLMAPI's setup-opencode added the freellmapi provider to OpenCode's config, made a FreeLLMAPI "
                 "model OpenCode's default, and gave OpenCode its own copy of FreeLLMAPI's key. Install also adds "
                 "Hermes's opencode skill to this profile."),
    "context7": ("Install adds the MCP server context7 to this profile's config.yaml. It answers without an API key, "
                 "with lower rate limits."),
}


def _json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")  # whole or not at all
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _router_cfg(home: Path):
    """The router's settings, or None without the router or with settings it cannot read (the doctor says why)."""
    try:
        return board.router_config(home)
    except Exception:
        return None


def hermes_version() -> str | None:
    """The release of the Hermes that runs this process, read as the doctor reads `hermes --version`
    (cli._hermes_version): a git install past its tag says 0.23.3+5.gabc1234, which is release 0.23.3."""
    try:
        from hermes_cli.version_info import get_version_info
        text = str(get_version_info().derived_version)
    except Exception:
        try:
            import hermes_cli
            text = str(hermes_cli.__version__)
        except Exception:
            return None
        if text == "0.0.0":  # a source checkout
            return None
    found = re.search(r"\d+\.\d+\.\d+", text)
    return found.group(0) if found else None


# --- [30] the gateway

def gateway(home: Path) -> dict:
    stale = doctor.stale_router(home)
    return {"stale": {"running": stale[0], "installed": stale[1]} if stale else None, "command": GATEWAY_RESTART}


# --- [140] the newest releases, from the last updates.check

def notes_url(name: str, version: str | None, lock: dict) -> str | None:
    """Where a release's notes are: GitHub's release page, else the package's page on npm or PyPI."""
    if not version or name not in releases.COMPONENTS:
        return None
    section, repo, _ = releases.COMPONENTS[name]
    v = quote(version, safe="")
    if repo:
        return f"https://github.com/{repo}/releases/tag/{v}"
    if name == "freellmapi-cli":
        return f"https://www.npmjs.com/package/freellmapi/v/{v}"
    try:
        package = releases.section(lock, name)["package"]
    except (KeyError, TypeError):
        return None
    if section.startswith("optional."):  # npm packages
        return f"https://www.npmjs.com/package/{package}/v/{v}"
    return f"https://pypi.org/project/{package}/{v}/"


def updates(lock: dict) -> dict | None:
    found = parts.updates()
    if not found:
        return None
    latest, current = found.get("polytropos"), board.plugin_version(Path(__file__).parent)
    rows = [{"name": name, "pinned": d.get("pinned"), "latest": d.get("latest"), "newer": bool(d.get("newer")),
             "notes_url": notes_url(name, d.get("latest"), lock)}
            for name, d in sorted((found.get("parts") or {}).items()) if isinstance(d, dict)]
    return {"checked": found.get("checked"), "errors": [str(e) for e in found.get("errors") or []], "parts": rows,
            "polytropos": {"latest": latest, "current": current,
                           "newer": bool(latest and current and releases.newer(latest, current)),
                           "notes_url": f"https://github.com/{releases.OWN_REPO}/releases/tag/{quote(latest, safe='')}"
                           if latest else None}}


# --- [34] stack-canary

def _matrix_cells() -> list[dict]:
    data = _json(paths.cache_dir() / "canary-matrix.json")
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("cells"), list):
        return []
    return [c for c in data["cells"] if isinstance(c, dict)]


def canary_view(home: Path, lock: dict) -> dict:
    """The verdicts behind the router's tool-turn choices: stack-canary's own runs on the cloud models in the routes,
    and the published matrix for the local Ollama models, check by check at the installed Ollama."""
    versions = parts.program_versions(lock) if lock else {}
    matrix_path = paths.cache_dir() / "canary-matrix.json"
    cells, local = _matrix_cells(), canary.load_local_results()
    ollama = versions.get("ollama")
    cfg = _router_cfg(home)
    cloud, models, seen = [], [], set()
    for slots in (cfg.routes.values() if cfg else ()):
        for s in slots:
            key, up = f"{s.upstream}/{s.model}", cfg.upstreams.get(s.upstream)
            if key in seen or up is None:
                continue
            seen.add(key)
            if not up.local:
                cloud.append({"model": key, "verdict": local.get(key)})
            elif up.runtime == "ollama":
                found = {c.get("check"): c.get("status") for c in cells
                         if c.get("ollama") == ollama and c.get("model") == s.model}
                checks = [{"check": c, "status": found.get(c)} for c in canary.TOOL_CHECKS]
                statuses = [c["status"] for c in checks]
                verdict = "fail" if "fail" in statuses else "pass" if all(x == "pass" for x in statuses) else "unknown"
                passing = canary.Matrix(canary.Cell(c.get("ollama"), c.get("model"), c.get("check"), c.get("status"))
                                        for c in cells).passing_versions(s.model) if verdict != "pass" else []
                models.append({"model": key, "verdict": verdict if ollama else "unknown", "checks": checks,
                               "passing": passing[:3]})
    others = sorted(k for k in local if k not in seen)  # tested earlier, in no route of this profile now
    return {"installed": versions.get("stack-canary") is not None, "commit": versions.get("stack-canary") or None,
            "ollama": ollama, "tested": _mtime(canary.local_results_path()), "cloud": cloud, "local": models,
            "elsewhere": [{"model": k, "verdict": local[k]} for k in others],
            "matrix": {"fetched": _mtime(matrix_path), "cells": len(cells),
                       "failed": _mtime(matrix_path.with_name(matrix_path.name + ".failed"))},
            "checks": list(canary.TOOL_CHECKS)}


# --- [41] whatsapp-human-pace

def _pace_env(home: Path) -> dict[str, str]:
    """HUMAN_PACE_* from the profile's .env, where the plugin's docs put them. Every other line is skipped unread."""
    try:
        text = (home / ".env").read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        key, sep, value = line.strip().removeprefix("export ").partition("=")
        if sep and key.strip().startswith("HUMAN_PACE_"):
            out[key.strip()] = value.strip().strip("'\"")
    return out


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def pace(home: Path, cfg: dict) -> dict | None:
    """The plugin's state as it reads it itself: settings.json (which /pace writes) wins over the .env defaults. Of the
    held chats only counts: pending.json holds the people's messages."""
    if board._plugin_folder(home, PACE) is None:
        return None
    folder = home / "plugins" / PACE
    saved = _json(folder / "settings.json")
    saved = saved if isinstance(saved, dict) else {}
    env = _pace_env(home)

    def seconds(key: str, name: str, default: float) -> tuple[float, str]:
        if _number(saved.get(key)):
            return float(saved[key]), "settings"
        try:
            return float(env[name]), ".env"
        except (KeyError, ValueError):
            return default, "default"
    lo, lo_from = seconds("min_seconds", "HUMAN_PACE_MIN_SECONDS", 300.0)
    hi, hi_from = seconds("max_seconds", "HUMAN_PACE_MAX_SECONDS", 600.0)
    lo, hi = max(0.0, min(lo, hi)), max(0.0, lo, hi)  # as the plugin's _bounds
    if "enabled" in saved:
        on, on_from = bool(saved["enabled"]), "settings"
    elif "HUMAN_PACE_DISABLED" in env:
        on, on_from = env["HUMAN_PACE_DISABLED"].lower() not in _TRUE, ".env"
    else:
        on, on_from = True, "default"
    entry = board.dig(cfg, f"plugins.entries.{PACE}")
    entry = entry if isinstance(entry, dict) else {}
    disclosure = entry.get("disclosure", True) is not False
    held = _json(folder / "pending.json")
    chats = [v for v in held.values() if isinstance(v, dict)] if isinstance(held, dict) else []
    dues = [v["due"] for v in chats if _number(v.get("due"))]
    return {"pacing": on, "pacing_from": on_from, "min_seconds": lo, "max_seconds": hi,
            "delay_from": next((f for f in ("settings", ".env") if f in (lo_from, hi_from)), "default"),
            "humanize": saved.get("humanize", True) is not False, "disclosure": disclosure,
            "disclosure_text": str(entry.get("disclosure_text") or PACE_NOTE) if disclosure else None,
            "waiting": {"chats": len(chats),
                        "messages": sum(len(v["texts"]) for v in chats if isinstance(v.get("texts"), list)),
                        "next_due": min(dues) if dues else None}}


def save_pace(home: Path, body) -> dict:
    """Write the plugin's settings.json as /pace does; the gateway reads it at each message. LookupError without the
    plugin, ValueError for a body it does not take."""
    if board._plugin_folder(home, PACE) is None:
        raise LookupError("whatsapp-human-pace is not installed in this profile")
    if not isinstance(body, dict) or not body or set(body) - set(PACE_KEYS):
        raise ValueError("Send an object with one or more of: " + ", ".join(PACE_KEYS))
    for key in ("pacing", "humanize"):
        if key in body and not isinstance(body[key], bool):
            raise ValueError(f"{key} must be true or false")
    if ("min_seconds" in body) != ("max_seconds" in body):
        raise ValueError("Send min_seconds and max_seconds together")
    if "min_seconds" in body:
        lo, hi = body["min_seconds"], body["max_seconds"]
        if not all(_number(v) and 0 <= v <= PACE_MAX_S for v in (lo, hi)):  # NaN and infinity fail here too
            raise ValueError(f"A delay is a number of seconds from 0 to {PACE_MAX_S}")
        if lo > hi:
            raise ValueError("The shortest delay is longer than the longest")
    path = home / "plugins" / PACE / "settings.json"
    saved = _json(path)
    saved = saved if isinstance(saved, dict) else {}
    if "pacing" in body:
        saved["enabled"] = body["pacing"]
    if "humanize" in body:
        saved["humanize"] = body["humanize"]
    if "min_seconds" in body:
        saved.update(min_seconds=round(float(body["min_seconds"]), 1), max_seconds=round(float(body["max_seconds"]), 1))
    _write_json(path, saved)
    return pace(home, board.config(home))


# --- [42] the optional programs

def _program_of(ran) -> str | None:
    """The program an integration that install recorded belongs to, by the command that added it (cli._added_by)."""
    if not isinstance(ran, list) or not all(isinstance(w, str) for w in ran):
        return None
    if ran[:3] == ["hermes", "skills", "install"] and len(ran) > 3:
        return ran[3].rsplit("/", 1)[-1]
    if ran[-1:] == ["setup-opencode"]:
        return "opencode"
    if ran[:2] == ["graphify", "install"]:
        return "graphify"
    if ran[1:] == ["init", "--agent", "hermes"]:
        return "rtk"
    return None


def _shown(path: str, home: Path) -> str:
    try:
        return Path(path).relative_to(home).as_posix()
    except ValueError:
        return path


def env_command(name: str, value: str, command: str, platform: str = sys.platform) -> str:
    """`command` with an environment variable set, quoted for the shell it is pasted into: PowerShell on Windows, where
    single quotes keep $ and & as they are, and a POSIX shell elsewhere."""
    if platform == "win32":
        return f"$env:{name}='" + value.replace("'", "''") + f"'; {command}"
    return f"{name}={shlex.quote(value)} {command}"


def programs_view(home: Path, cfg: dict) -> dict:
    record = load_state().profiles.get(str(home)) or {}
    added: dict[str, list[str]] = {}
    for item in record.get("integrations") or []:
        if isinstance(item, dict) and (name := _program_of(item.get("ran"))) and item.get("added"):
            added.setdefault(name, []).append(_shown(str(item["added"]), home))
    out = {name: {"note": note, "added": added.get(name, [])} for name, note in PROGRAM_NOTES.items()}
    entry = board.dig(cfg, "mcp_servers.context7")
    if isinstance(entry, dict):
        env = entry.get("env") if isinstance(entry.get("env"), dict) else {}
        args = [str(a) for a in entry.get("args")] if isinstance(entry.get("args"), list) else []
        # whether a key is set, never the key
        out["context7"].update(mcp_entry=True, key=bool(env.get("CONTEXT7_API_KEY")) or any(
            a == "--api-key" or a.startswith("--api-key=") for a in args))
        if any(isinstance(c, dict) and c.get("key") == "mcp_servers.context7" for c in record.get("config_changes") or []):
            out["context7"]["added"].append("config.yaml: mcp_servers.context7")
    else:
        out["context7"].update(mcp_entry=False, key=None)
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "qmd" / "models"
    try:
        size = sum(f.stat().st_size for f in cache.rglob("*") if f.is_file()) if cache.is_dir() else None
    except OSError:
        size = None
    out["qmd"].update(models_dir=str(cache), models_bytes=size)
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    root = board.freellmapi_url(_router_cfg(home))
    cli_version = (parts._lock().get("freellmapi") or {}).get("cli_version") or "latest"
    setup = f"npx -y freellmapi@{cli_version} setup-opencode"
    hidden = shown_url(root) != root  # a user, password or query in the address can hold a key: never to the browser
    out["opencode"].update(
        auth_file=str(data_home / "opencode" / "auth.json"),
        setup_command=None if hidden else env_command("FREELLMAPI_URL", root, setup),
        setup_note=(f"Run {setup} with FREELLMAPI_URL set to the base_url of the router's freellmapi upstream in "
                    "config.yaml. This page does not show that address, because it holds a user name, password or "
                    "query.") if hidden else None)
    return out


# --- the doctor [50] [10]

def checks_for(part: str, results: list) -> tuple:
    """The doctor's checks that report on a part: those whose results in the last run name it, and those that name it
    by default (doctor.PARTS). A check reports on every part it covers, so it runs whole."""
    names = {str(r.get("id") or "").split(".")[0] for r in results
             if isinstance(r, dict) and (r.get("part") or "polytropos") == part}
    names |= {doctor.check_name(c) for c in doctor.CHECKS if doctor.PARTS.get(doctor.check_name(c), "polytropos") == part}
    return tuple(c for c in doctor.CHECKS if doctor.check_name(c) in names)


def doctor_report(home: Path, last: dict | None) -> dict | None:
    """The last run as the dashboard shows it: each fix as an action or a command, when each part was checked again,
    and the parts that can be checked again on their own."""
    if not isinstance(last, dict) or not isinstance(last.get("results"), list):
        return None
    results = [r for r in last["results"] if isinstance(r, dict)]
    report = actions.report(home, results, last.get("time"))
    again = last.get("rechecked") if isinstance(last.get("rechecked"), dict) else {}
    report["rechecked"] = {str(k): v for k, v in again.items() if _number(v)}
    report["rerun"] = sorted({r["part"] for r in report["results"] if checks_for(r["part"], results)})
    return report


def toggles(home: Path) -> dict:
    """The parts with a switch on their card: part -> the plugin that switches it, for the plugins this profile has
    (rtk counts as installed with its program alone, so its plugin may be missing)."""
    return {part: name for part, name in actions_parts.TOGGLES.items() if actions_parts.present(home, name)}


def _part(make, *args):
    """One section of the view; a section that breaks says so in place, and the others still show."""
    try:
        return make(*args)
    except Exception as error:
        return {"error": f"Polytropos could not read this: {type(error).__name__}"}


def view(home: Path) -> dict:
    lock, cfg = parts._lock(), board.config(home)
    return {"gateway": _part(gateway, home), "updates": _part(updates, lock),
            "canary": _part(canary_view, home, lock), "pace": _part(pace, home, cfg),
            "programs": _part(programs_view, home, cfg), "toggles": _part(toggles, home),
            "hermes": hermes_version(), "time": time.time()}
