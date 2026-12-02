"""graphify in the dashboard: the knowledge graph of each project that Hermes knows, how fresh and how big it is, what
building it cost, and the per-project switches: rebuild on commit (graphify's git hooks), a hint for Hermes in the
project's AGENTS.md, and the query log. This module only reads; actions_rtk_graphify.py changes things.
docs/dev/rtk-graphify.md has the contract."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import board, filechanges

OUT = "graphify-out"
HOOK_MARK = "# graphify-hook-start"
HINT_START, HINT_END = "<!-- polytropos:graphify -->", "<!-- /polytropos:graphify -->"
HINT = (f"{HINT_START}\n## Code graph\n\nThis project has a graphify knowledge graph in graphify-out/. For a question about "
        "the code, run `graphify query \"<question>\"` before grep or reading files; `graphify explain \"<name>\"` and "
        "`graphify path \"<A>\" \"<B>\"` answer focused questions. After changing code, `graphify update .` refreshes "
        f"the graph for free, without a model.\n{HINT_END}\n")
LOG_KEY = "GRAPHIFY_QUERY_LOG"
GRAPH_LIMIT = 1500  # nodes the dashboard draws, the best connected first
MAX_GRAPH_BYTES = 64 * 2**20  # a bigger graph.json is counted by its size only
LOG_TAIL = 2 * 2**20
TTL = 30.0
_stats: dict[tuple, dict] = {}  # (graph.json, mtime, size) -> what it holds


def project_id(root: Path) -> str:
    return hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:12]


def log_path(home: Path) -> Path:
    return Path(home) / "plugin-data" / "polytropos" / "graphify-queries.jsonl"


def log_on(home: Path) -> bool:
    try:
        return filechanges.read(Path(home) / ".env", LOG_KEY) == str(log_path(home))
    except ValueError:
        return False


def _rows(db: Path, sql: str) -> list[str]:
    """One column of a query on a database of Hermes's, opened read-only; nothing when it is not there."""
    if not db.is_file():
        return []
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return []
    try:
        return [r[0] for r in conn.execute(sql).fetchall() if isinstance(r[0], str) and r[0]]
    except sqlite3.Error:  # an older Hermes without the table
        return []
    finally:
        conn.close()


def folders(home: Path) -> tuple[list[str], list[str]]:
    """The folders Hermes knows for this profile: its projects and the terminal's working folder (listed even without a
    graph), then the repositories it found and the folders its sessions ran in (listed when they have one)."""
    home = Path(home)
    cfg = board.config(home)
    terminal = cfg.get("terminal") if isinstance(cfg, dict) and isinstance(cfg.get("terminal"), dict) else {}
    cwd = terminal.get("cwd") if isinstance(terminal.get("cwd"), str) else None
    projects = _rows(home / "projects.db", "SELECT f.path FROM project_folders f JOIN projects p ON p.id = f.project_id "
                                           "WHERE p.archived = 0")
    sessions = (_rows(home / "state.db", "SELECT cwd FROM sessions WHERE cwd IS NOT NULL GROUP BY cwd "
                                         "ORDER BY MAX(started_at) DESC LIMIT 200")
                or _rows(home / "state.db", "SELECT DISTINCT cwd FROM sessions WHERE cwd IS NOT NULL LIMIT 200"))
    return projects + ([cwd] if cwd else []), _rows(home / "projects.db", "SELECT root FROM discovered_repos") + sessions


def _root(folder: Path) -> Path | None:
    """The folder, or the nearest folder above it, that holds graphify-out/graph.json; never above the user's home."""
    top = Path.home()
    for p in (folder, *list(folder.parents)[:5]):
        if (p / OUT / "graph.json").is_file():
            return p
        if p == top:
            break
    return None


def _folder(text: str) -> Path | None:
    try:
        p = Path(text).expanduser()
        return p.resolve() if p.is_absolute() and p.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def roots(home: Path) -> list[tuple[Path, bool]]:
    """Each project folder once, with whether it was listed for its own sake (a project or the working folder)."""
    listed, seen = folders(home)
    out: dict[Path, bool] = {}
    for texts, own in ((listed, True), (seen, False)):
        for text in texts:
            folder = _folder(text)
            if folder is None or folder == Path.home().resolve():
                continue
            root = _root(folder) or (folder if own else None)
            if root is not None:
                out[root] = out.get(root, False) or own
    return sorted(out.items(), key=lambda item: str(item[0]))


def _git(root: Path) -> dict:
    """HEAD and where git keeps the post-commit hook (core.hooksPath followed), or {} without git or a repository."""
    git = shutil.which("git")
    if not git or not (root / ".git").exists():
        return {}
    try:
        out = subprocess.run([git, "-C", str(root), "rev-parse", "HEAD", "--git-path", "hooks/post-commit"],
                             capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    lines = out.stdout.splitlines()
    if out.returncode != 0 or len(lines) < 2:
        return {}
    hook = Path(lines[1])
    return {"head": lines[0].strip(), "hook": hook if hook.is_absolute() else root / hook}


def _behind(root: Path, commit: str, head: str) -> int | None:
    if not commit or commit == head:
        return 0 if commit else None
    try:
        out = subprocess.run([shutil.which("git") or "git", "-C", str(root), "rev-list", "--count", f"{commit}..{head}"],
                             capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return int(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip().isdigit() else None


def load(graph: Path) -> dict | None:
    """graph.json as a dict, or None when it is too big, unreadable or not a graph."""
    try:
        if graph.stat().st_size > MAX_GRAPH_BYTES:
            return None
        data = json.loads(graph.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("nodes"), list) else None


def _links(data: dict) -> list:
    links = data.get("links", data.get("edges"))
    return links if isinstance(links, list) else []


def _contents(graph: Path) -> dict:
    """What a graph.json holds, kept per file, change time and size: parsing a big one takes a while."""
    st = graph.stat()
    key = (str(graph), st.st_mtime_ns, st.st_size)
    if key not in _stats:
        data = load(graph)
        if data is None:
            found = {"readable": False}
        else:
            nodes, links = data["nodes"], _links(data)
            meta = data.get("graph") if isinstance(data.get("graph"), dict) else {}
            confidence = Counter(l.get("confidence") for l in links if isinstance(l, dict))
            found = {"readable": True, "nodes": len(nodes), "edges": len(links),
                     "communities": len({n.get("community") for n in nodes if isinstance(n, dict) and n.get("community") is not None}),
                     "commit": data.get("built_at_commit") if isinstance(data.get("built_at_commit"), str) else None,
                     "version": meta.get("graphify_version") if isinstance(meta.get("graphify_version"), str) else None,
                     "inferred": confidence.get("INFERRED", 0), "ambiguous": confidence.get("AMBIGUOUS", 0)}
        for old in [k for k in _stats if k[0] == key[0]]:
            del _stats[old]
        _stats[key] = found
    return _stats[key]


def _cost(out: Path) -> dict | None:
    """graphify's ledger of the model tokens its builds used (cost.json); None when no build used a model."""
    try:
        data = json.loads((out / "cost.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    count = lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0  # noqa: E731
    return {"input": count(data.get("total_input_tokens")), "output": count(data.get("total_output_tokens")),
            "runs": len(data["runs"]) if isinstance(data.get("runs"), list) else 0}


def hint_on(root: Path) -> bool:
    try:
        return HINT_START in (root / "AGENTS.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def _hook_on(git: dict) -> bool | None:
    hook = git.get("hook")
    if hook is None:
        return None
    try:
        return HOOK_MARK in hook.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    except OSError:
        return None


def project(root: Path, own: bool, now: float) -> dict:
    out, git = root / OUT, _git(root)
    graph = out / "graph.json"
    info = {"id": project_id(root), "name": root.name or str(root), "root": str(root), "listed": own,
            "git": bool(git), "hook": _hook_on(git), "hint": hint_on(root), "graph": None}
    try:
        st = graph.stat()
    except OSError:
        return info
    found = _contents(graph)
    behind = _behind(root, found.get("commit") or "", git.get("head", "")) if git else None
    info["graph"] = dict(found, size=st.st_size, built=st.st_mtime, age=max(0.0, now - st.st_mtime), behind=behind,
                         fresh=behind == 0 if behind is not None else None, cost=_cost(out),
                         report=(out / "GRAPH_REPORT.md").is_file())
    return info


def usage(home: Path, now: float, days: int = 30) -> dict:
    """The query log, when it is on: graphify's queries per graph in the last `days` days, never their questions."""
    path = log_path(home)
    on = log_on(home)
    result = {"on": on, "path": str(path), "since": now - days * 86400, "by_graph": {}}
    try:
        with open(path, "rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - LOG_TAIL))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()[1 if size > LOG_TAIL else 0:]
    except OSError:
        return result
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or not isinstance(row.get("corpus"), str):
            continue
        try:
            ts = datetime.fromisoformat(row["ts"]).timestamp()  # graphify writes UTC with its offset
        except (KeyError, TypeError, ValueError):
            continue
        if ts < result["since"]:
            continue
        entry = result["by_graph"].setdefault(row["corpus"], {"queries": 0, "last": 0.0, "kinds": {}})
        entry["queries"] += 1
        entry["last"] = max(entry["last"], ts)
        kind = row.get("kind") if isinstance(row.get("kind"), str) else "query"
        entry["kinds"][kind] = entry["kinds"].get(kind, 0) + 1
    return result


def panel(home: Path, now: float | None = None) -> dict:
    """GET /graphify: graphify itself, the query log, and each project with its graph or without one yet."""
    home, now = Path(home), time.time() if now is None else now
    items = board.cached(("graphify-projects", str(home)), lambda: [project(r, own, now) for r, own in roots(home)], ttl=TTL)
    log = usage(home, now)
    for item in items:
        item["usage"] = log["by_graph"].get(str(Path(item["root"]) / OUT / "graph.json")) if log["on"] else None
    exe = shutil.which("graphify")
    return {"installed": bool(exe), "projects": items,
            "log": {k: log[k] for k in ("on", "path")},
            "skill": (home / "skills" / "graphify" / "SKILL.md").is_file()}


def find(home: Path, pid: str) -> Path | None:
    """The project folder of an id from GET /graphify."""
    for root, _ in roots(home):
        if project_id(root) == pid:
            return root
    return None


def graph(root: Path, limit: int = GRAPH_LIMIT) -> dict | None:
    """The project's graph for PolyGraph: its best connected `limit` nodes and the links between them."""
    data = load(root / OUT / "graph.json")
    if data is None:
        return None
    nodes = [n for n in data["nodes"] if isinstance(n, dict) and n.get("id") is not None]
    links = [l for l in _links(data) if isinstance(l, dict)]
    degree = Counter()
    for l in links:
        degree[str(l.get("source"))] += 1
        degree[str(l.get("target"))] += 1
    kept = sorted(nodes, key=lambda n: -degree[str(n["id"])])[:limit]
    ids = {str(n["id"]) for n in kept}

    def group(n):
        name = n.get("community_name")
        return name if isinstance(name, str) and name else (f"community {n['community']}" if n.get("community") is not None else None)

    return {"total_nodes": len(nodes), "total_edges": len(links), "trimmed": len(nodes) > limit,
            "nodes": [{"id": str(n["id"]), "label": str(n.get("label") or n["id"])[:120],
                       "kind": n.get("file_type") if isinstance(n.get("file_type"), str) else "code", "group": group(n),
                       "file": n.get("source_file") if isinstance(n.get("source_file"), str) else None,
                       "where": n.get("source_location") if isinstance(n.get("source_location"), str) else None}
                      for n in kept],
            "edges": [{"source": str(l.get("source")), "target": str(l.get("target")),
                       "kind": l.get("confidence") if l.get("confidence") in ("EXTRACTED", "INFERRED", "AMBIGUOUS") else "EXTRACTED",
                       "weight": l.get("weight") if isinstance(l.get("weight"), (int, float)) else 1}
                      for l in links if str(l.get("source")) in ids and str(l.get("target")) in ids]}


def forget(home: Path) -> None:
    board.forget(("graphify-projects", str(home)))
