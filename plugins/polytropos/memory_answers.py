"""The Memory view's answers to Holographic's open questions (P2-memory-ui): a fact that no longer holds ends, and a fact
that says what another says becomes part of it. Each change goes through Holographic's own MemoryStore, as recall.py's
changes do, and drops the store's export so the next view shows it. Also the copies merged into facts, for the graph's
merged lines. docs/dev/memory-ui.md has the routes."""

from pathlib import Path

from . import memgraph, recall


def _number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def merges(home: Path, config: dict, store: str = "") -> dict:
    """The copies Holographic merged into its facts (the export's MERGES): the store named, else the first, as the
    graph picks it. Each {from, into, d, text, cut}: the text is cut as a fact node's is, and null for a copy whose text
    the export hides. No store, or one Holographic cannot read: none, with the problem."""
    found = recall.stores(home, config)
    listed = recall.names(home, found)
    if not found:
        return {"store": None, "merges": [], "problem": None}
    index = listed.index(store) if store in listed else 0
    try:
        snap = recall.export(home, config, found[index])
    except recall.Unavailable as error:
        return {"store": listed[index], "merges": [], "problem": str(error)}
    out = []
    for m in snap.get("MERGES") or []:
        if isinstance(m, dict) and _number(m.get("from")) and _number(m.get("into")):
            text, cut = memgraph.brief(m["text"]) if isinstance(m.get("text"), str) else (None, False)
            out.append({"from": m["from"], "into": m["into"], "d": m["d"] if isinstance(m.get("d"), str) else None,
                        "text": text, "cut": cut})
    return {"store": listed[index], "merges": out, "problem": None}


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
