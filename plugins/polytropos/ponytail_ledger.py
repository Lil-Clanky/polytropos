"""Tests after the last change, reuse % and callers left open, for the Ponytail view [45]. docs/dev/ponytail.md is the
contract.

A post_tool_call hook, registered in __init__.py, counts what ponytail's band counts in Claude Code (ponytail's
hooks/band/metrics.ts and register.tsx, ported): a terminal command that runs tests, with its pass and fail counts,
and each write_file or patch of a code file. It never stores command output or file content. A test run keeps its exit
state and counts; a change keeps short hashes of the names it defined and of the known names it called, and the number
of calls left to definitions the chat removed or renamed. The lines go to
<profile>/plugin-data/polytropos/ponytail-ledger.jsonl; ponytail_board.py reads them."""

import hashlib
import json
import os
import queue
import re
import subprocess
import threading
import time
from collections import OrderedDict
from pathlib import Path

from . import programs

LEDGER = "ponytail-ledger.jsonl"
MAX_BYTES = 1_000_000  # then the file moves to .1: two files of at most about 1 MB
OUTPUT_TAIL = 65_536  # the end of a test run's output, where the runners print their counts
MAX_TEXT = 2_000_000  # a written file larger than this is counted as a change, without names
GIT_TIMEOUT = 3.0

# ponytail's rules (metrics.ts), with ASCII \w and \d as in JavaScript
SKIP_DIR = re.compile(r"(^|/)(node_modules|\.git|dist|build|out|vendor|venv|\.venv|__pycache__|coverage|\.next|target"
                      r"|migrations|fixtures|tests?|__tests__|spec)(/|$)", re.A)
SKIP_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*(_test|\.test|\.spec|\.gen|\.min|\.d)\.[a-z]+)$", re.A)
_M = re.M | re.A
DEFS = (
    (re.compile(r"\.py$"), (re.compile(r"^(?:async\s+)?def\s+([A-Za-z]\w*)", _M), re.compile(r"^class\s+([A-Za-z]\w*)", _M))),
    (re.compile(r"\.[cm]?[jt]sx?$"), (
        re.compile(r"^export\s+(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var)\s+([A-Za-z_$][\w$]*)", _M),
        re.compile(r"^(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)", _M))),
    (re.compile(r"\.go$"), (re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z]\w*)", _M),)),
    (re.compile(r"\.rs$"), (re.compile(r"^(?:pub\s+)?(?:async\s+)?fn\s+(\w+)", _M),)),
    (re.compile(r"\.rb$"), (re.compile(r"^\s*def\s+(?:self\.)?([A-Za-z]\w*[?!]?)", _M),)),
)
GREP_DEFS = "^[[:space:]]*(export|async|def|class|function|func|pub|fn)[[:space:]]"
GENERIC = frozenset("main init run get set test setup open close read write start stop load save update create delete "
                    "handle render index new call apply".split())
CALL = re.compile(r"(?<![\w$])([A-Za-z_$][\w$]*)\s*\(", re.A)
HIT = re.compile(r"^(.+?):(\d+):(.*)$")
TEST_CMD = re.compile(r"\b(npm (run )?test|pnpm (run )?test|yarn test|bun test|npx (jest|vitest)|jest|vitest|pytest"
                      r"|python3? -m pytest|go test|cargo test|mvn test|gradle test|rspec|phpunit|dotnet test"
                      r"|node --test|deno test|make test)\b", re.A)
PASSED = (re.compile(r"(\d+) (?:passed|passing)\b", re.A), re.compile(r"(?:ℹ |# )pass (\d+)", re.A))
FAILED = (re.compile(r"(\d+) (?:failed|failing)\b", re.A), re.compile(r"(?:ℹ |# )fail (\d+)", re.A))
STATES = ("none", "pass", "fail", "stale")


def is_code(file: str) -> bool:
    return any(ext.search(file) for ext, _ in DEFS)


def is_source(file: str) -> bool:
    """Code that counts for reuse: not tests, vendored or generated code."""
    return is_code(file) and not SKIP_DIR.search(file) and not SKIP_FILE.search(file)


def defs_in(file: str, text: str) -> set[str]:
    rules = next((rules for ext, rules in DEFS if ext.search(file)), ())
    return {m.group(1) for rule in rules for m in rule.finditer(text) if m.group(1)}


def known_defs(grep_output: str) -> set[str]:
    """The names defined in a project, from `git grep -n` rows of GREP_DEFS."""
    names: set[str] = set()
    for row in grep_output.split("\n"):
        hit = HIT.match(row)
        if hit and is_source(hit.group(1)):
            names |= defs_in(hit.group(1), hit.group(3).lstrip())
    return names


def added_lines(before: str, after: str) -> str:
    old = set(before.split("\n"))
    return "\n".join(line for line in after.split("\n") if line not in old)


def calls_in(text: str, known: set[str], own: set[str]) -> set[str]:
    """The known names that the text calls, other than its own definitions and names too generic to mean reuse."""
    return {n for n in CALL.findall(text) if n in known and n not in own and n.lower() not in GENERIC}


def test_counts(output: str) -> dict:
    def first(rules):
        for rule in rules:
            found = rule.search(output)
            if found:
                return int(found.group(1))
        return None
    return {"passed": first(PASSED), "failed": first(FAILED)}


def percent(reused: int, created: int) -> int | None:
    """ponytail's reuse %: None below three names, where a share says nothing."""
    return None if reused + created < 3 else int(reused * 100 / (reused + created) + 0.5)


def digest(name: str) -> str:
    return hashlib.blake2s(name.encode("utf-8"), digest_size=6).hexdigest()


# --- the ledger file

_file_lock = threading.Lock()


def ledger_path(home: Path) -> Path:
    return Path(home) / "plugin-data" / "polytropos" / LEDGER


def _append(home: Path | None, line: dict) -> None:
    if home is None or not Path(home).is_dir():  # no profile to write in: a test or a broken home
        return
    path = ledger_path(home)
    with _file_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.stat().st_size > MAX_BYTES:
                os.replace(path, path.with_name(LEDGER + ".1"))
        except OSError:  # no file yet, or a reader holds it open on Windows: the file grows a little longer
            pass
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, separators=(",", ":")) + "\n")


def read(home: Path) -> list[dict]:
    """Every line of the ledger, oldest first. A broken line is skipped."""
    path = ledger_path(home)
    rows = []
    for part in (path.with_name(LEDGER + ".1"), path):
        try:
            text = part.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("s"), str) and isinstance(row.get("t"), (int, float)):
                rows.append(row)
    rows.sort(key=lambda row: row["t"])  # a change waits in the worker, so a later test run can be written first
    return rows


def _count(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _names(value) -> set[str]:
    return {v for v in value if isinstance(v, str)} if isinstance(value, list) else set()


def by_chat(rows: list[dict], chat_of=None) -> dict[str, dict]:
    """Per chat, as ponytail's band counts per session: the tests after the last change and the reuse.

    tests.state is none (no test run yet), pass, fail, or stale (code changed since the last run). reused and created
    count distinct names. chat_of maps a session id to its chat (a compressed chat goes on in a new session), or to
    None to leave it out."""
    chats: dict[str, dict] = {}
    for row in rows:
        chat = row["s"] if chat_of is None else chat_of(row["s"])
        if chat is None:
            continue
        c = chats.setdefault(chat, {"state": "none", "passed": None, "failed": None, "time": None,
                                    "new": set(), "used": set(), "open": None})
        if row.get("k") == "test":
            c.update(state="pass" if row.get("ok") is True else "fail", passed=_count(row.get("passed")),
                     failed=_count(row.get("failed")), time=row["t"])
        elif row.get("k") == "edit":
            if c["state"] != "none":
                c["state"] = "stale"
            c["new"] |= _names(row.get("new"))
            c["used"] |= _names(row.get("used"))
            if "open" in row:  # the last change says how many calls are left open
                c["open"] = _count(row.get("open"))
    out = {}
    for chat, c in chats.items():
        used = c["used"] - c["new"]  # a name the chat defined itself is no reuse
        out[chat] = {"tests": {"state": c["state"], "passed": c["passed"], "failed": c["failed"], "time": c["time"]},
                     "reused": len(used), "created": len(c["new"]), "reuse": percent(len(used), len(c["new"])),
                     "open": c["open"]}
    return out


# --- the hook

def _home() -> Path | None:
    try:
        from .cli import hermes_home
        return hermes_home()
    except Exception:
        return None


def _json(result) -> dict:
    if isinstance(result, dict):
        return result
    if isinstance(result, str):
        try:
            data = json.loads(result)
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def on_post_tool_call(tool_name: str = "", args=None, result=None, session_id: str = "", task_id: str = "",
                      status=None, **_) -> None:
    """Hermes's post_tool_call hook. It never raises, and it leaves the slow part, git, to a thread of its own."""
    try:
        if not session_id or not isinstance(args, dict) or status == "blocked":
            return
        if tool_name == "terminal":
            _test_run(session_id, args, result)
        elif tool_name in ("write_file", "patch") and status in (None, "", "ok"):
            _change(session_id, task_id or "", tool_name, args, result)
    except Exception:  # a ledger must never break a tool call
        pass


def _test_run(session: str, args: dict, result) -> None:
    command = args.get("command")
    if not isinstance(command, str) or not TEST_CMD.search(command):
        return
    data = _json(result)
    # A command that did not run: denied (blocked), waiting for approval, or refused by the terminal (disabled, error,
    # degraded). Those answers carry exit_code -1 and a status; a run that finished has no status.
    if data.get("status") not in (None, "ok") or data.get("approval_pending"):
        return
    code = data.get("exit_code")
    if isinstance(code, bool) or not isinstance(code, int):  # a background run has no exit code yet
        return
    output = data.get("output")
    counts = test_counts(output[-OUTPUT_TAIL:] if isinstance(output, str) else "")
    _append(_home(), {"t": time.time(), "s": session, "k": "test", "ok": code == 0, **counts})


def _resolve(path: str, task_id: str) -> Path | None:
    """A tool's path as the tool resolved it: Hermes's own resolver, else the terminal's working directory."""
    try:
        from tools.file_tools import _resolve_or_none
        resolved = _resolve_or_none(path, task_id)
        if resolved:
            return Path(resolved)
    except Exception:  # outside Hermes, or another Hermes
        pass
    candidate = Path(os.path.expanduser(path))
    if candidate.is_absolute():
        return candidate
    try:
        from tools.terminal_tool import get_session_cwd
        cwd = get_session_cwd(task_id)
    except Exception:
        cwd = None
    cwd = cwd or os.environ.get("TERMINAL_CWD")
    return Path(cwd) / candidate if cwd else None


def v4a_files(patch: str) -> list[tuple[str, str, str]]:
    """(path, before, after) per file of a V4A patch: what its hunks remove and keep, and what they add and keep. A
    deleted file adds no code and is left out."""
    files, current = [], None
    heads = (("*** Update File: ", "update"), ("*** Add File: ", "add"), ("*** Delete File: ", "delete"))
    for line in patch.splitlines():
        head = next(((h, kind) for h, kind in heads if line.startswith(h)), None)
        if head:
            current = {"path": line[len(head[0]):].strip(), "kind": head[1], "before": [], "after": []}
            files.append(current)
        elif current is None or line.startswith("@@"):
            continue
        elif line.startswith("*** Move to: "):
            current["path"] = line[len("*** Move to: "):].strip()
        elif line.startswith("***"):
            continue
        elif line.startswith("+"):
            current["after"].append(line[1:])
        elif line.startswith("-"):
            current["before"].append(line[1:])
        elif line.startswith(" "):
            current["before"].append(line[1:])
            current["after"].append(line[1:])
    return [(f["path"], "\n".join(f["before"]), "\n".join(f["after"])) for f in files if f["kind"] != "delete" and f["path"]]


def _edits(tool: str, args: dict) -> list[tuple[str, str | None, str]]:
    """(path, before or None to read it from git, after) per file the call wrote."""
    if tool == "write_file":
        path, content = args.get("path"), args.get("content")
        return [(path, None, content)] if isinstance(path, str) and isinstance(content, str) else []
    if args.get("mode") == "patch":
        return v4a_files(args["patch"]) if isinstance(args.get("patch"), str) else []
    path, old, new = args.get("path"), args.get("old_string"), args.get("new_string")
    return [(path, old, new)] if isinstance(path, str) and isinstance(old, str) and isinstance(new, str) else []


def _change(session: str, task_id: str, tool: str, args: dict, result) -> None:
    data = _json(result)
    if data.get("error") or data.get("success") is False:
        return
    home = _home()
    if home is None or not home.is_dir():
        return
    files = []
    for path, before, after in _edits(tool, args):
        if not is_code(path) or not isinstance(after, str):
            continue
        resolved = _resolve(path, task_id)  # here: the tool's working directory belongs to this thread's task
        if resolved is not None:
            files.append((resolved, before, after if len(after) <= MAX_TEXT else ""))
    if files:
        when = time.time()
        _submit(lambda: _record(home, session, when, files))


# --- the worker: git runs here, so the agent never waits for it

_work: "queue.Queue" = queue.Queue(maxsize=256)
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()
_known: "OrderedDict[tuple[str, str], set[str]]" = OrderedDict()  # the worker's own: (session, root) -> names
_removed: "OrderedDict[tuple[str, str], set[str]]" = OrderedDict()  # (session, root) -> names the chat took away
MAX_REMOVED = 20  # removed names checked per chat and project: one git grep each


def _submit(job) -> None:
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_drain, name="polytropos-ponytail-ledger", daemon=True)
            _worker.start()
    try:
        _work.put_nowait(job)
    except queue.Full:  # a burst of edits: the ledger misses some rather than slow the agent down
        pass


def _drain() -> None:
    while True:
        job = _work.get()
        try:
            job()
        except Exception:
            pass
        finally:
            _work.task_done()


def wait() -> None:
    """Until the worker has written every change handed to it. For tests."""
    _work.join()


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=GIT_TIMEOUT,
                              env=programs.child_env(), stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):  # no git, or a repository too large to answer in time
        return None


def git_root(path: Path) -> Path | None:
    for folder in list(path.parents)[:40]:
        if (folder / ".git").exists():
            return folder
    return None


def _head_text(root: Path, rel: str) -> str | None:
    """The file as HEAD has it; "" for a file that HEAD does not have, None when git cannot say."""
    done = _git(root, "show", f"HEAD:{rel}")
    if done is None:
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def _known_names(session: str, root: Path) -> set[str]:
    """The names the project defined when the chat first changed it: what new code can reuse."""
    key = (session, str(root))
    if key in _known:
        _known.move_to_end(key)
        return _known[key]
    # shortcut: names by regex, as ponytail's band does; nested and dynamic definitions are missed. A parser if it matters.
    done = _git(root, "grep", "--untracked", "-n", "-I", "-E", GREP_DEFS)
    names = known_defs(done.stdout.decode("utf-8", "replace")) if done is not None and done.returncode in (0, 1) else set()
    _known[key] = names
    while len(_known) > 32:
        _known.popitem(last=False)
    return names


def open_calls(root: Path, names: set[str]) -> tuple[set[str], int]:
    """ponytail's callers left open: of the names a chat removed or renamed, those that nothing defines again but
    something still calls, and the number of lines that call them (ponytail's refs, file:line). A name git cannot answer
    for stays, uncounted."""
    # shortcut: names matched with git grep, as ponytail does, so a same-named call in another module counts too.
    still, calls = set(), 0
    for name in sorted(names)[:MAX_REMOVED]:
        done = _git(root, "grep", "--untracked", "-n", "-I", "-w", "-e", name)
        if done is None or done.returncode not in (0, 1):
            still.add(name)
            continue
        rows = [hit for hit in map(HIT.match, done.stdout.decode("utf-8", "replace").split("\n")) if hit]
        if any(name in defs_in(hit.group(1), hit.group(3).lstrip()) for hit in rows):
            continue  # defined again: moved, not removed
        call = re.compile(rf"(?<![\w$]){re.escape(name)}\s*\(", re.A)
        found = sum(1 for hit in rows if call.search(hit.group(3)))
        if found:
            still.add(name)
            calls += found
    return still, calls


def _record(home: Path, session: str, when: float, files: list) -> None:
    new, used, changed = set(), set(), False
    for path, before, after in files:
        root = git_root(path)
        if root is None:  # outside a project, as ponytail leaves files outside the project root
            continue
        rel = Path(os.path.relpath(path, root)).as_posix()
        if rel.startswith("../"):
            continue
        changed = True
        if not is_source(rel) or not after:
            continue
        if before is None:  # write_file: the file as HEAD has it stands in for the file before the write
            before = _head_text(root, rel)
            if before is None:
                continue
        own, had = defs_in(rel, after), defs_in(rel, before)
        new |= own - had
        used |= calls_in(added_lines(before, after), _known_names(session, root), own)
        if had - own:
            key = (session, str(root))
            _removed[key] = _removed.pop(key, set()) | (had - own)
            while len(_removed) > 32:
                _removed.popitem(last=False)
    if changed:
        line = {"t": when, "s": session, "k": "edit", "new": sorted(map(digest, new)), "used": sorted(map(digest, used))}
        mine = [key for key in _removed if key[0] == session]
        if mine:  # every project the chat took a name from: a call fixed since no longer counts
            line["open"] = 0
            for key in mine:
                _removed[key], calls = open_calls(Path(key[1]), _removed[key])
                line["open"] += calls
        _append(home, line)
