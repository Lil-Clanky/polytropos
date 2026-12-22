"""The Ponytail view's numbers from Hermes's session store (docs/dev/ponytail.md): chats, busy time, tokens, cost,
levels, the Claude Code lane, the last review and audit, and the Desktop band."""

import datetime as dt
import json
import sqlite3

import pytest

from polytropos import ponytail_board as pb
from polytropos import ponytail_ledger

TODAY = dt.date(2026, 12, 2)
NOW = dt.datetime(2026, 12, 2, 15, 0).timestamp()


def at(hour: int, minute: int = 0, second: int = 0, days_back: int = 0) -> float:
    return dt.datetime.combine(TODAY - dt.timedelta(days=days_back), dt.time(hour, minute, second)).timestamp()


SCHEMA = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, model TEXT, parent_session_id TEXT, started_at REAL,
  ended_at REAL, end_reason TEXT, input_tokens INTEGER, output_tokens INTEGER, cwd TEXT, git_repo_root TEXT,
  billing_provider TEXT, billing_base_url TEXT, estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT,
  title TEXT, last_activity_at REAL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT,
  timestamp REAL NOT NULL, _compressed_summary INTEGER NOT NULL DEFAULT 0, api_content TEXT,
  active INTEGER NOT NULL DEFAULT 1, compacted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE session_model_usage (session_id TEXT, model TEXT, billing_provider TEXT NOT NULL DEFAULT '',
  billing_base_url TEXT NOT NULL DEFAULT '', estimated_cost_usd REAL NOT NULL DEFAULT 0,
  actual_cost_usd REAL NOT NULL DEFAULT 0, cost_status TEXT);
"""


def make_store(home, sessions=(), messages=(), usage=()):
    home.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(home / "state.db")
    con.executescript(SCHEMA)
    for table, rows in (("sessions", sessions), ("messages", messages), ("session_model_usage", usage)):
        for row in rows:
            con.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                        tuple(row.values()))
    con.commit()
    con.close()


def session(sid, start, **kw):
    return {"id": sid, "source": "cli", "started_at": start, "input_tokens": 0, "output_tokens": 0, **kw}


def msg(sid, role, ts, content="hello", api=None):
    return {"session_id": sid, "role": role, "timestamp": ts, "content": content, "api_content": api}


def marker(level):
    return f"PONYTAIL MODE ACTIVE — level: {level}\n\nrules" if level != "off" else "PONYTAIL MODE OFF"


def world(home):
    """Chat a1 (alpha, today): compressed into a2, with a subagent a3. Chat b1 (beta, yesterday): one long turn."""
    make_store(home, sessions=[
        session("a1", at(10), git_repo_root="/w/alpha", end_reason="compression", input_tokens=1000,
                output_tokens=200, title="Fix the login", model="m1"),
        session("a2", at(11), parent_session_id="a1", cwd="/w/alpha/sub", git_repo_root="/w/alpha", input_tokens=500,
                output_tokens=100, model="m2"),
        session("a3", at(11, 1), parent_session_id="a2", source="subagent", input_tokens=300, output_tokens=50,
                billing_provider="anthropic", estimated_cost_usd=0.01),
        session("b1", at(20, days_back=1), source="telegram", cwd="/w/beta", input_tokens=100, output_tokens=10),
        session("old", at(9, days_back=200), cwd="/w/alpha", input_tokens=7, output_tokens=7),
    ], messages=[
        msg("a1", "user", at(10), api=marker("full")), msg("a1", "assistant", at(10, 5)), msg("a1", "tool", at(10, 6)),
        msg("a1", "assistant", at(10, 10)), msg("a1", "user", at(10, 30)), msg("a1", "assistant", at(10, 31)),
        msg("a2", "user", at(11), "[CONTEXT COMPACTION] earlier turns"),
        msg("a2", "user", at(11, 0, 30), api="\x00json:" + json.dumps([{"type": "text", "text": marker("ultra")}])),
        msg("a2", "assistant", at(11, 5)),
        msg("a3", "user", at(11, 1)), msg("a3", "assistant", at(11, 4)),  # a subagent works inside the turn
        msg("b1", "user", at(20, days_back=1), api=marker("off")), msg("b1", "assistant", at(23, 30, days_back=1)),
    ], usage=[
        {"session_id": "a1", "model": "m1", "billing_provider": "openrouter",
         "billing_base_url": "https://openrouter.ai/api/v1", "actual_cost_usd": 0.02, "cost_status": "actual"},
        {"session_id": "a2", "model": "m2", "billing_provider": "custom", "billing_base_url": "http://localhost:11434/v1"},
        {"session_id": "b1", "model": "x", "billing_provider": "openai", "cost_status": "unknown"},
    ])


def test_without_a_session_store_the_board_says_so(tmp_home):
    view = pb.view(tmp_home / ".hermes", 30, now=NOW, environ={"XDG_CONFIG_HOME": str(tmp_home / "cfg")})
    assert view["found"] is False and view["problem"] is None and view["sessions"] == [] and view["daily"] == []
    assert view["today"] == "2026-12-02" and view["claude_code"] is None


def test_a_broken_store_is_a_problem_not_a_crash(tmp_home):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "state.db").write_bytes(b"this is not a database at all" * 50)
    view = pb.view(home, 30, now=NOW, environ={})
    assert view["found"] is True and "could not" in view["problem"]


def test_chats_busy_time_tokens_and_cost_per_day_and_project(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    view = pb.view(home, 7, now=NOW, environ={})
    assert view["found"] and view["problem"] is None and view["since"] == "2026-09-10"  # 84 days for the honeycomb
    rows = {(d["day"], d["project"]): d for d in view["daily"]}
    alpha = rows[("2026-12-02", "/w/alpha")]
    assert (alpha["chats"], alpha["turns"], alpha["busy_s"]) == (1, 3, 600 + 60 + 270)
    assert (alpha["tokens_in"], alpha["tokens_out"]) == (1800, 350)  # the subagent's tokens count, not its time
    assert alpha["cost"] == pytest.approx(0.03) and alpha["unpriced"] == 0  # Ollama free, the estimate counted
    assert alpha["estimated"] == 1  # the subagent's price is Hermes's estimate, so the day's cost is "about"
    beta = rows[("2026-12-01", "/w/beta")]
    assert (beta["chats"], beta["busy_s"], beta["unpriced"]) == (1, pb.BUSY_CAP_S, 1)  # 3.5 h left open: two hours
    assert beta["estimated"] == 0
    assert "/w/alpha" in {p["id"] for p in view["projects"]} and ("2026-06-15", "/w/alpha") not in rows


def test_the_sessions_list_follows_each_chat_through_its_continuation(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    sessions = pb.view(home, 30, now=NOW, environ={})["sessions"]
    assert [s["id"] for s in sessions] == ["a1", "b1"]
    a, b = sessions
    assert a["title"] == "Fix the login" and a["turns"] == 3 and a["busy_s"] == 930 and a["model"] == "m2"
    assert a["level"] == "ultra" and a["cost_kind"] == "estimated" and a["cost"] == pytest.approx(0.03)
    assert b["level"] == "off" and b["cost"] is None and b["cost_kind"] == "unknown" and b["source"] == "telegram"


def test_messages_hermes_no_longer_counts_are_left_out(tmp_home):
    """A rewind, an edit or a regenerate archives the messages it replaces (active 0): no turn, no level. A compression
    keeps the ones it summed up (compacted 1), and Hermes still counts those."""
    home = tmp_home / ".hermes"
    world(home)
    con = sqlite3.connect(home / "state.db")
    con.executemany("INSERT INTO messages (session_id, role, content, timestamp, api_content, active, compacted) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)", [
                        ("a2", "user", "edited away", at(11, 10), marker("lite"), 0, 0),
                        ("a2", "assistant", "replaced", at(11, 12), None, 0, 0),
                        ("b1", "user", "summed up", at(23, 40, days_back=1), None, 0, 1),
                        ("b1", "assistant", "summed up", at(23, 45, days_back=1), None, 0, 1)])
    con.commit()
    con.close()
    a, b = pb.view(home, 30, now=NOW, environ={})["sessions"]
    assert (a["turns"], a["busy_s"], a["level"]) == (3, 930, "ultra") and b["turns"] == 2
    assert pb.band(home, "a2", now=NOW)["level"] == "ultra"
    assert pb._live(set()) == "" and pb._live({"active"}) == " AND active = 1"  # older stores


def test_levels_count_per_chat_and_per_turn(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    levels = pb.view(home, 30, now=NOW, environ={})["levels"]
    assert levels["chats"] == {"ultra": 1, "off": 1}
    assert levels["turns"] == {"full": 2, "ultra": 1, "off": 1}


def test_facts_and_cost_summary(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    view = pb.view(home, 30, now=NOW, environ={})
    facts = view["facts"]["*all"]
    assert facts["busiest_day"] == {"day": "2026-12-01", "busy_s": pb.BUSY_CAP_S}
    assert facts["longest"]["id"] == "b1" and facts["chats"] == 2 and facts["priced"] == 1
    assert view["cost"] == {"known": pytest.approx(0.03), "chats": 2, "free": 0, "estimated": 1, "actual": 0,
                            "unpriced": 1}


def test_the_router_is_free_only_when_every_upstream_is(tmp_home):
    free = pb.free_check(tmp_home / ".hermes")
    assert free("ollama", "") and free("custom", "http://127.0.0.1:11434/v1") and free("x", "http://[::1]:11434")
    assert not free("openrouter", "https://openrouter.ai/api/v1")
    assert pb.price({"billing_provider": "anthropic", "cost_status": "included"}, free) == ("included", 0.0)
    assert pb.price({"billing_provider": "anthropic", "cost_status": "estimated"}, free) == ("estimated", 0.0)
    assert pb.price({"billing_provider": "anthropic"}, free) == ("unknown", None)  # never an invented price
    assert pb.cost_kind({"free", "unknown"}) == "unknown" and pb.cost_kind({"actual", "unknown"}) == "partial"


def test_tests_and_reuse_come_from_the_ledger_through_the_chat(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    for line in ({"t": at(10, 7), "s": "a1", "k": "edit", "new": ["n1"], "used": ["u1", "u2"], "open": 2},
                 {"t": at(11, 2), "s": "a3", "k": "test", "ok": True, "passed": 12, "failed": 0}):
        ponytail_ledger._append(home, line)
    a = pb.view(home, 30, now=NOW, environ={})["sessions"][0]
    assert a["tests"]["state"] == "pass" and a["tests"]["passed"] == 12 and (a["reused"], a["created"]) == (2, 1)
    assert a["reuse"] == 67 and a["open"] == 2
    assert pb.band(home, "a2", now=NOW)["open"] == 2  # the band of the chat's continuation


def test_the_claude_code_lane_reads_ponytails_band_files(tmp_home):
    band = tmp_home / "cfg" / "ponytail" / "band"
    band.mkdir(parents=True)
    (band / "2026-12.csv").write_text(
        "key,started,project,name,cost_usd,turns,agent_minutes,tokens_total,tokens_output,reuse_pct,reused,new,"
        "callers_open,tests,level,model\n"
        'k1,2026-12-02 09:15,alpha,"Fix it, quickly",0.42,7,12.5,120000,3000,40,2,3,1,12 passed,full,claude-x\n'
        "k2,2026-01-02 09:15,old,old,1,1,1,1,1,,0,0,0,not run,full,claude-x\n"
        "k3,not a date,x,x,1,1,1,1,1,,0,0,0,,full,\n", encoding="utf-8")
    lane = pb.claude_code(dt.date(2026, 9, 9), {"XDG_CONFIG_HOME": str(tmp_home / "cfg")})
    assert lane["files"] == 1 and lane["skipped"] == 0 and len(lane["rows"]) == 1
    row = lane["rows"][0]
    assert row["name"] == "Fix it, quickly" and row["busy_s"] == 750 and row["cost"] == 0.42 and row["reuse"] == 40
    assert row["day"] == "2026-12-02" and row["time"] == "09:15" and row["tests"] == "12 passed" and row["open"] == 1
    assert pb.claude_code(dt.date(2026, 9, 9), {"XDG_CONFIG_HOME": str(tmp_home / "none")}) is None
    # a file the csv module cannot parse (a field over its limit) is skipped and counted; the others still read
    (band / "2026-11.csv").write_text("key,started,name\nk9,2026-11-30 10:00," + "x" * 200_000 + "\n", encoding="utf-8")
    lane = pb.claude_code(dt.date(2026, 9, 9), {"XDG_CONFIG_HOME": str(tmp_home / "cfg")})
    assert (lane["files"], lane["skipped"], len(lane["rows"])) == (2, 1, 1)


REVIEW = """Must fix
1. The feed crashes on every request.
2. Missing auth check.

Should fix
1. No test for the parser.

Verdict: fix 1 first.
Lean: cut the cache layer."""


def test_a_review_reply_parses_best_effort():
    got = pb.parse_reply(REVIEW)
    assert (got["must"], got["should"], got["nice"]) == (2, 1, 0)
    assert got["verdict"] == "fix 1 first." and got["lean"] == "cut the cache layer."
    assert pb.parse_reply("Looks good. Ship.")["verdict"] == "Looks good. Ship."
    assert pb.parse_reply("")["verdict"] is None


def test_the_last_review_and_audit_per_project(tmp_home):
    home = tmp_home / ".hermes"
    prompt = "Load and follow the Hermes plugin skill `ponytail:ponytail-{}`. Review it."
    archived = {"active": 0}  # a regenerate replaced it
    make_store(home, sessions=[session("r1", at(9), git_repo_root="/w/alpha", title="Review")], messages=[
        msg("r1", "user", at(9), prompt.format("review")), msg("r1", "assistant", at(9, 1), "Working on it"),
        msg("r1", "assistant", at(9, 3), REVIEW), msg("r1", "assistant", at(9, 5), "Verdict: an answer replaced.") | archived,
        msg("r1", "user", at(9, 30), prompt.format("audit")), msg("r1", "assistant", at(9, 40), "Healthy. Nothing to fix."),
        msg("r1", "user", at(9, 50), prompt.format("audit")) | archived])
    got = pb.verdicts(home, now=NOW)["/w/alpha"]
    assert got["review"]["must"] == 2 and got["review"]["chat"] == "r1" and got["review"]["answered"] is True
    assert got["review"]["verdict"] == "fix 1 first."
    assert got["audit"]["verdict"] == "Healthy. Nothing to fix." and got["audit"]["time"] == at(9, 30)


def test_the_band_gives_a_chats_level_and_todays_tokens(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    band = pb.band(home, "a2", now=NOW)
    assert band["session"] == "a1" and band["level"] == "ultra" and band["tokens_today"] == {"in": 1800, "out": 350}
    assert band["installed"] is False  # the Desktop band shows nothing without ponytail
    (home / "plugins" / "ponytail").mkdir(parents=True)
    assert pb.band(home, "nope", now=NOW)["level"] is None and pb.band(home, "", now=NOW)["installed"] is True
    assert pb.band(tmp_home / "nothing", "a1", now=NOW)["found"] is False


def test_the_band_counts_the_sessions_active_today(tmp_home):
    """A session that started before midnight and goes on today counts; one that ended yesterday does not."""
    home = tmp_home / ".hermes"
    make_store(home, sessions=[
        session("late", at(23, days_back=1), last_activity_at=at(1), input_tokens=40, output_tokens=4),
        session("done", at(9, days_back=1), last_activity_at=at(22, days_back=1), input_tokens=7, output_tokens=7)])
    assert pb.band(home, "", now=NOW)["tokens_today"] == {"in": 40, "out": 4}


def test_the_band_says_whether_hermes_loads_ponytail(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    assert pb.band(home, "a1", now=NOW)["enabled"] is None  # not installed: nothing to turn on
    (home / "plugins" / "ponytail").mkdir(parents=True)
    assert pb.band(home, "a1", now=NOW)["enabled"] is False  # installed, but plugins.enabled does not list it
    (home / "config.yaml").write_text("plugins:\n  enabled: [ponytail]\n", encoding="utf-8")
    assert pb.band(home, "a1", now=NOW)["enabled"] is True and pb.enabled(home) is True
    (home / "config.yaml").write_text("plugins:\n  enabled: [ponytail]\n  disabled: [ponytail]\n", encoding="utf-8")
    assert pb.band(home, "a1", now=NOW)["enabled"] is False


def test_project_roots_are_the_git_projects_on_this_machine(tmp_home):
    home = tmp_home / ".hermes"
    repo = tmp_home / "repo"
    (repo / ".git").mkdir(parents=True)
    make_store(home, sessions=[session("p1", NOW - 3600, cwd=str(repo)), session("p2", NOW - 3600, cwd="/nowhere"),
                               session("p3", NOW - 100 * 86400, cwd=str(repo))])
    assert pb.project_roots(home, now=NOW) == [{"root": str(repo), "label": "repo", "chats": 1, "hermes": False}]


def projects_db(home, projects):
    """Hermes's projects.db, in the schema of hermes_cli/projects_db.py: (name, archived, folders) per project."""
    con = sqlite3.connect(home / "projects.db")
    con.executescript("""
CREATE TABLE projects (id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, description TEXT, icon TEXT,
  color TEXT, board_slug TEXT, primary_path TEXT, created_at INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
CREATE TABLE project_folders (project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE, path TEXT NOT NULL,
  label TEXT, is_primary INTEGER NOT NULL DEFAULT 0, added_at INTEGER NOT NULL, PRIMARY KEY (project_id, path));
""")
    for i, (name, archived, folders) in enumerate(projects):
        con.execute("INSERT INTO projects (id, slug, name, created_at, archived) VALUES (?, ?, ?, 1, ?)",
                    (f"p{i}", f"p{i}", name, archived))
        for j, folder in enumerate(folders):
            con.execute("INSERT INTO project_folders (project_id, path, is_primary, added_at) VALUES (?, ?, ?, ?)",
                        (f"p{i}", folder, int(j == 0), j))
    con.commit()
    con.close()


def test_the_profiles_projects_in_hermes_join_the_chats_projects(tmp_home):
    """[55] The ledger lists the profile's projects in Hermes too, under their names, even before a chat works there.
    An archived project, a folder without git and a broken projects.db leave the chats' projects as they are."""
    home = tmp_home / ".hermes"
    repo, web, gone, plain = (tmp_home / name for name in ("repo", "web", "gone", "plain"))
    for folder in (repo, web, gone):
        (folder / ".git").mkdir(parents=True)
    plain.mkdir()
    make_store(home, sessions=[session("p1", NOW - 3600, cwd=str(repo))])
    projects_db(home, [("Polytropos", 0, [str(repo) + "/"]), ("Website", 0, [str(web), str(plain)]), ("Old", 1, [str(gone)])])
    assert pb.hermes_projects(home) == {str(repo): "Polytropos", str(web): "Website", str(plain): "Website"}
    assert pb.project_roots(home, now=NOW) == [{"root": str(repo), "label": "Polytropos", "chats": 1, "hermes": True},
                                              {"root": str(web), "label": "Website", "chats": 0, "hermes": True}]
    (home / "projects.db").write_bytes(b"not a database" * 100)
    assert pb.hermes_projects(home) == {}
    assert pb.project_roots(home, now=NOW) == [{"root": str(repo), "label": "repo", "chats": 1, "hermes": False}]


def test_platforms_count_the_chats_that_got_the_rules(tmp_home):
    home = tmp_home / ".hermes"
    world(home)
    rows = {r["source"]: r for r in pb.platforms(home, now=NOW)}
    assert rows["cli"] == {"source": "cli", "chats": 1, "with_rules": 1}
    assert rows["telegram"] == {"source": "telegram", "chats": 1, "with_rules": 0}  # OFF is no rules
