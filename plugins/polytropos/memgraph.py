"""The memory graph: one Holographic store's entities and facts, with the notes folder beside them, as nodes and edges
for the Memory view. Built from Holographic's export (memory_map.export_map), so it holds only what the export shows:
the facts it hides because they look like a secret or an instruction are only counted.

A node's id says what it is: e:<entity id>, f:<fact id>, n:<note path>, g:<a name no note has>, t:<tag>. Entity and
fact ids are the store's own, so anything a client keeps about a node is keyed by store and id together."""

from collections import Counter, defaultdict
from itertools import combinations

from . import notes
from .board import dig

HUB_DEGREE = 40  # Holographic's GRAPH_MAX_ENTITY_DEGREE: its graph recall never goes through an entity with more edges
TEXT = 160  # a fact node's text; the fact's card (GET /memory/fact) has all of it


def build(snap: dict, *, limit: int, scan: dict | None = None) -> dict:
    """Nodes and edges for at most *limit* entities, *limit* facts and *limit* notes, ghosts and tags each: the
    facts with an open question first, then those about the entities shown; the most used entities and notes."""
    ents = [e for e in snap.get("ENT") or [] if isinstance(e, dict) and isinstance(e.get("id"), int)]
    facts = [f for f in snap.get("FACTS") or [] if isinstance(f, dict) and isinstance(f.get("id"), int)]
    asked = questions(snap)
    pairs = cooccurrence(facts)
    partners = defaultdict(set)
    for a, b in pairs:
        partners[a].add(b)
        partners[b].add(a)
    shown_ents = _pick_entities(ents, facts, asked, limit)
    ent_ids = {e["id"] for e in shown_ents}
    shown_facts = sorted(facts, key=lambda f: (f["id"] not in asked, not ent_ids.intersection(f.get("ents") or ()),
                                               f.get("status") != "current", -f["id"]))[:limit]
    held = snap.get("degrees")  # Holographic's own count (recall reads its graph table); a store without one: ours
    degree = (lambda e: held.get(e, 0)) if isinstance(held, dict) else (lambda e: len(partners[e]))
    nodes = [_entity(e, degree(e["id"])) for e in shown_ents] + [_fact(f, asked) for f in shown_facts]
    edges = _fact_edges(snap, shown_facts, ent_ids)
    edges += [{"source": f"e:{a}", "target": f"e:{b}", "kind": "co", "weight": n}
              for (a, b), n in sorted(pairs.items()) if a in ent_ids and b in ent_ids]
    limits = {"entities": {"shown": len(shown_ents), "total": len(ents)},
              "facts": {"shown": len(shown_facts), "exported": len(facts),
                        "total": dig(snap, "SNAP.limits.facts.total", len(facts))},
              "notes": {"shown": 0, "total": 0, "truncated": False}, "ghosts": {"shown": 0, "total": 0},
              "tags": {"shown": 0, "total": 0}}
    if scan is not None:
        found = bridges(shown_ents, scan.get("notes") or {})
        part = notes.part(scan, limit=limit, first={path for _, path, _ in found})
        shown_notes = {node["id"] for node in part["nodes"]}
        nodes += part["nodes"]
        edges += part["edges"]
        edges += [{"source": f"e:{entity}", "target": f"n:{path}", "kind": "bridge", "by": by}
                  for entity, path, by in found if f"n:{path}" in shown_notes]
        limits.update(part["limits"])
    hidden = [h for h in snap.get("HIDDEN") or [] if isinstance(h, dict)]
    return {"made": dig(snap, "SNAP.made"), "hub_degree": HUB_DEGREE, "hidden": len(hidden),
            "hidden_why": dict(Counter(str(h.get("why")) for h in hidden)), "counts": dig(snap, "SNAP.counts"),
            "limits": limits, "nodes": nodes, "edges": edges,
            "notes": None if scan is None else {"exists": bool(scan.get("exists")),
                                                "truncated": bool(scan.get("truncated"))}}


def questions(snap: dict) -> dict[int, list[str]]:
    """The open questions about each fact (PENDING: a contradiction C<n>, a merge D-<n>, a MEMORY.md conflict M-<n>)."""
    out = defaultdict(list)
    for item in snap.get("PENDING") or []:
        if isinstance(item, dict):
            for key in ("a", "b", "keep", "copy", "fact"):
                if isinstance(item.get(key), int) and not isinstance(item.get(key), bool):
                    out[item[key]].append(str(item.get("id")))
    return dict(out)


def cooccurrence(facts: list[dict]) -> Counter:
    """How many current facts each pair of entities shares. Holographic's own table of these weighs every pair 1.0."""
    pairs = Counter()
    for fact in facts:
        if fact.get("status") == "current":
            ids = sorted({e for e in fact.get("ents") or () if isinstance(e, int)})
            pairs.update(combinations(ids, 2))
    return pairs


def brief(text, size: int = TEXT) -> tuple[str, bool]:
    """(the text, cut at a word to at most *size* characters with … at the end; whether it was cut)."""
    text = " ".join(str(text or "").split())
    if len(text) <= size:
        return text, False
    cut = text[:size - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut) + "…", True


def bridges(ents: list[dict], found: dict) -> list[tuple[int, str, str]]:
    """(entity id, note path, "name" or "alias") for each entity whose name or alias is a note's title or alias,
    compared as Holographic compares names (case, width and hyphens do not count)."""
    by_key = defaultdict(list)
    for path, note in found.items():
        for name, side in [(path.rsplit("/", 1)[-1][:-3], "name"), *((a, "alias") for a in note.get("aliases") or [])]:
            if key := notes.fold(name):
                by_key[key].append((path, side))
    out = {}
    for entity in ents:
        names = [(entity.get("name"), "name")] + [(a, "alias") for a in [*(entity.get("aliases") or []),
                                                                        *(entity.get("text_aliases") or [])]]
        for name, side in names:
            for path, other in by_key.get(notes.fold(name), []) if isinstance(name, str) else []:
                if out.get((entity["id"], path)) != "name":
                    out[(entity["id"], path)] = "name" if side == other == "name" else "alias"
    return [(entity, path, by) for (entity, path), by in sorted(out.items())]


def _pick_entities(ents: list[dict], facts: list[dict], asked: dict, limit: int) -> list[dict]:
    """The entities of facts with an open question first, then those with the most facts."""
    wanted = {e for f in facts if f["id"] in asked for e in f.get("ents") or ()}
    return sorted(ents, key=lambda e: (e["id"] not in wanted, -(e.get("facts") or 0),
                                       str(e.get("name") or "").casefold(), e["id"]))[:limit]


def _entity(entity: dict, degree: int) -> dict:
    aliases = [a for a in dict.fromkeys([*(entity.get("aliases") or []), *(entity.get("text_aliases") or [])])
               if isinstance(a, str)]
    return {"id": f"e:{entity['id']}", "kind": "entity", "entity": entity["id"], "name": entity.get("name"),
            "type": entity.get("type"), "standing": entity.get("standing"), "stale": bool(entity.get("stale")),
            "aliases": aliases, "facts": entity.get("facts"), "degree": degree, "hub": degree > HUB_DEGREE}


def _fact(fact: dict, asked: dict) -> dict:
    text, cut = brief(fact.get("text"))
    return {"id": f"f:{fact['id']}", "kind": "fact", "fact": fact["id"], "text": text, "cut": cut,
            **{key: fact.get(key) for key in ("cat", "trust", "trust_level", "status", "origin", "first", "rec",
                                               "recalls", "dup_of")},
            "weak": list(fact.get("weak") or []), "merged": len(fact.get("mergedFrom") or []),
            "questions": asked.get(fact["id"], [])}


def _fact_edges(snap: dict, shown: list[dict], ent_ids: set) -> list[dict]:
    """A fact's entities, the fact it nearly repeats, contradictions and open merge questions between shown facts."""
    fact_ids = {f["id"] for f in shown}
    edges = [{"source": f"f:{f['id']}", "target": f"e:{e}", "kind": "about"}
             for f in shown for e in dict.fromkeys(f.get("ents") or ()) if e in ent_ids]
    edges += [{"source": f"f:{f['id']}", "target": f"f:{f['dup_of']}", "kind": "duplicate"}
              for f in shown if f.get("dup_of") in fact_ids]
    for c in snap.get("CONFLICTS") or []:
        if isinstance(c, dict) and c.get("a") in fact_ids and c.get("b") in fact_ids:
            relies = c.get("relies") if isinstance(c.get("relies"), dict) else {}
            on = relies.get("on")
            edges.append({"source": f"f:{c['a']}", "target": f"f:{c['b']}", "kind": "contradicts", "id": c.get("id"),
                          "score": c.get("score"), "relies": f"f:{on}" if on in (c["a"], c["b"]) else None,
                          "why": relies.get("why")})
    for item in snap.get("PENDING") or []:
        if isinstance(item, dict) and item.get("kind") == "merge" and item.get("keep") in fact_ids \
                and item.get("copy") in fact_ids:
            edges.append({"source": f"f:{item['copy']}", "target": f"f:{item['keep']}", "kind": "merge_question",
                          "id": item.get("id"), "current": item.get("current")})
    return edges
