"""Achievements and levels of a profile (docs/dev/achievements.md).

Badges in Hermes's five tiers, Copper to Olympian, and levels with XP, computed only from what was recorded for this
profile: the router's daily tally (docs/dev/tally.md) and trace lines, rtk's own ledger, and the graphify graphs of
the profile's projects. Hermes's Achievements page sees the model `auto` while the router answers [114], so the four
model badges it cannot unlock are counted here from what really answered. What the data cannot prove is not counted:
a badge whose source is missing says so.

The unlocks, with their time, stay in <profile>/plugin-data/polytropos/achievements.json, with what this module has
counted so far: a tally day goes into the carry once it is final, a trace line counts once it is read, and every count
keeps the highest value it showed. So a badge, a level and the counts behind them never go back, also when the tally
or the traces lose days, as on a new machine after `hermes backup`. Nothing runs in the background: GET /achievements
looks when the dashboard or the Desktop asks."""

import contextlib
import datetime as _dt
import importlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import board, filechanges, programs
from ._shared import tallyfile
from .state import _hold

VERSION = 1
FILE = "achievements.json"
TIERS = ("Copper", "Silver", "Gold", "Diamond", "Olympian")  # Hermes's names and order (plugins/hermes-achievements)
FINAL_AFTER_DAYS = 2  # a tally day this old gets no more requests, so it goes into the carry: a lost tally loses less
ACTIVE_DAYS = 84  # active days and the streak over 12 weeks, as ponytail's board counts them
SESSIONS_KEPT = 5000  # chats remembered for Open Weights Pilgrim, far past its Olympian 100
RECENT = 10
NEWS = 10
LOCK_WAIT_S = 2.0
RTK_TTL_S = 600.0
GRAPHS_TTL_S = 600.0  # the graph scan runs git in every project
FUTURE_S = 86400.0  # a trace line from further ahead than this has a broken clock
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_PROJECT = re.compile(r"[0-9a-f]{12}")  # a project id of the graphify panel
_lock = threading.Lock()


@dataclass(frozen=True)
class Badge:
    id: str
    name: str
    category: str
    icon: str
    description: str
    counts: str  # what is counted, after "Counts ": "requests a model on this machine answered"
    unit: tuple[str, str]  # one, many
    tiers: tuple[int, int, int, int, int]
    source: str  # tally, trace, rtk or graphify


_TOKENS = (10_000, 100_000, 1_000_000, 10_000_000, 100_000_000)
CATALOG = (
    # Hermes's own model badges (Model Lore in hermes-achievements, MIT, see THIRD_PARTY_NOTICES), with its ids, names,
    # icons and tier ladders: Hermes sees only `auto` while the router answers, so these count what really answered.
    Badge("open_weights_pilgrim", "Open Weights Pilgrim", "Model Lore", "terminal",
          "Chat with a model that runs on this machine.",
          "chats in which a model on this machine answered", ("chat", "chats"), (1, 3, 10, 30, 100), "tally"),
    Badge("five_model_flight", "Five-Model Flight", "Model Lore", "prism",
          "Get answers from five different models instead of marrying the first one.",
          "different models that answered", ("model", "models"), (5, 10, 20, 40, 80), "tally"),
    Badge("multi_model_mage", "Multi-Model Mage", "Model Lore", "prism",
          "Get answers from a real spread of different models.",
          "different models that answered", ("model", "models"), (10, 20, 40, 80, 160), "tally"),
    Badge("provider_polyglot", "Provider Polyglot", "Model Lore", "swap",
          "Get answers from the models of several providers.",
          "providers whose models answered", ("provider", "providers"), (2, 3, 5, 8, 12), "tally"),
    # Polytropos's own
    Badge("quota_saver", "Quota Saver", "On This Machine", "cpu",
          "Let a model on this machine answer, so the request spends no cloud quota. Copper is the first local turn.",
          "requests a model on this machine answered", ("request", "requests"), (1, 100, 1_000, 10_000, 100_000),
          "tally"),
    Badge("home_grown", "Home-Grown Tokens", "On This Machine", "sprout",
          "Tokens that models on this machine read and wrote.",
          "tokens that models on this machine counted themselves; estimates do not count", ("token", "tokens"),
          _TOKENS, "tally"),
    Badge("unbroken_hearth", "Unbroken Hearth", "On This Machine", "flame",
          "Requests in a row that models on this machine answered, without a cloud answer between them.",
          "the longest run of requests in a row that models on this machine answered", ("request", "requests"),
          (10, 50, 250, 1_000, 5_000), "tally"),
    Badge("home_majority", "Home Majority", "On This Machine", "calendar",
          "Days in a row on which models on this machine answered at least half of the requests.",
          "the longest run of days in a row on which models on this machine answered at least half of the "
          "requests; a day without requests ends a run", ("day", "days"), (2, 7, 30, 90, 365), "tally"),
    Badge("free_lunch", "Free Lunch", "Routing", "cloud",
          "Tokens that FreeLLMAPI's free cloud providers read and wrote.",
          "tokens that FreeLLMAPI's providers counted for the requests they answered; estimates do not count",
          ("token", "tokens"), _TOKENS, "tally"),
    Badge("many_ways", "Many Ways", "Routing", "compass",
          "Ask for local, cloud or a route by its name, instead of auto.",
          "requests for the model local, cloud or a route's name", ("request", "requests"),
          (1, 25, 250, 2_500, 25_000), "tally"),
    Badge("fallback_survivor", "Fallback Survivor", "Routing", "buoy",
          "A model answered after another one failed: the router, or FreeLLMAPI, went on to the next.",
          "requests that another model answered after one failed; a first answer kept because no other model "
          "answered does not count", ("request", "requests"), (1, 25, 250, 2_500, 25_000), "tally"),
    Badge("long_voyage", "Long Voyage", "Routing", "ship",
          "Days on which the router answered requests.",
          "days on which a model answered at least one request through the router", ("day", "days"),
          (1, 7, 30, 100, 365), "tally"),
    Badge("steady_course", "Steady Course", "Routing", "anchor",
          "Days in a row on which the router answered requests.",
          "the longest run of days in a row on which a model answered at least one request through the router; a "
          "day without one ends a run", ("day", "days"), (3, 7, 30, 90, 365), "tally"),
    Badge("privacy_keeper", "Privacy Keeper", "Privacy and Thrift", "shield",
          "Stored memories stayed out of requests to cloud models.",
          "requests to a cloud model that left stored memories out", ("request", "requests"),
          (1, 50, 500, 5_000, 50_000), "tally"),
    Badge("lean_ponytail", "Lean Ponytail", "Privacy and Thrift", "feather",
          "Ponytail's rules stayed out of requests to local models, to keep their prompts short.",
          "requests to a local model that left ponytail's rules out", ("request", "requests"),
          (1, 100, 1_000, 10_000, 100_000), "tally"),
    Badge("output_trimmer", "Output Trimmer", "Privacy and Thrift", "zap",
          "Tokens that rtk kept out of the agent's context by trimming command output.",
          "tokens that rtk's ledger says it saved", ("token", "tokens"), _TOKENS, "rtk"),
    Badge("mapmaker", "Mapmaker", "Privacy and Thrift", "map",
          "Keep a project's graphify graph at its latest commit, so the agent reads the map instead of every file.",
          "projects whose graphify graph Polytropos saw built at the project's latest commit", ("project", "projects"),
          (1, 2, 4, 8, 16), "graphify"),
)
BY_ID = {b.id: b for b in CATALOG}
CATEGORIES = list(dict.fromkeys(b.category for b in CATALOG))

XP_RULES = (  # (tally field, XP for each, in words)
    ("local", 3, "each request a model on this machine answered"),
    ("cloud", 1, "each request a cloud model answered"),
    ("memory.stripped", 1, "each request to a cloud model that left stored memories out"),
)
RANKS = ("Deckhand", "Oarsman", "Lookout", "Rigger", "Helmsman", "Boatswain", "Wayfarer", "Pathfinder", "Navigator",
         "Cartographer", "Pilot", "Quartermaster", "First Mate", "Captain", "Commodore", "Admiral", "Argonaut",
         "Hero of Troy", "Odyssean", "Polytropos")


def xp_for(level: int) -> int:
    """The XP at which a level starts: 0 for level 1, then a curve that grows steeper."""
    return round(50 * (level - 1) ** 2.5)


def rank(level: int) -> str:
    return RANKS[min(level, len(RANKS)) - 1]


def level_of(xp: int, at_least: int = 1) -> dict:
    """The level of ``xp``, never below ``at_least``: a level once reached stays."""
    level = max(1, at_least)
    while xp_for(level + 1) <= xp:
        level += 1
    floor, top = xp_for(level), xp_for(level + 1)
    return {"level": level, "rank": rank(level), "xp": xp, "floor": floor, "next": top, "to_next": top - xp,
            "next_rank": rank(level + 1), "pct": max(0, min(99, (xp - floor) * 100 // (top - floor)))}


def path(home: Path) -> Path:
    return home / "plugin-data" / "polytropos" / FILE


# --- reading what the router recorded

def _n(data: Any, *keys: str) -> int:
    """A count at ``keys``, else 0: a hand-edited file cannot break a badge."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data if isinstance(data, int) and not isinstance(data, bool) and data >= 0 else 0


def _counts(day: dict, key: str) -> dict[str, int]:
    value = day.get(key)
    return {k: v for k, v in value.items() if isinstance(k, str) and _n(value, k)} if isinstance(value, dict) else {}


def _model(served_by: str) -> str | None:
    """The model of a `served_by` key, lower case. None when it names none: `auto` is a choice, not a model."""
    model = served_by.partition("/")[2].strip().lower()
    return None if not model or model == "auto" or model.startswith("auto:") else model


def _answered(day: dict) -> int:
    return _n(day, "local") + _n(day, "cloud")


def _home(day: dict) -> bool:
    """Models on this machine answered at least half of the day's requests."""
    return 0 < _answered(day) <= 2 * _n(day, "local")


def _active(day: dict) -> bool:
    return _answered(day) > 0


def _last(day: dict) -> str | None:
    return day.get("last") if isinstance(day.get("last"), str) else None


def _iso(when: float) -> str:
    return _dt.datetime.fromtimestamp(when).astimezone().isoformat(timespec="seconds")


def _ts(iso: str | None) -> float:
    try:
        return _dt.datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return -1.0


def _day(key: Any) -> bool:
    """A tally key that is a real date; a hand-edited or broken one is skipped, never a failed page."""
    if not isinstance(key, str) or not _DATE.fullmatch(key):
        return False
    try:
        _dt.date.fromisoformat(key)
    except ValueError:
        return False
    return True


def _moment(t: Any, now: float) -> bool:
    """A trace line's time that can be one: a finite number, from no further ahead than a day."""
    return isinstance(t, (int, float)) and not isinstance(t, bool) and math.isfinite(t) and 0 <= t <= now + FUTURE_S


def _days(profile: str, state: Path | None) -> dict[str, dict]:
    """The days of this profile's tally, each made whole; {} without one."""
    data = tallyfile.read(tallyfile.path(profile, state))
    if data.get("v") != tallyfile.VERSION or data.get("profile") != profile or not isinstance(data.get("days"), dict):
        return {}
    return {key: tallyfile.merge(tallyfile.new_day(), day) for key, day in data["days"].items()
            if _day(key) and isinstance(day, dict)}


def _saves_traces(home: Path) -> bool:
    """save_traces of this profile's router, read as the router reads it: on unless it is false."""
    return board.dig(board.config(home), "plugins.entries.polytropos-router.save_traces", True) is not False


_SUMS: dict[str, Callable[[dict], int]] = {
    "quota_saver": lambda d: _n(d, "local"),
    "home_grown": lambda d: _n(d, "tokens", "local", "in") + _n(d, "tokens", "local", "out"),
    "many_ways": lambda d: sum(n for m, n in _counts(d, "models").items() if m != "auto"),
    "privacy_keeper": lambda d: _n(d, "memory", "stripped"),
    "lean_ponytail": lambda d: _n(d, "ponytail_stripped"),
    "free_lunch": lambda d: _n(d, "free_tokens"),
    "fallback_survivor": lambda d: _n(d, "rescued"),
    "xp": lambda d: sum(xp * _n(d, *field.split(".")) for field, xp, _ in XP_RULES),
}


def _walk(carry: dict, rows: list[tuple[str, dict]]) -> list[tuple[str | None, dict]]:
    """Each tally count after the carry, then after each day, oldest first, with the day's last request as its time:
    a count that crossed a tier on a day had crossed it by then."""
    day = carry["day"]
    sums = {key: count(day) for key, count in _SUMS.items()}
    sums["long_voyage"] = _n(carry, "days")
    models = {m for m in map(_model, _counts(day, "served_by")) if m}
    providers = {p for p in _counts(day, "providers") if p != "freellmapi"}  # FreeLLMAPI that named no provider
    run = _n(day, "local_streak")

    def now() -> dict:
        return {**sums, "five_model_flight": len(models), "multi_model_mage": len(models),
                "provider_polyglot": len(providers), "unbroken_hearth": run}
    points = [(None, now())]
    for _, day in rows:
        for key, count in _SUMS.items():
            sums[key] += count(day)
        sums["long_voyage"] += _active(day)
        models |= {m for m in map(_model, _counts(day, "served_by")) if m}
        providers |= {p for p in _counts(day, "providers") if p != "freellmapi"}
        run = max(run, _n(day, "local_streak"))
        points.append((_last(day), now()))
    return points


def _runs(days: dict[str, dict], best: int, holds: Callable[[dict], bool]) -> list[tuple[str | None, int]]:
    """The longest run of days in a row that ``holds``, after each day of the tally, oldest first; ``best`` is the
    longest one seen before, also from days the tally no longer holds. A day without requests ends a run."""
    points, run, before = [(None, best)], 0, None
    for key in sorted(days):
        day, date = days[key], _dt.date.fromisoformat(key)
        if holds(day):
            run = run + 1 if before is not None and (date - before).days == 1 else 1
            before = date
        else:
            run, before = 0, None
        best = max(best, run)
        points.append((_last(day), best))
    return points


def _activity(days: dict[str, dict], today: _dt.date, longest: int) -> dict:
    """The active days of the last ACTIVE_DAYS and the streak up to today, which a quiet today does not end yet."""
    def active(back: int) -> bool:
        return _active(days.get((today - _dt.timedelta(days=back)).isoformat(), {}))
    back = 0 if active(0) else 1
    streak = 0
    while active(back + streak):
        streak += 1
    return {"days": ACTIVE_DAYS, "active": sum(active(b) for b in range(ACTIVE_DAYS)), "streak": streak,
            "longest": max(longest, streak)}


def _fold(carry: dict, days: dict[str, dict], today: _dt.date) -> None:
    """Add the final days to the carry, each once, so their counts outlive the tally."""
    cutoff = (today - _dt.timedelta(days=FINAL_AFTER_DAYS)).isoformat()
    for key in sorted(days):
        if key > cutoff:
            break
        if carry["until"] is None or key > carry["until"]:  # its chats are in trace.sessions: the file stays small
            tallyfile.merge(carry["day"], {k: v for k, v in days[key].items() if k != "local_chats"})
            carry["days"] += _active(days[key])
            carry["until"] = key


def _since(carry: dict, rows: list[tuple[str, dict]]) -> str | None:
    """The first request in the carry and the tally's newer days."""
    firsts = [t for t in [carry["day"].get("first")] + [day.get("first") for _, day in rows] if isinstance(t, str)]
    return min(firsts, key=_ts) if firsts else None


def _scan(trace: dict, profile: str, lines: list[dict], now: float) -> dict[str, list[tuple[str | None, int]]]:
    """Count this profile's trace lines after ``trace["through"]`` into ``trace``, and return each count after each
    line that changed it. A line names its profile from 0.4.0 on; one that names none is not counted."""
    known = set(trace["sessions"])
    points: dict[str, list] = {"open_weights_pilgrim": [(None, trace["chats"])],
                               "free_lunch": [(None, trace["free_tokens"])],
                               "fallback_survivor": [(None, trace["survived"])]}
    start = through = min(trace["through"], now + FUTURE_S)  # a hand-edited mark from the future cannot stop counting
    for line in lines:
        t, slot = line.get("time"), line.get("slot")
        if line.get("profile") != profile or not _moment(t, now) or t <= start:
            continue
        through = max(through, t)
        if not isinstance(slot, str) or not slot or line.get("ended") == "failed":
            continue  # no model answered it
        when, session = _iso(t), line.get("session")
        if line.get("local") is True and isinstance(session, str) and session:
            key = tallyfile.chat_key(session)
            if key not in known:
                known.add(key)
                trace["sessions"].append(key)
                trace["chats"] += 1
                points["open_weights_pilgrim"].append((when, trace["chats"]))
        usage = line.get("usage")
        if slot.startswith("freellmapi/") and line.get("local") is not True and isinstance(usage, dict):
            if _n(usage, "in") + _n(usage, "out"):
                trace["free_tokens"] += _n(usage, "in") + _n(usage, "out")
                points["free_lunch"].append((when, trace["free_tokens"]))
        if tallyfile.rescued(line):
            trace["survived"] += 1
            points["fallback_survivor"].append((when, trace["survived"]))
    trace["through"] = through
    del trace["sessions"][:-SESSIONS_KEPT]
    return points


def _chats(trace: dict, rows: list[tuple[str, dict]]) -> list[tuple[str | None, int]]:
    """Add the local chats of the tally's days after the carry to ``trace``, each chat once with the ones the traces
    counted, so a chat counts also when its trace lines rotated out before any look; the count after each new one."""
    known, points = set(trace["sessions"]), []
    for _, day in rows:
        new = [key for key in _counts(day, "local_chats") if key not in known]
        if new:
            known.update(new)
            trace["sessions"] += new
            trace["chats"] += len(new)
            points.append((_last(day), trace["chats"]))
    del trace["sessions"][:-SESSIONS_KEPT]
    return points


def _map(graphs: dict, scan: dict, stamp: str) -> list[tuple[str | None, int]]:
    """The projects seen with a graph at their latest commit, before this look and after it."""
    points = [(None, len(graphs["fresh"]))]
    new = [p for p in dict.fromkeys(scan.get("fresh") or []) if p not in graphs["fresh"]]
    if new:
        graphs["fresh"] += new
        points.append((stamp, len(graphs["fresh"])))
    return points


def _cross(points: list[tuple[str | None, int]], tiers: tuple[int, ...]) -> tuple[int, dict[int, str | None]]:
    """The last value, and for each tier reached the time of the first point that reached it."""
    value, at = 0, {}
    for when, count in points:
        value = max(value, count)
        for threshold in tiers:
            if threshold not in at and value >= threshold:
                at[threshold] = when
    return value, at


def _high(record: dict, key: str, value: int | None) -> int | None:
    """``value``, or the highest one shown before when that is more: a count never goes back."""
    if value is None:
        return None
    record["high"][key] = value = max(value, _n(record["high"], key))
    return value


# --- rtk's ledger and the graphs

def _rtk_exe() -> str | None:
    found = shutil.which("rtk")
    local = Path.home() / ".local" / "bin" / ("rtk.exe" if sys.platform == "win32" else "rtk")
    return found or (str(local) if local.is_file() else None)


def rtk_gain(home: Path, run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
             exe: Callable[[], str | None] = _rtk_exe) -> dict:
    """{"saved", "scope", "problem"}: the tokens rtk's ledger says it saved. The profile's own ledger when its .env
    names one (RTK_DB_PATH, which Count this profile apart in the Token savers view sets), else the ledger rtk keeps
    for the whole machine: its default file, or the one RTK_DB_PATH names in the machine's environment."""
    program = exe()
    if not program:
        return {"saved": None, "scope": None, "problem": "rtk is not installed."}
    try:
        db = filechanges.read(home / ".env", "RTK_DB_PATH")
    except (OSError, ValueError):
        db = None
    db = db.strip().strip("'\"") if isinstance(db, str) else None
    env = programs.child_env()  # no provider keys for a downloaded tool
    env["RTK_TELEMETRY_DISABLED"] = "1"  # reading the ledger sends nothing anywhere
    if db or os.environ.get("RTK_DB_PATH"):
        env["RTK_DB_PATH"] = db or os.environ["RTK_DB_PATH"]  # child_env leaves the machine's out
    scope = "profile" if db else "machine"
    try:
        done = run([program, "gain", "--format", "json"], capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=10, env=env, stdin=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # no console window on Windows
        saved = json.loads(done.stdout[done.stdout.index("{"):])["summary"]["total_saved"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        saved, done = None, None
    if done is None or done.returncode != 0 or isinstance(saved, bool) or not isinstance(saved, int) or saved < 0:
        return {"saved": None, "scope": scope, "problem": "rtk's ledger could not be read."}
    return {"saved": saved, "scope": scope, "problem": None}


def _gain(home: Path) -> dict:
    return board.cached(("achievements-rtk", str(home)), lambda: rtk_gain(home), ttl=RTK_TTL_S)


def graph_scan(home: Path) -> dict:
    """{"fresh", "problem"}: the ids of this profile's projects whose graphify graph is built at their latest commit,
    from the scan of the Token savers view (graphify_panel.py, docs/dev/rtk-graphify.md); None without it."""
    try:
        panel = importlib.import_module(".graphify_panel", __package__)
    except ImportError:
        return {"fresh": None, "problem": "This Polytropos cannot read graphify's graphs yet."}
    try:
        projects = panel.panel(home)["projects"]
        fresh = [p["id"] for p in projects if isinstance(p, dict) and isinstance(p.get("id"), str)
                 and _PROJECT.fullmatch(p["id"]) and isinstance(p.get("graph"), dict) and p["graph"].get("fresh") is True]
    except Exception:  # another package's scan of git and Hermes's databases: its failure must not fail this page
        return {"fresh": None, "problem": "The projects' graphs could not be read."}
    return {"fresh": fresh, "problem": None}


def _graphs(home: Path) -> dict:
    return board.cached(("achievements-graphs", str(home)), lambda: graph_scan(home), ttl=GRAPHS_TTL_S)


# --- the file

def _fresh(profile: str, stamp: str) -> dict:
    return {"v": VERSION, "profile": profile, "started": stamp, "n": 0, "seen": 0, "unlocks": [],
            "carry": {"until": None, "days": 0, "day": tallyfile.new_day()},
            "best": {"home_majority": 0, "steady_course": 0}, "high": {}, "graphs": {"fresh": []},
            "trace": {"through": 0, "sessions": [], "chats": 0, "free_tokens": 0, "survived": 0}}


def _unlock(u: Any) -> bool:
    if not isinstance(u, dict) or not _n(u, "n") or not (u.get("at") is None or isinstance(u.get("at"), str)):
        return False
    if u.get("kind") == "level":
        return _n(u, "level") >= 2
    return u.get("kind") == "badge" and isinstance(u.get("id"), str) and u.get("tier") in TIERS


def _normal(data: Any, profile: str, stamp: str) -> dict | None:
    """The saved record with every field checked, None when it is not one."""
    if not isinstance(data, dict) or data.get("v") != VERSION:
        return None
    out = _fresh(profile, stamp)
    out["started"] = data["started"] if isinstance(data.get("started"), str) else stamp
    unlocks = data.get("unlocks") if isinstance(data.get("unlocks"), list) else []
    out["unlocks"] = [u for u in unlocks if _unlock(u)]
    out["n"] = max([_n(data, "n")] + [u["n"] for u in out["unlocks"]])
    out["seen"] = min(_n(data, "seen"), out["n"])
    carry = data.get("carry") if isinstance(data.get("carry"), dict) else {}
    if _day(carry.get("until")) and isinstance(carry.get("day"), dict):
        out["carry"] = {"until": carry["until"], "days": _n(carry, "days"),
                        "day": tallyfile.merge(tallyfile.new_day(), carry["day"])}
    out["best"] = {key: _n(data, "best", key) for key in out["best"]}
    high = data.get("high") if isinstance(data.get("high"), dict) else {}
    out["high"] = {key: _n(high, key) for key in high if isinstance(key, str) and _n(high, key)}
    fresh = data["graphs"].get("fresh") if isinstance(data.get("graphs"), dict) else None
    out["graphs"]["fresh"] = list(dict.fromkeys(p for p in fresh if isinstance(p, str) and _PROJECT.fullmatch(p))) \
        if isinstance(fresh, list) else []
    trace = data.get("trace") if isinstance(data.get("trace"), dict) else {}
    through = trace.get("through")
    sessions = trace.get("sessions") if isinstance(trace.get("sessions"), list) else []
    out["trace"] = {"through": through if _moment(through, math.inf) else 0,
                    "sessions": [s for s in sessions if isinstance(s, str)][-SESSIONS_KEPT:],
                    "chats": _n(trace, "chats"), "free_tokens": _n(trace, "free_tokens"),
                    "survived": _n(trace, "survived")}
    return out


def _load(file: Path, profile: str, stamp: str, move: bool) -> dict | None:
    """The saved record, None when there is none. One that cannot be read is moved aside (with ``move``), and
    counting starts over: the next look takes in what the tally and the traces still hold, without news."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        data = None
    record = _normal(data, profile, stamp)
    if record is None and move:
        with contextlib.suppress(OSError):
            os.replace(file, file.with_name(f"{file.name}.broken-{int(time.time())}"))
    return record


def _save(file: Path, record: dict) -> bool:
    """Replace the file whole; False when it cannot be written, so nothing is announced that is not kept."""
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=".achievements.")
    except OSError:
        return False
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())  # on disk before the swap: a crash leaves the old file or the new one, whole
        os.replace(tmp, file)
        return True
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        return False


def _open_lock(folder: Path, wait: float):
    """The profile's lock file, locked: the web dashboard and `hermes serve` (the Desktop's) may both ask at once.
    None when it cannot be made, or another process holds it longer than ``wait``."""
    deadline = time.monotonic() + wait
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handle = open(folder / "achievements.lock", "a+b")
    except OSError:
        return None
    while True:
        try:
            _hold(handle, True)
            return handle
        except OSError:
            if time.monotonic() >= deadline:
                handle.close()
                return None
            time.sleep(0.05)


@contextlib.contextmanager
def _locked(folder: Path, wait: float = LOCK_WAIT_S):
    """True while this thread holds the profile's achievements, False when it could not get them in time."""
    if not _lock.acquire(timeout=wait):
        yield False
        return
    try:
        handle = _open_lock(folder, wait)
        try:
            yield handle is not None
        finally:
            if handle is not None:
                with contextlib.suppress(OSError):
                    _hold(handle, False)
                handle.close()
    finally:
        _lock.release()


# --- unlocks

def _key(u: dict) -> tuple:
    return (u["kind"], u.get("id"), u.get("tier"), u.get("level"))


def _note(u: dict) -> dict | None:
    """An unlock as the page shows it, with its badge's name and icon or its level's rank."""
    if u["kind"] == "level":
        return {"n": u["n"], "kind": "level", "level": u["level"], "rank": rank(u["level"]), "at": u["at"]}
    badge = BY_ID.get(u["id"])
    return None if badge is None else {"n": u["n"], "kind": "badge", "id": badge.id, "name": badge.name,
                                       "icon": badge.icon, "tier": u["tier"], "at": u["at"]}


def _add(record: dict, found: list[dict]) -> None:
    """Number the unlocks not recorded yet in the order they happened, and keep them."""
    have = {_key(u) for u in record["unlocks"]}
    new = [(i, u) for i, u in enumerate(found) if _key(u) not in have]
    for _, u in sorted(new, key=lambda pair: (_ts(pair[1]["at"]), pair[0])):
        record["n"] += 1
        record["unlocks"].append({"n": record["n"], **u})


# --- the view

def _values(record: dict, points: dict, walked: list, rtk: dict, stamp: str) -> dict[str, tuple[int | None, dict]]:
    """Each badge's count, kept at its highest, and the tiers this look saw it cross, with their times."""
    values = {}
    for badge in CATALOG:
        if badge.source == "rtk":  # a reading of rtk's ledger, at its highest per ledger: another one counts apart
            saved = rtk.get("saved")
            crossed = {t: stamp for t in badge.tiers if saved is not None and saved >= t}
            values[badge.id] = (_high(record, f"{badge.id}:{rtk.get('scope')}", saved), crossed)
            continue
        found = points[badge.id] if badge.id in points else [(when, counts[badge.id]) for when, counts in walked]
        count, crossed = _cross(found, badge.tiers)
        values[badge.id] = (_high(record, badge.id, count), crossed)
    return values


def view(home: Path, *, state: Path | None = None, now: float | None = None,
         gain: Callable[[Path], dict] | None = None, graphs: Callable[[Path], dict] | None = None) -> dict:
    """GET /achievements: count what is new, keep the unlocks it finds, and say where everything stands."""
    now = time.time() if now is None else now
    stamp, today = _iso(now), _dt.date.fromtimestamp(now)
    profile, file = str(home), path(home)
    router = board._plugin_folder(home, "polytropos-router") is not None  # this profile's, not the server's first
    sources = {"router": router, "recording": router and _saves_traces(home), "rtk": (gain or _gain)(home),
               "graphs": (graphs or _graphs)(home)}
    days, lines = _days(profile, state), board.traces(profile, state)
    with _locked(file.parent) as held:
        loaded = _load(file, profile, stamp, move=held)
        record = json.loads(json.dumps(loaded)) if loaded else _fresh(profile, stamp)
        carry = record["carry"]
        rows = [(k, days[k]) for k in sorted(days) if carry["until"] is None or k > carry["until"]]
        walked = _walk(carry, rows)
        points = {"home_majority": _runs(days, record["best"]["home_majority"], _home),
                  "steady_course": _runs(days, record["best"]["steady_course"], _active)}
        record["best"] = {key: run[-1][1] for key, run in points.items()}
        points.update(_scan(record["trace"], profile, lines, now))
        points["open_weights_pilgrim"] += _chats(record["trace"], rows)
        for key in ("free_lunch", "fallback_survivor"):  # the tally's count, or the traces' while that is more
            points[key] = [(when, counts[key]) for when, counts in walked] + points[key]
        points["mapmaker"] = _map(record["graphs"], sources["graphs"], stamp)
        values = _values(record, points, walked, sources["rtk"], stamp)
        xp_points = [(when, counts["xp"]) for when, counts in walked]
        levels = range(2, level_of(xp_points[-1][1])["level"] + 1)
        reached = _cross(xp_points, tuple(xp_for(lv) for lv in levels))[1]
        _add(record, [{"kind": "badge", "id": b.id, "tier": tier, "at": values[b.id][1].get(threshold)}
                      for b in CATALOG for tier, threshold in zip(TIERS, b.tiers) if threshold in values[b.id][1]]
             + [{"kind": "level", "level": lv, "at": reached.get(xp_for(lv))} for lv in levels])
        top = max([u["level"] for u in record["unlocks"] if u["kind"] == "level"], default=1)
        level = level_of(_high(record, "xp", xp_points[-1][1]), top)
        since, activity = _since(carry, rows), _activity(days, today, record["best"]["steady_course"])
        _fold(carry, days, today)  # after this look kept its unlocks with their times
        if loaded is None:
            record["seen"] = record["n"]  # the first look takes in the past without news
        kept = held and (record == loaded or _save(file, record))
    return _answer(record, values, level, sources, stamp, kept, since, activity)


def _note_for(badge: Badge, sources: dict, stop: str | None) -> tuple[bool, str | None]:
    """Whether the badge can count now, and what to say about its source."""
    if badge.source == "rtk":
        rtk = sources["rtk"]
        return rtk.get("saved") is not None, rtk.get("problem") or (
            "From rtk's ledger for this profile." if rtk.get("scope") == "profile" else
            "From rtk's ledger for this machine: every program that runs its commands through rtk counts. Count this "
            "profile apart, in the Token savers view, gives this profile a ledger of its own.")
    if badge.source == "graphify":
        return sources["graphs"].get("fresh") is not None, sources["graphs"].get("problem")
    return sources["recording"], stop


def _answer(record: dict, values: dict, level: dict, sources: dict, stamp: str, kept: bool, since: str | None,
            activity: dict) -> dict:
    stop = None if sources["recording"] else (
        "Traces are off in this profile, so the router counts nothing new." if sources["router"] else
        "The Polytropos router is not installed in this profile, so nothing new counts.")
    unlocked: dict[str, dict[str, str | None]] = {}
    for u in record["unlocks"]:
        if u["kind"] == "badge":
            unlocked.setdefault(u["id"], {})[u["tier"]] = u["at"]
    items = []
    for badge in CATALOG:
        value, crossed = values[badge.id]
        have = unlocked.get(badge.id, {})
        index = max([i for i, t in enumerate(TIERS) if t in have or badge.tiers[i] in crossed], default=-1)
        if value is not None and index >= 0:
            value = max(value, badge.tiers[index])  # never below a tier it unlocked, as after a change of ledger
        top = index == len(TIERS) - 1
        low = badge.tiers[index] if index >= 0 else 0
        pct = 100 if top else min(99, max(0, ((value or 0) - low) * 100 // (badge.tiers[index + 1] - low)))
        available, note = _note_for(badge, sources, stop)
        items.append({"id": badge.id, "name": badge.name, "category": badge.category, "icon": badge.icon,
                      "description": badge.description, "counts": badge.counts, "one": badge.unit[0],
                      "unit": badge.unit[1], "source": badge.source, "available": available, "note": note,
                      "value": value, "tier": TIERS[index] if index >= 0 else None,
                      "next_tier": None if top else TIERS[index + 1],
                      "next_threshold": None if top else badge.tiers[index + 1], "pct": pct,
                      "tiers": [{"name": t, "threshold": badge.tiers[i], "unlocked": i <= index, "at": have.get(t)}
                                for i, t in enumerate(TIERS)]})
    shown = [s for s in map(_note, record["unlocks"]) if s]
    news = [s for s in shown if s["n"] > record["seen"]][-NEWS:] if kept else []
    return {"v": VERSION, "profile": record["profile"], "router": sources["router"],
            "recording": sources["recording"], "since": since, "checked_at": stamp,
            "level": {**level, "rules": [{"xp": xp, "what": what} for _, xp, what in XP_RULES]},
            "activity": activity, "tiers": list(TIERS), "categories": CATEGORIES, "achievements": items,
            "unlocked": sum(TIERS.index(i["tier"]) + 1 for i in items if i["tier"]),
            "total": len(CATALOG) * len(TIERS),
            "recent": sorted(shown, key=lambda s: s["n"], reverse=True)[:RECENT], "news": news,
            "seen": record["seen"], "newest": record["n"]}


class Busy(Exception):
    """Another process holds this profile's achievements."""


def mark_seen(home: Path, n: int) -> int:
    """POST /achievements/seen: the unlocks up to ``n`` were shown; they are no news any more, here or elsewhere."""
    file = path(home)
    with _locked(file.parent) as held:
        if not held:
            raise Busy()
        record = _load(file, str(home), _iso(time.time()), move=False)
        if record is None:
            return 0
        seen = max(record["seen"], min(n, record["n"]))
        if seen != record["seen"]:
            record["seen"] = seen
            if not _save(file, record):
                raise OSError("achievements.json could not be written")
        return seen
