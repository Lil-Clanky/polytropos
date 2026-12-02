"""p2-polymetis-ui: what the Polymetis view reads (polymetis_panel.py), against a small stand-in for Polymetis's own
code in a temp profile: the state and the experiment, the decisions with the router's requests, the report and its
fallback, the skills, Try a message, the files, the status line and the doctor."""

import datetime
import hashlib
import json
import time
from pathlib import Path

import pytest
import yaml

from polytropos import board
from polytropos import polymetis_panel as panel
from polytropos._shared import paths

NEW = {
    "__init__.py": "",
    "plugin.yaml": "name: polymetis\nversion: 0.3.0\n",
    "config.py": '''
import datetime
DEFAULTS = {"apply": [], "log": True, "min_score": 1.0, "max_tips": 1, "pin": [], "block": [], "local_tools": ["terminal"],
            "platform_levels": {}, "ablation": {"share": 0, "until": None}}


class Settings:
    def __init__(self, values):
        self.values = values
        for key, value in values.items():
            setattr(self, key, value)

    def to_mapping(self):
        return dict(self.values)


def parse_mapping(values):
    problems = ["%s: not a Polymetis setting" % k for k in values if k not in DEFAULTS]
    ablation = dict(values["ablation"]) if isinstance(values.get("ablation"), dict) else {}
    share = ablation.get("share", 0)
    if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 <= share <= 1:
        problems.append("ablation.share: expected a number from 0 to 1")
        ablation.pop("share")  # as Polymetis: an ablation with a problem does not run
    if isinstance(ablation.get("until"), datetime.date):
        problems.append("ablation.until: put the date in quotes, as YYYY-MM-DD")
    kept = {k: v for k, v in values.items() if k in DEFAULTS}
    kept["ablation"] = {**DEFAULTS["ablation"], **ablation}
    return Settings({**DEFAULTS, **kept}), problems
''',
    "decide.py": '''
def turn_key(chat, turn):
    return "%s:%s" % (chat, turn)


def explain(message, rows, found, platform=""):
    words = set(message.lower().replace("-", " ").split())
    ranked = []
    for r in rows:
        score = float(len(words & set((r["name"] + " " + r["description"]).lower().replace("-", " ").split())))
        if score and r["name"] not in found.block:
            ranked.append([r["name"], score])
    ranked.sort(key=lambda c: (-c[1], c[0]))
    top = ranked[0][1] if ranked else 0.0
    level = "lean" if top >= found.min_score else "none"
    tip = [n for n, s in ranked if s >= found.min_score][:found.max_tips] if level == "lean" else []
    return {"skills": [{"name": n, "score": s, "pinned": n in found.pin, "why": "tip" if n in tip else "below_min_score"}
                       for n, s in ranked],
            "level": level, "level_reason": "match" if level == "lean" else "no_match", "level_why": "words",
            "tip": tip, "tip_given": "tips" in found.apply and bool(tip), "min_score": found.min_score,
            "max_tips": found.max_tips, "scale": {"skills": len(rows), "rare_name_word": 1.9,
                                                  "rare_description_word": 1.4, "common_word": 0.7}}
''',
    "report.py": '''
def summary(rows, days=30, catalogs=None, now=None):
    used = {n for r in rows for n in r.get("used_skills") or []}
    every = sorted({n for names in (catalogs or {}).values() for n in names})
    return {"days": days, "sessions": len({r.get("chat") for r in rows}), "turns": len(rows),
            "unused": {"log_days": 20.0, "needs_days": 14, "skills": [n for n in every if n not in used]} if every else None,
            "comparison": None, "ablation_proposal": None}
''',
}

# a Polymetis before the panel contract: settings through parse_settings, no report.summary, no explain()
OLD = {
    "__init__.py": "",
    "plugin.yaml": "name: polymetis\nversion: 0.1.0\n",
    "config.py": '''
class Found:
    pass


def parse_settings(get):
    f = Found()
    f.apply, f.log, f.min_score, f.max_tips = get("apply", []), get("log", True), get("min_score", 1.0), get("max_tips", 1)
    f.pin, f.block, f.platform_levels = get("pin", []), get("block", []), get("platform_levels", {})
    f.local_tools, f.ablation_share, f.ablation_until = get("local_tools", ["terminal"]), get("ablation.share", 0), get("ablation.until")
    return f, []
''',
}

# Polymetis 0.1.0, the version hermes-pack.yaml pins: parse_settings, rank, tip and session_level, no parse_mapping or explain
RANKED = {**OLD, "catalog.py": '''
from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    category: str
''', "search.py": '''
def rank(query, skills, *, pin=(), block=frozenset(), limit=10):
    words = set(query.lower().split())
    found = [(s.name, float(len(words & set((s.name + " " + s.description).lower().split())))) for s in skills
             if s.name not in block]
    return sorted([f for f in found if f[1]], key=lambda f: (-f[1], f[0]))[:limit]
''', "decide.py": '''
def session_level(settings, *, platform, top):
    return ("lean", "match") if top >= settings.min_score else ("none", "no_match")


def tip(settings, candidates):
    return [n for n, s in candidates if s >= settings.min_score][:settings.max_tips]
'''}

SKILLS = [{"name": "git", "description": "Use git to commit and merge", "category": "dev"},
          {"name": "pdf", "description": "Read and fill PDF files", "category": "docs"},
          {"name": "plan", "description": "Plan a project step by step", "category": "work"}]


def turn_id(turn: str) -> str:
    return hashlib.sha256(turn.encode()).hexdigest()[:16]


def profile(home: Path, code: dict = NEW, settings: dict | None = None, enabled: bool = True, gateway: dict | None = None,
            rows: int = 12, now: float | None = None) -> Path:
    """A profile with Polymetis installed from `code`, its settings, a log of `rows` turns, a skill index for cli, a
    gateway's status entry (`gateway` overrides it; {} for none) and one running turn."""
    now = now or time.time()
    home.mkdir(parents=True, exist_ok=True)
    root = home / "plugins" / "polymetis"
    root.mkdir(parents=True, exist_ok=True)
    for name in set(NEW) - set(code):  # a profile's Polymetis is one version: drop what another left
        (root / name).unlink(missing_ok=True)
    for name, text in code.items():
        (root / name).write_text(text, encoding="utf-8")
    cfg = {"model": {"provider": "polytropos-router"},
           "plugins": {"enabled": ["polymetis"] if enabled else [], "entries": {"polymetis": {"settings": settings or {}}}}}
    (home / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    data = home / "plugin-data" / "agent-plugin-polymetis-1717164d"
    data.mkdir(parents=True, exist_ok=True)
    (data / "index-cli.json").write_text(json.dumps(SKILLS), encoding="utf-8")
    lines = [{"time": now - i * 3600, "session": f"s{i // 3}", "chat": f"c{i // 3}", "turn": i % 3 + 1, "turn_id": turn_id(f"t{i}"),
              "platform": "cli" if i % 2 else "telegram", "level": "lean" if i % 3 else "none", "level_reason": "match" if i % 3 else "no_match",
              "arm": "normal", "apply": ["tips"], "min_score": 1.0, "max_tips": 1,
              "candidates": [["git", 3.0 - i % 3], ["plan", 0.5]], "tip": ["git"] if i % 3 else None, "tip_given": bool(i % 3 == 1),
              "used_skills": ["git"] if i % 4 == 0 else [], "api_calls": 2, "tokens_in": 1000, "tokens_out": 100,
              "outcome": "completed" if i % 5 else "failed", "tool_errors": i % 2} for i in range(rows)]
    (data / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reversed(lines)), encoding="utf-8")
    entry = {"pid": 4242, "ppid": 1, "version": "0.3.0", "loaded_at": now - 99, "updated_at": now - 5, "serving": True,
             "ablation_ready": False, "ablation": "off", "settings": {"log": True, "apply": ["tips"]}, "problems": []}
    if gateway != {}:
        entry.update(gateway or {})
        (home / "gateway.pid").write_text(json.dumps({"pid": 4242}), encoding="utf-8")
        (data / "status.json").write_text(json.dumps({"format": 1, "processes": [entry]}), encoding="utf-8")
        (data / "live.json").write_text(json.dumps({"format": 1, "processes": [{"pid": 4242, "updated_at": now, "decisions": [
            {"time": now - 2, "chat": "cz", "turn": 1, "turn_id": turn_id("running"), "platform": "cli", "candidates": [["git", 2.0]]}],
            "sessions": [{"session": "cz", "chat": "cz", "platform": "cli", "level": "lean", "arm": "normal", "busy": True}]}]}),
            encoding="utf-8")
    trace = paths.state_dir() / board.TRACES
    trace.parent.mkdir(parents=True, exist_ok=True)
    trace.write_text(json.dumps({"time": now - 1, "turn": "t0", "profile": str(home), "slot": "ollama/qwen3:8b",
                                 "tier": "simple", "duration_ms": 900}) + "\n", encoding="utf-8")
    return home


@pytest.fixture
def home(tmp_home):
    return tmp_home / ".hermes"


def day(days: int) -> str:
    return (datetime.date.today() + datetime.timedelta(days=days)).isoformat()


def test_state_reads_the_settings_the_gateway_and_the_experiment(home):
    profile(home, settings={"apply": ["tips"], "min_scroe": 3, "ablation": {"share": 0.25, "until": day(7)}})
    s = panel.state(home)
    assert (s["installed"], s["enabled"], s["version"], s["importable"], s["mode"]) == (True, True, "0.3.0", True, "tips")
    assert s["features"]["explain"] and s["features"]["summary"] and not s["features"]["rank"]
    assert s["ablation"]["state"] == "waiting" and s["ablation"]["configured"]  # set while the gateway runs: at its next load
    assert s["gateway"]["running"] and s["gateway"]["loaded"] and not s["gateway"]["stale"]
    typo = next(p for p in s["problems"] if p["key"] == "min_scroe")
    assert typo["source"] == "settings" and typo["fix"]["command"] == "hermes config edit"
    assert s["open_sessions"]["total"] == 1 and s["index"] == {"platforms": ["cli"], "skills": 3}
    assert {"name": "subagent", "label": panel.EXTRA_PLATFORMS["subagent"]} in s["platforms"]  # [96]

    profile(home, settings={"ablation": {"share": 0.25, "until": day(7)}}, gateway={"ablation": "running"})
    assert panel.state(home)["ablation"]["state"] == "running"
    profile(home, settings={"ablation": {"share": 0.25, "until": day(-1)}})
    assert panel.state(home)["ablation"]["state"] == "ended"
    profile(home, settings={"ablation": {"share": 0, "until": None}})
    assert panel.state(home)["ablation"]["state"] == "off"


def test_an_older_polymetis_is_read_and_explained_by_hand(home):
    profile(home, code=RANKED, settings={"apply": ["tips"], "min_score": 1, "min_scroe": 3})
    mods = panel.modules(home)
    assert panel.features(mods)["rank"] and not panel.features(mods)["explain"]
    found, problems = panel.parse(mods, {"min_scroe": 3, "ablation": {"share": 0.25, "until": datetime.date(2099, 1, 31)}})
    assert problems == ["min_scroe: not a Polymetis setting", panel.UNQUOTED]
    assert panel.as_mapping(found) == {"apply": [], "log": True, "min_score": 1.0, "max_tips": 1, "pin": [], "block": [],
                                       "platform_levels": {}, "local_tools": ["terminal"],
                                       "ablation": {"share": 0.25, "until": "2099-01-31"}}
    e = panel.explain(home, "plan a git commit", "cli")
    assert [(k["name"], k["why"]) for k in e["skills"]] == [("git", "tip"), ("plan", "over_max_tips")]
    assert (e["level"], e["tip"], e["tip_given"], e["can_explain"]) == ("lean", ["git"], True, False)
    assert any(p["key"] == "min_scroe" for p in panel.state(home)["problems"])


def test_state_gives_the_update_that_moves_a_pinned_polymetis(home):
    profile(home)
    assert panel.state(home)["install"]["update"]["command"] == "hermes plugins update polymetis"
    (home / "plugins" / ".install-metadata.json").write_text(json.dumps({"polymetis": {
        "source": "https://github.com/Lil-Clanky/polymetis", "revision": "b" * 40, "pinned": True}}))
    assert panel.state(home)["install"]["update"]["command"] == panel.PACK_UPDATE
    profile(home, code=OLD)  # no rank: Try says how to move it
    with pytest.raises(panel.Unavailable, match="pack install --force"):
        panel.explain(home, "plan a git commit", "cli")


def test_a_share_polymetis_refuses_runs_no_experiment_and_says_why(home):
    profile(home, settings={"ablation": {"share": 1.5, "until": day(7)}}, gateway={"ablation": "running"})
    s = panel.state(home)
    ab = s["ablation"]
    assert (ab["state"], ab["configured"], ab["share"], ab["until"]) == ("refused", True, 1.5, day(7))  # the form shows it
    assert ab["problem"] == "ablation.share: expected a number from 0 to 1"
    assert next(p for p in s["problems"] if p["key"] == "ablation.share")["fix"] == {"place": "experiment"}

    class Ctx:
        hermes_home = home
    check = next(c for c in panel.check_polymetis(Ctx) if c.id == "ablation.share")
    assert check.status == "warn" and check.detail.startswith("No experiment runs until it is fixed")
    profile(home, settings={"ablation": {"share": 0.25, "until": day(7)}}, gateway={"ablation": "running"})
    assert panel.state(home)["ablation"]["problem"] is None


def test_an_unquoted_end_date_is_a_problem_with_its_fix(home):
    profile(home)
    text = (home / "config.yaml").read_text(encoding="utf-8")
    (home / "config.yaml").write_text(text.replace("settings: {}", f"settings:\n          ablation: {{share: 0.25, until: {day(7)}}}"), encoding="utf-8")
    problem = next(p for p in panel.state(home)["problems"] if p["key"] == "ablation.until")
    assert problem["fix"] == {"quote_until": day(7)}


def test_not_installed_and_off(home):
    home.mkdir(parents=True)
    s = panel.state(home)
    assert (s["installed"], s["enabled"], s["mode"]) == (False, False, "off")
    assert s["install"]["command"] == "hermes plugins install Lil-Clanky/polymetis --enable"  # [102]
    assert panel.status_line(home) == "Polymetis: not installed in this profile"
    profile(home, enabled=False)
    assert panel.state(home)["mode"] == "off" and "off in this profile" in panel.status_line(home)


@pytest.mark.parametrize("pinned, command", [(True, panel.PACK_UPDATE), (False, panel.UPDATE), (None, panel.UPDATE)])
def test_the_update_command_follows_hermess_install_record(home, pinned, command):
    """A pack install pins Polymetis, and hermes plugins update refuses a pinned plugin."""
    home.mkdir(parents=True)
    if pinned is not None:
        (home / "plugins").mkdir()
        (home / "plugins" / ".install-metadata.json").write_text(json.dumps({"polymetis": {
            "pinned": pinned, "revision": "a" * 40, "source": "https://github.com/Lil-Clanky/polymetis.git"}}))
    update = panel.state(home)["install"]["update"]
    assert update["command"] == command and bool(update["note"]) == (command == panel.PACK_UPDATE)
    assert panel.state(home)["install"]["reinstall"] == "hermes plugins install Lil-Clanky/polymetis --force"


def test_decisions_join_running_turns_and_the_routers_requests(home):
    profile(home)
    d = panel.decisions(home, {}, days=7, limit=5)
    assert d["running"] == 1 and d["rows"][0]["live"] and d["total"] == 13 and d["more"]
    newest = d["rows"][1]
    assert newest["turn_id"] == turn_id("t0") and len(newest["requests"]) == 1 and newest["requests"][0]["local"] in (True, False)
    assert set(newest) <= set(panel.LOG_FIELDS) | {"live", "key", "requests", "route"}  # names, scores and counts only
    page = panel.decisions(home, {}, days=7, skip=10, limit=5)
    assert len(page["rows"]) == 3 and not page["more"]
    assert panel.decisions(home, {"tip": "sent"}, days=7)["total"] == 4
    assert panel.decisions(home, {"outcome": "running"}, days=7)["total"] == 1
    assert d["facets"]["platforms"] == ["cli", "telegram"] and "failed" in d["facets"]["outcomes"]


def test_answered_by_names_the_routed_model_not_auto(home):
    now = time.time()
    profile(home, now=now)
    data = home / "plugin-data" / "agent-plugin-polymetis-1717164d"
    with open(data / "decisions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"time": now - 10, "chat": "cx", "turn": 1, "turn_id": turn_id("tx"), "platform": "cli",
                            "provider": "polytropos-router", "model": "auto", "answered_by": ["auto"],
                            "outcome": "completed"}) + "\n")
    line = {"time": now - 9, "turn": "tx", "profile": str(home), "tier": "simple"}
    with open(paths.state_dir() / board.TRACES, "a", encoding="utf-8") as f:
        for extra in ({"slot": "freellmapi/auto", "served_by": "google/gemini-2.5-flash"}, {"slot": None},
                      {"slot": "freellmapi/auto", "served_by": "cache"}):
            f.write(json.dumps({**line, **extra}) + "\n")
    d = panel.decisions(home, {}, days=7)
    rows = {r.get("turn_id"): r for r in d["rows"]}
    assert rows[turn_id("tx")]["answered_by"] == ["google/gemini-2.5-flash", "freellmapi/auto"]
    assert rows[turn_id("t0")]["answered_by"] == ["ollama/qwen3:8b"]  # a local request: its slot
    assert next(r for r in d["rows"] if r["live"]).get("answered_by") in (None, [])  # a running turn has none yet


def test_a_requests_local_mark_follows_a_config_change(home):
    profile(home)
    assert panel.requests_by_turn(home)[turn_id("t0")][0]["local"] is False  # no ollama upstream yet
    cfg = yaml.safe_load((home / "config.yaml").read_text(encoding="utf-8"))
    cfg["plugins"]["entries"]["polytropos-router"] = {
        "upstreams": {"ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True}},
        "routes": {"simple": ["ollama/qwen3:8b"], "complex": ["ollama/qwen3:8b"]}}
    (home / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    assert panel.requests_by_turn(home)[turn_id("t0")][0]["local"] is True  # the cache filled anew


def test_a_request_opens_in_the_routing_log_only_from_its_first_page(home):
    now = time.time()
    profile(home, now=now)

    def line(turn, t):
        return json.dumps({"time": t, "turn": turn, "profile": str(home), "slot": "ollama/qwen3:8b", "tier": "simple"}) + "\n"
    # t1's request, then a page of newer ones: the routing log's first page ends just after it
    others = [line(f"other{i}", now - 400 + i) for i in range(panel.LOG_PAGE - 1)]
    (paths.state_dir() / board.TRACES).write_text(line("t1", now - 500) + "".join(others) + line("t0", now - 1), encoding="utf-8")
    rows = {r.get("turn_id"): r for r in panel.decisions(home, {}, days=7)["rows"]}
    assert rows[turn_id("t0")]["requests"][0]["on_first_page"] is True
    assert rows[turn_id("t1")]["requests"][0]["on_first_page"] is False


def test_the_report_is_polymetis_own_and_counts_here_for_an_older_one(home):
    profile(home)
    r = panel.report(home, 7)
    assert r["source"] == "polymetis" and r["summary"]["unused"]["skills"] == ["pdf", "plan"]
    assert len(r["extras"]["per_day"]) == 7 and r["extras"]["best_scores"]["bins"]
    profile(home, code=OLD)
    r = panel.report(home, 7)
    tips = r["summary"]["tips"]
    assert r["source"] == "polytropos" and r["summary"]["comparison"] is None
    assert (tips["matched"], tips["sent"], tips["not_sent"]) == (8, 4, 4)  # [84] sent and not sent apart


def test_skills_are_checked_against_the_index(home):
    profile(home, settings={"pin": ["git", "ghost"], "block": ["git"]})
    by_name = {k["name"]: k for k in panel.skills_table(home, 30)["skills"]}
    assert by_name["git"]["pinned"] and by_name["git"]["blocked"] and by_name["git"]["pin_without_effect"]
    assert by_name["ghost"]["in_index"] is False and by_name["pdf"]["in_index"] is True
    assert by_name["git"]["loaded"] == 3 and by_name["git"]["candidate"] == 12


def test_explain_ranks_a_message_and_keeps_nothing(home):
    profile(home, settings={"apply": ["tips"]})
    log = home / "plugin-data" / "agent-plugin-polymetis-1717164d" / "decisions.jsonl"
    before = log.read_bytes()
    e = panel.explain(home, "commit with git", "cli", {"min_score": 1})
    assert e["skills"][0]["name"] == "git" and e["tip"] == ["git"] and e["tip_given"]
    assert (e["index"], e["index_skills"], e["can_explain"], e["min_score"]) == ("cli", 3, True, 1)
    assert log.read_bytes() == before
    assert panel.explain(home, "commit with git", "telegram")["index"] == "all"  # no index for it: every platform's
    profile(home, code=OLD)
    with pytest.raises(panel.Unavailable):
        panel.explain(home, "commit with git")


def test_files_and_clearing_the_log(home):
    profile(home)
    kinds = {f["name"]: f["kind"] for f in panel.files(home)["files"]}
    assert kinds == {"decisions.jsonl": "log", "index-cli.json": "index", "live.json": "status", "status.json": "status"}
    assert panel.clear_decisions(home) == {"deleted": ["decisions.jsonl", "live.json"], "failed": []}
    assert [f["name"] for f in panel.files(home)["files"]] == ["index-cli.json", "status.json"]
    assert panel.decisions(home, {}, days=7)["total"] == 0


def test_status_line_and_doctor(home):
    profile(home, settings={"apply": ["tips", "local_tools"], "ablation": {"share": 0.25, "until": day(7)}})
    line = panel.status_line(home)
    assert line.startswith("Polymetis 0.3.0: on, tips and smaller local requests") and "experiment waiting" in line

    class Ctx:
        hermes_home = home
    ids = {c.id for c in panel.check_polymetis(Ctx)}
    assert "ablation" in ids
    profile(home, enabled=False)
    assert [c.id for c in panel.check_polymetis(Ctx)] == ["off"]
