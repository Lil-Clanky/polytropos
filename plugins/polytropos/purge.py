"""`hermes polytropos purge` [187]: delete what Polytropos keeps about this profile's use, and keep what uninstall
needs. The profile's plugin-data/polytropos goes, except the settings in KEEP; the trace file and the live files are
shared by every profile, so only this profile's lines and files go from them."""

import hashlib
import json
import os
import shutil
from pathlib import Path

from ._shared import livefiles, tallyfile
from .board import TRACES


KEEP = ("ponytail.json", "onboarding.json")  # settings, not use: ponytail's marker word and the welcome's answers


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


def tally(profile: str, state: Path) -> bool:
    """Delete this profile's daily tally and the broken copies the router set aside beside it (docs/dev/tally.md);
    False when there was none. Its empty lock file stays: a router that still holds that lock keeps writers apart."""
    file = tallyfile.path(profile, state)
    found = list(file.parent.glob(f"{file.name}.broken-*")) + ([file] if file.exists() else [])
    # shortcut: a router write that read the file before this unlink puts its days back; take the tally's lock here
    # once its helpers move from the router into tallyfile
    for path in found:
        path.unlink(missing_ok=True)
    return bool(found)


def glance(profile: str, state: Path) -> bool:
    """Delete this profile's quota glance for the TUI widget (desktop_view.glance_file); False when there was none."""
    path = state / "glance" / f"{livefiles.prefix(profile)}.json"
    found = path.exists()
    path.unlink(missing_ok=True)
    return found


def data(home: Path) -> bool:
    """Delete what the profile's plugin-data/polytropos holds about its use, everything but KEEP; False when there was
    nothing."""
    if not folder(home).is_dir():
        return False
    found = [path for path in folder(home).iterdir() if path.name not in KEEP]
    for path in found:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    return bool(found)
