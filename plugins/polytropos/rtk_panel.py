"""rtk in the dashboard: what it saved and for whom, whether it still rewrites Hermes's commands, and its settings.

rtk keeps its numbers in one SQLite file per machine, for every agent that runs it, unless RTK_DB_PATH names another
file. The ledger gives a profile a file of its own: RTK_DB_PATH in the profile's .env, which the gateway hands to its
terminal when it starts. The numbers come from `rtk gain --daily --format json`; rtk counts its days in UTC. This module
only reads; the actions in actions_rtk_graphify.py change things. docs/dev/rtk-graphify.md has the contract."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import board, filechanges, programs
from .freellmapi_service import mask

PLUGIN = "rtk-rewrite"  # rtk's Hermes plugin
LEDGER_KEY = "RTK_DB_PATH"
TELEMETRY_OFF = "RTK_TELEMETRY_DISABLED"
HISTORY_DAYS = (7, 14, 30, 60, 90, 180, 365)
DEFAULT_HISTORY = 90  # rtk's own, when config.toml does not say
# rtk (1.3.0) reads these tables of config.toml whole or not at all: one of these keys missing and it ignores the whole
# file, the exclusions too, without a word. Its own defaults, as `rtk config --create` writes them.
REQUIRED = {
    "tracking": {"enabled": True, "history_days": DEFAULT_HISTORY},
    "display": {"colors": True, "emoji": True, "max_width": 120},
    "filters": {"ignore_dirs": [".git", "node_modules", "target", "__pycache__", ".venv", "vendor"],
                "ignore_files": ["*.lock", "*.min.js", "*.min.css"]},
    "telemetry": {"enabled": False},  # rtk asks before it sends anything, so off is its default
    "limits": {"grep_max_results": 200, "grep_max_per_file": 25, "status_max_files": 15, "status_max_untracked": 10,
               "passthrough_max_chars": 2000},
}
LIVE_HOURS = 24
LIVE_MIN = 3  # commands rtk would rewrite, with no record on their days, before the panel says rtk stopped
LIVE_SAMPLE = 20  # distinct commands asked of `rtk rewrite`, newest first
PLUGIN_TIMEOUT = 5  # seconds rtk's Hermes plugin waits for `rtk rewrite` (RTK_HERMES_TIMEOUT)
PROJECTS_MAX = 20  # folders counted apart, each one `rtk gain --project`
PROJECTS_BUDGET = 30.0  # seconds GET /rtk/projects spends on them before it leaves the rest out
GAIN_TTL, LIVE_TTL, PROJECTS_TTL = 60.0, 300.0, 300.0
_HOME_VARS = ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "PATH")


def ledger_path(home: Path) -> Path:
    return Path(home) / "plugin-data" / "polytropos" / "rtk-history.db"


def ledger_on(home: Path) -> bool:
    """True when the profile's .env points rtk at this profile's own ledger."""
    try:
        return filechanges.read(Path(home) / ".env", LEDGER_KEY) == str(ledger_path(home))
    except ValueError:
        return False


def config_path(env=None) -> Path:
    """rtk's config.toml, where rtk reads it: one per user and machine, for every profile and agent."""
    env = os.environ if env is None else env
    if sys.platform == "win32":
        base = env.get("APPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "rtk" / "config.toml"
    if sys.platform == "darwin":  # rtk reads no XDG_CONFIG_HOME there
        return Path.home() / "Library" / "Application Support" / "rtk" / "config.toml"
    xdg = env.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config") / "rtk" / "config.toml"


def read_config(path: Path) -> tuple[dict, str | None]:
    """The parsed config.toml and, when rtk ignores it, why: rtk reads the whole file or none of it, and a table of
    REQUIRED without one of its keys makes it use every default, its exclusions too, without a word."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, None
    except (OSError, UnicodeDecodeError) as error:
        return {}, f"rtk's config.toml could not be read ({type(error).__name__})"
    except tomllib.TOMLDecodeError:
        return {}, "rtk's config.toml is not valid TOML, so rtk uses its defaults for everything"
    for table, keys in REQUIRED.items():
        have = data.get(table)
        if table in data and not isinstance(have, dict):
            return data, (f"rtk's config.toml sets {table} to a value that is not a table, so rtk ignores the whole "
                          "file and uses its defaults, without your exclusions")
        missing = [key for key in keys if isinstance(have, dict) and key not in have]
        if missing:
            names = ", ".join(missing[:-1]) + " and " + missing[-1] if len(missing) > 1 else missing[0]
            return data, (f"rtk's config.toml has a [{table}] table without {names}, so rtk ignores the whole file and "
                          "uses its defaults, without your exclusions")
    return data, None


def missing_defaults(data: dict) -> dict:
    """The keys ("table.key"), with rtk's default values, that complete the incomplete tables of REQUIRED."""
    return {f"{table}.{key}": value for table, keys in REQUIRED.items() if isinstance(data.get(table), dict)
            for key, value in keys.items() if key not in data[table]}


def settings(data: dict) -> dict:
    """What config.toml sets, with rtk's defaults where it says nothing. `consent`: whether the user agreed to rtk's
    telemetry; rtk sends nothing without it, even when `telemetry` (its enabled) is on."""
    tracking = data.get("tracking") if isinstance(data.get("tracking"), dict) else {}
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    telemetry = data.get("telemetry") if isinstance(data.get("telemetry"), dict) else {}
    days = tracking.get("history_days")
    exclude = hooks.get("exclude_commands")
    return {
        "tracking": tracking.get("enabled") is not False,
        "history_days": days if isinstance(days, int) and not isinstance(days, bool) and days > 0 else DEFAULT_HISTORY,
        "exclude": [c for c in exclude if isinstance(c, str)] if isinstance(exclude, list) else [],
        "telemetry": telemetry.get("enabled") is True,
        "consent": telemetry.get("consent_given") is True,
    }


def telemetry_env_off(home: Path) -> bool:
    """Whether RTK_TELEMETRY_DISABLED=1 stops rtk's telemetry for the agent: in this process's environment, which the
    gateway shares when it serves the dashboard, or in the profile's .env, which the gateway loads."""
    if os.environ.get(TELEMETRY_OFF, "") == "1":
        return True
    try:
        return filechanges.read(Path(home) / ".env", TELEMETRY_OFF) == "1"
    except ValueError:
        return False


def profile_name(home: Path) -> str:
    """The name `hermes -p` takes for this profile: the folder's name under profiles/, else default."""
    home = Path(home)
    return home.name if home.parent.name == "profiles" else "default"


def find_rtk() -> str | None:
    """rtk as Hermes's plugin finds it, on PATH, else where Polytropos installs it."""
    found = shutil.which("rtk")
    if found:
        return found
    exe = Path.home() / ".local" / "bin" / ("rtk.exe" if sys.platform == "win32" else "rtk")
    return str(exe) if exe.is_file() else None


def _env(home: Path, ledger: bool) -> dict[str, str]:
    env = programs.child_env()
    for name in _HOME_VARS:  # rtk finds its config and its database through these
        if name in os.environ:
            env.setdefault(name, os.environ[name])
    env.pop(LEDGER_KEY, None)
    if ledger:
        env[LEDGER_KEY] = str(ledger_path(home))
    env["RTK_TELEMETRY_DISABLED"] = "1"  # the dashboard's own reads send nothing anywhere
    return env


def _run(argv: list[str], env: dict, timeout: float, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(argv, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, stdin=subprocess.DEVNULL, cwd=None if cwd is None else str(cwd),
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def gain(home: Path, ledger: bool, exe: str | None = None, project: Path | None = None) -> dict:
    """`rtk gain --daily --format json` for the machine's file or the profile's ledger: {"summary", "daily"}, or
    {"error"} when rtk gave no answer. With `project`, the commands that ran in that folder or below it only."""
    exe = exe or find_rtk()
    if not exe:
        return {"error": "rtk is not installed"}
    if ledger and not ledger_path(home).is_file():
        return {"summary": {}, "daily": []}  # nothing recorded there yet; reading would only create the file
    try:
        out = _run([exe, "gain", *(["--project"] if project else []), "--daily", "--format", "json"],
                   _env(home, ledger), 15, cwd=project)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"error": f"rtk gain gave no answer ({type(error).__name__})"}
    if out.returncode != 0:
        return {"error": f"rtk gain ended with exit code {out.returncode}"}
    try:
        data = json.loads(out.stdout)
    except ValueError:
        return {"error": "rtk gain printed no JSON"}
    return data if isinstance(data, dict) else {"error": "rtk gain printed no JSON object"}


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def per_day(daily) -> dict[str, dict]:
    """rtk's daily rows by UTC date, with the counts the panel uses."""
    out = {}
    for row in daily if isinstance(daily, list) else []:
        d = _day(row.get("date")) if isinstance(row, dict) else None
        if d:
            out[d.isoformat()] = {"commands": _count(row.get("commands")), "saved": _count(row.get("saved_tokens")),
                                  "input": _count(row.get("input_tokens")), "ms": _count(row.get("total_time_ms"))}
    return out


def period(daily, days: int, today: date) -> dict:
    """The last `days` UTC days up to today: saved tokens, commands, the time those commands ran (rtk's
    total_time_ms) and a row per day, oldest first."""
    rows, first = per_day(daily), today - timedelta(days=days - 1)
    series = []
    for i in range(days):
        d = (first + timedelta(days=i)).isoformat()
        row = rows.get(d, {})
        series.append({"day": d, "saved": row.get("saved", 0), "commands": row.get("commands", 0)})
    saved = sum(r["saved"] for r in series)
    given = sum(rows.get(r["day"], {}).get("input", 0) for r in series)
    return {"days": days, "since": first.isoformat(), "until": today.isoformat(), "saved": saved,
            "commands": sum(r["commands"] for r in series), "input": given,
            "time_ms": sum(rows.get(r["day"], {}).get("ms", 0) for r in series),
            "pct": round(100 * saved / given, 1) if given else None, "series": series}


def hermes_commands(home: Path, since: float) -> list[tuple[float, str]] | None:
    """The terminal commands this profile's agent asked for since `since` (epoch seconds), newest first, from Hermes's
    state.db opened read-only. None when there is no state.db to read."""
    db = Path(home) / "state.db"
    if not db.is_file():
        return None
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return None
    try:
        rows = conn.execute("SELECT timestamp, tool_calls FROM messages WHERE role = 'assistant' AND tool_calls IS NOT "
                            "NULL AND timestamp >= ? ORDER BY timestamp DESC LIMIT 500", (since,)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return [(float(ts), cmd) for ts, calls in rows if isinstance(ts, (int, float)) for cmd in terminal_commands(calls)]


def terminal_commands(calls) -> list[str]:
    """The commands of the terminal tool calls in a message's tool_calls (OpenAI's shape, arguments as JSON text)."""
    try:
        data = json.loads(calls) if isinstance(calls, str) else calls
    except ValueError:
        return []
    found = []
    for call in data if isinstance(data, list) else []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") if isinstance(call.get("function"), dict) else call
        if fn.get("name") != "terminal":
            continue
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                continue
        command = args.get("command") if isinstance(args, dict) else None
        if isinstance(command, str) and command.strip():
            found.append(command.strip())
    return found


def would_rewrite(exe: str, command: str, env: dict) -> bool | None:
    """Whether rtk rewrites the command, as its Hermes plugin asks it: exit 0 or 3 with another command; None when rtk
    gave no answer."""
    try:
        out = _run([exe, "rewrite", command], env, 3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode in (0, 3):
        new = out.stdout.strip()
        return bool(new) and new != command
    return False if out.returncode in (1, 2) else None


def liveness(home: Path, exe: str | None, recorded: dict[str, dict], tracking: bool, ledger: bool, now: float) -> dict:
    """Whether rtk still rewrites the agent's commands: the commands this profile's agent ran in the last 24 hours that
    rtk would rewrite, against what rtk recorded on those UTC days. Without the ledger, other agents' records count
    too, so a stop can hide behind them, but never shows where there is none."""
    if not exe:
        return {"state": "unknown", "text": "rtk is not installed, so nothing rewrites the agent's commands."}
    if not tracking:
        return {"state": "unknown", "text": "rtk's tracking is off in its config.toml, so it records nothing to check against."}
    commands = hermes_commands(home, now - LIVE_HOURS * 3600)
    if commands is None:
        return {"state": "unknown", "text": "This profile has no session database to check yet."}
    commands = [(t, c) for t, c in commands if not c.startswith("rtk ")]  # typed as rtk commands: no rewrite needed
    if not commands:
        return {"state": "idle", "text": "The agent ran no terminal commands in the last 24 hours.", "rewritable": 0}
    env, verdict = _env(home, ledger), {}
    for _, command in commands:
        # never put a secret on a command line, where ps shows it: such a command counts as not rewritable
        if command not in verdict and len(verdict) < LIVE_SAMPLE and mask(command) == command:
            verdict[command] = would_rewrite(exe, command, env)
    days = Counter(datetime.fromtimestamp(t, timezone.utc).date().isoformat() for t, c in commands if verdict.get(c))
    rewritable = sum(days.values())
    if not rewritable:
        return {"state": "idle", "rewritable": 0,
                "text": f"The agent ran {len(commands)} terminal command{'s' if len(commands) != 1 else ''} in the last "
                        "24 hours, none of them one that rtk rewrites."}
    seen = sum(recorded.get(d, {}).get("commands", 0) for d in days)
    if seen:
        return {"state": "ok", "rewritable": rewritable, "recorded": seen,
                "text": f"rtk recorded {seen} command{'s' if seen != 1 else ''} on the days the agent ran "
                        f"{rewritable} that it rewrites." + ("" if ledger else " Without the ledger they may be "
                                                             "another agent's, so this is no proof for Hermes.")}
    if rewritable < LIVE_MIN:
        return {"state": "unknown", "rewritable": rewritable, "recorded": 0,
                "text": f"The agent ran {rewritable} command{'s' if rewritable != 1 else ''} that rtk rewrites and rtk "
                        "recorded none; too few to tell."}
    return {"state": "stopped", "rewritable": rewritable, "recorded": 0, "cause": stop_cause(),
            "text": f"The agent ran {rewritable} commands in the last 24 hours that rtk rewrites, and rtk recorded "
                    f"none on those days: its Hermes plugin is not rewriting them. {stop_cause()}"}


def stop_cause() -> str:
    """The likely reason rtk's Hermes plugin rewrites nothing: it registers nothing when rtk is not on the gateway's
    PATH, and passes a command through when `rtk rewrite` takes longer than it waits."""
    if not shutil.which("rtk"):
        return ("Likely cause: rtk is not on PATH here, and the plugin registers only when it finds rtk on the "
                "gateway's PATH. The doctor has the command that adds it; restart the gateway afterwards.")
    return ("Likely cause: the gateway has not restarted since the plugin was turned on, or `rtk rewrite` took longer "
            f"than the {PLUGIN_TIMEOUT} seconds the plugin waits (RTK_HERMES_TIMEOUT), so it ran the commands as they "
            "were. Restart the gateway.")


def _plugin(home: Path) -> dict:
    cfg = board.config(home)
    plugins = cfg.get("plugins") if isinstance(cfg, dict) and isinstance(cfg.get("plugins"), dict) else {}
    listed = lambda key: isinstance(plugins.get(key), list) and PLUGIN in plugins[key]  # noqa: E731
    return {"name": PLUGIN, "installed": (Path(home) / "plugins" / PLUGIN).is_dir(),
            "enabled": listed("enabled") and not listed("disabled")}


def _numbers(home: Path, ledger: bool, exe: str | None) -> tuple[dict, dict[str, dict]]:
    """rtk's answer for the profile's scope, and the commands it recorded per UTC day. With the ledger on, the machine's
    file counts too: until the gateway restarts, the agent's commands still go there."""
    numbers = board.cached(("rtk-gain", str(home), ledger), lambda: gain(home, ledger, exe), ttl=GAIN_TTL)
    recorded = per_day(numbers.get("daily"))
    if ledger:
        machine = board.cached(("rtk-gain", str(home), False), lambda: gain(home, False, exe), ttl=GAIN_TTL)
        for d, row in per_day(machine.get("daily")).items():
            recorded.setdefault(d, {"commands": 0})["commands"] += row["commands"]
    return numbers, recorded


def live_status(home: Path, exe: str | None = None, now: float | None = None) -> dict:
    """Whether rtk still rewrites the agent's commands (liveness), with the numbers and the cache that GET /rtk uses:
    for the doctor, which calls it only once it found the plugin enabled."""
    home, now = Path(home), time.time() if now is None else now
    exe = exe or find_rtk()
    ledger, tracking = ledger_on(home), settings(read_config(config_path())[0])["tracking"]
    _, recorded = _numbers(home, ledger, exe)
    return board.cached(("rtk-live", str(home), ledger), lambda: liveness(home, exe, recorded, tracking, ledger, now),
                        ttl=LIVE_TTL)


def panel(home: Path, days: int = 30, now: float | None = None) -> dict:
    """GET /rtk: the numbers for the last `days` UTC days and in all, their scope, whether rtk still works for this
    profile, and its settings."""
    home, now = Path(home), time.time() if now is None else now
    exe, path = find_rtk(), config_path()
    data, problem = read_config(path)
    conf, ledger = settings(data), ledger_on(home)
    numbers, _ = _numbers(home, ledger, exe)
    plugin = _plugin(home)
    live = ({"state": "off", "text": "rtk's Hermes plugin is not enabled in this profile, so it rewrites nothing here."}
            if exe and not (plugin["installed"] and plugin["enabled"]) else live_status(home, exe, now))
    summary = numbers.get("summary") if isinstance(numbers.get("summary"), dict) else {}
    today = datetime.fromtimestamp(now, timezone.utc).date()
    env_off = telemetry_env_off(home)
    avg_ms = summary.get("avg_time_ms")
    return {
        "installed": bool(exe),
        "profile": profile_name(home),
        "scope": "profile" if ledger else "machine",
        "ledger": {"on": ledger, "path": str(ledger_path(home)), "started": ledger_path(home).is_file()},
        "plugin": plugin,
        "error": numbers.get("error"),
        "total": {"saved": _count(summary.get("total_saved")), "commands": _count(summary.get("total_commands")),
                  "input": _count(summary.get("total_input")), "time_ms": _count(summary.get("total_time_ms")),
                  "avg_ms": avg_ms if isinstance(avg_ms, (int, float)) and not isinstance(avg_ms, bool) else None,
                  "pct": summary.get("avg_savings_pct") if isinstance(summary.get("avg_savings_pct"), (int, float)) else None},
        "period": period(numbers.get("daily"), days, today),
        "live": live,
        "settings": dict(conf, path=str(path), problem=problem, repair=sorted(missing_defaults(data)),
                         history_choices=list(HISTORY_DAYS), telemetry_env_off=env_off,
                         telemetry_sending=conf["telemetry"] and conf["consent"] and not env_off),
    }


def projects(home: Path, days: int = 30, now: float | None = None) -> dict:
    """GET /rtk/projects: what rtk saved per folder that Hermes knows (graphify_panel.known_folders, at most
    PROJECTS_MAX), in the profile's scope, the most first. rtk counts a command for the folder it ran in and every folder
    above it, so a folder's numbers hold those of the folders below it."""
    from . import graphify_panel  # only here: graphify_panel is about graphs
    home, now = Path(home), time.time() if now is None else now
    exe, ledger = find_rtk(), ledger_on(home)
    result = {"days": days, "scope": "profile" if ledger else "machine", "projects": [], "error": None,
              "more": 0}
    if not exe:
        return dict(result, error="rtk is not installed")
    folders = [folder for folder, _ in graphify_panel.known_folders(home)]
    result["more"] = max(0, len(folders) - PROJECTS_MAX)
    today = datetime.fromtimestamp(now, timezone.utc).date()

    def count(folder: Path) -> dict | None:
        numbers = board.cached(("rtk-gain-project", str(home), ledger, str(folder)),
                               lambda: gain(home, ledger, exe, project=folder), ttl=PROJECTS_TTL)
        if numbers.get("error"):
            return {"root": str(folder), "error": numbers["error"]}
        p = period(numbers.get("daily"), days, today)
        if not p["commands"]:
            return None
        return {"root": str(folder), "name": folder.name or str(folder), "saved": p["saved"], "commands": p["commands"],
                "pct": p["pct"], "time_ms": p["time_ms"]}

    started, found = time.monotonic(), []
    for folder in folders[:PROJECTS_MAX]:
        if time.monotonic() - started > PROJECTS_BUDGET:  # a slow rtk: the folders left count as not counted
            result["more"] += 1
            continue
        row = count(folder)
        if row:
            found.append(row)
    failed = [row for row in found if row.get("error")]
    if failed and len(failed) == len(found):
        result["error"] = failed[0]["error"]
    result["projects"] = sorted((row for row in found if not row.get("error")), key=lambda row: -row["saved"])
    return result


def forget(home: Path) -> None:
    """Drop the cached numbers after a change, so the panel shows it at once."""
    board.forget(*[(kind, str(home), ledger) for kind in ("rtk-gain", "rtk-live") for ledger in (True, False)])
