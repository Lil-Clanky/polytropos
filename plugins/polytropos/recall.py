"""The Memory view of the dashboard tab: Hermes's built-in memory, what Holographic stores, and the notes folder.

Facts are listed through Holographic's own read-only exporter (memory_map.export_map), which leaves out what looks like
a secret or an instruction, and forgotten through its own MemoryStore.forget_fact, never with SQL of our own: a fact
lives on in its history tables unless Holographic itself removes it."""

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import board

_import_lock = threading.Lock()  # Hermes notes that a first import of native modules from threads can hang on Windows
MAX_FACTS = 1000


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


def view(home: Path, config: dict, *, store: int = 0, query: str = "", now: float | None = None) -> dict:
    """Everything the Memory view shows, for one store."""
    store_cfg = section(config)
    found = stores(home, config)
    base = {"provider": board.dig(config, "memory.provider") or None,
            "holographic": board.plugin_version(home / "plugins" / "holographic"),
            "embeddings": str(store_cfg.get("embeddings", "off")).lower() in ("on", "true", "yes", "1"),
            "embedding_model": store_cfg.get("embedding_model"), "budget": store_cfg.get("prefetch_max_tokens", 0),
            "builtin": builtin(home, config), "vault": vault_view(home, config),
            "stores": [str(p.relative_to(home)) if p.is_relative_to(home) else str(p) for p in found]}
    if not found:
        return {**base, "facts": [], "total": 0, "hidden": 0}
    index = store if 0 <= store < len(found) else 0
    try:
        snapshot = holographic("memory_map").export_map(str(found[index]), hermes_home=home,
                                                        config=store_cfg or None, max_facts=MAX_FACTS)
    except ImportError:
        return {**base, "store": index, "facts": [], "total": fact_count(found[index]), "hidden": 0,
                "problem": "Holographic is not installed in this profile, so its facts cannot be listed."}
    except sqlite3.OperationalError:
        return {**base, "store": index, "facts": [], "total": None, "hidden": 0,
                "problem": "Holographic's database is busy. Try again in a moment."}
    facts = [f for f in snapshot.get("FACTS") or [] if isinstance(f, dict)]
    words = query.casefold().split()
    if words:
        facts = [f for f in facts if all(w in str(f.get("text", "")).casefold() or
                                         any(w in str(e).casefold() for e in f.get("ents") or []) for w in words)]
    return {**base, "store": index, "total": len(snapshot.get("FACTS") or []),
            "hidden": len(snapshot.get("HIDDEN") or []),
            "facts": [{k: f.get(k) for k in ("id", "text", "cat", "trust_level", "status", "ents")}
                      for f in reversed(facts)][:300]}


def forget(home: Path, config: dict, store: int, fact_id: int) -> dict:
    """Holographic forgets one fact for good, with its history. Raises LookupError for an unknown fact or store."""
    found = stores(home, config)
    if not 0 <= store < len(found):
        raise LookupError("no such store")
    module = holographic("store")
    opened = module.MemoryStore(str(found[store]))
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
    cache = Path.home() / ".cache" / "qmd" / f"{index}.sqlite"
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
