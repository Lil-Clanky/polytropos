"""ponytail at its pinned commit, as a clone that Polytropos makes and records [25] [127].

Hermes refuses ponytail's plugin.json, which holds only its name, in every git install, so `hermes plugins install`
cannot install ponytail. ponytail's own INSTALL.md gives the way around: clone the repository into the profile's plugins
folder and enable it. Polytropos clones the commit that versions.lock pins, checks that the clone is at that commit
before it moves the clone where Hermes loads it, and records the install in state.json, because Hermes keeps no install
record of a clone. The doctor, update and uninstall read that record."""

import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from .programs import child_env
from .state import State

NAME = "ponytail"
_SHA = re.compile(r"[0-9a-f]{40}")
# For a ponytail that Polytropos did not clone, such as one Hermes installed before v0.23.2
MOVE = ("Hermes refuses ponytail's plugin.json, so it cannot move this ponytail. Remove it with hermes plugins remove "
        "ponytail, then run hermes polytropos install --only ponytail, which installs the pinned commit as a clone")


class CloneError(Exception):
    """The clone is not at the pinned commit; the message says where it is."""


def folder(home: Path) -> Path:
    return home / "plugins" / NAME


def recorded(state: State, home: Path) -> dict | None:
    """Polytropos's record of the clone it made in this profile, or None."""
    record = state.profiles.get(str(home), {}).get(NAME)
    return record if isinstance(record, dict) else None


def record(state: State, home: Path, pin: dict) -> None:
    state.profiles.setdefault(str(home), {})[NAME] = {"repo": pin["repo"], "commit": pin["commit"]}


def head(clone: Path) -> str | None:
    """The commit a clone is at, read from its .git folder, so no process runs."""
    git = clone / ".git"
    try:
        text = (git / "HEAD").read_text(encoding="utf-8").strip()
        if text.startswith("ref: "):  # on a branch: its own file, or its line in packed-refs
            ref = text.removeprefix("ref: ")
            if (git / ref).is_file():
                text = (git / ref).read_text(encoding="utf-8").strip()
            else:
                lines = (git / "packed-refs").read_text(encoding="utf-8").splitlines()
                text = next((sha for sha, _, name in (line.partition(" ") for line in lines) if name == ref), "")
    except OSError:
        return None
    return text.lower() if _SHA.fullmatch(text.lower()) else None


def _at_pin(clone: Path, pin: dict) -> None:
    at = head(clone)
    if at != pin["commit"].lower():
        raise CloneError(f"the clone is at {at[:7] if at else 'an unknown commit'}, not at the pinned commit "
                         f"{pin['commit'][:7]}")


def _git(run, *args: str) -> None:
    run(["git", *args], check=True, env=child_env())  # git gets no provider keys either


def _delete(tree: Path) -> None:
    """Delete a clone. git makes its object files read-only, and Windows deletes no read-only file."""
    for path in tree.rglob("*"):
        if path.is_file() and not path.is_symlink():
            path.chmod(stat.S_IREAD | stat.S_IWRITE)
    shutil.rmtree(tree, ignore_errors=True)


def install(home: Path, pin: dict, run) -> None:
    """Clone the pinned commit into a hidden folder in plugins/, which Hermes does not load, and move it into place once
    it is at that commit. CalledProcessError or OSError from git, or CloneError."""
    plugins = home / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{NAME}-", dir=plugins))  # Hermes skips folders whose names start with .
    try:
        clone = staging / NAME
        _git(run, "clone", "--quiet", pin["repo"], str(clone))
        _git(run, "-C", str(clone), "checkout", "--quiet", "--detach", pin["commit"])
        _at_pin(clone, pin)
        os.replace(clone, folder(home))  # one rename on the same volume
    finally:
        _delete(staging)


def move(home: Path, pin: dict, run) -> None:
    """Move the recorded clone to a new pin. git refuses when that would overwrite files changed in the clone."""
    clone = str(folder(home))
    _git(run, "-C", clone, "fetch", "--quiet", "origin", pin["commit"])
    _git(run, "-C", clone, "checkout", "--quiet", "--detach", pin["commit"])
    _at_pin(folder(home), pin)
