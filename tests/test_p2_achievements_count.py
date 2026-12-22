"""P2-achievements (docs/dev/achievements.md): badges, levels and unlocks counted only from the tally, the traces,
rtk's ledger and the graphify graphs, kept with their time and never going back, and the news that the dashboard and
the Desktop announce once."""

import datetime as dt
import json
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

from polytropos import achievements as ach
from polytropos._shared import tallyfile

NOW = dt.datetime(2026, 12, 2, 18, 0).timestamp()  # local time, as the tally's days
TODAY = dt.date(2026, 12, 2)
D0, D1 = TODAY - dt.timedelta(days=2), TODAY - dt.timedelta(days=1)


def stamp(day: dt.date, hour: int = 12) -> str:
    return dt.datetime.combine(day, dt.time(hour)).astimezone().isoformat(timespec="seconds")


def iso(when: float) -> str:
    return dt.datetime.fromtimestamp(when).astimezone().isoformat(timespec="seconds")


def tokens(local_in=0, local_out=0) -> dict:
    return {"local": {"in": local_in, "out": local_out, "est_in": 0, "unknown": 0},
            "cloud": {"in": 0, "out": 0, "est_in": 0, "unknown": 0}}


def write_tally(state: Path, profile: str, days: dict, owner: str | None = None) -> None:
    file = tallyfile.path(profile, state)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"v": 1, "profile": owner or profile, "streak": 0, "days": days}))


def write_traces(state: Path, lines: list[dict]) -> None:
    file = state / "router-traces.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("".join(json.dumps(line) + "\n" for line in lines))


def no_rtk(home):
    return {"saved": None, "scope": None, "problem": "rtk is not installed."}


NO_GRAPHS = "This Polytropos cannot read graphify's graphs yet."


def no_graphs(home):
    return {"fresh": None, "problem": NO_GRAPHS}


@pytest.fixture
def profile(tmp_path):
    home = tmp_path / "home"
    (home / "plugins" / "polytropos-router").mkdir(parents=True)  # the router, installed in this profile
    (home / "plugins" / "polytropos-router" / "plugin.yaml").write_text("name: polytropos-router\n")
    return home, tmp_path / "state"


def look(home: Path, state: Path, now: float = NOW, gain=no_rtk, graphs=no_graphs) -> dict:
    return ach.view(home, state=state, now=now, gain=gain, graphs=graphs)


def badge(view: dict, badge_id: str) -> dict:
    return next(a for a in view["achievements"] if a["id"] == badge_id)


def unlocks(view: dict) -> list[tuple]:
    return [(u.get("id") or f"level {u['level']}", u.get("tier"), u["at"]) for u in sorted(view["recent"],
                                                                                        key=lambda u: u["n"])]


DAY0 = {"requests": 4, "local": 2, "cloud": 1, "failed": 1, "tokens": tokens(6000, 1000),
        "served_by": {"ollama/qwen3:8b": 2, "groq/llama-3.3-70b": 1}, "providers": {"ollama": 2, "groq": 1},
        "models": {"auto": 3, "local": 1}, "memory": {"stripped": 1, "dropped": 0}, "ponytail_stripped": 2,
        "local_streak": 2, "first": stamp(D0, 9), "last": stamp(D0, 17)}
DAY1 = {"requests": 2, "local": 2, "tokens": tokens(3000, 500),
        "served_by": {"llamacpp/gemma-3-4b": 1, "ollama/qwen3:8b": 1}, "providers": {"llamacpp": 1, "ollama": 1},
        "models": {"auto": 2}, "ponytail_stripped": 2, "local_streak": 4, "first": stamp(D1, 10), "last": stamp(D1, 11)}


def test_the_catalog_has_hermes_tiers_and_its_four_model_badges():
    assert ach.TIERS == ("Copper", "Silver", "Gold", "Diamond", "Olympian")
    assert len({b.id for b in ach.CATALOG}) == len(ach.CATALOG) == 17
    for b in ach.CATALOG:
        assert list(b.tiers) == sorted(set(b.tiers)) and len(b.tiers) == 5
        assert b.source in ("tally", "trace", "rtk", "graphify")
    hermes = {b.id: (b.name, b.category, b.tiers) for b in ach.CATALOG[:4]}
    assert hermes == {  # as plugins/hermes-achievements has them
        "open_weights_pilgrim": ("Open Weights Pilgrim", "Model Lore", (1, 3, 10, 30, 100)),
        "five_model_flight": ("Five-Model Flight", "Model Lore", (5, 10, 20, 40, 80)),
        "multi_model_mage": ("Multi-Model Mage", "Model Lore", (10, 20, 40, 80, 160)),
        "provider_polyglot": ("Provider Polyglot", "Model Lore", (2, 3, 5, 8, 12))}


def test_levels_come_with_xp_and_have_a_rank():
    assert [ach.xp_for(level) for level in (1, 2, 3, 5, 10)] == [0, 50, 283, 1600, 12150]
    assert ach.level_of(0) == {"level": 1, "rank": "Deckhand", "xp": 0, "floor": 0, "next": 50, "to_next": 50,
                               "next_rank": "Oarsman", "pct": 0}
    assert ach.level_of(49)["level"] == 1 and ach.level_of(50)["level"] == 2
    assert ach.level_of(200)["pct"] == (200 - 50) * 100 // (283 - 50)
    assert ach.rank(20) == ach.rank(31) == "Polytropos"
    held = ach.level_of(10, at_least=3)  # a level once reached stays, also when the XP behind it is lost
    assert (held["level"], held["rank"], held["pct"], held["to_next"]) == (3, "Lookout", 0, ach.xp_for(4) - 10)


def test_a_profile_without_records_has_every_badge_locked(profile):
    home, state = profile
    view = look(home, state)
    assert view["level"]["level"] == 1 and view["level"]["xp"] == 0 and view["level"]["rules"][0]["xp"] == 3
    assert (view["unlocked"], view["total"], view["recent"], view["news"], view["since"]) == (0, 85, [], [], None)
    assert view["recording"] is True and view["router"] is True
    assert view["activity"] == {"days": 84, "active": 0, "streak": 0, "longest": 0}
    quota = badge(view, "quota_saver")
    assert (quota["value"], quota["tier"], quota["next_tier"], quota["next_threshold"], quota["pct"]) == \
        (0, None, "Copper", 1, 0)
    assert badge(view, "output_trimmer")["note"] == "rtk is not installed." and not badge(view, "output_trimmer")[
        "available"]
    maker = badge(view, "mapmaker")
    assert (maker["value"], maker["available"], maker["note"]) == (0, False, NO_GRAPHS)
    assert json.loads(ach.path(home).read_text())["seen"] == 0


def test_the_tally_unlocks_tiers_on_the_day_they_were_crossed(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1})
    view = look(home, state)
    last0, last1 = stamp(D0, 17), stamp(D1, 11)
    assert unlocks(view) == [
        ("provider_polyglot", "Copper", last0), ("quota_saver", "Copper", last0), ("many_ways", "Copper", last0),
        ("long_voyage", "Copper", last0), ("privacy_keeper", "Copper", last0), ("lean_ponytail", "Copper", last0),
        ("provider_polyglot", "Silver", last1), ("home_grown", "Copper", last1), ("home_majority", "Copper", last1)]
    values = {a["id"]: a["value"] for a in view["achievements"]}
    assert values == {"open_weights_pilgrim": 0, "five_model_flight": 3, "multi_model_mage": 3,
                      "provider_polyglot": 3, "quota_saver": 4, "home_grown": 10_500, "unbroken_hearth": 4,
                      "home_majority": 2, "free_lunch": 0, "many_ways": 1, "fallback_survivor": 0, "long_voyage": 2,
                      "steady_course": 2, "privacy_keeper": 1, "lean_ponytail": 4, "output_trimmer": None,
                      "mapmaker": 0}
    assert view["level"]["xp"] == 3 * 4 + 1 * 1 + 1 * 1
    assert view["unlocked"] == 9 and view["since"] == stamp(D0, 9)
    polyglot = badge(view, "provider_polyglot")
    assert (polyglot["tier"], polyglot["next_tier"], polyglot["next_threshold"], polyglot["pct"]) == \
        ("Silver", "Gold", 5, 0)
    assert [(t["name"], t["unlocked"], t["at"]) for t in polyglot["tiers"][:3]] == \
        [("Copper", True, last0), ("Silver", True, last1), ("Gold", False, None)]
    assert view["news"] == [] and view["seen"] == view["newest"] == 9, "the first look takes in the past quietly"


def test_new_unlocks_are_news_until_a_page_has_shown_them(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1})
    look(home, state)
    today = {"requests": 100, "local": 100, "local_streak": 104, "first": stamp(TODAY, 8), "last": stamp(TODAY, 16)}
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1, TODAY.isoformat(): today})
    view = look(home, state)
    last = stamp(TODAY, 16)
    assert [(u["n"], u["kind"], u.get("name") or u.get("rank"), u.get("tier"), u["at"]) for u in view["news"]] == [
        (10, "badge", "Quota Saver", "Silver", last), (11, "badge", "Unbroken Hearth", "Copper", last),
        (12, "badge", "Unbroken Hearth", "Silver", last), (13, "badge", "Steady Course", "Copper", last),
        (14, "level", "Oarsman", None, last), (15, "level", "Lookout", None, last)]
    assert view["news"][0]["icon"] == "cpu" and view["level"]["level"] == 3
    assert look(home, state)["news"] == view["news"], "news stay until a page says it showed them"
    assert ach.mark_seen(home, 12) == 12
    assert [u["n"] for u in look(home, state)["news"]] == [13, 14, 15]
    assert ach.mark_seen(home, 99) == 15, "never past the newest"
    assert ach.mark_seen(home, 3) == 15, "never back"
    assert look(home, state)["news"] == []


def test_model_badges_count_the_models_behind_auto_and_not_auto_itself(profile):
    home, state = profile
    day = {"requests": 6, "cloud": 6, "served_by": {"freellmapi/auto": 1, "freellmapi/auto:fast": 1,
                                                    "groq/Llama-3.3-70B": 1, "cerebras/llama-3.3-70b": 1,
                                                    "gemini/gemini-2.5-flash": 1, "ollama/qwen3:8b": 1},
           "providers": {"freellmapi": 2, "groq": 1, "cerebras": 1, "gemini": 1, "ollama": 1},
           "first": stamp(TODAY, 9), "last": stamp(TODAY, 10)}
    write_tally(state, str(home), {TODAY.isoformat(): day})
    view = look(home, state)
    assert badge(view, "five_model_flight")["value"] == 3  # llama-3.3-70b on two providers is one model
    assert badge(view, "provider_polyglot")["value"] == 4  # FreeLLMAPI that named no provider is none
    assert badge(view, "provider_polyglot")["tier"] == "Silver"


def test_trace_lines_count_chats_free_tokens_and_rescues_once(profile):
    home, state = profile
    p, t0 = str(home), NOW - 3600
    lines = [
        {"time": t0, "profile": p, "session": "s1", "slot": "ollama/qwen3:8b", "local": True, "ended": "done"},
        {"time": t0 + 1, "profile": p, "session": "s1", "slot": "ollama/qwen3:8b", "local": True},
        {"time": t0 + 2, "profile": None, "session": "s9", "slot": "ollama/qwen3:8b", "local": True},  # before 0.4.0
        {"time": t0 + 3, "profile": "/someone/else", "session": "s8", "slot": "ollama/qwen3:8b", "local": True},
        {"time": t0 + 4, "profile": p, "session": "s2", "slot": "llamacpp/gemma", "local": True},
        {"time": t0 + 5, "profile": p, "session": "s3", "slot": "freellmapi/auto", "local": False,
         "usage": {"in": 6000, "out": 4000}, "fell_back_from": ["ollama/qwen3:8b"]},
        {"time": t0 + 6, "profile": p, "session": "s3", "slot": "freellmapi/auto", "local": False, "tokens_est": 9e4},
        {"time": t0 + 7, "profile": p, "session": "s3", "ended": "failed", "fell_back_from": ["freellmapi/auto"]},
        {"time": t0 + 8, "profile": p, "slot": "freellmapi/auto", "local": False, "hops_total": 2, "ended": "cut"},
        {"time": t0 + 9, "profile": p, "slot": "freellmapi/auto", "local": False, "served_by": "groq/llama-3.3-70b",
         "hops": [{"model": "gemini/gemini-2.5-flash", "key": 1, "why": "429"}]},  # FreeLLMAPI went on to another model
        {"time": t0 + 10, "profile": p, "session": "s5", "slot": "ollama/qwen3:8b-cloud", "local": False},
        # not rescues: the router kept a broken first answer, a key of the same model failed, a bare hop count
        {"time": t0 + 11, "profile": p, "slot": "freellmapi/auto", "local": False, "fell_back_from": ["freellmapi/auto"]},
        {"time": t0 + 12, "profile": p, "slot": "freellmapi/auto", "local": False, "served_by": "groq/llama-3.3-70b",
         "hops": [{"model": "Groq/Llama-3.3-70B", "key": 0, "why": "429"}]},
        {"time": t0 + 13, "profile": p, "slot": "freellmapi/auto", "local": False, "hops_total": 3}]
    write_traces(state, lines)
    view = look(home, state)
    assert [badge(view, i)["value"] for i in ("open_weights_pilgrim", "free_lunch", "fallback_survivor")] == \
        [2, 10_000, 2]
    assert unlocks(view) == [("open_weights_pilgrim", "Copper", iso(t0)), ("free_lunch", "Copper", iso(t0 + 5)),
                             ("fallback_survivor", "Copper", iso(t0 + 5))]
    text = ach.path(home).read_text()
    assert '"s1"' not in text and '"s2"' not in text, "chats are kept as hashes"
    assert look(home, state)["recent"] == view["recent"], "a line counts once"
    write_traces(state, lines + [{"time": t0 + 20, "profile": p, "session": "s6", "slot": "ollama/a", "local": True}])
    later = look(home, state)
    assert badge(later, "open_weights_pilgrim")["value"] == 3
    assert [(u["id"], u["tier"], u["at"]) for u in later["news"]] == [("open_weights_pilgrim", "Silver",
                                                                       iso(t0 + 20))]


def test_the_tally_counts_chats_free_tokens_and_rescues_whose_trace_lines_rotated_out(profile):
    home, state = profile
    s1, s2 = tallyfile.chat_key("s1"), tallyfile.chat_key("s2")
    write_traces(state, [])
    write_tally(state, str(home), {
        D0.isoformat(): {**DAY0, "free_tokens": 6000, "rescued": 1, "local_chats": {s1: 2}},
        D1.isoformat(): {**DAY1, "free_tokens": 5000, "rescued": 1, "local_chats": {s1: 1, s2: 1}}})
    view = look(home, state)
    assert [badge(view, i)["value"] for i in ("open_weights_pilgrim", "free_lunch", "fallback_survivor")] == \
        [2, 11_000, 2], "a chat in two days counts once"
    assert [badge(view, i)["tier"] for i in ("open_weights_pilgrim", "free_lunch", "fallback_survivor")] == \
        ["Copper", "Copper", "Copper"]
    saved = json.loads(ach.path(home).read_text())
    assert saved["carry"]["until"] == D0.isoformat() and not saved["carry"]["day"]["local_chats"], \
        "a folded day's chats stay out of the carry"
    assert set(saved["trace"]["sessions"]) == {s1, s2}
    again = look(home, state)
    assert [badge(again, i)["value"] for i in ("open_weights_pilgrim", "free_lunch", "fallback_survivor")] == \
        [2, 11_000, 2], "each counts once, also after its day went into the carry"
    # a chat the traces counted first is the same chat in the tally
    write_traces(state, [{"time": NOW - 60, "profile": str(home), "session": "s3", "slot": "ollama/qwen3:8b",
                          "local": True}])
    write_tally(state, str(home), {D1.isoformat(): {**DAY1, "local_chats": {s1: 1, s2: 1}},
                                   TODAY.isoformat(): {"requests": 1, "local": 1, "last": stamp(TODAY, 17),
                                                       "local_chats": {tallyfile.chat_key("s3"): 1}}})
    assert badge(look(home, state), "open_weights_pilgrim")["value"] == 3


def test_the_carry_keeps_the_days_the_tally_drops_and_counts_each_once(profile):
    home, state = profile
    old = TODAY - dt.timedelta(days=380)
    first = {"requests": 5, "local": 5, "first": stamp(old, 9), "last": stamp(old, 10)}
    today = {"requests": 1, "local": 1, "first": stamp(TODAY, 9), "last": stamp(TODAY, 10)}
    write_tally(state, str(home), {old.isoformat(): first, TODAY.isoformat(): today})
    assert badge(look(home, state), "quota_saver")["value"] == 6
    carry = json.loads(ach.path(home).read_text())["carry"]
    assert carry["until"] == old.isoformat() and carry["days"] == 1 and carry["day"]["local"] == 5
    assert badge(look(home, state), "quota_saver")["value"] == 6, "a carried day still in the tally counts once"
    write_tally(state, str(home), {TODAY.isoformat(): {**today, "requests": 2, "local": 2}})  # 400 days later
    view = look(home, state)
    assert badge(view, "quota_saver")["value"] == 7 and badge(view, "long_voyage")["value"] == 2
    assert view["since"] == stamp(old, 9) and view["level"]["xp"] == 21


def test_home_majority_wants_days_in_a_row_and_keeps_its_best(profile):
    home, state = profile

    def day(offset, local, cloud):
        when = TODAY - dt.timedelta(days=offset)
        return when.isoformat(), {"requests": local + cloud, "local": local, "cloud": cloud,
                                  "first": stamp(when, 9), "last": stamp(when, 10)}
    write_tally(state, str(home), dict([day(5, 1, 0), day(4, 2, 2), day(2, 1, 0), day(1, 0, 1), day(0, 3, 1)]))
    view = look(home, state)
    assert badge(view, "home_majority")["value"] == 2
    assert ("home_majority", "Copper", stamp(TODAY - dt.timedelta(days=4), 10)) in unlocks(view)
    write_tally(state, str(home), dict([day(0, 3, 1)]))
    assert badge(look(home, state), "home_majority")["value"] == 2, "the best run outlives the tally's days"


def test_steady_course_and_the_streak_count_days_in_a_row(profile):
    home, state = profile

    def day(offset, local=1):
        when = TODAY - dt.timedelta(days=offset)
        return when.isoformat(), {"requests": local, "local": local, "first": stamp(when, 9), "last": stamp(when, 10)}
    write_tally(state, str(home), dict([day(6), day(5), day(4), day(2), day(1), day(0, 0)]))
    view = look(home, state)
    steady = badge(view, "steady_course")
    assert (steady["value"], steady["tier"]) == (3, "Copper")
    assert ("steady_course", "Copper", stamp(TODAY - dt.timedelta(days=4), 10)) in unlocks(view)
    assert view["activity"] == {"days": 84, "active": 5, "streak": 2, "longest": 3}, "a quiet today ends nothing yet"
    write_tally(state, str(home), dict([day(1), day(0)]))
    assert look(home, state)["activity"] == {"days": 84, "active": 2, "streak": 2, "longest": 3}


def test_final_days_go_into_the_carry_after_the_look_that_kept_their_unlocks(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1})
    first = look(home, state)
    carry = json.loads(ach.path(home).read_text())["carry"]
    assert carry["until"] == D0.isoformat() and carry["day"]["local"] == 2, "a day two days old is final"
    assert ("quota_saver", "Copper", stamp(D0, 17)) in unlocks(first), "kept with the time it was crossed"
    write_tally(state, str(home), {})  # a new machine without the state folder: the tally is gone
    view = look(home, state)
    assert [badge(view, i)["value"] for i in ("quota_saver", "home_grown", "provider_polyglot")] == [4, 10_500, 3]
    assert view["level"] == first["level"] and view["unlocked"] == first["unlocked"] and view["news"] == []
    write_tally(state, str(home), {TODAY.isoformat(): {"requests": 3, "local": 3, "first": stamp(TODAY, 8),
                                                       "last": stamp(TODAY, 9)}})
    assert badge(look(home, state), "quota_saver")["value"] == 5, "the carry and the new days, nothing counted twice"


def test_a_level_and_a_badge_never_show_less_than_they_reached(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1})
    look(home, state)
    record = json.loads(ach.path(home).read_text())
    record["unlocks"].append({"n": record["n"] + 1, "kind": "level", "level": 3, "at": None})
    record["n"] += 1
    del record["high"]
    ach.path(home).write_text(json.dumps(record))
    view = look(home, state)
    assert (view["level"]["level"], view["level"]["rank"], view["level"]["pct"]) == (3, "Lookout", 0)
    look(home, state, gain=lambda h: {"saved": 150_000, "scope": "machine", "problem": None})
    trimmer = badge(look(home, state, gain=lambda h: {"saved": 50, "scope": "profile", "problem": None}), "output_trimmer")
    assert (trimmer["value"], trimmer["tier"], trimmer["next_threshold"], trimmer["pct"]) == \
        (100_000, "Silver", 1_000_000, 0), "a new ledger starts low; the card shows what the tier proved"
    grown = badge(look(home, state, gain=lambda h: {"saved": 200_000, "scope": "profile", "problem": None}),
                  "output_trimmer")
    assert grown["value"] == 200_000


def test_broken_days_and_times_are_skipped_not_a_failed_page(profile):
    home, state = profile
    write_tally(state, str(home), {"2026-13-45": DAY0, "2026-02-30": DAY0, "someday": DAY0, D1.isoformat(): DAY1})
    p, t0 = str(home), NOW - 3600
    write_traces(state, [{"time": when, "profile": p, "session": f"s{i}", "slot": "ollama/a", "local": True}
                         for i, when in enumerate((float("inf"), float("nan"), 1e20, NOW + 2 * 86400, -5.0, t0))])
    view = look(home, state)
    assert badge(view, "quota_saver")["value"] == 2 and badge(view, "open_weights_pilgrim")["value"] == 1
    assert json.loads(ach.path(home).read_text())["trace"]["through"] == t0
    record = json.loads(ach.path(home).read_text())
    record["trace"]["through"] = 1e20  # a hand-edited mark from the future
    ach.path(home).write_text(json.dumps(record))
    look(home, state)
    assert json.loads(ach.path(home).read_text())["trace"]["through"] <= NOW + 86400, "it cannot stop counting"


def test_the_router_counts_only_in_a_profile_that_has_it(profile, monkeypatch):
    home, state = profile
    shutil.rmtree(home / "plugins")
    monkeypatch.setattr(ach.board, "router_config", lambda h: object())  # another profile's router in this process
    write_tally(state, str(home), {D0.isoformat(): DAY0})
    view = look(home, state)
    assert (view["router"], view["recording"]) == (False, False)
    quota = badge(view, "quota_saver")
    assert not quota["available"] and quota["tier"] == "Copper"
    assert quota["note"] == "The Polytropos router is not installed in this profile, so nothing new counts."
    assert badge(view, "output_trimmer")["note"] == "rtk is not installed.", "a source of its own says its own"


def test_mapmaker_counts_each_project_seen_with_a_fresh_graph_once(profile):
    home, state = profile
    two = lambda h: {"fresh": ["0123456789ab", "ba9876543210"], "problem": None}  # noqa: E731
    maker = badge(look(home, state, graphs=two), "mapmaker")
    assert (maker["value"], maker["tier"], maker["available"], maker["note"]) == (2, "Silver", True, None)
    assert [t["at"] for t in maker["tiers"][:2]] == [iso(NOW)] * 2
    stale = badge(look(home, state, graphs=lambda h: {"fresh": [], "problem": None}), "mapmaker")
    assert stale["value"] == 2, "a graph that falls behind keeps what it counted"
    gone = badge(look(home, state), "mapmaker")
    assert (gone["value"], gone["tier"], gone["available"], gone["note"]) == (2, "Silver", False, NO_GRAPHS)
    assert badge(look(home, state, graphs=two), "mapmaker")["value"] == 2, "a project counts once"


def test_graph_scan_takes_the_token_savers_scan(tmp_path, monkeypatch):
    panel = types.ModuleType("polytropos.graphify_panel")
    panel.panel = lambda home: {"projects": [
        {"id": "0123456789ab", "graph": {"fresh": True}}, {"id": "ba9876543210", "graph": {"fresh": False}},
        {"id": "cccccccccccc", "graph": None}, {"id": "../etc", "graph": {"fresh": True}},
        {"id": "dddddddddddd", "graph": {"fresh": None}}, "not a project"]}
    monkeypatch.setitem(sys.modules, "polytropos.graphify_panel", panel)
    assert ach.graph_scan(tmp_path) == {"fresh": ["0123456789ab"], "problem": None}

    def broken(home):
        raise RuntimeError("git is gone")
    panel.panel = broken
    assert ach.graph_scan(tmp_path) == {"fresh": None, "problem": "The projects' graphs could not be read."}
    monkeypatch.setitem(sys.modules, "polytropos.graphify_panel", None)  # a Polytropos without the panel
    assert ach.graph_scan(tmp_path) == {"fresh": None, "problem": NO_GRAPHS}


def test_with_traces_off_nothing_new_counts_and_what_was_unlocked_stays(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0})
    look(home, state)
    (home / "config.yaml").write_text("plugins:\n  entries:\n    polytropos-router:\n      save_traces: false\n")
    view = look(home, state)
    assert view["recording"] is False
    quota = badge(view, "quota_saver")
    assert quota["tier"] == "Copper" and not quota["available"]
    assert quota["note"] == "Traces are off in this profile, so the router counts nothing new."


def test_a_tally_of_another_profile_is_not_counted(profile):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0}, owner="/someone/else")
    assert look(home, state)["unlocked"] == 0


def test_a_broken_file_is_moved_aside_and_counting_starts_over_quietly(profile):
    home, state = profile
    ach.path(home).parent.mkdir(parents=True)
    ach.path(home).write_text("{not json")
    write_tally(state, str(home), {D0.isoformat(): DAY0})
    view = look(home, state)
    assert view["unlocked"] > 0 and view["news"] == []
    assert len(list(ach.path(home).parent.glob("achievements.json.broken-*"))) == 1
    assert json.loads(ach.path(home).read_text())["v"] == 1


def test_while_another_process_counts_nothing_is_announced_or_written(profile, monkeypatch):
    home, state = profile
    write_tally(state, str(home), {D0.isoformat(): DAY0})
    monkeypatch.setattr(ach, "_open_lock", lambda folder, wait: None)
    view = look(home, state)
    assert view["unlocked"] > 0 and view["news"] == [] and not ach.path(home).exists()
    with pytest.raises(ach.Busy):
        ach.mark_seen(home, 1)


def test_seen_without_a_record_is_zero(profile):
    home, _ = profile
    assert ach.mark_seen(home, 5) == 0


def _ran(stdout: str, code: int = 0):
    calls = []

    def run(cmd, **kwargs):
        calls.append((cmd, kwargs["env"], kwargs))
        return subprocess.CompletedProcess(cmd, code, stdout=stdout, stderr="")
    return run, calls


def test_rtk_gain_reads_the_profiles_own_ledger_else_the_machines(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    monkeypatch.delenv("RTK_DB_PATH", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    out = json.dumps({"summary": {"total_commands": 4, "total_saved": 123_456, "avg_savings_pct": 80.0}})
    run, calls = _ran(out)
    assert ach.rtk_gain(home, run=run, exe=lambda: "/bin/rtk") == {"saved": 123_456, "scope": "machine",
                                                                    "problem": None}
    assert calls[0][0] == ["/bin/rtk", "gain", "--format", "json"] and "RTK_DB_PATH" not in calls[0][1]
    assert "OPENAI_API_KEY" not in calls[0][1], "a downloaded tool gets no provider keys"
    assert calls[0][1]["RTK_TELEMETRY_DISABLED"] == "1", "reading the ledger sends nothing anywhere"
    assert calls[0][2]["stdin"] is subprocess.DEVNULL, "no console to wait on"
    assert calls[0][2]["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0), "no window on Windows"
    monkeypatch.setenv("RTK_DB_PATH", "/m/rtk.db")
    assert ach.rtk_gain(home, run=run, exe=lambda: "/bin/rtk")["scope"] == "machine"
    assert calls[1][1]["RTK_DB_PATH"] == "/m/rtk.db", "the machine's own ledger, where the machine keeps it"
    (home / ".env").write_text('OPENAI_API_KEY=x\nexport RTK_DB_PATH="/p/rtk.db"\n')
    assert ach.rtk_gain(home, run=run, exe=lambda: "/bin/rtk")["scope"] == "profile"
    assert calls[2][1]["RTK_DB_PATH"] == "/p/rtk.db"
    assert ach.rtk_gain(home, run=_ran("no json here")[0], exe=lambda: "/bin/rtk")["problem"] == \
        "rtk's ledger could not be read."
    assert ach.rtk_gain(home, run=_ran(out, code=1)[0], exe=lambda: "/bin/rtk")["saved"] is None
    assert ach.rtk_gain(home, run=run, exe=lambda: None) == {"saved": None, "scope": None,
                                                             "problem": "rtk is not installed."}


def test_rtk_savings_unlock_when_they_are_read(profile):
    home, state = profile
    view = look(home, state, gain=lambda h: {"saved": 150_000, "scope": "profile", "problem": None})
    trimmer = badge(view, "output_trimmer")
    assert (trimmer["value"], trimmer["tier"], trimmer["note"]) == (150_000, "Silver",
                                                                    "From rtk's ledger for this profile.")
    assert [t["at"] for t in trimmer["tiers"][:2]] == [iso(NOW)] * 2
    gone = badge(look(home, state), "output_trimmer")
    assert gone["value"] is None and gone["tier"] == "Silver", "an unlock stays when rtk is gone"


# --- the routes

@pytest.fixture
def api(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import importlib.util
    import sys
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_achievements_test",
                                                  root / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.achievements, "_gain", no_rtk)
    monkeypatch.setattr(module.achievements, "_graphs", no_graphs)
    app = fastapi.FastAPI()
    app.include_router(module.router, prefix="/api/plugins/polytropos")
    return TestClient(app), home, module


def test_the_routes_serve_this_profile_and_take_what_was_shown(api):
    client, home, module = api
    state = module.achievements.board.paths.state_dir()
    write_tally(state, str(home), {D0.isoformat(): DAY0})
    body = client.get("/api/plugins/polytropos/achievements").json()
    assert body["profile"] == str(home) and body["unlocked"] == 6 and body["news"] == []
    write_tally(state, str(home), {D0.isoformat(): DAY0, D1.isoformat(): DAY1})
    assert client.get("/api/plugins/polytropos/achievements").json()["unlocked"] == 6, "kept for 20 seconds"
    module.board.forget(("achievements", str(home)))
    body = client.get("/api/plugins/polytropos/achievements").json()
    assert [u["n"] for u in body["news"]] == [7, 8, 9]
    for bad in ({"n": True}, {"n": -1}, {"n": "9"}, {}):
        answer = client.post("/api/plugins/polytropos/achievements/seen", json=bad)
        assert answer.status_code == 400 and answer.json()["detail"].startswith("Send {")
    assert client.post("/api/plugins/polytropos/achievements/seen", json={"n": 9}).json() == {"seen": 9}
    assert client.get("/api/plugins/polytropos/achievements").json()["news"] == [], "a seen mark is read at once"
