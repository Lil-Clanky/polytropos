"""The Ponytail view's numbers for Hermes [45] [56], read from Hermes's session store. docs/dev/ponytail.md is the
contract.

The store is <profile>/state.db, opened read-only for each request, as Hermes's own dashboard routers open it. A chat
is a session with the sessions that carry it on: a compression continuation, and the sessions of its subagents and
tools. A branch is a chat of its own. Days are local dates.

- Chats count on the day their first session started; tokens and cost on the day each session started.
- Busy time is the agent's time from each user message to its last reply before the next user message, at most two
  hours a turn, and counts on the day of the user message. Subagents work inside a turn, so only their tokens count.
- The level of a chat is the last marker ponytail's hook wrote into the user messages it changed (messages.api_content).
- Cost: $0 for turns that FreeLLMAPI or Ollama answered and for turns a plan includes; otherwise the cost Hermes
  recorded, marked when it is an estimate. Without one the turn is unpriced: never an invented price.
- Messages that a rewind, an edit or a regenerate archived (active 0) do not count, as in Hermes's own counts.
- Tests after the last change, reuse % and callers left open come from ponytail_ledger.py."""

import contextlib
import csv
import datetime as _dt
import io
import ipaddress
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import board, ponytail, ponytail_ledger

STORE = "state.db"
PERIODS = (7, 30, 90, 365)
HEAT_DAYS = 84  # the honeycomb: twelve weeks
BUSY_CAP_S = 2 * 3600  # a longer turn is a chat left open, not work
TOP_PROJECTS = 6  # the rest count as other projects
SHOWN = 100  # chats in the list
MAX_PROJECTS = 8  # projects in the debt ledger: each costs a scan
OTHER, NONE = "*other", "*none"
LEVELS = ("off", "lite", "full", "ultra")
MARKER = re.compile(r"PONYTAIL MODE (?:ACTIVE — level: ([a-z]+)|OFF)")
SKILL = "Load and follow the Hermes plugin skill `ponytail:ponytail-"
SKILL_KIND = re.compile(r"`ponytail:ponytail-(review|audit)`")
JOINS = ("subagent", "tool")  # sources of sessions that work inside a turn of their parent's chat
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}$")
_SESSION_COLUMNS = ("id", "source", "model", "parent_session_id", "started_at", "ended_at", "end_reason",
                    "input_tokens", "output_tokens", "cwd", "git_repo_root", "billing_provider", "billing_base_url",
                    "estimated_cost_usd", "actual_cost_usd", "cost_status", "title", "last_activity_at")
_CHUNK = 400  # ids per IN (...) list, under SQLite's oldest limit of 999 variables
# A column that holds a text: as bytes, because LIKE stops at the NUL that starts Hermes's \x00json: values
_HOLDS = "instr(CAST({} AS BLOB), CAST(? AS BLOB)) > 0"


class StoreError(Exception):
    """The session store exists but cannot be read; the message says why, in words to show."""


# --- the store

@contextlib.contextmanager
def store(home: Path):
    """A read-only connection to the profile's session store, or None when the profile has none yet."""
    path = Path(home) / STORE
    if not path.is_file():
        yield None
        return
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error as error:
        raise StoreError(f"Hermes's session store could not be opened: {error}") from None
    con.row_factory = sqlite3.Row
    try:
        yield con
    except sqlite3.Error as error:
        raise StoreError(f"Hermes's session store could not be read: {error}") from None
    finally:
        con.close()


def _columns(con, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def _live(cols: set[str]) -> str:
    """The messages Hermes still counts: a rewind, an edit or a regenerate archives the ones it replaces (active 0),
    a compression keeps the ones it summed up (compacted 1)."""
    if "active" not in cols:
        return ""
    return " AND (active = 1 OR compacted = 1)" if "compacted" in cols else " AND active = 1"


def _chunks(ids: list) -> list[list]:
    return [ids[i:i + _CHUNK] for i in range(0, len(ids), _CHUNK)]


def text_of(value) -> str:
    """A stored message as text: Hermes stores structured content as \\x00json: and its JSON."""
    if not isinstance(value, str):
        return ""
    if not value.startswith("\x00json:"):
        return value
    try:
        return _flatten(json.loads(value[6:]))
    except ValueError:
        return value


def _flatten(data) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, list):
        return "\n".join(_flatten(part) for part in data)
    if isinstance(data, dict):
        return _flatten(data.get("text") or data.get("content") or "")
    return ""


def _num(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _day(ts: float) -> str:
    return _dt.date.fromtimestamp(ts).isoformat()


def _midnight(day: _dt.date) -> float:
    return _dt.datetime.combine(day, _dt.time()).timestamp()


class Sessions:
    """Every session of the store, and the chat each belongs to."""

    def __init__(self, con):
        cols = _columns(con, "sessions")
        if "id" not in cols:
            raise StoreError("Hermes's session store has no sessions table")
        select = ", ".join(c if c in cols else f"NULL AS {c}" for c in _SESSION_COLUMNS)
        self.rows = {r["id"]: dict(r) for r in con.execute(f"SELECT {select} FROM sessions")}
        self.chat = self._chats()
        self.members: dict[str, list[str]] = {}
        for sid, chat in self.chat.items():
            self.members.setdefault(chat, []).append(sid)

    def _chats(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for sid in self.rows:
            path, cur = [], sid
            while cur not in out:
                path.append(cur)
                row = self.rows[cur]
                parent = self.rows.get(row.get("parent_session_id") or "")
                if parent is None or parent["id"] in path or not _joins(row, parent):
                    out[cur] = cur
                    break
                cur = parent["id"]
            for member in path:
                out[member] = out[cur]
        return out

    def project(self, chat: str) -> str:
        row = self.rows.get(chat) or {}
        folder = row.get("git_repo_root") or row.get("cwd")
        return str(folder).rstrip("/\\") or NONE if isinstance(folder, str) and folder.strip() else NONE

    def started(self, chat: str) -> float:
        return _num((self.rows.get(chat) or {}).get("started_at"))


def _joins(child: dict, parent: dict) -> bool:
    """A session that carries on its parent's chat: a subagent's or a tool's, or the continuation of a compression."""
    return child.get("source") in JOINS or parent.get("end_reason") == "compression"


def _markers(con, sessions: Sessions, chats: set[str]) -> dict[str, list[tuple[float, str]]]:
    """Per chat, ponytail's markers in time order: (time, level), level off for PONYTAIL MODE OFF."""
    cols = _columns(con, "messages")
    if "api_content" not in cols:
        return {}
    ids = [sid for chat in chats for sid in sessions.members.get(chat, ())]
    out: dict[str, list[tuple[float, str]]] = {}
    for part in _chunks(ids):
        rows = con.execute("SELECT session_id, timestamp, api_content FROM messages WHERE role = 'user' AND "
                           f"{_HOLDS.format('api_content')} AND session_id IN ({','.join('?' * len(part))})"
                           + _live(cols), ["PONYTAIL MODE ", *part])
        for row in rows:
            found = MARKER.findall(text_of(row["api_content"]))
            if found:
                level = found[-1] or "off"
                if level in LEVELS:
                    out.setdefault(sessions.chat[row["session_id"]], []).append((_num(row["timestamp"]), level))
    for marks in out.values():
        marks.sort()
    return out


def level_at(marks: list[tuple[float, str]], ts: float) -> str:
    """The level in effect at a time: the last marker at or before it, else none."""
    level = "none"
    for when, mark in marks:
        if when > ts + 1e-6:
            break
        level = mark
    return level


def _turns(con, sessions: Sessions, since: float) -> list[tuple[str, float, float]]:
    """(chat, time, busy seconds) per user turn since a time, in the chats' own sessions."""
    cols = _columns(con, "messages")
    summary = " AND _compressed_summary = 0" if "_compressed_summary" in cols else ""
    rows = con.execute("SELECT session_id, role, timestamp FROM messages WHERE timestamp >= ? AND role IN "
                       "('user', 'assistant', 'tool')" + summary + _live(cols) +
                       " AND NOT (role = 'user' AND COALESCE(content, '') LIKE '[CONTEXT COMPACTION%')", (since,))
    by_session: dict[str, list[tuple[float, bool]]] = {}
    for row in rows:
        sid = row["session_id"]
        if (sessions.rows.get(sid) or {}).get("source") in JOINS or sid not in sessions.chat:
            continue
        by_session.setdefault(sid, []).append((_num(row["timestamp"]), row["role"] == "user"))
    seen: dict[str, set] = {}
    out = []
    for sid, items in by_session.items():
        chat = sessions.chat[sid]
        items.sort()
        start, last = None, None
        for ts, is_user in items + [(None, True)]:
            if is_user:
                if start is not None:
                    key = round(start, 3)  # a compression hands recent messages on: count each turn once
                    if key not in seen.setdefault(chat, set()):
                        seen[chat].add(key)
                        out.append((chat, start, min(max(0.0, (last or start) - start), BUSY_CAP_S)))
                start, last = ts, None
            else:
                last = ts
    return out


# --- cost

def _origin(url) -> str | None:
    if not isinstance(url, str) or "://" not in url:
        return None
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
        port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    except ValueError:
        return None
    if _loopback(host):
        host = "loopback"
    return f"{host}:{port}"


def _loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def free_check(home: Path):
    """free(provider, base_url): whether a turn went to FreeLLMAPI or Ollama, so it cost nothing."""
    cfg = board.router_config(home)
    freellmapi = _origin(board.freellmapi_url(cfg))
    ups = list(cfg.upstreams.items()) if cfg is not None else []
    local = {_origin(u.base_url) for _, u in ups if u.local}
    free_ups = all(u.local or name == "freellmapi" or _origin(u.base_url) == freellmapi for name, u in ups)
    router_free = cfg is not None and bool(ups) and free_ups

    def free(provider, base_url) -> bool:
        provider = str(provider or "").lower()
        if provider == "polytropos-router" or str(base_url or "").startswith("polytropos://"):
            return router_free  # the router names no upstream per turn: free when every upstream is
        origin = _origin(base_url)
        if origin and (origin == freellmapi or origin in local or origin == "loopback:11434"):
            return True
        return provider == "ollama"
    return free


def price(row: dict, free) -> tuple[str, float | None]:
    """(kind, dollars) of a usage row: free, included, actual, estimated, or unknown without a price."""
    if free(row.get("billing_provider"), row.get("billing_base_url")):
        return "free", 0.0
    status = str(row.get("cost_status") or "").lower()
    actual, estimated = _num(row.get("actual_cost_usd")), _num(row.get("estimated_cost_usd"))
    if status == "included":
        return "included", 0.0
    if status == "actual" or (not status and actual > 0):
        return "actual", actual
    if status == "estimated" or (not status and estimated > 0):
        return "estimated", estimated
    return "unknown", None


def _usage(con, sessions: Sessions, free) -> dict[str, list[tuple[str, float | None]]]:
    """Per session, the price of each model it used; the session's own columns where Hermes kept no usage rows."""
    out: dict[str, list] = {}
    if "session_id" in _columns(con, "session_model_usage"):
        cols = _columns(con, "session_model_usage")
        want = ("session_id", "billing_provider", "billing_base_url", "cost_status", "estimated_cost_usd",
                "actual_cost_usd")
        select = ", ".join(c if c in cols else f"NULL AS {c}" for c in want)
        for row in con.execute(f"SELECT {select} FROM session_model_usage"):
            out.setdefault(row["session_id"], []).append(price(dict(row), free))
    for sid, row in sessions.rows.items():
        if sid not in out:
            out[sid] = [price(row, free)]
    return out


def cost_kind(kinds: set[str]) -> str:
    if kinds <= {"free", "included"}:
        return "free"
    if "unknown" in kinds:
        return "partial" if kinds - {"unknown", "free", "included"} else "unknown"
    return "estimated" if "estimated" in kinds else "actual"


# --- the board

def _label(path: str, others: list[str]) -> str:
    if path in (OTHER, NONE):
        return {"*other": "Other projects", "*none": "No folder"}[path]
    parts = [p for p in re.split(r"[\\/]", path) if p]
    name = parts[-1] if parts else path
    twins = sum(1 for o in others if o != path and re.split(r"[\\/]", o.rstrip("/\\"))[-1:] == [name])
    return "/".join(parts[-2:]) if twins and len(parts) > 1 else name


def view(home: Path, days: int = 30, now: float | None = None, environ=os.environ) -> dict:
    """GET /ponytail/board: days, projects, the sessions, the facts, the levels, the cost and the Claude Code lane."""
    now = time.time() if now is None else now
    today = _dt.date.fromtimestamp(now)
    span = max(2 * days, HEAT_DAYS)
    start, first = today - _dt.timedelta(days=span - 1), today - _dt.timedelta(days=days - 1)
    since, period = _midnight(start), _midnight(first)
    out = {"days": days, "today": today.isoformat(), "since": start.isoformat(), "period_since": first.isoformat(),
           "found": False, "problem": None, "projects": [], "daily": [], "sessions": [], "more": 0, "facts": {},
           "levels": {"chats": {}, "turns": {}}, "cost": {}, "claude_code": claude_code(start, environ)}
    try:
        with store(home) as con:
            if con is None:
                return out
            out["found"] = True
            out.update(_board(con, home, since, period))
    except StoreError as error:
        out["problem"] = str(error)
    return out


def _board(con, home: Path, since: float, period: float) -> dict:
    sessions = Sessions(con)
    turns = _turns(con, sessions, since)
    usage = _usage(con, sessions, free_check(home))
    active = {chat for chat, _, _ in turns} | {sessions.chat[sid] for sid, r in sessions.rows.items()
                                              if _num(r.get("started_at")) >= since}
    marks = _markers(con, sessions, active)
    ledger = ponytail_ledger.by_chat(ponytail_ledger.read(home), sessions.chat.get)

    daily: dict[tuple[str, str], dict] = {}

    def cell(day: str, chat: str) -> dict:
        return daily.setdefault((day, sessions.project(chat)), {"chats": 0, "busy_s": 0.0, "turns": 0, "tokens_in": 0,
                                                                "tokens_out": 0, "cost": 0.0, "unpriced": 0,
                                                                "estimated": 0})

    chats: dict[str, dict] = {}

    def chat_of(chat: str) -> dict:
        return chats.setdefault(chat, {"busy_s": 0.0, "turns": 0, "period_turns": 0, "last": 0.0,
                                       "levels": {}})

    for chat, ts, busy in turns:
        c = cell(_day(ts), chat)
        c["busy_s"] += busy
        c["turns"] += 1
        info = chat_of(chat)
        info["busy_s"] += busy
        info["turns"] += 1
        info["last"] = max(info["last"], ts + busy)
        if ts >= period:
            info["period_turns"] += 1
            level = level_at(marks.get(chat, []), ts)
            info["levels"][level] = info["levels"].get(level, 0) + 1
    for sid, row in sessions.rows.items():
        started, chat = _num(row.get("started_at")), sessions.chat[sid]
        if started < since:
            continue
        c = cell(_day(started), chat)
        c["tokens_in"] += int(_num(row.get("input_tokens")))
        c["tokens_out"] += int(_num(row.get("output_tokens")))
        kinds = usage.get(sid, ())
        c["unpriced"] += any(kind == "unknown" for kind, _ in kinds)  # sessions with a model use without a price
        c["estimated"] += any(kind == "estimated" for kind, _ in kinds)  # sessions priced by Hermes's estimate
        c["cost"] += sum(dollars or 0.0 for kind, dollars in kinds if kind != "unknown")
        if chat == sid:
            c["chats"] += 1
            chat_of(chat)["last"] = max(chat_of(chat)["last"], started)

    # projects: the six with the most busy time, then the rest as one
    totals: dict[str, list] = {}
    for (day, project), c in daily.items():
        t = totals.setdefault(project, [0.0, 0])
        t[0] += c["busy_s"]
        t[1] += c["chats"]
    ranked = sorted((p for p in totals if p != NONE), key=lambda p: (-totals[p][0], -totals[p][1], p))
    keep = set(ranked[:TOP_PROJECTS])

    def shown(project: str) -> str:
        return project if project in keep or project == NONE else OTHER
    merged: dict[tuple[str, str], dict] = {}
    for (day, project), c in daily.items():
        m = merged.setdefault((day, shown(project)), dict.fromkeys(c, 0))
        for key, value in c.items():
            m[key] += value
    names = [p for p in ranked[:TOP_PROJECTS]] + [p for p in (OTHER, NONE) if any(k[1] == p for k in merged)]
    projects = [{"id": p, "label": _label(p, names), "busy_s": round(sum(c["busy_s"] for k, c in merged.items()
                                                                         if k[1] == p)),
                 "chats": sum(c["chats"] for k, c in merged.items() if k[1] == p)} for p in names]
    out_daily = [{"day": day, "project": project, **{k: (round(v, 6) if k == "cost" else round(v) if k == "busy_s"
                                                      else v) for k, v in c.items()}}
                 for (day, project), c in sorted(merged.items())]

    # the chats of the period
    rows = []
    for chat, info in chats.items():
        if info["period_turns"] == 0 and sessions.started(chat) < period:
            continue
        members = sessions.members.get(chat, [chat])
        prices = [p for sid in members for p in usage.get(sid, ())]
        known = [d for kind, d in prices if kind != "unknown"]
        own = [sessions.rows[sid] for sid in members if sessions.rows[sid].get("source") not in JOINS]
        latest = max(own or [sessions.rows[chat]], key=lambda r: _num(r.get("started_at")))
        title = next((r.get("title") for r in sorted(own, key=lambda r: _num(r.get("started_at")))
                      if isinstance(r.get("title"), str) and r.get("title").strip()), None)
        tests = ledger.get(chat)
        rows.append({
            "id": chat, "title": (title or "")[:160], "project": shown(sessions.project(chat)),
            "started": sessions.started(chat), "last": info["last"], "busy_s": round(info["busy_s"]),
            "turns": info["turns"], "tokens_in": int(sum(_num(sessions.rows[s].get("input_tokens")) for s in members)),
            "tokens_out": int(sum(_num(sessions.rows[s].get("output_tokens")) for s in members)),
            "cost": round(sum(d or 0.0 for d in known), 6) if known else None,
            "cost_kind": cost_kind({kind for kind, _ in prices}) if prices else "unknown",
            "model": latest.get("model") or None, "source": (sessions.rows.get(chat) or {}).get("source") or None,
            "level": (marks.get(chat) or [(0, "none")])[-1][1],
            "tests": tests["tests"] if tests else None, "reuse": tests["reuse"] if tests else None,
            "reused": tests["reused"] if tests else 0, "created": tests["created"] if tests else 0,
            "open": tests["open"] if tests else None})
    rows.sort(key=lambda r: -max(r["last"], r["started"]))

    levels_chats: dict[str, int] = {}
    levels_turns: dict[str, int] = {}
    for r in rows:
        levels_chats[r["level"]] = levels_chats.get(r["level"], 0) + 1
    for info in chats.values():
        for level, n in info["levels"].items():
            levels_turns[level] = levels_turns.get(level, 0) + n

    return {"projects": projects, "daily": out_daily, "sessions": rows[:SHOWN], "more": max(0, len(rows) - SHOWN),
            "facts": _facts(rows, out_daily, period), "levels": {"chats": levels_chats, "turns": levels_turns},
            "cost": _cost(rows)}


def _facts(rows: list[dict], daily: list[dict], period: float) -> dict:
    """Per project (and "*all"): the busiest day, the longest chat, and the average busy time and cost per chat."""
    first = _day(period)
    scopes: dict[str, dict] = {}
    for scope in {"*all"} | {r["project"] for r in rows} | {d["project"] for d in daily}:
        chats = [r for r in rows if scope == "*all" or r["project"] == scope]
        by_day: dict[str, float] = {}
        for d in daily:
            if d["day"] >= first and (scope == "*all" or d["project"] == scope):
                by_day[d["day"]] = by_day.get(d["day"], 0) + d["busy_s"]
        busiest = max(by_day.items(), key=lambda kv: (kv[1], kv[0]), default=None)
        longest = max(chats, key=lambda r: r["busy_s"], default=None)
        priced = [r for r in chats if r["cost"] is not None and r["cost_kind"] != "partial"]
        scopes[scope] = {
            "chats": len(chats),
            "busiest_day": {"day": busiest[0], "busy_s": round(busiest[1])} if busiest and busiest[1] > 0 else None,
            "longest": {"id": longest["id"], "title": longest["title"], "busy_s": longest["busy_s"]}
            if longest and longest["busy_s"] > 0 else None,
            "avg_busy_s": round(sum(r["busy_s"] for r in chats) / len(chats)) if chats else None,
            "avg_cost": round(sum(r["cost"] for r in priced) / len(priced), 6) if priced else None,
            "priced": len(priced)}
    return scopes


def _cost(rows: list[dict]) -> dict:
    kinds = [r["cost_kind"] for r in rows]
    return {"known": round(sum(r["cost"] or 0.0 for r in rows), 6), "chats": len(rows),
            "free": kinds.count("free"), "estimated": kinds.count("estimated"), "actual": kinds.count("actual"),
            "unpriced": kinds.count("unknown") + kinds.count("partial")}


# --- the Claude Code lane: ponytail's own band, read only

def band_folder(environ=os.environ) -> Path:
    """Where ponytail's band in Claude Code keeps its ledger: ~/.config, also on Windows."""
    return Path(environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ponytail" / "band"


def _int(value) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def _float(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number == number and number >= 0 else 0.0  # NaN and negatives are no cost


def claude_code(since: _dt.date, environ=os.environ) -> dict | None:
    """Claude Code's sessions from ponytail's band CSVs since a day, or None when there are none. A file that cannot be
    read or parsed (a field over the csv module's limit, say) adds no row and counts as skipped."""
    folder = band_folder(environ)
    try:
        files = sorted(folder.glob("*.csv"))[:200]
    except OSError:
        return None
    if not files:
        return None
    rows, skipped = [], 0
    for file in files:
        try:
            reader = csv.DictReader(io.StringIO(file.read_text(encoding="utf-8-sig", errors="replace")))
            if not reader.fieldnames or "key" not in reader.fieldnames:  # not a band ledger
                continue
            found = list(reader)
        except (OSError, csv.Error):
            skipped += 1
            continue
        for r in found:
            started = str(r.get("started") or "")
            if not _ISO_DAY.match(started[:10]) or started[:10] < since.isoformat():
                continue
            reuse = r.get("reuse_pct")
            rows.append({"day": started[:10], "time": started[11:16], "project": str(r.get("project") or "")[:80],
                         "name": str(r.get("name") or "")[:160], "cost": _float(r.get("cost_usd")),
                         "turns": _int(r.get("turns")), "busy_s": round(_float(r.get("agent_minutes")) * 60),
                         "tokens": _int(r.get("tokens_total")), "tokens_out": _int(r.get("tokens_output")),
                         "reuse": _int(reuse) if str(reuse or "").strip() else None,
                         "open": _int(r.get("callers_open")),
                         "tests": str(r.get("tests") or "")[:40], "level": str(r.get("level") or "")[:20],
                         "model": str(r.get("model") or "")[:80]})
    rows.sort(key=lambda r: (r["day"], r["time"]), reverse=True)
    return {"folder": str(folder), "files": len(files), "skipped": skipped, "rows": rows[:2000]}


# --- the projects, the platforms and the last review and audit

def hermes_projects(home: Path) -> dict[str, str]:
    """The folders of the profile's projects in Hermes, as its Desktop sidebar and its chat's workspace picker list
    them: folder -> project name. Read only from <profile>/projects.db; empty without one or when it cannot be read."""
    path = Path(home) / "projects.db"
    if not path.is_file():
        return {}
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute("SELECT f.path, p.name FROM project_folders f JOIN projects p ON p.id = f.project_id "
                               "WHERE COALESCE(p.archived, 0) = 0 ORDER BY f.is_primary, f.added_at DESC").fetchall()
        finally:
            con.close()
    except sqlite3.Error:  # an older or a broken store: the chats' projects still show
        return {}
    return {folder.rstrip("/\\"): str(name or "") for folder, name in rows if isinstance(folder, str) and folder.strip()}


def _same(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def project_roots(home: Path, days: int = 90, now: float | None = None) -> list[dict]:
    """The git projects on this machine that this profile works in: the folders of its projects in Hermes and those its
    chats worked in over the last days. The eight with the most chats; at a tie, Hermes's projects first."""
    now = time.time() if now is None else now
    since = now - days * 86400
    counts: dict[str, int] = {}
    with store(home) as con:
        sessions = Sessions(con) if con is not None else None
    for chat in set(sessions.chat.values()) if sessions else ():
        if max(_num((sessions.rows[s]).get("started_at")) for s in sessions.members[chat]) >= since:
            project = sessions.project(chat)
            if project != NONE:
                counts[project] = counts.get(project, 0) + 1
    seen = {_same(p): p for p in counts}  # a chat's spelling of a folder wins: its review and audit are filed under it
    named = {}
    for folder, name in hermes_projects(home).items():
        named[seen.setdefault(_same(folder), folder)] = name
        counts.setdefault(seen[_same(folder)], 0)
    roots = sorted((p for p in counts if (Path(p) / ".git").exists()),
                   key=lambda p: (-counts[p], p not in named, p))[:MAX_PROJECTS]
    return [{"root": p, "label": named.get(p) or _label(p, roots), "chats": counts[p], "hermes": p in named}
            for p in roots]


def platforms(home: Path, days: int = 30, now: float | None = None) -> list[dict]:
    """Per platform (the session source) over the last days: its chats, and those that got ponytail's rules."""
    now = time.time() if now is None else now
    since = now - days * 86400
    with store(home) as con:
        if con is None:
            return []
        sessions = Sessions(con)
        active = {sessions.chat[sid] for sid, r in sessions.rows.items() if _num(r.get("started_at")) >= since
                  or _num(r.get("last_activity_at")) >= since}
        marks = _markers(con, sessions, active)
    out: dict[str, list[int]] = {}
    for chat in active:
        source = str((sessions.rows.get(chat) or {}).get("source") or "unknown")
        counts = out.setdefault(source, [0, 0])
        counts[0] += 1
        counts[1] += any(level != "off" for _, level in marks.get(chat, ()))
    return [{"source": s, "chats": c[0], "with_rules": c[1]} for s, c in sorted(out.items(), key=lambda kv: -kv[1][0])]


_GROUP = re.compile(r"^\W*(must fix|should fix|nice to have)\b", re.I)
_ITEM = re.compile(r"^\s*\d+[.)]\s+\S")
_VERDICT = re.compile(r"^\W*verdict\W+(.+)$", re.I)
_LEAN = re.compile(r"^\W*lean\W+(.+)$", re.I)
_CLEAN = ("Healthy. Nothing to fix.", "Looks good. Ship.")


def parse_reply(text: str) -> dict:
    """What a ponytail-review or ponytail-audit reply says: the numbered findings per group, the verdict and the lean
    line. Best effort: the replies are free text in a set shape."""
    counts = {"must": 0, "should": 0, "nice": 0}
    group, verdict, lean = None, None, None
    for line in text.splitlines():
        head = _GROUP.match(line)
        if head:
            group = {"must fix": "must", "should fix": "should", "nice to have": "nice"}[head.group(1).lower()]
            continue
        found = _VERDICT.match(line)
        if found and verdict is None:
            verdict, group = found.group(1).strip(" *_`"), None
            continue
        found = _LEAN.match(line)
        if found and lean is None:
            lean, group = found.group(1).strip(" *_`"), None
            continue
        if group and _ITEM.match(line):
            counts[group] += 1
    if verdict is None:
        verdict = next((clean for clean in _CLEAN if clean in text), None)
    return {**counts, "verdict": verdict[:200] if verdict else None, "lean": lean[:200] if lean else None}


def verdicts(home: Path, days: int = 365, now: float | None = None) -> dict[str, dict]:
    """Per project, the last ponytail review and audit: when, in which chat, and what its reply says."""
    now = time.time() if now is None else now
    out: dict[str, dict] = {}
    with store(home) as con:
        if con is None:
            return out
        sessions = Sessions(con)
        live = _live(_columns(con, "messages"))
        hits = con.execute("SELECT session_id, timestamp, content FROM messages WHERE role = 'user' AND "
                           f"{_HOLDS.format('content')} AND timestamp >= ?{live} ORDER BY timestamp DESC LIMIT 400",
                           (SKILL, now - days * 86400)).fetchall()
        for hit in hits:
            kind = SKILL_KIND.search(text_of(hit["content"]))
            chat = sessions.chat.get(hit["session_id"])
            if not kind or chat is None:
                continue
            project = sessions.project(chat)
            if kind.group(1) in out.get(project, {}) or len(out) > 40:
                continue
            reply = None
            for row in con.execute("SELECT role, content FROM messages WHERE session_id = ? AND timestamp > ? AND role "
                                   f"IN ('user', 'assistant'){live} ORDER BY timestamp, id LIMIT 200",
                                   (hit["session_id"], hit["timestamp"])):
                if row["role"] == "user":
                    break
                said = text_of(row["content"]).strip()
                if said:
                    reply = said  # the last reply before the next user message is the answer
            title = (sessions.rows.get(chat) or {}).get("title")
            out.setdefault(project, {})[kind.group(1)] = {
                "time": _num(hit["timestamp"]), "chat": chat, "title": title if isinstance(title, str) else None,
                "answered": reply is not None, **parse_reply(reply or "")}
    return out


def enabled(home: Path) -> bool:
    """Whether Hermes loads ponytail in this profile: plugins.enabled lists it and plugins.disabled does not."""
    cfg = board.config(Path(home))

    def listed(key: str) -> bool:
        value = board.dig(cfg, f"plugins.{key}")
        return isinstance(value, list) and ponytail.NAME in value
    return listed("enabled") and not listed("disabled")


def band(home: Path, session: str, now: float | None = None) -> dict:
    """The Desktop band for one chat: its level, the tokens of the profile's sessions active today (Hermes keeps
    tokens per session, so a session counts whole), and the chat's tests and reuse."""
    now = time.time() if now is None else now
    midnight = _midnight(_dt.date.fromtimestamp(now))
    installed = ponytail.folder(Path(home)).is_dir()
    out = {"installed": installed, "enabled": enabled(home) if installed else None, "session": None, "level": None,
           "tokens_today": {"in": 0, "out": 0}, "tests": None, "reuse": None, "reused": 0, "created": 0, "open": None,
           "found": False, "problem": None}
    try:
        with store(home) as con:
            if con is None:
                return out
            out["found"] = True
            sessions = Sessions(con)
            chat = sessions.chat.get(session)
            marks = _markers(con, sessions, {chat}) if chat else {}
    except StoreError as error:
        out["problem"] = str(error)
        return out
    for row in sessions.rows.values():
        if max(_num(row.get("started_at")), _num(row.get("last_activity_at"))) >= midnight:
            out["tokens_today"]["in"] += int(_num(row.get("input_tokens")))
            out["tokens_today"]["out"] += int(_num(row.get("output_tokens")))
    if chat:
        out["session"] = chat
        out["level"] = (marks.get(chat) or [(0, "none")])[-1][1]
        tests = ponytail_ledger.by_chat(ponytail_ledger.read(home), sessions.chat.get).get(chat)
        if tests:
            out.update(tests=tests["tests"], reuse=tests["reuse"], reused=tests["reused"], created=tests["created"],
                       open=tests["open"])
    return out
