"""The titles of Hermes's chats, for the live views of the dashboard (docs/dev/live-ui.md): the routing log, the Now
card and the strip on Hermes's Chat page name a turn's chat by its title where Hermes has one.

Read from the profile's own session store, ``<HERMES_HOME>/state.db``, opened read-only as Hermes's own readers open
it. Only ``id`` and ``title`` of the asked sessions are read: no messages."""

import sqlite3
from pathlib import Path

MAX_TITLE = 120  # characters; Hermes's titles are short, and a row of the log has room for one line
TIMEOUT_S = 0.5  # Hermes may be writing; a title is not worth waiting for


def titles(home: Path, ids: list[str]) -> dict:
    """{"titles": {id: title}} for each of ``ids`` that has a title. A store that is missing, locked, broken or of
    another shape gives no titles, never an error: the views show the session id instead."""
    db = Path(home) / "state.db"
    found: dict[str, str] = {}
    if not ids or not db.is_file():
        return {"titles": found}
    try:
        con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=TIMEOUT_S)
        try:
            rows = con.execute("SELECT id, title FROM sessions WHERE id IN (%s)" % ",".join("?" * len(ids)),
                               list(ids)).fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError):
        return {"titles": found}
    for sid, title in rows:
        text = " ".join(title.split()) if isinstance(title, str) else ""
        if isinstance(sid, str) and text:
            found[sid] = text if len(text) <= MAX_TITLE else text[:MAX_TITLE - 1].rstrip() + "…"
    return {"titles": found}
