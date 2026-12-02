"""Achievements and levels of a profile (docs/dev/achievements.md).

Badges in Hermes's five tiers, Copper to Olympian, and levels with XP, computed only from what the router recorded for
this profile: its daily tally (docs/dev/tally.md), its trace lines, and rtk's own ledger. Hermes's Achievements page
sees the model `auto` while the router answers [114], so the four model badges it cannot unlock are counted here from
what really answered. What the data cannot prove is not counted: a badge whose source is missing says so.

The unlocks, with their time, stay in <profile>/plugin-data/polytropos/achievements.json, with what this module has
counted so far: the tally keeps 400 days and the traces rotate within days, but a badge, a level and the counts behind
them never go back. Nothing runs in the background: GET /achievements looks when the dashboard or the Desktop asks."""

import contextlib
import datetime as _dt
import hashlib
import json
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
CARRY_AFTER_DAYS = 365  # an older day of the tally goes into the carry; the tally keeps 400, so none is lost between
SESSIONS_KEPT = 5000  # chats remembered for Open Weights Pilgrim, far past its Olympian 100
RECENT = 10
NEWS = 10
LOCK_WAIT_S = 2.0
RTK_TTL_S = 600.0
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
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
    source: str  # tally, trace or rtk


_TOKENS = (10_000, 100_000, 1_000_000, 10_000_000, 100_000_000)
CATALOG = (
    # Hermes's own model badges (Model Lore in hermes-achievements, MIT, see THIRD_PARTY_NOTICES), with its ids, names,
    # icons and tier ladders: Hermes sees only `auto` while the router answers, so these count what really answered.
    Badge("open_weights_pilgrim", "Open Weights Pilgrim", "Model Lore", "terminal",
          "Chat with a model that runs on this machine.",
          "chats in which a model on this machine answered", ("chat", "chats"), (1, 3, 10, 30, 100), "trace"),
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
          ("token", "tokens"), _TOKENS, "trace"),
    Badge("many_ways", "Many Ways", "Routing", "compass",
          "Ask for local, cloud or a route by its name, instead of auto.",
          "requests for the model local, cloud or a route's name", ("request", "requests"),
          (1, 25, 250, 2_500, 25_000), "tally"),
    Badge("fallback_survivor", "Fallback Survivor", "Routing", "buoy",
          "A model answered after another one failed: the router, or FreeLLMAPI, went on to the next.",
          "requests that a model answered after another model failed", ("request", "requests"),
          (1, 25, 250, 2_500, 25_000), "trace"),
    Badge("long_voyage", "Long Voyage", "Routing", "ship",
          "Days on which the router answered requests.",
          "days on which a model answered at least one request through the router", ("day", "days"),
          (1, 7, 30, 100, 365), "tally"),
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


def level_of(xp: int) -> dict:
    level = 1
    while xp_for(level + 1) <= xp:
        level += 1
    floor, top = xp_for(level), xp_for(level + 1)
    return {"level": level, "rank": rank(level), "xp": xp, "floor": floor, "next": top, "to_next": top - xp,
            "next_rank": rank(level + 1), "pct": min(99, (xp - floor) * 100 // (top - floor))}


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


def _last(day: dict) -> str | None:
    return day.get("last") if isinstance(day.get("last"), str) else None


def _iso(when: float) -> str:
    return _dt.datetime.fromtimestamp(when).astimezone().isoformat(timespec="seconds")


def _ts(iso: str | None) -> float:
    try:
        return _dt.datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return -1.0


def _days(profile: str, state: Path | None) -> dict[str, dict]:
    """The days of this profile's tally, each made whole; {} without one."""
    data = tallyfile.read(tallyfile.path(profile, state))
    if data.get("v") != tallyfile.VERSION or data.get("profile") != profile or not isinstance(data.get("days"), dict):
        return {}
    return {key: tallyfile.merge(tallyfile.new_day(), day) for key, day in data["days"].items()
            if isinstance(key, str) and _DATE.fullmatch(key) and isinstance(day, dict)}


_SUMS: dict[str, Callable[[dict], int]] = {
    "quota_saver": lambda d: _n(d, "local"),
    "home_grown": lambda d: _n(d, "tokens", "local", "in") + _n(d, "tokens", "local", "out"),
    "many_ways": lambda d: sum(n for m, n in _counts(d, "models").items() if m != "auto"),
    "privacy_keeper": lambda d: _n(d, "memory", "stripped"),
    "lean_ponytail": lambda d: _n(d, "ponytail_stripped"),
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
        sums["long_voyage"] += _answered(day) > 0
        models |= {m for m in map(_model, _counts(day, "served_by")) if m}
        providers |= {p for p in _counts(day, "providers") if p != "freellmapi"}
        run = max(run, _n(day, "local_streak"))
        points.append((_last(day), now()))
    return points


def _majority(days: dict[str, dict], best: int) -> list[tuple[str | None, int]]:
    """The longest run of days in a row on which local models answered at least half, after each day of the tally;
    ``best`` is the longest one seen before, also from days the tally no longer holds."""
    points, run, before = [(None, best)], 0, None
    for key in sorted(days):
        day, date = days[key], _dt.date.fromisoformat(key)
        if 0 < _answered(day) <= 2 * _n(day, "local"):
            run = run + 1 if before is not None and (date - before).days == 1 else 1
            before = date
        else:
            run, before = 0, None
        best = max(best, run)
        points.append((_last(day), best))
    return points


def _fold(carry: dict, days: dict[str, dict], today: _dt.date) -> None:
    """Add the days older than CARRY_AFTER_DAYS to the carry, each once, so their counts outlive the tally."""
    cutoff = (today - _dt.timedelta(days=CARRY_AFTER_DAYS)).isoformat()
    for key in sorted(days):
        if key > cutoff:
            break
        if carry["until"] is None or key > carry["until"]:
            tallyfile.merge(carry["day"], days[key])
            carry["days"] += _answered(days[key]) > 0
            carry["until"] = key


def _scan(trace: dict, profile: str, lines: list[dict]) -> dict[str, list[tuple[str | None, int]]]:
    """Count this profile's trace lines after ``trace["through"]`` into ``trace``, and return each count after each
    line that changed it. A line names its profile from 0.4.0 on; one that names none is not counted."""
    known = set(trace["sessions"])
    points: dict[str, list] = {"open_weights_pilgrim": [(None, trace["chats"])],
                               "free_lunch": [(None, trace["free_tokens"])],
                               "fallback_survivor": [(None, trace["survived"])]}
    start, through = trace["through"], trace["through"]
    for line in lines:
        t, slot = line.get("time"), line.get("slot")
        if line.get("profile") != profile or isinstance(t, bool) or not isinstance(t, (int, float)) or t <= start:
            continue
        through = max(through, t)
        if not isinstance(slot, str) or not slot or line.get("ended") == "failed":
            continue  # no model answered it
        when, session = _iso(t), line.get("session")
        if line.get("local") is True and isinstance(session, str) and session:
            key = hashlib.sha256(session.encode("utf-8")).hexdigest()[:16]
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
        rescued = (isinstance(line.get("fell_back_from"), list) and line["fell_back_from"]) or \
            (isinstance(line.get("hops"), list) and line["hops"]) or _n(line, "hops_total")
        if rescued and line.get("ended") != "cut":
            trace["survived"] += 1
            points["fallback_survivor"].append((when, trace["survived"]))
    trace["through"] = through
    del trace["sessions"][:-SESSIONS_KEPT]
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


# --- rtk's ledger

def _rtk_exe() -> str | None:
    found = shutil.which("rtk")
    local = Path.home() / ".local" / "bin" / ("rtk.exe" if sys.platform == "win32" else "rtk")
    return found or (str(local) if local.is_file() else None)


def rtk_gain(home: Path, run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
             exe: Callable[[], str | None] = _rtk_exe) -> dict:
    """{"saved", "scope", "problem"}: the tokens rtk's ledger says it saved. The profile's own ledger when its .env
    names one (RTK_DB_PATH, as `hermes polytropos setup` writes it), else rtk's ledger for the whole machine."""
    program = exe()
    if not program:
        return {"saved": None, "scope": None, "problem": "rtk is not installed."}
    try:
        db = filechanges.read(home / ".env", "RTK_DB_PATH")
    except (OSError, ValueError):
        db = None
    db = db.strip().strip("'\"") if isinstance(db, str) else None
    env = programs.child_env()  # no provider keys for a downloaded tool
    if db:
        env["RTK_DB_PATH"] = db
    scope = "profile" if db else "machine"
    try:
        done = run([program, "gain", "--format", "json"], capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=10, env=env)
        saved = json.loads(done.stdout[done.stdout.index("{"):])["summary"]["total_saved"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        saved, done = None, None
    if done is None or done.returncode != 0 or isinstance(saved, bool) or not isinstance(saved, int) or saved < 0:
        return {"saved": None, "scope": scope, "problem": "rtk's ledger could not be read."}
    return {"saved": saved, "scope": scope, "problem": None}


def _gain(home: Path) -> dict:
    return board.cached(("achievements-rtk", str(home)), lambda: rtk_gain(home), ttl=RTK_TTL_S)


# --- the file

def _fresh(profile: str, stamp: str) -> dict:
    return {"v": VERSION, "profile": profile, "started": stamp, "n": 0, "seen": 0, "unlocks": [],
            "carry": {"until": None, "days": 0, "day": tallyfile.new_day()}, "best": {"home_majority": 0},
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
    until = carry.get("until")
    if isinstance(until, str) and _DATE.fullmatch(until) and isinstance(carry.get("day"), dict):
        out["carry"] = {"until": until, "days": _n(carry, "days"),
                        "day": tallyfile.merge(tallyfile.new_day(), carry["day"])}
    out["best"]["home_majority"] = _n(data, "best", "home_majority")
    trace = data.get("trace") if isinstance(data.get("trace"), dict) else {}
    through = trace.get("through")
    sessions = trace.get("sessions") if isinstance(trace.get("sessions"), list) else []
    out["trace"] = {"through": through if isinstance(through, (int, float)) and not isinstance(through, bool) else 0,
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

def view(home: Path, *, state: Path | None = None, now: float | None = None,
         gain: Callable[[Path], dict] | None = None) -> dict:
    """GET /achievements: count what is new, keep the unlocks it finds, and say where everything stands."""
    now = time.time() if now is None else now
    stamp, today = _iso(now), _dt.date.fromtimestamp(now)
    profile, file = str(home), path(home)
    cfg = board.router_config(home)
    days, lines, rtk = _days(profile, state), board.traces(profile, state), (gain or _gain)(home)
    with _locked(file.parent) as held:
        loaded = _load(file, profile, stamp, move=held)
        record = json.loads(json.dumps(loaded)) if loaded else _fresh(profile, stamp)
        carry = record["carry"]
        _fold(carry, days, today)
        rows = [(k, days[k]) for k in sorted(days) if carry["until"] is None or k > carry["until"]]
        walked = _walk(carry, rows)
        majority = _majority(days, record["best"]["home_majority"])
        record["best"]["home_majority"] = majority[-1][1]
        traced = _scan(record["trace"], profile, lines)
        values: dict[str, tuple[int | None, dict]] = {}
        for badge in CATALOG:
            if badge.source == "rtk":
                saved = rtk.get("saved")
                values[badge.id] = (saved, {t: stamp for t in badge.tiers if saved is not None and saved >= t})
            elif badge.id in traced:
                values[badge.id] = _cross(traced[badge.id], badge.tiers)
            elif badge.id == "home_majority":
                values[badge.id] = _cross(majority, badge.tiers)
            else:
                values[badge.id] = _cross([(when, counts[badge.id]) for when, counts in walked], badge.tiers)
        xp_points = [(when, counts["xp"]) for when, counts in walked]
        xp = xp_points[-1][1]
        level = level_of(xp)
        reached = _cross(xp_points, tuple(xp_for(lv) for lv in range(2, level["level"] + 1)))[1]
        found = [{"kind": "badge", "id": b.id, "tier": tier, "at": values[b.id][1].get(threshold)}
                 for b in CATALOG for tier, threshold in zip(TIERS, b.tiers) if threshold in values[b.id][1]]
        found += [{"kind": "level", "level": lv, "at": reached.get(xp_for(lv))} for lv in range(2, level["level"] + 1)]
        _add(record, found)
        if loaded is None:
            record["seen"] = record["n"]  # the first look takes in the past without news
        kept = held and (record == loaded or _save(file, record))
    return _answer(record, values, level, cfg, rtk, stamp, kept, carry, rows)


def _answer(record: dict, values: dict, level: dict, cfg: Any, rtk: dict, stamp: str, kept: bool, carry: dict,
            rows: list) -> dict:
    recording = bool(cfg is not None and cfg.save_traces)
    stop = None if recording else ("The Polytropos router is not installed, so nothing new counts." if cfg is None
                                   else "Traces are off in this profile, so the router counts nothing new.")
    unlocked: dict[str, dict[str, str | None]] = {}
    for u in record["unlocks"]:
        if u["kind"] == "badge":
            unlocked.setdefault(u["id"], {})[u["tier"]] = u["at"]
    items = []
    for badge in CATALOG:
        value, crossed = values[badge.id]
        have = unlocked.get(badge.id, {})
        index = max([i for i, t in enumerate(TIERS) if t in have or badge.tiers[i] in crossed], default=-1)
        top = index == len(TIERS) - 1
        low = badge.tiers[index] if index >= 0 else 0
        pct = 100 if top else min(99, max(0, ((value or 0) - low) * 100 // (badge.tiers[index + 1] - low)))
        if badge.source == "rtk":
            available = rtk.get("saved") is not None
            note = rtk.get("problem") or ("From rtk's ledger for this profile." if rtk.get("scope") == "profile" else
                                          "From rtk's ledger for this machine: every program that runs its commands "
                                          "through rtk counts.")
        else:
            available, note = recording, stop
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
    firsts = [t for t in [carry["day"].get("first")] + [day.get("first") for _, day in rows] if isinstance(t, str)]
    return {"v": VERSION, "profile": record["profile"], "router": cfg is not None, "recording": recording,
            "since": min(firsts, key=_ts) if firsts else None, "checked_at": stamp,
            "level": {**level, "rules": [{"xp": xp, "what": what} for _, xp, what in XP_RULES]},
            "tiers": list(TIERS), "categories": CATEGORIES, "achievements": items,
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
