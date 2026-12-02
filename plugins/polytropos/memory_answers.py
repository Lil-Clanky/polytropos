"""The Memory view's answers to Holographic's open questions (P2-memory-ui): a fact that no longer holds ends, and a fact
that says what another says becomes part of it. Each change goes through Holographic's own MemoryStore, as recall.py's
changes do, and drops the store's export so the next view shows it. docs/dev/memory-ui.md has the routes."""

from pathlib import Path

from . import recall


def end(home: Path, config: dict, store: str, fact_id: int) -> dict:
    """The fact stopped holding: Holographic closes its current version as ended and recall leaves it out. Its history
    stays. Raises LookupError for an unknown store or fact, ValueError for a fact that ended already."""
    path = recall._store_path(home, config, store)
    opened = recall._open(path, config)
    try:
        result = opened.end_fact(int(fact_id))
    except Exception as error:
        raise recall._plain(error, "no such current fact: it is forgotten, merged or ended already") from None
    finally:
        opened.close()
        recall.drop(path)
    return {"status": result.get("status"), "to": result.get("valid_to")}


def merge(home: Path, config: dict, store: str, question: str, keep: int, copy: int) -> dict:
    """Holographic's merge question (D-<n>) answered yes: *copy* becomes part of *keep*, with its history and
    confirmations kept under its own number. Only for a question Holographic still asks about these two facts, while
    both are as it saw them. The kept fact keeps its own keywords: joining both lists would need the screen the provider
    runs on them, which only the provider has."""
    path = recall._store_path(home, config, store)
    asked = next((q for q in recall.export(home, config, path).get("PENDING") or []
                  if isinstance(q, dict) and q.get("kind") == "merge" and q.get("id") == question), None)
    if asked is None or (asked.get("keep"), asked.get("copy")) != (keep, copy):
        raise LookupError("Holographic no longer asks this. Reload the page.")
    if not asked.get("current"):
        raise ValueError("One of the two facts changed since Holographic asked, so the question no longer applies.")
    opened = recall._open(path, config)
    try:
        # shortcut: checked against the export, not inside the merge's own transaction (the export names no version
        # ids); a change made in the moment between is merged as it is. Pass expect= once the export has the ids.
        result = opened.merge_facts(int(keep), [int(copy)])
    except Exception as error:
        raise recall._plain(error) from None
    finally:
        opened.close()
        recall.drop(path)
    return {"into": result.get("into", keep), "merged": [int(i) for i in result.get("merged") or []]}
