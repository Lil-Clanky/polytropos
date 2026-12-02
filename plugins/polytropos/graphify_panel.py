"""graphify in the dashboard: the knowledge graph of each project that Hermes knows, how fresh and how big it is, what
building it cost, its report and what one node connects to, and the per-project switches: rebuild on commit
(graphify's git hooks), a hint for Hermes in the project's instructions file, and the query log. This module only
reads; actions_rtk_graphify.py changes things. docs/dev/rtk-graphify.md has the contract."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import board, filechanges, programs

OUT = "graphify-out"
HOOK_MARK = "# graphify-hook-start"
HINT_START, HINT_END = "<!-- polytropos:graphify -->", "<!-- /polytropos:graphify -->"
HINT = (f"{HINT_START}\n## Code graph\n\nThis project has a graphify knowledge graph in graphify-out/. For a question about "
        "the code, run `graphify query \"<question>\"` before grep or reading files; `graphify explain \"<name>\"` and "
        "`graphify path \"<A>\" \"<B>\"` answer focused questions. After changing code, `graphify update .` refreshes "
        f"the graph for free, without a model.\n{HINT_END}\n")
# Hermes loads one kind of project instructions, the first it finds, and leaves the others out (agent/prompt_builder.py
# of Hermes): a new AGENTS.md would hide a project's CLAUDE.md, so the hint goes into the file Hermes reads.
CONTEXT_FILES = ((".hermes.md", "HERMES.md"), ("AGENTS.override.md", "AGENTS.md", "agents.md"), ("CLAUDE.md", "claude.md"),
                 (".cursorrules",))
LOG_KEY = "GRAPHIFY_QUERY_LOG"
LOCK = Path(__file__).with_name("versions.lock")
GRAPH_LIMIT = 1500  # nodes the dashboard draws, the best connected first
MAX_GRAPH_BYTES = 64 * 2**20  # a bigger graph.json is counted by its size only
LOG_TAIL = 2 * 2**20
USAGE_DAYS = 30
REPORT_BYTES, REPORT_SECTIONS, REPORT_ITEMS, REPORT_CHARS = 2**20, 40, 200, 600
EXPLAIN_LIMIT = 40
TTL, VERSION_TTL = 30.0, 300.0
_COMMIT = re.compile(r"[0-9a-f]{7,64}")  # a commit id, never an option that git would take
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


def _folder(text: str) -> Path | None:
    try:
        p = Path(text).expanduser()
        return p.resolve() if p.is_absolute() and p.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def known_folders(home: Path) -> list[tuple[Path, bool]]:
    """The folders of folders(), resolved, each once and never the user's home, with whether it was listed for its own
    sake; the listed ones first."""
    listed, seen = folders(home)
    top = Path.home().resolve()
    out: dict[Path, bool] = {}
    for texts, own in ((listed, True), (seen, False)):
        for text in texts:
            folder = _folder(text)
            if folder is not None and folder != top:
                out[folder] = out.get(folder, False) or own
    return sorted(out.items(), key=lambda item: not item[1])


def _root(folder: Path) -> Path | None:
    """The folder, or the nearest folder above it, that holds graphify-out/graph.json; never the user's home or a
    folder above it, whose graph would make every folder below it one project."""
    top = Path.home().resolve()
    for p in (folder, *list(folder.parents)[:5]):
        if p == top:
            return None
        if (p / OUT / "graph.json").is_file():
            return p
    return None


def roots(home: Path) -> list[tuple[Path, bool]]:
    """Each project folder once, with whether it was listed for its own sake (a project or the working folder)."""
    out: dict[Path, bool] = {}
    for folder, own in known_folders(home):
        root = _root(folder) or (folder if own else None)
        if root is not None:
            out[root] = out.get(root, False) or own
    return sorted(out.items(), key=lambda item: str(item[0]))


def _git_run(root: Path, *args: str) -> str | None:
    """git's output in the folder, or None when git is missing, fails or takes too long."""
    git = shutil.which("git")
    if not git:
        return None
    try:
        out = subprocess.run([git, "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=5, stdin=subprocess.DEVNULL, env=programs.child_env(),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def _within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _git(root: Path) -> dict:
    """The repository that holds the folder, as graphify's hook commands find it: its top, HEAD (None before the first
    commit) and the post-commit hook graphify writes. {} without git or outside a repository. The folder may lie deep
    in the repository, as a project in a monorepo does."""
    out = _git_run(root, "rev-parse", "--show-toplevel", "--git-common-dir", "--git-path", "hooks")
    lines = out.splitlines() if out else []
    if len(lines) != 3 or not all(lines):
        return {}
    at = lambda text: (root / text).resolve()  # noqa: E731 (a relative answer is relative to the folder)
    top, builtin, hooks = Path(lines[0]).resolve(), at(lines[1]) / "hooks", at(lines[2])
    if not _within(hooks, top) and hooks != builtin:
        hooks = builtin  # graphify refuses a core.hooksPath outside the repository and uses git's own folder
    if hooks.name == "_":
        hooks = hooks.parent  # Husky's wrappers: graphify writes the hooks in the folder above
    head = (_git_run(root, "rev-parse", "-q", "--verify", "HEAD^{commit}") or "").strip()
    return {"top": top, "head": head if _COMMIT.fullmatch(head) else None, "hook": hooks / "post-commit"}


def _behind(root: Path, commit: str | None, head: str | None) -> int | None:
    """Commits from the graph's commit to HEAD; None when either is unknown or git cannot tell."""
    if not commit or not head or not _COMMIT.fullmatch(commit) or not _COMMIT.fullmatch(head):
        return None
    if head.startswith(commit):
        return 0
    out = _git_run(root, "rev-list", "--count", "--end-of-options", f"{commit}..{head}")
    return int(out.strip()) if out and out.strip().isdigit() else None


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
            commit = data.get("built_at_commit")
            inferred, ambiguous = confidence.get("INFERRED", 0), confidence.get("AMBIGUOUS", 0)
            found = {"readable": True, "nodes": len(nodes), "edges": len(links),
                     "communities": len({n.get("community") for n in nodes if isinstance(n, dict) and n.get("community") is not None}),
                     "commit": commit if isinstance(commit, str) and _COMMIT.fullmatch(commit) else None,
                     "version": meta.get("graphify_version") if isinstance(meta.get("graphify_version"), str) else None,
                     "extracted": len(links) - inferred - ambiguous, "inferred": inferred, "ambiguous": ambiguous}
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


def _text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def hint_file(root: Path) -> Path:
    """The project's instructions file that Hermes reads, where the hint goes: the first of .hermes.md, AGENTS.md,
    CLAUDE.md and .cursorrules (or .cursor/rules) with text in it, else a new AGENTS.md."""
    for names in CONTEXT_FILES:
        for name in names:
            if (_text(root / name) or "").strip():
                return root / name
            if name == ".cursorrules" and any((_text(p) or "").strip() for p in sorted((root / ".cursor" / "rules").glob("*.mdc"))):
                return root / name  # Hermes adds .cursorrules to those rules
    return root / "AGENTS.md"


def hint_where(root: Path) -> str | None:
    """The name of the instructions file that holds the Polytropos hint, or None."""
    for names in CONTEXT_FILES:
        for name in names:
            if HINT_START in (_text(root / name) or ""):
                return name
    return None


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
    hint = hint_where(root)
    info = {"id": project_id(root), "name": root.name or str(root), "root": str(root), "listed": own,
            "git": bool(git), "commits": bool(git.get("head")), "repo": str(git["top"]) if git else None,
            "hook": _hook_on(git), "hint": bool(hint), "hint_file": hint or hint_file(root).name, "graph": None}
    try:
        st = graph.stat()
    except OSError:
        return info
    found = _contents(graph)
    behind = _behind(root, found.get("commit"), git.get("head"))
    info["graph"] = dict(found, size=st.st_size, built=st.st_mtime, age=max(0.0, now - st.st_mtime), behind=behind,
                         fresh=behind == 0 if behind is not None else None, cost=_cost(out),
                         report=(out / "GRAPH_REPORT.md").is_file(), needs_update=(out / "needs_update").exists())
    return info


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def usage(home: Path, now: float, days: int = USAGE_DAYS) -> dict:
    """The query log, when it is on: graphify's queries per graph in the last `days` UTC days, never their questions.
    Per graph: the count, the last one, and per kind (query, explain, path) the count, a count per day, and the average
    of the nodes each one returned and of the time it took."""
    path = log_path(home)
    on = log_on(home)
    today = datetime.fromtimestamp(now, timezone.utc).date()
    first = today - timedelta(days=days - 1)
    since = datetime(first.year, first.month, first.day, tzinfo=timezone.utc).timestamp()
    result = {"on": on, "path": str(path), "since": since, "days": days, "by_graph": {}}
    try:
        with open(path, "rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - LOG_TAIL))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()[1 if size > LOG_TAIL else 0:]
    except OSError:
        return result
    raw: dict[str, dict] = {}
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
        day = (datetime.fromtimestamp(ts, timezone.utc).date() - first).days
        if not 0 <= day < days:
            continue
        entry = raw.setdefault(row["corpus"], {"queries": 0, "last": 0.0, "kinds": {}})
        entry["queries"] += 1
        entry["last"] = max(entry["last"], ts)
        kind = row.get("kind") if isinstance(row.get("kind"), str) and row["kind"] else "query"
        k = entry["kinds"].setdefault(kind[:40], {"count": 0, "series": [0] * days, "nodes": [], "ms": []})
        k["count"] += 1
        k["series"][day] += 1
        for name, key in (("nodes", "nodes_returned"), ("ms", "duration_ms")):
            if _number(row.get(key)) is not None:
                k[name].append(_number(row[key]))
    mean = lambda values: round(sum(values) / len(values), 1) if values else None  # noqa: E731
    for corpus, entry in raw.items():
        result["by_graph"][corpus] = {
            "queries": entry["queries"], "last": entry["last"],
            "kinds": {kind: k["count"] for kind, k in entry["kinds"].items()},
            "per_kind": {kind: {"count": k["count"], "per_day": round(k["count"] / days, 2), "series": k["series"],
                                "nodes": mean(k["nodes"]), "ms": mean(k["ms"])} for kind, k in entry["kinds"].items()},
        }
    return result


def versions() -> dict:
    """graphify's version on this machine against the one versions.lock pins; None for one that is not known. Kept a
    while: each look starts graphify."""
    def make():
        try:
            pinned = programs.load_lock(LOCK)["graphify"]["version"]
        except (OSError, ValueError, KeyError, TypeError):
            pinned = None
        found = (programs.installed_version(programs.Program("graphify", pinned or "", ["graphify", "--version"], []))
                 if shutil.which("graphify") else None)
        return {"installed": found, "pinned": pinned if isinstance(pinned, str) else None}
    return board.cached(("graphify-version",), make, ttl=VERSION_TTL)


def skill(home: Path) -> dict:
    """graphify's skill in this profile: there or not, the graphify version that wrote it (its .graphify_version
    stamp), and how often Hermes loaded it (skills/.usage.json, Hermes's own count)."""
    folder = Path(home) / "skills" / "graphify"
    stamp = (_text(folder / ".graphify_version") or "").strip()[:40]
    try:
        record = json.loads((Path(home) / "skills" / ".usage.json").read_text(encoding="utf-8-sig")).get("graphify")
    except (OSError, ValueError, AttributeError):
        record = None
    record = record if isinstance(record, dict) else {}
    uses = record.get("use_count")
    try:
        last = datetime.fromisoformat(record["last_used_at"]).timestamp()
    except (KeyError, TypeError, ValueError):
        last = None
    return {"present": (folder / "SKILL.md").is_file(), "version": stamp or None,
            "uses": uses if isinstance(uses, int) and not isinstance(uses, bool) and uses >= 0 else None, "last": last}


def panel(home: Path, now: float | None = None) -> dict:
    """GET /graphify: graphify itself, the query log, and each project with its graph or without one yet."""
    home, now = Path(home), time.time() if now is None else now
    items = board.cached(("graphify-projects", str(home)), lambda: [project(r, own, now) for r, own in roots(home)], ttl=TTL)
    log = usage(home, now)
    for item in items:
        item["usage"] = log["by_graph"].get(str(Path(item["root"]) / OUT / "graph.json")) if log["on"] else None
    return {"installed": bool(shutil.which("graphify")), "version": versions(), "projects": items,
            "log": {k: log[k] for k in ("on", "path", "days")}, "skill": skill(home)}


def find(home: Path, pid: str) -> Path | None:
    """The project folder of an id from GET /graphify."""
    for root, _ in roots(home):
        if project_id(root) == pid:
            return root
    return None


def _node(n: dict) -> dict:
    name = n.get("community_name")
    group = name if isinstance(name, str) and name else (f"community {n['community']}" if n.get("community") is not None else None)
    return {"id": str(n["id"]), "label": str(n.get("label") or n["id"])[:120],
            "kind": n.get("file_type") if isinstance(n.get("file_type"), str) else "code", "group": group,
            "file": n.get("source_file") if isinstance(n.get("source_file"), str) else None,
            "where": n.get("source_location") if isinstance(n.get("source_location"), str) else None}


def _confidence(link: dict) -> str:
    return link.get("confidence") if link.get("confidence") in ("EXTRACTED", "INFERRED", "AMBIGUOUS") else "EXTRACTED"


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
    return {"total_nodes": len(nodes), "total_edges": len(links), "trimmed": len(nodes) > limit,
            "nodes": [_node(n) for n in kept],
            "edges": [{"source": str(l.get("source")), "target": str(l.get("target")), "kind": _confidence(l),
                       "weight": l.get("weight") if isinstance(l.get("weight"), (int, float)) else 1}
                      for l in links if str(l.get("source")) in ids and str(l.get("target")) in ids]}


def explain(root: Path, node: str, limit: int = EXPLAIN_LIMIT) -> dict | None:
    """What `graphify explain` tells of one node, read from graph.json itself: where it is, its community, and what it
    connects to, the best connected first. No process runs, so the agent's query log and graphify's last-query stamp
    stay as they are. None without a readable graph, {"found": False} for a node that is not in it."""
    data = load(root / OUT / "graph.json")
    if data is None:
        return None
    nodes = {str(n["id"]): n for n in data["nodes"] if isinstance(n, dict) and n.get("id") is not None}
    if node not in nodes:
        return {"found": False}
    degree: Counter = Counter()
    near = []
    for l in _links(data):
        if not isinstance(l, dict):
            continue
        source, target = str(l.get("source")), str(l.get("target"))
        degree[source] += 1
        degree[target] += 1
        if node in (source, target):
            near.append((target if source == node else source, "out" if source == node else "in", l))
    near.sort(key=lambda c: -degree[c[0]])
    return {"found": True, **_node(nodes[node]), "degree": len(near), "more": max(0, len(near) - limit),
            "connections": [{"id": other, "label": _node(nodes[other])["label"] if other in nodes else other,
                             "relation": str(l.get("relation") or "related to")[:60], "confidence": _confidence(l),
                             "way": way, "file": _node(nodes[other])["file"] if other in nodes else None}
                            for other, way, l in near[:limit]]}


_NUMBERED = re.compile(r"(\d+)\.\s+(.*)")
_WIKI = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_ITALIC = re.compile(r"(?<![\w*])_([^_\n]+)_(?![\w*])")


def _plain(text: str) -> str:
    """A line of the report without Markdown's marks: links keep their text, snake_case names stay as they are."""
    text = _LINK.sub(r"\1", _WIKI.sub(r"\1", text))
    return _ITALIC.sub(r"\1", text.replace("**", "").replace("`", "")).strip()[:REPORT_CHARS]


def report(root: Path) -> dict | None:
    """graphify's GRAPH_REPORT.md as plain text in sections: {title, built, truncated, sections: [{title, items}]},
    each item {type: h3 | li | ol | p, text, sub?}. None without a report. The browser shows it as text, never as HTML."""
    path = root / OUT / "GRAPH_REPORT.md"
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(REPORT_BYTES + 1)
        built = path.stat().st_mtime
    except OSError:
        return None
    truncated = len(text) > REPORT_BYTES
    title, sections, fence = None, [], False
    for line in text[:REPORT_BYTES].splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
            continue
        if not line.strip():
            continue
        if line.startswith("# ") and title is None and not sections and not fence:
            title = _plain(line[2:])
            continue
        if line.startswith("## ") and not fence:
            if len(sections) == REPORT_SECTIONS:
                truncated = True
                break
            sections.append({"title": _plain(line[3:]), "items": []})
            continue
        if not sections:
            continue
        items = sections[-1]["items"]
        if line.startswith((" ", "\t")) and items and items[-1]["type"] in ("li", "ol") and not fence:
            items[-1]["sub"] = (items[-1].get("sub", "") + " " + _plain(line)).strip()[:REPORT_CHARS]
            continue
        if len(items) == REPORT_ITEMS:
            sections[-1]["more"] = sections[-1].get("more", 0) + 1
            continue
        numbered = _NUMBERED.fullmatch(line.strip())
        if fence:
            items.append({"type": "p", "text": line.strip()[:REPORT_CHARS]})
        elif line.startswith("### "):
            items.append({"type": "h3", "text": _plain(line[4:])})
        elif line.startswith(("- ", "* ")):
            items.append({"type": "li", "text": _plain(line[2:])})
        elif numbered:
            items.append({"type": "ol", "n": int(numbered.group(1)), "text": _plain(numbered.group(2))})
        else:
            items.append({"type": "p", "text": _plain(line)})
    return {"title": title, "built": built, "truncated": truncated, "sections": sections}


def forget(home: Path) -> None:
    board.forget(("graphify-projects", str(home)))
