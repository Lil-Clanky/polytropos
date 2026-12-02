"""The Memory view of the dashboard tab: Hermes's built-in memory, what Holographic stores, and the notes folder.

Facts are listed through Holographic's own read-only exporter (memory_map.export_map), which leaves out what looks like
a secret or an instruction, and changed only through its own MemoryStore (forget_fact, correct_fact), never with SQL of
our own: a fact lives on in its history tables unless Holographic itself removes it. One export per store is kept until
the store, the night's files or the settings change; the list, search, the graph and a fact's card all read that one.
Fact ids are per store: whatever the page keeps about a fact, it keys by store and id."""

import hashlib
import hmac
import inspect
import ipaddress
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import board, memgraph, notes, vault
from ._shared import guard
from .settings import shown_url

_import_lock = threading.Lock()  # Hermes notes that a first import of native modules from threads can hang on Windows
# shortcut: a store over 10,000 facts lists, searches and draws its newest 10,000; page the export when stores get there
EXPORT_FACTS = 10_000
LISTED = 300  # the view lists the newest of the facts that match
NEEDS = (0, 25, 0)  # export_map's limits arrived in Holographic 0.25.0
BUSY = "Holographic's database is busy. Try again in a moment."
NOT_INSTALLED = "Holographic is not installed in this profile, so its facts cannot be listed."
SOURCE = {"via": "dashboard", "origin": "said"}  # a correction typed in the tab is the person's own words
_KEPT = 4  # exports kept in memory: the most recently made
_exports: dict[str, tuple[tuple, dict]] = {}  # store path -> (what it was made from, the export)
_writes: dict[str, int] = {}  # store path -> writes of our own: an export made during one is not served after it
_export_locks: dict[str, threading.Lock] = {}
_exports_lock = threading.Lock()
OPENAI = ("https://api.openai.com/v1", "text-embedding-3-small")  # Holographic's defaults (embeddings.py) when unset
_ENTRY_KEY = os.urandom(16)  # names MEMORY.md entries in this process only: no hash of a secret leaves it
_FAILURE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\S*\s.*?holographic: (?:embeddings endpoint failed \((.*)\);"
                      r"|search by meaning is on but cannot run \((.*)\);|(embeddings endpoint works again))")
# Hermes logs this after Holographic started; Holographic logs "cannot run" just before it, at every start it cannot
_STARTED = re.compile(r"^\d{4}-\d\d-\d\d \S+ INFO agent\.memory_manager: Memory provider 'holographic' registered")


class Unavailable(Exception):
    """Holographic cannot list this store, or Hermes cannot change its memory here; the message says what to do."""


def holographic(submodule: str):
    """A module of the profile's Holographic, as Hermes itself loads it (the package itself for "")."""
    with _import_lock:
        from plugins.memory import import_provider_module  # Hermes; ImportError outside it
        return import_provider_module("holographic", submodule)


def section(config: dict) -> dict:
    data = board.dig(config, "plugins.hermes-memory-store", {})
    return data if isinstance(data, dict) else {}


def stores(home: Path, config: dict) -> list[Path]:
    """Holographic's database files: the profile's, and with scope user, chat or thread one per user or chat."""
    raw = str(section(config).get("db_path") or "$HERMES_HOME/memory_store.db")
    main = Path(raw.replace("$HERMES_HOME", str(home)).replace("${HERMES_HOME}", str(home))).expanduser()
    found = [main] if main.is_file() else []
    scope = section(config).get("scope", "profile")
    if scope in ("user", "chat", "thread"):
        folder = main.parent / ("holographic-users" if scope == "user" else "holographic-chats")
        found += sorted(folder.glob("*.db"))
    return found


def names(home: Path, found: list[Path]) -> list[str]:
    """The stores as the view lists them: a path in the profile relative to it. The view and forget name a store by
    this, never by its place in the list, which a new chat's store shifts. Forward slashes on every system."""
    return [p.relative_to(home).as_posix() if p.is_relative_to(home) else str(p) for p in found]


def _store_path(home: Path, config: dict, store: str) -> Path:
    found = stores(home, config)  # one scan: names and files must come from the same list
    path = dict(zip(names(home, found), found)).get(store)
    if path is None:
        raise LookupError("no such store: the list of stores changed, so reload the page")
    return path


def _setting(config: dict, key: str, default, kind):
    """A number of Holographic's settings, read as Holographic reads it."""
    try:
        return kind(section(config).get(key, default))
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"plugins.hermes-memory-store.{key} must be a number") from None


def fact_count(path: Path) -> int | None:
    """How many facts a store holds, read-only and quick, for the status card."""
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2) as db:
            return int(db.execute("SELECT COUNT(*) FROM facts").fetchone()[0])
    except sqlite3.Error:
        return None


# --- the export, kept per store

def export(home: Path, config: dict, path: Path) -> dict:
    """Holographic's memory map of one store, made again only when the store, its write-ahead log, the night's files
    or the settings changed, or an hour passed (the week and "stale" move on). Raises Unavailable."""
    store_cfg = section(config)
    key = str(path)
    with _exports_lock:
        lock = _export_locks.setdefault(key, threading.Lock())
    with lock:  # requests that come together wait for one export
        # before the export: a write during it makes the next stamp differ, by its file times or by drop()'s count
        stamp = _writes.get(key, 0), _stamp(home, path, store_cfg)
        with _exports_lock:
            hit = _exports.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
        data = _export(home, path, store_cfg)
        with _exports_lock:
            _exports.pop(key, None)
            _exports[key] = (stamp, data)
            while len(_exports) > _KEPT:
                _exports.pop(next(iter(_exports)))
    return data


def drop(path: Path) -> None:
    """Forget a store's export after a write of our own: a file time may not show a change made in the same tick, and
    an export that ran during the write must not be served after it."""
    with _exports_lock:
        _exports.pop(str(path), None)
        _writes[str(path)] = _writes.get(str(path), 0) + 1


def _stamp(home: Path, path: Path, store_cfg: dict) -> tuple:
    seen = []
    for file in (path, Path(f"{path}-wal"), home / "cache" / "dream-proposals.json", home / "cache" / "dream.json",
                 home / "pending" / "memory"):
        try:
            stat = file.stat()
            seen.append((stat.st_size, stat.st_mtime_ns))
        except OSError:
            seen.append(None)
    return tuple(seen), json.dumps(store_cfg, sort_keys=True, default=str), int(time.time() // 3600)


def _export(home: Path, path: Path, store_cfg: dict) -> dict:
    version = board.plugin_version(home / "plugins" / "holographic")
    try:
        export_map = holographic("memory_map").export_map
    except ImportError as error:
        if not (home / "plugins" / "holographic" / "plugin.yaml").is_file():
            raise Unavailable(NOT_INSTALLED) from None
        raise Unavailable(_too_old(version) if _older(version) else
                          f"{_named(version)} is installed but did not load ({type(error).__name__}). "
                          "Run hermes polytropos doctor.") from None
    if _older(version) or not _takes_limits(export_map):
        raise Unavailable(_too_old(version))
    try:
        data = export_map(str(path), hermes_home=home, config=store_cfg or None, max_facts=EXPORT_FACTS,
                          max_entities=None)
    except FileNotFoundError:
        raise Unavailable("This store is gone. Reload the page.") from None
    except (sqlite3.OperationalError, RuntimeError):  # RuntimeError: Holographic's read transaction ended early
        raise Unavailable(BUSY) from None
    except ValueError:
        raise Unavailable("Holographic's settings could not be read. Check plugins.hermes-memory-store in "
                          "config.yaml, or run hermes polytropos doctor.") from None
    except Exception as error:  # a store or a release this view does not know: say which, not a traceback
        raise Unavailable(f"Holographic could not read this store ({type(error).__name__}).") from None
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise Unavailable("This Holographic exports its memory in a format this Polytropos does not know. "
                          "Update Polytropos.")
    return {**data, "degrees": _degrees(path)}


def _degrees(path: Path) -> dict[int, int] | None:
    """Each entity's edges in Holographic's graph table, counted as its recall counts them to skip hubs (graph.py,
    entity_degrees): every row, also those of facts the export hides or leaves out. Read-only; None without it."""
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=2)) as db:
            return dict(db.execute("SELECT eid, COUNT(*) FROM (SELECT src_entity_id AS eid FROM entity_relations "
                                   "UNION ALL SELECT dst_entity_id FROM entity_relations) GROUP BY eid"))
    except (sqlite3.Error, OSError, ValueError):
        return None


def _older(version: str | None) -> bool:
    parts = re.findall(r"\d+", version or "")[:3]
    return bool(parts) and tuple(int(p) for p in parts) < NEEDS


def _takes_limits(export_map) -> bool:
    try:
        params = inspect.signature(export_map).parameters.values()
    except (TypeError, ValueError):  # a callable Python cannot describe: try it
        return True
    return any(p.name == "max_facts" or p.kind is p.VAR_KEYWORD for p in params)


def _named(version: str | None) -> str:
    return f"Holographic {version}" if version else "Holographic"


def _too_old(version: str | None) -> str:
    return (f"{_named(version)} is too old for this view: it needs {'.'.join(map(str, NEEDS))} or newer. "
            "Update it with: hermes plugins update holographic")


# --- the view

def view(home: Path, config: dict, *, store: str = "", query: str = "", status: str = "all",
         now: float | None = None) -> dict:
    """Everything the Memory view shows, for one store: the one named, else the first."""
    store_cfg = section(config)
    found = stores(home, config)
    listed = names(home, found)
    seen, memory_md = meaning(home, config), builtin(home, config)
    base = {"provider": board.dig(config, "memory.provider") or None,
            "holographic": board.plugin_version(home / "plugins" / "holographic"),
            "embeddings": seen["on"], "embedding_model": seen["model"],
            "budget": store_cfg.get("prefetch_max_tokens", 0), "meaning": seen, "builtin": memory_md,
            "vault": vault_view(home, config), "notes_folders": vault.obsidian_vaults(), "stores": listed,
            # every answer has every field: without a store, or when Holographic cannot answer, they stay empty
            "store": None, "matched": 0, "searched": 0, "hidden_why": {}, "counts": None, "made": None,
            "conflicts": [], "questions": [], "week": []}
    if not found:
        return {**base, "facts": [], "total": 0, "hidden": 0}
    index = listed.index(store) if store in listed else 0
    try:
        snap = export(home, config, found[index])
    except Unavailable as error:
        return {**base, "store": listed[index], "facts": [], "total": fact_count(found[index]), "hidden": 0,
                "problem": str(error)}
    entity = {e.get("id"): e.get("name") for e in snap.get("ENT") or [] if isinstance(e, dict)}
    every = [f for f in snap.get("FACTS") or [] if isinstance(f, dict)]
    by_id = {f.get("id"): f for f in every}
    asked = memgraph.questions(snap)
    facts = [f for f in every if status not in ("current", "ended") or f.get("status") == status]
    words = query.casefold().split()
    if words:
        facts = [f for f in facts if all(w in str(f.get("text", "")).casefold() or
                                         any(w in str(entity.get(e, "")).casefold() for e in f.get("ents") or [])
                                         for w in words)]
    limits = board.dig(snap, "SNAP.limits.facts", {}) or {}
    total = limits.get("total", len(every))
    hidden = [h for h in snap.get("HIDDEN") or [] if isinstance(h, dict)]
    redact, in_file = _redactor(), {item["key"] for item in memory_md[0]["items"]}
    return {**base, "store": listed[index], "total": total, "matched": len(facts),
            "searched": limits.get("shown", total),  # the export holds the newest EXPORT_FACTS; search looks in those
            "hidden": len(hidden), "hidden_why": dict(Counter(str(h.get("why")) for h in hidden)),
            "counts": board.dig(snap, "SNAP.counts"), "made": board.dig(snap, "SNAP.made"),
            "facts": [_listed(f, entity, asked) for f in reversed(facts[-LISTED:])],
            "conflicts": [_conflict(c, by_id, entity) for c in snap.get("CONFLICTS") or [] if isinstance(c, dict)],
            "questions": [_question(q, by_id, redact, in_file) for q in snap.get("PENDING") or []
                          if isinstance(q, dict) and q.get("kind") != "conflict"],  # conflicts are in their own list
            "week": [_change(e, by_id) for e in snap.get("FEED") or [] if isinstance(e, dict)]}


def _listed(fact: dict, entity: dict, asked: dict) -> dict:
    return {**{k: fact.get(k) for k in ("id", "text", "cat", "origin", "trust", "trust_level", "status", "from", "to",
                                         "first", "rec", "recalls", "dup_of")},
            "weak": list(fact.get("weak") or []), "merged": len(fact.get("mergedFrom") or []),
            "questions": asked.get(fact.get("id"), []),
            "ents": [entity[e] for e in fact.get("ents") or [] if entity.get(e)]}  # Holographic lists ids


def _brief(fact_id, by_id: dict) -> dict:
    """A fact another item names: its text only when the export shows the fact (a hidden one is named by id)."""
    fact = by_id.get(fact_id) or {}
    return {"id": fact_id, "text": fact.get("text"), "status": fact.get("status"),
            "trust_level": fact.get("trust_level")}


def _conflict(item: dict, by_id: dict, entity: dict) -> dict:
    return {**{k: item.get(k) for k in ("id", "score", "since", "differ", "relies")},
            "a": _brief(item.get("a"), by_id), "b": _brief(item.get("b"), by_id),
            "shared": [entity[e] for e in item.get("shared") or [] if entity.get(e)]}


_QUOTES = {"memory_conflict": "entry", "relevant": "text"}  # the MEMORY.md entry a question quotes, by its kind


def _question(item: dict, by_id: dict, redact, in_file: set) -> dict:
    """An open question, with the facts it names as short facts. The MEMORY.md entry it quotes, as dream's report saved
    it, is masked as builtin() masks the file, since Holographic's own screen misses some secrets; its "key" names the
    entry for POST /memory/builtin, null when the entry is no longer in MEMORY.md as written."""
    out = {**item, **{k: _brief(item[k], by_id) for k in ("keep", "copy", "fact") if k in item}}
    field = _QUOTES.get(item.get("kind"))
    if field and isinstance(item.get(field), str):
        entry = item[field].strip()
        out["key"] = _key(entry) if _key(entry) in in_file else None
        out[field] = _masked(entry, redact)
        for name in ("memory_numbers", "memory_negations"):  # taken from the entry too
            if isinstance(out.get(name), list):
                out[name] = [_masked(str(v), redact) for v in out[name]]
    return out


def _masked(text: str, redact) -> str:
    return redact(text) if redact else text  # outside Hermes no redaction runs, as builtin() says with "checked"


def _change(event: dict, by_id: dict) -> dict:
    return {**event, "text": (by_id.get(event["f"]) or {}).get("text")} if "f" in event else dict(event)


def fact(home: Path, config: dict, store: str, fact_id: int) -> dict:
    """One fact as the export holds it, for its card: every version, where it was written, its confirmations, the
    contradictions and questions about it and the copies merged into it."""
    snap = export(home, config, _store_path(home, config, store))
    every = [f for f in snap.get("FACTS") or [] if isinstance(f, dict)]
    found = next((f for f in every if f.get("id") == fact_id), None)
    if found is None:
        raise LookupError("no such fact: it is forgotten, hidden because it looks like a secret or an instruction, "
                          f"or older than the newest {EXPORT_FACTS:,}")
    entity = {e.get("id"): e.get("name") for e in snap.get("ENT") or [] if isinstance(e, dict)}
    by_id = {f.get("id"): f for f in every}
    return {**found, "ents": [{"id": e, "name": entity.get(e)} for e in found.get("ents") or []],
            "questions": memgraph.questions(snap).get(fact_id, []),
            "conflicts": [_conflict(c, by_id, entity) for c in snap.get("CONFLICTS") or []
                          if isinstance(c, dict) and fact_id in (c.get("a"), c.get("b"))],
            "merges": [m for m in snap.get("MERGES") or [] if isinstance(m, dict) and m.get("into") == fact_id]}


def graph(home: Path, config: dict, *, store: str = "", limit: int = 300, with_notes: bool = True) -> dict:
    """The memory as nodes and edges: one store's entities and facts, and the notes folder beside them. With no store,
    or one Holographic cannot read, the notes alone and the problem."""
    found = stores(home, config)
    listed = names(home, found)
    index = listed.index(store) if store in listed else 0
    snap, problem = {}, None
    if found:
        try:
            snap = export(home, config, found[index])
        except Unavailable as error:
            problem = str(error)
    folder = _folder(config)
    scan = board.cached(("notes", str(home), str(folder)), lambda: notes.read(home, folder), ttl=15.0) \
        if with_notes and folder else None
    return {"store": listed[index] if found else None, "stores": listed, "problem": problem,
            **memgraph.build(snap, limit=limit, scan=scan)}


# --- changes, each through Holographic's own store

def _open(path: Path, config: dict):
    # opened with the profile's settings: another hrr_dim would make the store encode every fact anew
    return holographic("store").MemoryStore(str(path), default_trust=_setting(config, "default_trust", 0.5, float),
                                            hrr_dim=_setting(config, "hrr_dim", 1024, int))


def _plain(error: Exception, missing: str = "no such fact") -> Exception:
    """Holographic's own errors as the API's: a missing fact is a LookupError, a duplicate names the fact it repeats."""
    name = type(error).__name__
    if name == "NotFound":
        return LookupError(missing)
    if name == "DuplicateContentError":
        return ValueError(f"fact #{getattr(error, 'fact_id', '?')} already says this")
    return error


def forget(home: Path, config: dict, store: str, fact_id: int) -> dict:
    """Holographic forgets one fact for good, with its history. Raises LookupError for an unknown fact or store, and
    ValueError when Holographic's own settings do not read, as Holographic then opens no store either."""
    path = _store_path(home, config, store)
    opened = _open(path, config)
    try:
        result = opened.forget_fact(int(fact_id))
    except Exception as error:
        raise _plain(error) from None
    finally:
        opened.close()
        drop(path)
    return {"forgotten": bool(result.get("forgotten")), "scrub": result.get("scrub")}


def correct(home: Path, config: dict, store: str, fact_id: int, text: str) -> dict:
    """Holographic corrects a fact's text: the old text stays in the fact's history as corrected and is never recalled
    again. The new text must pass the screen Holographic puts a person's own words through. A store without history
    is changed in place, as Holographic's update does."""
    text = text.strip()
    if not text:
        raise ValueError("The new text is empty")
    if problem := _write_problem(text):
        raise ValueError(f"Holographic would not store this text: {problem}")
    path = _store_path(home, config, store)
    opened = _open(path, config)
    try:
        if callable(getattr(opened, "history_ready", None)) and opened.history_ready():
            result = opened.correct_fact(int(fact_id), text, source=dict(SOURCE))
        elif opened.update_fact(int(fact_id), content=text, source=dict(SOURCE)):
            result = {"status": "corrected"}
        else:
            raise LookupError("no such fact")
    except Exception as error:
        raise _plain(error) from None
    finally:
        opened.close()
        drop(path)
    return {"status": result.get("status")}


def confirm(home: Path, config: dict, store: str, fact_id: int) -> dict:
    """The person confirms a current fact, as Holographic's own fact_feedback "confirmed" records it: the fact counts
    as confirmed, and its trust rises once (Holographic counts one confirmation a day from the dashboard)."""
    path = _store_path(home, config, store)
    opened = _open(path, config)
    try:
        result = opened.record_confirmation(int(fact_id), dict(SOURCE))
    except Exception as error:
        raise _plain(error, "no such current fact: only a fact that holds now can be confirmed") from None
    finally:
        opened.close()
        drop(path)
    return {"confirmed": bool(result.get("confirmed")), "confirmations": result.get("confirmations"),
            "trust": result.get("trust_score"), "origin": result.get("origin")}


def _write_problem(text: str) -> str | None:
    """Why Holographic would not store *text* as a fact the person wrote, or None."""
    try:
        check = getattr(holographic(""), "_write_problem", None)
    except ImportError:
        check = None
    if check is not None:
        return check(text, True)
    screen = getattr(holographic("memory_map"), "_screen", None)  # before _write_problem: its export screen
    if screen is None:
        raise Unavailable("This Holographic cannot check a correction. Update it with: "
                          "hermes plugins update holographic")
    why = screen(text)
    return {"credential": "looks like it holds a secret", "instruction": "reads like an instruction",
            "markup": "contains markup"}.get(why, why) if why else None


def forget_hidden(home: Path, config: dict, store: str, count: int, why: str | None = None) -> dict:
    """Forget the facts the export hides (all, or those hidden for one reason): they look like a secret or an
    instruction, so the page shows only how many. *count* is the number the page showed; another number means they
    changed since, and nothing is forgotten."""
    path = _store_path(home, config, store)
    hidden = [h.get("id") for h in export(home, config, path).get("HIDDEN") or []
              if isinstance(h, dict) and (why is None or h.get("why") == why)]
    if count != len(hidden):
        raise ValueError("The hidden facts changed since the page loaded. Reload it and try again.")
    opened = _open(path, config)
    gone = 0
    try:
        for fact_id in hidden:
            try:
                gone += bool(opened.forget_fact(int(fact_id)).get("forgotten"))
            except Exception as error:
                if type(error).__name__ != "NotFound":  # forgotten meanwhile: the count says so
                    raise _plain(error) from None
    finally:
        opened.close()
        drop(path)
    return {"forgotten": gone}


# --- MEMORY.md and USER.md

def _redactor():
    from .doctor import _redact  # Hermes's own redaction, as the doctor's secret check uses it; None outside Hermes
    return _redact()


def _key(entry: str) -> str:
    return hmac.new(_ENTRY_KEY, entry.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _entries(text: str) -> list[tuple[str, int, int]]:
    """(entry, its first line, its last line) as Hermes splits the file: entries between § lines, stripped."""
    out, line = [], 1
    for part in text.split("\n§\n"):
        entry = part.strip()
        if entry:
            first = line + part[:len(part) - len(part.lstrip())].count("\n")
            out.append((entry, first, first + entry.count("\n")))
        line += part.count("\n") + 2
    return out


def builtin(home: Path, config: dict) -> list[dict]:
    """MEMORY.md and USER.md, as Hermes splits them into entries, and how full they are. An entry Hermes's redaction
    would change is shown masked, with the lines that hold the secret: the secret itself never leaves this process."""
    limits = {"MEMORY.md": board.dig(config, "memory.memory_char_limit", 2200),
              "USER.md": board.dig(config, "memory.user_char_limit", 1375)}
    redact = _redactor()
    out = []
    for name, limit in limits.items():
        try:  # utf-8-sig as Hermes reads it: a BOM from Notepad must not stick to the first entry
            text = (home / "memories" / name).read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            text = ""
        items = []
        for entry, first, last in _entries(text):
            shown = redact(entry) if redact else entry
            secret = [first + i for i, row in enumerate(entry.split("\n")) if redact(row) != row] if shown != entry \
                else []
            items.append({"key": _key(entry), "text": shown, "lines": [first, last],
                          "secret_lines": secret or (list(range(first, last + 1)) if shown != entry else [])})
        out.append({"name": name, "path": f"memories/{name}", "entries": [i["text"] for i in items], "items": items,
                    "chars": len("\n§\n".join(e for e, _, _ in _entries(text))),
                    "limit": limit if isinstance(limit, int) else None, "checked": redact is not None})
    return out


def change_builtin(home: Path, name: str, key: str, action: str, text: str | None = None) -> dict:
    """Remove, mask or rewrite one entry of MEMORY.md or USER.md through Hermes's own memory tool, with its lock and
    § separators. Only the entry the page showed (by its key) changes: one that changed since is not touched."""
    target = {"MEMORY.md": "memory", "USER.md": "user"}[name]
    try:
        current = (home / "memories" / name).read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        current = ""
    entry = next((e for e, _, _ in _entries(current) if hmac.compare_digest(_key(e), key)), None)
    if entry is None:
        raise LookupError(f"That entry is no longer in {name}. Reload the page.")
    if action == "edit" and (not text or not text.strip() or "\n§\n" in f"\n{text.strip()}\n"):
        raise ValueError("The new text must not be empty or hold a line with only §")
    redact = _redactor()
    if action == "mask" and redact is None:
        raise Unavailable("Hermes's redaction is not available here, so nothing can be masked.")
    try:
        from tools.memory_tool import load_on_disk_store  # Hermes; the request's profile
    except ImportError:
        raise Unavailable("Hermes's memory tool is not available here.") from None
    store = load_on_disk_store()
    if action == "remove":
        result = store.remove(target, entry, matched_entry=entry)
    else:
        result = store.replace(target, entry, redact(entry) if action == "mask" else text.strip(), matched_entry=entry)
    if not isinstance(result, dict) or not result.get("success"):  # its message can quote entries: never passed on
        raise ValueError(f"Hermes did not change {name}: the entry may have changed, or the new text is too long or "
                         "not allowed in memory.")
    return {"file": name, "done": action}


# --- search by meaning and the notes folder

def meaning(home: Path, config: dict) -> dict:
    """Search by meaning as it is, not as config.yaml says: whether it is on, the model and where it comes from,
    whether a local Ollama answers and has the model, and the last failure Holographic logged."""
    store_cfg = section(config)
    on = str(store_cfg.get("embeddings", "off")).strip().lower() in ("on", "true", "yes", "1")
    # unset, Holographic sends to OpenAI's API: the view names that, so the person sees their memory leaves the machine
    url = str(store_cfg.get("embedding_url") or (OPENAI[0] if on else "")).strip()
    model = store_cfg.get("embedding_model") or (OPENAI[1] if on else None)
    return board.cached(("meaning", str(home), on, url, str(model)),
                        lambda: _meaning(home, on, url, model), ttl=30.0)


def _meaning(home: Path, on: bool, url: str, model) -> dict:
    out = {"on": on, "model": model, "where": shown_url(url) if url else None, "answers": None,
           "has_model": None, "last_error": _logged_failure(home) if on else None}
    if on and url and _nearby(url):  # an address on the internet is not the dashboard's to call
        status, body = board.http_get(guard.ollama_root(url) + "/api/tags")
        out["answers"] = status is not None
        listed = body.get("models") if isinstance(body, dict) else None
        if status == 200 and isinstance(listed, list) and model:
            tags = {str(m.get("name")) for m in listed if isinstance(m, dict)}
            out["has_model"] = model in tags or f"{model}:latest" in tags
    return out


def _nearby(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")
    return ip.is_loopback or ip.is_private


def _logged_failure(home: Path) -> dict | None:
    """The last time Holographic logged that search by meaning failed, and why; None once it logged that the
    endpoint works again, once it started without "cannot run" (numpy installed, say), or when it logged nothing. Only
    the end of agent.log is read."""
    try:
        with open(home / "logs" / "agent.log", "rb") as handle:
            handle.seek(max(0, handle.seek(0, os.SEEK_END) - 256_000))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    last, at_start, warned = None, False, False  # warned: "cannot run" since Holographic last started
    for line in tail.splitlines():
        if _STARTED.match(line):
            if at_start and not warned:
                last = None
            warned = False
        elif (found := _FAILURE.match(line)) is not None:
            last = None if found.group(4) else {"when": found.group(1), "why": found.group(2) or found.group(3)}
            at_start = warned = found.group(3) is not None
    if last is not None:
        redact = _redactor()
        last["why"] = (redact(last["why"]) if redact else last["why"])[:200]
    return last


def _folder(config: dict) -> str | None:
    return board.dig(config, "plugins.entries.polytropos.settings.vault") or None


def note(config: dict, path: str) -> dict:
    """One note of the notes folder, for the graph's note card."""
    folder = _folder(config)
    if not folder:
        raise LookupError("This profile has no notes folder")
    return notes.text(folder, path)


def vault_view(home: Path, config: dict) -> dict | None:
    """The notes folder: where it is, how many notes it has, whether qmd indexed it after its newest note changed."""
    settings = board.dig(config, "plugins.entries.polytropos.settings", {}) or {}
    folder, index = settings.get("vault"), settings.get("vault_index")
    if not folder or not index:
        return None
    found = board.cached(("notes-stats", str(folder)), lambda: notes.stats(folder), ttl=15.0)
    indexed, newest = vault.indexed(str(index)), found["newest"]
    return {"path": str(folder), "exists": found["exists"], "notes": found["count"], "truncated": found["truncated"],
            "newest": newest, "index": str(index), "indexed": indexed,
            "age": time.time() - indexed if indexed else None,
            "stale": bool(newest and (indexed is None or newest > indexed)), "qmd": shutil.which("qmd") is not None}


def status(home: Path, config: dict) -> dict[str, Any]:
    found = stores(home, config)
    return {"provider": board.dig(config, "memory.provider") or None,
            "facts": fact_count(found[0]) if found else None,
            "vault": bool(board.dig(config, "plugins.entries.polytropos.settings.vault_index"))}
