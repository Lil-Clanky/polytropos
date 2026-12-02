"""The notes tools of the memory part: search your vault by keywords, and read one note, through qmd. qmd searches
here with BM25 only (`qmd search`, `qmd get`), so none of its models loads. Each profile has its own qmd index."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import notes
from .programs import child_env

COLLECTION = "obsidian"
MAX_CHARS = 12_000  # one note at most: a small local model's window is 8k tokens
SEARCH = {"name": "notes_search", "description": (
    "Search the user's own notes (their Obsidian vault) by keywords. Use it when a question may be answered by "
    "something the user wrote down. Returns the matching notes with a short excerpt; read one with notes_read."),
    "parameters": {"type": "object", "properties": {
        "query": {"type": "string", "description": "Keywords to look for"},
        "limit": {"type": "integer", "description": "How many notes, 1 to 20 (default 8)"}},
        "required": ["query"]}}
READ = {"name": "notes_read", "description": "Read one of the user's notes, by the path that notes_search returned.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "The note's path, such as projects/lisbon.md"}},
            "required": ["path"]}}
_PATH = re.compile(r"[^\0\n?\\]{1,400}")  # a ? would start qmd's ?index=; # and : can be in a note's name
LOOK_EVERY = 60  # seconds between two looks at the notes' age from a search
UPDATE_EVERY = 600  # seconds between two index updates a search starts
UPDATING = "The notes index is being updated with recent changes, so the newest notes may be missing here."
_looked: dict[str, float] = {}  # index -> when a search last looked at the notes' age
_updates: dict[str, tuple[float, subprocess.Popen]] = {}  # index -> (when, the qmd update a search started)
_fresh_lock = threading.Lock()


def index_file(index: str) -> Path:
    """Where qmd keeps an index: under XDG_CACHE_HOME, which qmd follows, else ~/.cache."""
    cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    return Path(cache or Path.home() / ".cache") / "qmd" / f"{index}.sqlite"


def indexed(index: str) -> float | None:
    """When qmd last wrote the index: its database or its write-ahead log, whichever is newer."""
    times = []
    for path in (index_file(index), Path(f"{index_file(index)}-wal")):
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times, default=None)


def freshen(index: str, folder) -> bool:
    """Start `qmd update` in the background when a note changed after qmd last indexed the folder: so the agent finds
    what was written after set-up. Looks at most once a minute, starts at most once in ten; True while it runs."""
    now = time.monotonic()
    with _fresh_lock:
        when, job = _updates.get(index, (None, None))
        if job is not None and job.poll() is None:
            return True
        if (not folder or now - _looked.get(index, -LOOK_EVERY) < LOOK_EVERY
                or (when is not None and now - when < UPDATE_EVERY)):
            return False
        _looked[index] = now
    newest, found = notes.stats(folder)["newest"], shutil.which("qmd")
    if newest is None or not found or newest <= (indexed(index) or 0):
        return False
    try:
        job = subprocess.Popen([found, "--index", index, "update"], env=child_env(), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        return False
    with _fresh_lock:
        _updates[index] = (now, job)
    return True


def index_name(home: Path) -> str:
    """This profile's qmd index, so two profiles keep their vaults apart."""
    return "polytropos-" + hashlib.sha256(str(home).encode()).hexdigest()[:10]


def folder_id(folder) -> str:
    return hashlib.sha256(str(folder).encode("utf-8")).hexdigest()[:12]


def obsidian_vaults(environ=os.environ) -> list[dict]:
    """The vaults Obsidian lists in its own obsidian.json, each an existing folder, once: the notes folders the page may
    offer. Obsidian keeps that file in its config folder on macOS, Windows, Linux and in its Flatpak."""
    home = Path.home()
    places = (home / "Library" / "Application Support" / "obsidian",
              Path(environ.get("APPDATA") or home / "AppData" / "Roaming") / "obsidian",
              Path(environ.get("XDG_CONFIG_HOME") or home / ".config") / "obsidian",
              home / ".var" / "app" / "md.obsidian.Obsidian" / "config" / "obsidian")
    found: dict[str, dict] = {}
    for place in places:
        try:
            listed = json.loads((place / "obsidian.json").read_text(encoding="utf-8")).get("vaults")
        except (OSError, ValueError, AttributeError):
            continue
        for entry in listed.values() if isinstance(listed, dict) else ():
            path = entry.get("path") if isinstance(entry, dict) else None
            try:  # a vault on a drive that is gone, or a path no folder can have, is left out
                folder = Path(path).expanduser() if isinstance(path, str) and path else None
                if folder is None or not folder.is_absolute() or not folder.is_dir():
                    continue
                folder = folder.resolve()
            except (OSError, ValueError, RuntimeError):
                continue
            found.setdefault(str(folder), {"id": folder_id(folder), "path": str(folder), "name": folder.name})
    return sorted(found.values(), key=lambda f: f["name"].lower())


def qmd(args: list[str], timeout: float = 30) -> subprocess.CompletedProcess:
    found = shutil.which("qmd")
    if not found:
        raise FileNotFoundError("qmd is not installed")
    return subprocess.run([found, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=child_env(), stdin=subprocess.DEVNULL)


def _error(what: str) -> str:
    return json.dumps({"error": what})


def search(index: str, query: str, limit: int = 8, folder=None) -> str:
    if not isinstance(query, str) or not query.strip():
        return _error("query is empty")
    limit = limit if isinstance(limit, int) and 1 <= limit <= 20 else 8
    updating = freshen(index, folder)
    try:
        # after --, a query such as "-n" stays a query: qmd would read it as an option and search everywhere
        done = qmd(["--index", index, "search", "-c", COLLECTION, "-n", str(limit), "--json", "--", query.strip()])
        hits = json.loads(done.stdout or "[]") if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        return _error(f"the notes search did not run: {type(error).__name__}")
    if not isinstance(hits, list):
        return _error("the notes search failed")
    found = {"results": [{"path": _path(h.get("file")), "title": h.get("title"), "excerpt": _excerpt(h.get("snippet"))}
                         for h in hits if isinstance(h, dict)]}
    return json.dumps({**found, "note": UPDATING} if updating else found, ensure_ascii=False)


def read(index: str, path: str) -> str:
    """One note by the path notes_search gave. Only a plain relative path: qmd takes ?index= in a virtual path and
    would then read another index, such as another profile's notes."""
    if (not isinstance(path, str) or not _PATH.fullmatch(path) or path.startswith("/") or "://" in path
            or ".." in Path(path).parts):
        return _error("path is not a note path")
    target = f"qmd://{COLLECTION}/{path}"
    try:
        done = qmd(["--index", index, "get", target])
    except (OSError, subprocess.SubprocessError) as error:
        return _error(f"the note was not read: {type(error).__name__}")
    if done.returncode:
        return _error("no such note")
    text = re.sub(r"(?m)^\d+: ", "", done.stdout.split("\n---\n", 1)[-1]).strip()  # qmd numbers the lines
    return json.dumps({"path": path, "text": text[:MAX_CHARS], "cut": len(text) > MAX_CHARS}, ensure_ascii=False)


def _path(file) -> str | None:
    """qmd://obsidian/projects/lisbon.md?index=… → projects/lisbon.md"""
    if not isinstance(file, str):
        return None
    return file.split("?", 1)[0].removeprefix(f"qmd://{COLLECTION}/")


def _excerpt(snippet) -> str:
    if not isinstance(snippet, str):
        return ""
    return "\n".join(line for line in snippet.splitlines() if not line.startswith("@@")).strip()[:400]


def register(ctx, index: str) -> None:
    """The two tools, for a profile with a vault. Their results never reach a cloud model: the router withholds them."""
    folder = ctx.get_config("vault", None)  # a search keeps the index of this folder fresh
    ctx.register_tool(name="notes_search", toolset="polytropos", schema=SEARCH,
                      handler=lambda args, **_: search(index, args.get("query"), args.get("limit") or 8, folder),
                      description=SEARCH["description"], emoji="📒")
    ctx.register_tool(name="notes_read", toolset="polytropos", schema=READ,
                      handler=lambda args, **_: read(index, args.get("path")),
                      description=READ["description"], emoji="📒")
