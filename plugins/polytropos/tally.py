"""The router's daily tally for the dashboard (docs/dev/tally.md), read from the file the router keeps next to its
traces. A profile sees only its own tally."""

import datetime as _dt
from pathlib import Path

from ._shared import tallyfile

MAX_DAYS = tallyfile.KEEP_DAYS


def tally(profile: str, days: int = 30, state: Path | None = None, today: _dt.date | None = None) -> dict:
    """{"days", "totals", "profile", "streak", "since", "until"}: the days of the last ``days`` local days that have
    requests, oldest first, each with its "day", and their sum."""
    today = today or _dt.date.today()
    since = (today - _dt.timedelta(days=days - 1)).isoformat()
    data = tallyfile.read(tallyfile.path(profile, state))
    if data.get("profile") != profile or data.get("v") != tallyfile.VERSION or not isinstance(data.get("days"), dict):
        data = {"days": {}}
    rows = [{"day": key, **tallyfile.merge(tallyfile.new_day(), day)}
            for key, day in sorted(data["days"].items()) if since <= key <= today.isoformat() and isinstance(day, dict)]
    totals = tallyfile.new_day()
    for row in rows:
        tallyfile.merge(totals, row)
    streak = data.get("streak")
    return {"days": rows, "totals": totals, "profile": profile,
            "streak": streak if isinstance(streak, int) and not isinstance(streak, bool) else 0,
            "since": since, "until": today.isoformat()}
