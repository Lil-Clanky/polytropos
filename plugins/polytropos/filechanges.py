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
    data = (json.loads(text) if text.strip() else {}) if kind == "json" else tomllib.loads(text)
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


def _put_toml(text: str, key: str, value) -> str:
    table, _, name = key.rpartition(".")
    lines, current = text.splitlines(), ""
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
        return "\n".join([*lines, *([""] if lines else []), f"[{table}]", f"{name} = {_toml_value(value)}"]) + "\n"
    end = len(lines) if end is None else end
    at = next((i for i in range(start, end) if re.match(rf"\s*{re.escape(name)}\s*=", lines[i])), None)
    if at is not None:
        try:
            tomllib.loads(lines[at])
        except tomllib.TOMLDecodeError:
            raise ValueError(f"{key} spans several lines, which Polytropos does not change") from None
        lines[at:at + 1] = [] if value is _GONE else [f"{name} = {_toml_value(value)}"]
    elif value is not _GONE:
        at = end
        while at > start and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, f"{name} = {_toml_value(value)}")
    return "\n".join(lines) + "\n"


def _put_env(text: str, key: str, value) -> str:
    if value is not _GONE and (not isinstance(value, str) or "\n" in value or "\r" in value):
        raise ValueError(f"{key} takes one line of text")
    lines, placed = [], False
    for line in text.splitlines():
        found = _ENV.match(line)
        if found and found.group(1) == key:
            if value is not _GONE and not placed:
                lines.append(f"{key}={value}")
            placed = True
        else:
            lines.append(line)
    if value is not _GONE and not placed:
        lines.append(f"{key}={value}")
    return "\n".join(lines) + ("\n" if lines else "")


def _put(kind: str, text: str, key: str, value) -> str:
    """The text with the key set to value, or without the key for _GONE."""
    if kind == "json":
        data = json.loads(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise ValueError("the file holds no JSON object")
        if value is _GONE:
            data.pop(key, None)
        else:
            data[key] = value
        new = json.dumps(data, indent=2) + "\n"
    else:
        new = (_put_toml if kind == "toml" else _put_env)(text, key, value)
    if _get(kind, new, key) != value:  # the file must read back as meant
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
    text = _put(kind, _text(path) or "", key, old)
    empty = not text.strip() if kind == "env" else _no_values(json.loads(text) if kind == "json" else tomllib.loads(text))
    if record.get("created") and empty:
        path.unlink()  # the file came with the key
    else:
        _write(path, text)
    return None
