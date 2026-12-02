"""`hermes polytropos purge` [187]: delete what Polytropos keeps about this profile's use, and keep what uninstall
needs. The profile's plugin-data/polytropos goes whole; the trace file and the live files are shared by every profile,
so only this profile's lines and files go from them."""

import hashlib
import json
import os
import shutil
from pathlib import Path

from .board import TRACES


def folder(home: Path) -> Path:
    return home / "plugin-data" / "polytropos"


def _shown(line: bytes, profile: str) -> bool:
    """A line this profile's routing log shows: its own, and those from before 0.4.0, which name no profile."""
    try:
        record = json.loads(line)
    except ValueError:  # a cut-off line names no profile anyone can read
        return False
    return isinstance(record, dict) and record.get("profile") in (None, profile)


def traces(profile: str, state: Path) -> int:
    """Remove this profile's lines from the trace file and its older copy; the number removed. OSError when a file
    could not be rewritten, as while the router writes to it on Windows."""
    removed = 0
    for path in (state / TRACES, state / f"{TRACES}.1"):
        try:
            lines = path.read_bytes().splitlines(keepends=True)
        except FileNotFoundError:
            continue
        kept = [line for line in lines if not _shown(line, profile)]
        if len(kept) == len(lines):
            continue
        tmp = path.with_name(path.name + ".purge")
        try:
            with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as handle:
                handle.writelines(kept)
            # shortcut: a line the router appends between the read and this rename is lost; traces are a log
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        removed += len(lines) - len(kept)
    return removed


def live(profile: str, state: Path) -> int:
    """Delete this profile's live files, whose names start with the first 12 hex digits of the SHA-256 of the profile
    (docs/dev/live.md); the number deleted."""
    found = list((state / "live").glob(hashlib.sha256(profile.encode()).hexdigest()[:12] + "-*.json"))
    for path in found:
        path.unlink(missing_ok=True)
    return len(found)


def data(home: Path) -> bool:
    """Delete the profile's plugin-data/polytropos; False when there was none."""
    if not folder(home).is_dir():
        return False
    shutil.rmtree(folder(home))
    return True
