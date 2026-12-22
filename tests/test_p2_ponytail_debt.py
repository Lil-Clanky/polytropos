"""[55] [56] The shortcut-debt ledger per project, without a model: ponytail's own git grep, the text after the marker
only, a daily count for the trend, a marker word of the user's, and the last review and audit per project."""

import json
import shutil
import subprocess
import time

import pytest

from polytropos import ponytail_debt as pd
from test_p2_ponytail_board import make_store, msg, session

git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def project(tmp_home):
    root = tmp_home / "proj"
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    (root / "src").mkdir()
    (root / "web").mkdir()
    (root / "src" / "app.py").write_text("# shortcut: in-memory cache, move to Redis when we run two workers\n"
                                         "x = 1  # ponytail: global lock\n"
                                         "# shortcut: Ctrl+K opens the search\n", encoding="utf-8")
    (root / "web" / "x.ts").write_text("/* shortcut: fixed 5 s timeout, until the API sends Retry-After */\n",
                                       encoding="utf-8")
    (root / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    (root / "ignored.py").write_text("# shortcut: ignored by git, so not debt\n", encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\x00\x01# shortcut: inside a binary file\n")
    (root / "notes.md").write_text("// debt: a word of the user's\n", encoding="utf-8")
    return root


def test_a_comment_becomes_a_row_by_the_convention():
    row = pd.parse("a.py", "3", "    # shortcut: no retry, add backoff when the API rate-limits", "shortcut")
    assert row == {"file": "a.py", "line": 3, "text": "no retry, add backoff when the API rate-limits",
                   "ceiling": "no retry", "upgrade": "add backoff when the API rate-limits", "no_trigger": False}
    assert pd.parse("a.py", "4", "// ponytail: global lock", "shortcut")["no_trigger"] is True
    assert pd.parse("a.py", "5", "# shortcut: works until we have users", "shortcut")["no_trigger"] is False
    assert pd.parse("a.py", "6", "# shortcut: Cmd+S saves", "shortcut") is None  # a keyboard shortcut is no debt
    assert pd.parse("a.c", "7", "/* shortcut: fixed size, grow it once logs pass 1 GB */ int x;", "shortcut")["text"] \
        == "fixed size, grow it once logs pass 1 GB"
    assert pd.parse("a.py", "8", "# debt: a custom word", "debt")["text"] == "a custom word"
    assert pd.parse("a.py", "x", "# shortcut: a line that is no number", "shortcut") is None


@git
def test_the_scan_follows_gitignore_and_skips_binary_files(tmp_home):
    root = project(tmp_home)
    got = pd.scan(root, "shortcut")
    assert got["error"] is None and (got["count"], got["no_trigger"], got["truncated"]) == (3, 1, False)
    rows = {(r["file"], r["line"]): r for r in got["rows"]}
    assert set(rows) == {("src/app.py", 1), ("src/app.py", 2), ("web/x.ts", 1)}
    assert rows[("src/app.py", 1)]["upgrade"] == "move to Redis when we run two workers"
    assert rows[("web/x.ts", 1)]["ceiling"] == "fixed 5 s timeout"
    custom = pd.scan(root, "debt")
    assert [(r["file"], r["text"]) for r in custom["rows"]] == [("notes.md", "a word of the user's")]
    assert pd.scan(tmp_home / "missing", "shortcut")["error"].startswith("git grep failed")


def test_a_scan_that_hangs_stops(tmp_home, monkeypatch):
    def hang(*a, **k):
        raise subprocess.TimeoutExpired("git", pd.SCAN_TIMEOUT)
    monkeypatch.setattr(pd.subprocess, "run", hang)
    got = pd.scan(tmp_home, "shortcut")
    assert got["count"] is None and "longer than 5 seconds" in got["error"]


def test_the_marker_word_is_checked_and_kept_per_profile(tmp_home):
    home = tmp_home / ".hermes"
    assert pd.marker(home) == "shortcut" and pd.pattern("shortcut") == "(#|//|/[*]) ?(shortcut|ponytail):"
    assert pd.set_marker(home, "debt") == {"marker": "debt"} and pd.marker(home) == "debt"
    assert pd.pattern("debt") == "(#|//|/[*]) ?(debt):"
    for bad in ("two words", "", "x" * 40, "1st", "a|b", 7):
        with pytest.raises(ValueError):
            pd.set_marker(home, bad)
    assert pd.set_marker(home, None) == {"marker": "shortcut"}
    assert json.loads((home / "plugin-data" / "polytropos" / "ponytail.json").read_text(encoding="utf-8")) == {}


def test_the_trend_keeps_a_count_a_day_for_90_days(tmp_home):
    home = tmp_home / ".hermes"
    pd._record(home, "/r", 9, "2026-09-03")
    pd._record(home, "/r", 7, "2026-12-01")
    pd._record(home, "/r", 5, "2026-12-02")
    pd._record(home, "/r", 4, "2026-12-02")  # a scan later that day replaces the count
    assert pd.trend(home, "/r") == [{"day": "2026-12-01", "count": 7}, {"day": "2026-12-02", "count": 4}]
    assert pd.trend(home, "/other") == []


@git
def test_the_projects_with_their_debt_trend_and_last_review(tmp_home):
    home = tmp_home / ".hermes"
    root = project(tmp_home)
    now = time.time()
    prompt = "Load and follow the Hermes plugin skill `ponytail:ponytail-review`. Review the last commit."
    make_store(home, sessions=[session("s1", now - 3600, cwd=str(root), title="Review the cache")], messages=[
        msg("s1", "user", now - 3600, prompt),
        msg("s1", "assistant", now - 3500, "Must fix\n1. The cache never expires.\n\nVerdict: fix 1 first.")])
    got = pd.view(home)
    assert got["marker"] == "shortcut" and got["problem"] is None and got["keep_days"] == 90
    (proj,) = got["projects"]
    assert (proj["root"], proj["label"], proj["chats"]) == (str(root), "proj", 1)
    assert proj["debt"]["count"] == 3 and [t["count"] for t in proj["trend"]] == [3]
    assert proj["review"]["verdict"] == "fix 1 first." and proj["review"]["must"] == 1 and proj["audit"] is None
    (root / "src" / "more.py").write_text("# shortcut: one more\n", encoding="utf-8")
    assert pd.view(home)["projects"][0]["debt"]["count"] == 3  # kept for five minutes
    pd.forget(home)
    assert pd.view(home)["projects"][0]["debt"]["count"] == 4  # Refresh scans again


def test_without_a_session_store_there_are_no_projects(tmp_home):
    got = pd.view(tmp_home / ".hermes")
    assert got["projects"] == [] and got["problem"] is None


def test_the_projects_are_read_once_until_refresh(tmp_home, monkeypatch):
    """A year of messages is read for the roots and the verdicts: kept between polls, read again on Refresh."""
    home, calls = tmp_home / ".hermes", []
    monkeypatch.setattr(pd.ponytail_board, "project_roots", lambda h: calls.append("roots") or [])
    monkeypatch.setattr(pd.ponytail_board, "verdicts", lambda h: calls.append("verdicts") or {})
    pd.view(home)
    pd.view(home)
    assert calls == ["roots", "verdicts"]
    pd.forget(home)
    pd.view(home)
    assert calls.count("verdicts") == 2
