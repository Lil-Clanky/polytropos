"""Changes to files outside config.yaml, recorded so uninstall can undo them [54]: a whole file, or one key in a JSON
object, a TOML table or a .env file, such as ponytail's config.json, rtk's config.toml and the profile's .env.
docs/dev/file-changes.md has the contract.

A record sits in state.json under profiles.<profile>.file_changes: the path, the key (null for a whole file) and "new".
It holds "old" only when there was an old value; without it the file or key was not there, and uninstall removes it.
"created" marks a key that came with its file. When the same path and key change twice, the first old value stays."""

import json
import os
import re
import stat
import tempfile
import tomllib
from pathlib import Path

from .state import State

_GONE = object()  # no such file, or no such key in it
_SECRET = re.compile(r"key|token|secret|passw|credential|auth", re.I)
_ENV = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_TABLE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")


def _kind(path: Path) -> str | None:
    if path.name == ".env" or path.suffix == ".env":
        return "env"
    return path.suffix[1:] if path.suffix in (".json", ".toml") else None


def _text(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", newline="") as handle:  # newline="": a file comes back as it was
            return handle.read()
    except FileNotFoundError:
        return None


def _get(kind: str, text: str, key: str):
    if kind == "env":
        found = [m.group(2) for m in map(_ENV.match, text.splitlines()) if m and m.group(1) == key]
        return found[-1] if found else _GONE  # the last one counts, as in a shell
    # p2-ponytail [44]: a JSON file may start with a byte-order mark, as Windows PowerShell writes ponytail's config.json
    data = (json.loads(text.removeprefix("\ufeff")) if text.strip() else {}) if kind == "json" else tomllib.loads(text)
    table, _, name = key.rpartition(".") if kind == "toml" else ("", "", key)
    for part in table.split(".") if table else ():
        data = data.get(part, {}) if isinstance(data, dict) else None
    if not isinstance(data, dict):
        raise ValueError(f"{key} is not in an object or a table")
    return data.get(name, _GONE)


def read(path: Path, key: str | None = None):
    """The file's text, or the key's value; _GONE when either is not there. ValueError when the file does not parse."""
    text = _text(Path(path))
    if text is None or key is None:
        return _GONE if text is None else text
    return _get(_kind(Path(path)), text, key)


def _toml_value(value) -> str:
    """A TOML value on one line: JSON writes strings, numbers, booleans and flat arrays of them as TOML reads them."""
    flat = isinstance(value, list) and all(isinstance(v, (str, int, float)) for v in value)
    if not (isinstance(value, (str, int, float)) or flat):
        raise ValueError("Polytropos writes strings, numbers, booleans and flat arrays into TOML")
    return json.dumps(value)


def _split(text: str) -> tuple[list[str], list[str], str, bool]:
    """The lines without their ends, each line's own end, the end a new line gets (CRLF in a file that has one), and
    whether the text ends with a line end."""
    pieces = re.findall(r"[^\n]*\n|[^\n]+", text)
    ends = ["\r\n" if p.endswith("\r\n") else "\n" if p.endswith("\n") else "" for p in pieces]
    lines = [p[:len(p) - len(end)] for p, end in zip(pieces, ends)]
    return lines, ends, "\r\n" if "\r\n" in text else "\n", not text or text.endswith("\n")


def _join(lines: list[str], ends: list[str], nl: str, final: bool) -> str:
    """The lines as text: each with its own end, a new one with nl, and the last as the file ended."""
    ends = [end or nl for end in ends]
    if ends and not final:
        ends[-1] = ""
    return "".join(line + end for line, end in zip(lines, ends))


def _comment(line: str) -> int | None:
    """Where a TOML line's comment starts: the first # after a whole key and value."""
    for i, char in enumerate(line):
        if char == "#":
            try:
                tomllib.loads(line[:i])
                return i
            except tomllib.TOMLDecodeError:  # a # inside a string
                continue
    return None


def _put_toml(text: str, key: str, value) -> str:
    """Only the key's line changes: its indent, spacing and comment stay, as do the other lines and the line ends."""
    table, _, name = key.rpartition(".")
    (lines, ends, nl, final), current = _split(text), ""
    start, end = (0 if not table else None), None
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("["):
            continue
        if current == table and start is not None and end is None:
            end = i
        header = _TABLE.match(line)
        current = header.group(1).strip() if header else None  # an [[array]] table is never the one
        if current == table:
            start = i + 1
    if start is None:  # no such table yet
        if value is _GONE:
            return text
        added = [*([""] if lines else []), f"[{table}]", f"{name} = {_toml_value(value)}"]
        return _join(lines + added, ends + [""] * len(added), nl, final)
    end = len(lines) if end is None else end
    at = next((i for i in range(start, end) if re.match(rf"\s*{re.escape(name)}\s*=", lines[i])), None)
    if at is not None:
        line = lines[at]
        try:
            tomllib.loads(line)
        except tomllib.TOMLDecodeError:
            raise ValueError(f"{key} spans several lines, which Polytropos does not change") from None
        if value is _GONE:
            del lines[at], ends[at]
        else:
            cut = _comment(line)
            tail = "" if cut is None else line[len(line[:cut].rstrip()):]  # the comment and the space before it
            lines[at] = re.match(rf"\s*{re.escape(name)}\s*=\s*", line).group(0) + _toml_value(value) + tail
    elif value is not _GONE:
        at = end
        while at > start and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, f"{name} = {_toml_value(value)}")
        ends.insert(at, "")
    return _join(lines, ends, nl, final)


def _put_env(text: str, key: str, value) -> str:
    """Only the last definition changes, as it is the one that counts: its export prefix stays, as do the other lines
    and the line ends. _GONE removes that one line, so an earlier definition counts again."""
    if value is not _GONE and (not isinstance(value, str) or "\n" in value or "\r" in value):
        raise ValueError(f"{key} takes one line of text")
    lines, ends, nl, final = _split(text)
    found = [(i, m) for i, m in enumerate(map(_ENV.match, lines)) if m and m.group(1) == key]
    if not found:
        if value is _GONE:
            return text
        lines.append(f"{key}={value}")
        ends.append("")
    elif value is _GONE:
        del lines[found[-1][0]], ends[found[-1][0]]
    else:
        at, m = found[-1]
        lines[at] = lines[at][:m.start(2)] + value
    return _join(lines, ends, nl, final)


def _put(kind: str, text: str, key: str, value) -> str:
    """The text with the key set to value, or without the key for _GONE."""
    if kind == "json":
        # p2-ponytail [44]: the byte-order mark stays, as Windows PowerShell writes ponytail's config.json
        bom = "\ufeff" if text.startswith("\ufeff") else ""
        data = json.loads(text[len(bom):]) if text.strip() else {}
        if not isinstance(data, dict):
            raise ValueError("the file holds no JSON object")
        if value is _GONE:
            data.pop(key, None)
        else:
            data[key] = value
        *_, nl, final = _split(text)
        # p2-ponytail [44]: the byte-order mark goes back in front of the new text
        new = bom + json.dumps(data, indent=2).replace("\n", nl) + (nl if final else "")  # JSON escapes its own newlines
    else:
        new = (_put_toml if kind == "toml" else _put_env)(text, key, value)
    # The file must read back as meant. A .env may hold an earlier definition of the key, the user's, which counts
    # once the line Polytropos wrote is gone.
    if _get(kind, new, key) != value and not (kind == "env" and value is _GONE):
        raise ValueError(f"Polytropos could not write {key}")
    return new


def _write(path: Path, text: str) -> None:
    """Replace the file in one step, keeping its mode; a new file gets mode 0600."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        mode = 0o600
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def change(state: State, profile: str, path: Path, new, key: str | None = None) -> None:
    """Write new, a file's whole text or one key's value, and record the change for the profile's uninstall; the
    caller saves the state. ValueError for a secret, which state.json must not hold (a key whose name says so, or a
    whole .env file), for another format than JSON, TOML or .env, and for a value Polytropos cannot write; OSError
    from the file."""
    path = Path(path).absolute()
    kind = _kind(path)
    if key is None and kind == "env" or key is not None and _SECRET.search(key):
        raise ValueError("Polytropos keeps no secret in state.json, so it does not make this change")
    if key is None and not isinstance(new, str) or key is not None and kind is None:
        raise ValueError("Polytropos changes a whole file as text, and keys in .json, .toml and .env files only")
    before, old = _text(path), read(path, key)
    _write(path, new if key is None else _put(kind, before or "", key, new))
    changes = state.profiles.setdefault(profile, {}).setdefault("file_changes", [])
    record = next((c for c in changes if c["path"] == str(path) and c.get("key") == key), None)
    if record is None:
        record = {"path": str(path), "key": key, **({} if old is _GONE else {"old": old})}
        if key is not None and before is None:
            record["created"] = True
        changes.append(record)
    record["new"] = new


def where(record: dict) -> str:
    return f"{record['key']} in {record['path']}" if record.get("key") else record["path"]


def _no_values(data) -> bool:
    return isinstance(data, dict) and all(_no_values(v) for v in data.values())


def undo(record: dict) -> str | None:
    """Put the old value back while the file still holds what Polytropos wrote. A line for the user when the file
    changed since, which uninstall then leaves as it is; None when it is restored, or was already. OSError when a write
    failed."""
    if record.get("section"):  # p2-rtk-graphify: a marked section, see the end of this file
        return _undo_section(record)
    path, key = Path(record["path"]), record.get("key")
    old = record.get("old", _GONE)
    try:
        now = read(path, key)
    except ValueError:  # JSON and TOML errors are ValueErrors too
        return f"{where(record)} no longer reads as Polytropos wrote it, so uninstall leaves it as it is."
    if now == old:  # _GONE equals only itself
        return None
    if now != record["new"]:
        return f"{where(record)} was changed after Polytropos changed it, so uninstall leaves it as it is."
    if key is None:
        if old is _GONE:
            path.unlink()
        else:
            _write(path, old)
        return None
    kind = _kind(path)
    try:
        text = _put(kind, _text(path) or "", key, old)
    except ValueError:  # such as a value that now spans several lines
        return f"{where(record)} no longer reads as Polytropos wrote it, so uninstall leaves it as it is."
    # p2-ponytail [44]: a JSON file may start with a byte-order mark
    empty = not text.strip() if kind == "env" else _no_values(json.loads(text.removeprefix("\ufeff")) if kind == "json"
                                                              else tomllib.loads(text))
    if record.get("created") and empty:
        path.unlink()  # the file came with the key
    else:
        _write(path, text)
    return None


# --- p2-rtk-graphify: values that complete a file without a record, and a marked section of a text file, such as the
# graphify hint in a project's AGENTS.md. A section's record holds "section": [start mark, end mark], the text it
# added ("new") and the line ends put before it ("gap"), so its undo takes out that section alone, whatever else
# changed in the file since. docs/dev/rtk-graphify.md has the details.

def fill(path: Path, values: dict) -> bool:
    """Set each key of `values` ("table.key" in TOML) that the file lacks, without a record: for values that only
    complete a file, whose undo would break it. Keys the file has stay as they are. True when it wrote. ValueError
    when the file does not parse, OSError from the file."""
    path = Path(path)
    kind = _kind(path)
    if kind is None:
        raise ValueError("Polytropos fills keys in .json, .toml and .env files only")
    text = _text(path) or ""
    new = text
    for key, value in values.items():
        if _get(kind, new, key) is _GONE:
            new = _put(kind, new, key, value)
    if new != text:
        _write(path, new)
    return new != text


def add_section(state: State, profile: str, path: Path, start: str, end: str, body: str) -> bool:
    """Append `body`, which runs from the `start` mark through the `end` mark and a line end, to a text file after a
    blank line, in the file's own line ends, and record it for the profile's uninstall. False, with nothing written,
    when the file already holds `start`. ValueError for a file that is no UTF-8 text, OSError from the file."""
    if not (body.startswith(start) and body.rstrip("\r\n").endswith(end)):
        raise ValueError("a section runs from its start mark through its end mark")
    path = Path(path).absolute()
    before = _text(path)
    text = before or ""
    if start in text:
        return False
    nl = "\r\n" if "\r\n" in text else "\n"  # the section takes the file's own line ends, as Windows editors save them
    body = body.replace("\r\n", "\n").replace("\n", nl)
    gap = "" if not text or text.endswith(("\n\n", "\r\n\r\n")) else nl if text.endswith("\n") else nl * 2
    _write(path, text + gap + body)
    record = {"path": str(path), "key": None, "section": [start, end], "new": body, "gap": gap}
    if before is None:
        record["created"] = True
    state.profiles.setdefault(profile, {}).setdefault("file_changes", []).append(record)
    return True


def cut_section(path: Path, start: str, end: str, gap: str | None = None) -> str | None:
    """Take the section from `start` through `end` and its line end out of a text file. `gap`, the line ends that came
    with it, goes too when the section is the file's last text, so an untouched file comes back as it was; without it
    the file keeps one line end. Between other text, one blank line stays. A file left with blank space only is
    deleted, never written empty. None when the section is out, or was never there; a line for the user when its end
    mark is lost, and the file stays as it is. OSError from the file."""
    path = Path(path)
    try:
        text = _text(path)
    except UnicodeDecodeError:
        return f"{path} is no longer UTF-8 text, so Polytropos leaves it as it is."
    if text is None or start not in text:
        return None
    at = text.index(start)
    stop = text.find(end, at)
    if stop < 0:
        return f"The section {start} in {path} lost its end mark, so Polytropos leaves it as it is. Remove it there."
    stop += len(end)
    stop += 2 if text.startswith("\r\n", stop) else 1 if text.startswith("\n", stop) else 0
    head, tail = text[:at], text[stop:]
    if not tail.strip():
        if gap is not None and head.endswith(gap):
            head = head[:len(head) - len(gap)]
        elif gap is None:
            head = head.rstrip("\r\n") + "\n" if head.strip() else ""
        tail = ""
    else:
        head, tail = head.rstrip("\r\n") + "\n\n" if head.strip() else "", tail.lstrip("\r\n")
    new = head + tail
    if not new.strip():
        path.unlink()
    else:
        _write(path, new)
    return None


def _undo_section(record: dict) -> str | None:
    start, end = record["section"]
    return cut_section(Path(record["path"]), start, end, record.get("gap", ""))
