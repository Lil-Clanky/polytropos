"""p2-onboarding: the welcome's answer and the step marks, saved per profile in
<HERMES_HOME>/plugin-data/polytropos/onboarding.json (docs/dev/onboarding.md)."""

import json
import threading

import pytest

from polytropos import onboarding


@pytest.fixture
def home(tmp_home):
    path = tmp_home / ".hermes"
    path.mkdir()
    return path


def files(home):
    return sorted(p.name for p in onboarding.path(home).parent.iterdir())


def test_a_new_profile_gets_the_welcome_and_reading_writes_nothing(home):
    assert onboarding.load(home) == {"state": "new", "marks": {}, "updated": None}
    assert not onboarding.path(home).exists()


def test_an_answer_is_saved_in_the_profile(home):
    saved = onboarding.save(home, {"state": "skipped"}, now=100.0)
    assert saved == {"state": "skipped", "marks": {}, "updated": 100.0}
    assert onboarding.path(home) == home / "plugin-data" / "polytropos" / "onboarding.json"
    assert json.loads(onboarding.path(home).read_text(encoding="utf-8")) == saved
    assert onboarding.load(home) == saved
    assert files(home) == ["onboarding.json"]  # no temporary file left behind


def test_marks_are_added_and_taken_away(home):
    onboarding.save(home, {"marks": {"local": "skipped", "desktop": "done"}}, now=1.0)
    saved = onboarding.save(home, {"state": "done", "marks": {"local": None}}, now=2.0)
    assert saved == {"state": "done", "marks": {"desktop": "done"}, "updated": 2.0}
    assert onboarding.load(home) == saved


@pytest.mark.parametrize("change", [
    None, [], "seen", {}, {"state": "gone"}, {"state": None}, {"other": 1}, {"state": "seen", "extra": True},
    {"marks": []}, {"marks": {"router": "skipped"}}, {"marks": {"memory": "done"}}, {"marks": {"local": "maybe"}},
    {"marks": {"freellmapi": None}}, {"marks": {"local": "skipped", "key": "skipped"}},
])
def test_any_other_change_is_refused_and_changes_nothing(home, change):
    onboarding.save(home, {"state": "seen"}, now=1.0)
    with pytest.raises(onboarding.BadChange):
        onboarding.save(home, change)
    assert onboarding.load(home) == {"state": "seen", "marks": {}, "updated": 1.0}


def test_a_refusal_never_repeats_what_was_sent(home):
    sent = "sk-or-v1-0123456789abcdef"  # looks like a key: the error goes back to the browser
    for change in ({"state": sent}, {"marks": {sent: "skipped"}}, {"marks": {"local": sent}}, {sent: 1}):
        with pytest.raises(onboarding.BadChange) as caught:
            onboarding.save(home, change)
        assert sent not in str(caught.value)


@pytest.mark.parametrize("text, marks", [
    ("{not json", {}),
    ("[]", {}),
    ('{"state": 3, "marks": {"router": "skipped", "local": "skipped", "memory": "done"}, "updated": "x"}', {"local": "skipped"}),
])
def test_a_broken_file_counts_as_seen(home, text, marks):
    onboarding.path(home).parent.mkdir(parents=True)
    onboarding.path(home).write_text(text, encoding="utf-8")
    assert onboarding.load(home) == {"state": "seen", "marks": marks, "updated": None}  # no welcome on every page


def test_a_failed_write_keeps_the_answer_before_it(home, monkeypatch):
    onboarding.save(home, {"state": "seen"}, now=1.0)

    def full(src, dst):
        raise OSError("no space left on device")
    with monkeypatch.context() as patch:
        patch.setattr(onboarding.os, "replace", full)
        with pytest.raises(OSError):
            onboarding.save(home, {"state": "done"})
    assert onboarding.load(home) == {"state": "seen", "marks": {}, "updated": 1.0}
    assert files(home) == ["onboarding.json"]


def test_a_read_waits_for_a_write_in_progress(home):
    """On Windows os.replace fails while another thread has the file open, so reading takes the writers' lock."""
    onboarding.save(home, {"state": "seen"}, now=1.0)
    got = []
    with onboarding._lock:  # a write in progress
        reader = threading.Thread(target=lambda: got.append(onboarding.load(home)))
        reader.start()
        reader.join(0.2)
        assert reader.is_alive() and not got
    reader.join(5)
    assert got == [{"state": "seen", "marks": {}, "updated": 1.0}]
