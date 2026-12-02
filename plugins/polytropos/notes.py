"""The notes folder as a graph: each note's [[wikilinks]], Markdown links to other notes, #tags and the tags and
aliases of its front matter, read from the Markdown files themselves (qmd keeps no links). A file is read again only
when its size or modification time changed; what was read is kept in plugin-data, so a restart reads only that.

Only .md files inside the folder are read. A symlink is followed only to a note inside the folder, a linked folder (or
a Windows junction) never; a file over MAX_BYTES is listed, not read; the walk stops after MAX_NOTES notes. Every path
this module returns is relative to the folder, with forward slashes: nothing outside the folder is named."""

import json
import os
import posixpath
import re
import threading
import time
import unicodedata
import urllib.parse
from collections import Counter
from pathlib import Path

MAX_NOTES = 20_000
MAX_BYTES = 1_000_000  # a larger note is listed, not read
_MAX_FRONT = 64_000
_CACHE = "notes-cache.json"
_VERSION = 1
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_CODE = re.compile(r"(`+)(?:(?!\1).)*?\1")
_WIKI = re.compile(r"!?\[\[([^\[\]\n]{1,400})\]\]")
_LINK = re.compile(r"\[[^\]\n]*\]\(<?([^()<>\s]{1,400})>?(?:\s+\"[^\"\n]*\")?\)")
_TAG = re.compile(r"(?<!\S)#([^\s#\[\](){}<>,.;:!?\"'`|\\]{1,100})")
_ATTACHMENT = re.compile(r"\.(png|jpe?g|gif|svg|webp|bmp|avif|pdf|mp3|wav|ogg|m4a|flac|mp4|webm|mov|mkv|canvas|base|"
                         r"excalidraw|csv|zip)$", re.IGNORECASE)
_ABSOLUTE = re.compile(r"^[/\\~]|^[a-z]:|://|^(mailto|file|data|javascript|obsidian):", re.IGNORECASE)  # not a note
_UP = re.compile(r"(^|[/\\])\.\.([/\\]|$)")  # a step out of a folder
_lock = threading.Lock()


# --- reading one note

def parse(text: str) -> dict:
    """A note's links as written ([kind, target]: "wiki" or "md"), its tags (casefolded) and its aliases. Code blocks
    and inline code hold no links or tags."""
    front, body = _front_matter(text)
    tags = _values(front, ("tags", "tag"), r"[,\s]+")
    aliases = _values(front, ("aliases", "alias"), r",")
    links, fence = [], None
    for line in body.split("\n"):
        marker = _FENCE.match(line)
        if marker:
            mark = marker.group(1)
            if fence is None:
                fence = mark
            elif mark[0] == fence[0] and len(mark) >= len(fence):
                fence = None
            continue
        if fence is not None:
            continue
        line = _CODE.sub(" ", line)
        links += [["wiki", m.group(1)] for m in _WIKI.finditer(line)]
        links += [["md", m.group(1)] for m in _LINK.finditer(line)]
        tags += [m.group(1) for m in _TAG.finditer(line)]
    tags = [t.strip("/").casefold() for t in tags]
    return {"links": [list(x) for x in dict.fromkeys(map(tuple, links))],
            "tags": list(dict.fromkeys(t for t in tags if t and any(not c.isdigit() for c in t.replace("/", "")))),
            "aliases": list(dict.fromkeys(aliases))}


def _front_matter(text: str) -> tuple[dict, str]:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i in range(1, min(len(lines), 2000)):
        if lines[i].strip() in ("---", "..."):
            raw, body = "\n".join(lines[1:i]), "\n".join(lines[i + 1:])
            if len(raw) > _MAX_FRONT:
                return {}, body
            try:
                data = _yaml(raw)
            except Exception:  # front matter that is not YAML: the note still counts
                return {}, body
            return (data if isinstance(data, dict) else {}), body
    return {}, text


def _yaml(text: str):
    try:
        from hermes_yaml import safe_load
    except ImportError:  # outside Hermes
        from yaml import safe_load
    return safe_load(text)


def _values(front: dict, keys: tuple, separator: str) -> list[str]:
    out = []
    for key in keys:
        value = front.get(key)
        items = value if isinstance(value, list) else re.split(separator, value) if isinstance(value, str) else []
        out += [str(v).strip().lstrip("#").strip() for v in items
                if isinstance(v, (str, int, float)) and not isinstance(v, bool)]
    return [v[:200] for v in out if v]


# --- walking the folder

def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), root]) == root
    except ValueError:  # another drive
        return False


def _walk(root: Path):
    """(relative path, path to read, its stat) of each .md file in the folder, never leaving it. Dot folders
    (.obsidian, .trash, .git) are skipped."""
    real = os.path.normcase(str(root))
    stack = [(str(root), "")]
    while stack:
        folder, rel = stack.pop()
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith("."):
                continue
            sub = f"{rel}/{entry.name}" if rel else entry.name
            try:
                if entry.is_symlink():
                    target = os.path.realpath(entry.path)
                    if entry.name.lower().endswith(".md") and _inside(target, real) and os.path.isfile(target):
                        yield sub, target, os.stat(target)
                elif entry.is_dir():
                    # a Windows junction is no symlink to Python before 3.12: its real path gives it away
                    if os.path.normcase(os.path.realpath(entry.path)) == os.path.normcase(entry.path):
                        stack.append((entry.path, sub))
                elif entry.name.lower().endswith(".md") and entry.is_file():
                    yield sub, entry.path, entry.stat()
            except OSError:
                continue


def _root(folder) -> Path | None:
    try:
        root = Path(str(folder)).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return root if root.is_dir() else None


def stats(folder) -> dict:
    """How many notes the folder holds and when the newest changed, without reading them."""
    root = _root(folder)
    if root is None:
        return {"exists": False, "count": 0, "newest": None, "truncated": False}
    count, newest, now = 0, 0, time.time_ns()
    for _, _, stat in _walk(root):
        if count >= MAX_NOTES:
            return {"exists": True, "count": count, "newest": newest / 1e9 or None, "truncated": True}
        count, newest = count + 1, max(newest, _changed(stat, now))
    return {"exists": True, "count": count, "newest": newest / 1e9 or None, "truncated": False}


def _changed(stat, now: int) -> int:
    """When a note last changed, as far as this machine can tell: its modification time, or for a note dated in the
    future (a zip made in a time zone ahead, a device whose clock runs ahead) its ctime, when it arrived here. A date
    in the future would leave the index stale whatever qmd does."""
    return next((t for t in (stat.st_mtime_ns, stat.st_ctime_ns) if t <= now), 0)


def read(home: Path, folder) -> dict:
    """Every note of the folder with its links, tags and aliases: {"exists", "notes": {path: note}, "count",
    "newest", "truncated"}. Only new and changed files are read."""
    root = _root(folder)
    if root is None:
        return {"exists": False, "notes": {}, "count": 0, "newest": None, "truncated": False}
    with _lock:
        cached = _load(home, root)
        notes, newest, truncated, now = {}, 0, False, time.time_ns()
        for rel, path, stat in _walk(root):
            if len(notes) >= MAX_NOTES:
                truncated = True
                break
            newest = max(newest, _changed(stat, now))
            hit, size, mtime = cached.get(rel), stat.st_size, stat.st_mtime_ns
            notes[rel] = hit if hit and hit.get("size") == size and hit.get("mtime") == mtime else _read(path, size,
                                                                                                         mtime)
        if notes != cached:
            _save(home, root, notes)
    return {"exists": True, "notes": notes, "count": len(notes), "newest": newest / 1e9 or None,
            "truncated": truncated}


def text(folder, rel: str) -> dict:
    """One note's text by its path in the folder, as the graph names it. Never a file outside the folder, in a dot
    folder or over MAX_BYTES. Raises LookupError for a missing note, ValueError for a path that is no note's."""
    root = _root(folder)
    if root is None:
        raise LookupError("The notes folder is gone")
    parts = rel.split("/")
    if (not rel.lower().endswith(".md") or "\\" in rel or "\0" in rel or _ABSOLUTE.search(rel)
            or any(not p or p.startswith(".") for p in parts)):
        raise ValueError("path must be a note's path in the notes folder, such as projects/lisbon.md")
    path = os.path.realpath(root.joinpath(*parts))
    if not _inside(path, os.path.normcase(str(root))) or not os.path.isfile(path):
        raise LookupError("no such note")
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_BYTES + 1)
    except OSError:
        raise LookupError("no such note") from None
    if len(data) > MAX_BYTES:
        raise ValueError("This note is too large to show here")
    return {"path": rel, "text": data.decode("utf-8", errors="replace")}


def _read(path: str, size: int, mtime: int) -> dict:
    note = {"size": size, "mtime": mtime, "links": [], "tags": [], "aliases": []}
    if size > MAX_BYTES:
        return {**note, "large": True}
    try:
        with open(path, "rb") as handle:  # read and close at once: Windows can then move the file
            data = handle.read(MAX_BYTES + 1)
    except OSError:
        return {**note, "unreadable": True}
    if len(data) > MAX_BYTES:  # it grew since the walk
        return {**note, "large": True}
    return {**note, **parse(data.decode("utf-8", errors="replace"))}


def _cache_file(home: Path) -> Path:
    return home / "plugin-data" / "polytropos" / _CACHE


def _load(home: Path, root: Path) -> dict:
    try:
        data = json.loads(_cache_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != _VERSION or data.get("root") != str(root):
        return {}  # another folder: nothing of it is this one's
    notes = data.get("notes")
    return notes if isinstance(notes, dict) else {}


def _save(home: Path, root: Path, notes: dict) -> None:
    if not home.is_dir():
        return
    path = _cache_file(home)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"version": _VERSION, "root": str(root), "notes": notes}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:  # a cache that cannot be written is read again next time
        pass


# --- links between notes

def fold(name: str) -> str:
    """A name as Holographic compares entity names (entity_key): case, width, hyphens and quotes around it do not
    count, so the entity "Project Lisbon" is the note project-lisbon.md."""
    text = unicodedata.normalize("NFKC", name or "").casefold().replace("-", " ").replace("_", " ").replace("ё", "е")
    return " ".join(text.split()).strip(_EDGES).rstrip(_EDGES + ".")


_EDGES = " ,;:!?'\"«»“”„‘’"


def _wiki_name(raw: str) -> str | None:
    """The note a [[wikilink]] names: [[Note|alias]], [[Note#heading]] and [[Note^block]] name Note; [[#heading]]
    names a place in the same note and [[image.png]] an attachment, so neither names a note."""
    name = re.split(r"[#^]", raw.split("|", 1)[0].rstrip("\\"), maxsplit=1)[0].strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    return None if not name or _ATTACHMENT.search(name) else name


def _md_path(raw: str, here: str) -> str | None:
    """The note a Markdown link names, relative to the folder and without .md; None for a web address, another kind
    of file, or a path that leaves the folder."""
    target = urllib.parse.unquote(raw.split("#", 1)[0]).replace("\\", "/")
    if not target.lower().endswith(".md") or _ABSOLUTE.search(target):
        return None
    path = _join(here, target)
    return path and path[:-3]


def _join(here: str, target: str) -> str | None:
    """*target* read from the folder *here*, as a path in the notes folder; None when it leaves the folder."""
    path = posixpath.normpath(posixpath.join(here, target))
    return None if path in (".", "..") or path.startswith("../") else path


def links(notes: dict) -> tuple[Counter, dict]:
    """(how often each note links to each target, the names of the targets no note has). A target is "n:<path>" for
    a note and "g:<name, folded>" for a name no note has (a ghost). A [[name]] resolves by file name as Obsidian does:
    a note in the linking note's folder first, then the one with the shortest path; a [[./name]] or [[../name]], as
    Obsidian writes links with "relative path to file", from the linking note's folder."""
    by_name, by_path = {}, {}
    for rel in notes:
        bare = rel[:-3]
        by_path.setdefault(bare.casefold(), rel)
        by_name.setdefault(posixpath.basename(bare).casefold(), []).append(rel)
    counts, ghosts = Counter(), {}
    for rel, note in notes.items():
        here = posixpath.dirname(rel)
        for kind, raw in note.get("links") or []:
            name = _wiki_name(raw) if kind == "wiki" else _md_path(raw, here)
            exact = kind == "md"
            if kind == "wiki" and name and name.startswith(("./", "../")):
                name, exact = _join(here, name), True
            if not name or _ABSOLUTE.search(name) or _UP.search(name):  # a name, never a way out of the folder
                continue
            key = name.casefold()
            if exact:
                hits = [by_path[key]] if key in by_path else []
            elif "/" in key:
                hits = [by_path[key]] if key in by_path else [p for k, p in by_path.items() if k.endswith("/" + key)]
            else:
                hits = by_name.get(key, [])
            target = min(hits, key=lambda p: (posixpath.dirname(p) != here, p.count("/"), p)) if hits else None
            if target == rel:
                continue
            if target is None:
                ghosts.setdefault(f"g:{key}", name[:200])
            counts[(rel, f"n:{target}" if target else f"g:{key}")] += 1
    return counts, ghosts


def part(scan: dict, *, limit: int, first: set = frozenset()) -> dict:
    """The notes' nodes and edges for the graph: at most *limit* notes (the *first* ones, then the most linked),
    the ghosts and tags they name, at most *limit* of each."""
    notes = scan.get("notes") or {}
    counts, ghosts = links(notes)
    out_deg, in_deg = Counter(), Counter()
    for (source, target), n in counts.items():
        out_deg[source] += n
        in_deg[target] += n
    order = sorted(notes, key=lambda r: (r not in first, -(out_deg[r] + in_deg[f"n:{r}"]),
                                         -notes[r].get("mtime", 0), r))
    shown = order[:limit]
    ids = {f"n:{r}" for r in shown}
    ghost_hits = Counter()
    for (source, target), n in counts.items():
        if target.startswith("g:") and f"n:{source}" in ids:
            ghost_hits[target] += n
    shown_ghosts = [g for g, _ in sorted(ghost_hits.items(), key=lambda x: (-x[1], x[0]))][:limit]
    tag_hits = Counter(t for r in shown for t in notes[r].get("tags") or [])
    all_tags = {t for note in notes.values() for t in note.get("tags") or []}
    shown_tags = [t for t, _ in sorted(tag_hits.items(), key=lambda x: (-x[1], x[0]))][:limit]
    ids |= set(shown_ghosts)
    nodes = [{"id": f"n:{r}", "kind": "note", "name": posixpath.basename(r)[:-3], "path": r,
              "tags": notes[r].get("tags") or [], "aliases": notes[r].get("aliases") or [],
              "links": out_deg[r], "backlinks": in_deg[f"n:{r}"], "large": bool(notes[r].get("large"))}
             for r in shown]
    nodes += [{"id": g, "kind": "ghost", "name": ghosts[g], "backlinks": in_deg[g]} for g in shown_ghosts]
    nodes += [{"id": f"t:{t}", "kind": "tag", "name": t, "notes": tag_hits[t]} for t in shown_tags]
    edges = [{"source": f"n:{s}", "target": t, "kind": "link", "weight": n}
             for (s, t), n in sorted(counts.items()) if f"n:{s}" in ids and t in ids]
    tags = set(shown_tags)
    edges += [{"source": f"n:{r}", "target": f"t:{t}", "kind": "tag"}
              for r in shown for t in notes[r].get("tags") or [] if t in tags]
    return {"nodes": nodes, "edges": edges,
            "limits": {"notes": {"shown": len(shown), "total": len(notes), "truncated": bool(scan.get("truncated"))},
                       "ghosts": {"shown": len(shown_ghosts), "total": len(ghosts)},
                       "tags": {"shown": len(shown_tags), "total": len(all_tags)}}}
