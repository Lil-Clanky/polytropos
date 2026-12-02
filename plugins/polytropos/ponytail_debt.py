"""The shortcut-debt ledger per project [55], and the last ponytail review and audit per project [56], for the Ponytail
view. No model: ponytail's own scan from its ponytail-debt skill, run with git grep in the git projects that this
profile's chats worked in. Only the text after a marker leaves this module, never other file content. A daily count
per project, kept 90 days in <profile>/plugin-data/polytropos/ponytail-debt.json, gives the trend; the marker word is
in ponytail.json beside it. docs/dev/ponytail.md is the contract."""

import datetime as _dt
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import board, ponytail_board, programs

DEFAULT_MARKER = "shortcut"  # with ponytail's older ponytail: markers
MARKER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,31}")  # literal in a git grep -E pattern
SETTINGS = "ponytail.json"
HISTORY = "ponytail-debt.json"
KEEP_DAYS = 90
MAX_ROWS = 500
SCAN_TIMEOUT = 5.0
TTL = 300.0  # seconds a scan stays: Refresh scans again
_TRIGGER = re.compile(r"\b(when|whenever|if|once|until|after|before|upgrade|replace|switch|move)\b", re.I)
_KEYS = re.compile(r"\b(ctrl|cmd|alt|shift|meta|option|keyboard|key ?binding|hotkey)\b|[⌘⌥⇧]", re.I)
_lock = threading.Lock()


def _folder(home: Path) -> Path:
    return Path(home) / "plugin-data" / "polytropos"


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def marker(home: Path) -> str:
    word = _load(_folder(home) / SETTINGS).get("marker")
    return word if isinstance(word, str) and MARKER.fullmatch(word) else DEFAULT_MARKER


def set_marker(home: Path, word) -> dict:
    """PUT /ponytail/marker: the marker word the scan looks for, or null for ponytail's own. ValueError when invalid."""
    if word is not None and not (isinstance(word, str) and MARKER.fullmatch(word)):
        raise ValueError("marker must be a word of 1 to 32 letters, digits, _ or -, starting with a letter, or null")
    path = _folder(home) / SETTINGS
    with _lock:
        data = _load(path)
        if word is None or word == DEFAULT_MARKER:
            data.pop("marker", None)
        else:
            data["marker"] = word
        _save(path, data)
    forget(home)
    return {"marker": marker(home)}


def pattern(word: str) -> str:
    """The skill's own scan, for its marker words or for one of the user's."""
    return rf"(#|//|/[*]) ?({'shortcut|ponytail' if word == DEFAULT_MARKER else word}):"


def parse(file: str, line: str, text: str, word: str) -> dict | None:
    """One ledger row from a hit: the comment after the marker, split by the convention `<ceiling>, <upgrade path>`.
    None for a hit that is no deferral, such as a note about a keyboard shortcut."""
    words = "shortcut|ponytail" if word == DEFAULT_MARKER else word
    found = re.search(rf"(?:#|//|/\*) ?(?:{words}):\s*(.*)$", text)
    if not found or not line.isdigit():
        return None
    body = re.sub(r"\s*\*/.*$", "", found.group(1)).strip()
    if word == DEFAULT_MARKER and _KEYS.search(body[:60]):
        return None
    ceiling, _, upgrade = body.partition(", ")
    return {"file": file[:400], "line": int(line), "text": body[:300], "ceiling": ceiling[:200] or None,
            "upgrade": upgrade[:200] or None, "no_trigger": not upgrade.strip() and not _TRIGGER.search(body)}


def scan(root: Path, word: str) -> dict:
    """The ledger of one project: {rows, count, no_trigger, truncated, error, time}."""
    out = {"rows": [], "count": None, "no_trigger": None, "truncated": False, "error": None, "time": time.time()}
    argv = ["git", "-C", str(root), "grep", "--no-index", "--exclude-standard", "-I", "-n", "-z", "-E", pattern(word)]
    try:
        done = subprocess.run(argv, capture_output=True, timeout=SCAN_TIMEOUT, env=programs.child_env(),
                              stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        out["error"] = f"The scan took longer than {SCAN_TIMEOUT:g} seconds, so it stopped"
        return out
    except OSError as error:
        out["error"] = f"git could not run ({type(error).__name__})"
        return out
    if done.returncode not in (0, 1):  # 1: no hit
        reason = done.stderr.decode("utf-8", "replace").strip().splitlines()[:1]
        out["error"] = f"git grep failed: {reason[0][:200] if reason else f'exit code {done.returncode}'}"
        return out
    rows = []
    for hit in done.stdout.decode("utf-8", "replace").split("\n"):  # not splitlines: a comment may hold \x1c or \x85
        file, _, rest = hit.partition("\0")
        line, _, text = rest.partition("\0")
        row = parse(file, line, text, word)
        if row:
            rows.append(row)
    out.update(rows=rows[:MAX_ROWS], count=len(rows), no_trigger=sum(r["no_trigger"] for r in rows),
               truncated=len(rows) > MAX_ROWS)
    return out


def _record(home: Path, root: str, count: int, today: str) -> None:
    """Today's count of a project, for the trend; days older than KEEP_DAYS go."""
    path = _folder(home) / HISTORY
    first = (_dt.date.fromisoformat(today) - _dt.timedelta(days=KEEP_DAYS - 1)).isoformat()
    with _lock:
        data = _load(path)
        roots = data.get("roots") if isinstance(data.get("roots"), dict) else {}
        days = roots.get(root) if isinstance(roots.get(root), dict) else {}
        days[today] = count
        roots[root] = {d: n for d, n in days.items() if isinstance(d, str) and d >= first and isinstance(n, int)}
        try:
            _save(path, {"v": 1, "roots": roots})
        except OSError:  # no trend today: the ledger still shows
            pass


def trend(home: Path, root: str) -> list[dict]:
    days = (_load(_folder(home) / HISTORY).get("roots") or {}).get(root)
    return [{"day": d, "count": n} for d, n in sorted(days.items())] if isinstance(days, dict) else []


def _key(home: Path, root: str, word: str) -> tuple:
    return ("ponytail-debt", str(home), root, word)


def ledger(home: Path, root: str, word: str) -> dict:
    """A project's ledger, scanned at most every TTL seconds; each scan counts toward the trend."""
    def make():
        found = scan(Path(root), word)
        if found["count"] is not None:
            _record(home, root, found["count"], _dt.date.today().isoformat())
        return found
    return board.cached(_key(home, root, word), make, ttl=TTL)


def forget(home: Path) -> None:
    word = marker(home)
    board.forget(("ponytail-projects", str(home)))
    try:
        roots = ponytail_board.project_roots(home)
    except ponytail_board.StoreError:
        return
    board.forget(*(_key(home, r["root"], word) for r in roots))


def view(home: Path) -> dict:
    """GET /ponytail/projects: per project its ledger, its trend, and its last review and audit."""
    word, problem = marker(home), None
    try:  # a year of user messages to read: kept as long as the scans, which Refresh redoes
        roots, last = board.cached(("ponytail-projects", str(home)),
                                   lambda: (ponytail_board.project_roots(home), ponytail_board.verdicts(home)), ttl=TTL)
    except ponytail_board.StoreError as error:
        roots, last, problem = [], {}, str(error)
    with ThreadPoolExecutor(max_workers=4) as pool:
        ledgers = list(pool.map(lambda r: ledger(home, r["root"], word), roots))
    projects = [{**r, "debt": debt, "trend": trend(home, r["root"]), "review": last.get(r["root"], {}).get("review"),
                 "audit": last.get(r["root"], {}).get("audit")} for r, debt in zip(roots, ledgers)]
    return {"marker": word, "default_marker": DEFAULT_MARKER, "pattern": pattern(word), "projects": projects,
            "keep_days": KEEP_DAYS, "problem": problem}
