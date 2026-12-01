"""The Memory view of the dashboard tab: Hermes's built-in memory, what Holographic stores, and the notes folder.

Facts are listed through Holographic's own read-only exporter (memory_map.export_map), which leaves out what looks like
a secret or an instruction, and forgotten through its own MemoryStore.forget_fact, never with SQL of our own: a fact
lives on in its history tables unless Holographic itself removes it."""

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import board, vault

_import_lock = threading.Lock()  # Hermes notes that a first import of native modules from threads can hang on Windows
MAX_FACTS = 1000
LISTED = 300  # the view lists the newest of them


def holographic(submodule: str):
    """A module of the profile's Holographic, as Hermes itself loads it."""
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


def builtin(home: Path, config: dict) -> list[dict]:
    """MEMORY.md and USER.md, as Hermes splits them into entries, and how full they are."""
    limits = {"MEMORY.md": board.dig(config, "memory.memory_char_limit", 2200),
              "USER.md": board.dig(config, "memory.user_char_limit", 1375)}
    out = []
    for name, limit in limits.items():
        try:
            text = (home / "memories" / name).read_text(encoding="utf-8")
        except (OSError, ValueError):
            text = ""
        entries = [e.strip() for e in text.split("\n§\n") if e.strip()]
        out.append({"name": name, "entries": entries, "chars": len("\n§\n".join(entries)),
                    "limit": limit if isinstance(limit, int) else None})
    return out


def view(home: Path, config: dict, *, store: str = "", query: str = "", now: float | None = None) -> dict:
    """Everything the Memory view shows, for one store: the one named, else the first."""
    store_cfg = section(config)
    found = stores(home, config)
    listed = names(home, found)
    base = {"provider": board.dig(config, "memory.provider") or None,
            "holographic": board.plugin_version(home / "plugins" / "holographic"),
            "embeddings": str(store_cfg.get("embeddings", "off")).lower() in ("on", "true", "yes", "1"),
            "embedding_model": store_cfg.get("embedding_model"), "budget": store_cfg.get("prefetch_max_tokens", 0),
            "builtin": builtin(home, config), "vault": vault_view(home, config),
            "stores": listed}
    if not found:
        return {**base, "facts": [], "total": 0, "hidden": 0}
    index = listed.index(store) if store in listed else 0
    try:
        snapshot = holographic("memory_map").export_map(str(found[index]), hermes_home=home,
                                                        config=store_cfg or None, max_facts=MAX_FACTS)
    except ImportError:
        return {**base, "store": listed[index], "facts": [], "total": fact_count(found[index]), "hidden": 0,
                "problem": "Holographic is not installed in this profile, so its facts cannot be listed."}
    except sqlite3.OperationalError:
        return {**base, "store": listed[index], "facts": [], "total": None, "hidden": 0,
                "problem": "Holographic's database is busy. Try again in a moment."}
    entity = {e.get("id"): e.get("name") for e in snapshot.get("ENT") or [] if isinstance(e, dict)}
    facts = [{**f, "ents": [entity[e] for e in f.get("ents") or [] if entity.get(e)]}  # Holographic lists ids
             for f in snapshot.get("FACTS") or [] if isinstance(f, dict)]
    words = query.casefold().split()
    if words:
        facts = [f for f in facts if all(w in str(f.get("text", "")).casefold() or
                                         any(w in str(e).casefold() for e in f["ents"]) for w in words)]
    limits = board.dig(snapshot, "SNAP.limits.facts", {}) or {}
    total = limits.get("total", len(snapshot.get("FACTS") or []))
    return {**base, "store": listed[index], "total": total, "hidden": len(snapshot.get("HIDDEN") or []),
            "searched": limits.get("shown", total),  # Holographic exports the newest MAX_FACTS; search looks in those
            "facts": [{k: f.get(k) for k in ("id", "text", "cat", "trust_level", "status", "ents")}
                      for f in reversed(facts)][:LISTED]}


def forget(home: Path, config: dict, store: str, fact_id: int) -> dict:
    """Holographic forgets one fact for good, with its history. Raises LookupError for an unknown fact or store, and
    ValueError when Holographic's own settings do not read, as Holographic then opens no store either."""
    found = stores(home, config)  # one scan: names and files must come from the same list
    path = dict(zip(names(home, found), found)).get(store)
    if path is None:
        raise LookupError("no such store: the list of stores changed, so reload the page")
    # opened with the profile's settings: another hrr_dim would make the store encode every fact anew
    opened = holographic("store").MemoryStore(str(path), default_trust=_setting(config, "default_trust", 0.5, float),
                                              hrr_dim=_setting(config, "hrr_dim", 1024, int))
    try:
        result = opened.forget_fact(int(fact_id))
    except Exception as error:  # Holographic's NotFound
        if type(error).__name__ == "NotFound":
            raise LookupError("no such fact") from None
        raise
    finally:
        opened.close()
    return {"forgotten": bool(result.get("forgotten")), "scrub": result.get("scrub")}


def vault_view(home: Path, config: dict) -> dict | None:
    """The notes folder: where it is, how many notes it has, and when qmd last indexed it."""
    settings = board.dig(config, "plugins.entries.polytropos.settings", {}) or {}
    folder, index = settings.get("vault"), settings.get("vault_index")
    if not folder or not index:
        return None
    path = Path(str(folder))
    count = 0
    if path.is_dir():
        for _ in path.rglob("*.md"):
            count += 1
            if count >= 50_000:
                break
    cache = vault.index_file(str(index))
    try:
        indexed = cache.stat().st_mtime
    except OSError:
        indexed = None
    return {"path": str(path), "exists": path.is_dir(), "notes": count, "index": str(index), "indexed": indexed,
            "age": time.time() - indexed if indexed else None}


def status(home: Path, config: dict) -> dict[str, Any]:
    found = stores(home, config)
    return {"provider": board.dig(config, "memory.provider") or None,
            "facts": fact_count(found[0]) if found else None,
            "vault": bool(board.dig(config, "plugins.entries.polytropos.settings.vault_index"))}
