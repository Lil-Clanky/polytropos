"""Check the pinned programs against their upstream releases and print the updates as JSON."""

import argparse
import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release  # noqa: E402
import vendor_freellmapi  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# The release lookups live in the plugin, whose dashboard checks for updates with them too.
_spec = importlib.util.spec_from_file_location("polytropos_releases", ROOT / "plugins" / "polytropos" / "releases.py")
releases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(releases)
GITHUB, COMPONENTS, Fetch, http_fetch = releases.GITHUB, releases.COMPONENTS, releases.Fetch, releases.http_fetch
parse_version, newer, latest_tag = releases.parse_version, releases.newer, releases.latest_tag
pypi_version, npm_version = releases.pypi_version, releases.npm_version
PACK_REPOS = {"ponytail": "DietrichGebert/ponytail", "superpowers": "obra/superpowers"}


def update_lock(path: Path, section: str, values: dict[str, str]) -> bool:
    """Rewrite `key = "value"` lines inside one section only. Returns whether the file changed."""
    out, inside = [], False
    for line in path.read_text().splitlines(keepends=True):
        header = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if header:
            inside = header.group(1) == section
        elif inside:
            m = re.match(r'^(\s*(\w[\w-]*)\s*=\s*)"[^"]*"', line)
            if m and m.group(2) in values:
                line = f'{m.group(1)}"{values[m.group(2)]}"{line[m.end():]}'
        out.append(line)
    new = "".join(out)
    if new == path.read_text():
        return False
    path.write_text(new)
    return True


def find_updates(lock_path: Path, fetch: Fetch) -> list[dict[str, str]]:
    lock = tomllib.loads(lock_path.read_text())
    found = []
    for name in COMPONENTS:
        current, latest = releases.pinned(lock, name), releases.latest_version(name, lock, fetch)
        if newer(latest, current):
            found.append({"component": name, "current": current, "latest": latest})
    return found


def apply_update(lock_path: Path, pack_path: Path, update: dict[str, str], fetch: Fetch) -> None:
    """Write one update from find_updates into versions.lock (and the pack file for plugins)."""
    name, latest = update["component"], update["latest"]
    section, repo, key = COMPONENTS[name]
    values = {key: latest.removeprefix("v") if name == "rtk" else latest}  # rtk keeps its version without the tag's v
    if name in PACK_REPOS or name == "freellmapi":
        # the commits endpoint peels annotated tags
        sha = json.loads(fetch(f"{GITHUB}{repo}/commits/{latest}"))["sha"]
        values["commit"] = sha
        if name in PACK_REPOS:
            release.bump_pack_refs(pack_path, PACK_REPOS[name], sha)
    update_lock(lock_path, section, values)
    if name == "freellmapi":  # the key helper's provider list follows the pinned release (freellmapi work package)
        vendor_freellmapi.vendor(latest, fetch)
    if name == "rtk":
        # Each asset keeps its target name; its url and sha256 follow the new release.
        sums = fetch(f"https://github.com/{repo}/releases/download/{latest}/checksums.txt").decode()
        digests = {n.lstrip("*"): d for d, n in (l.split() for l in sums.splitlines() if l.strip())}
        for target, asset in tomllib.loads(lock_path.read_text())["rtk"]["assets"].items():
            file = asset["url"].rsplit("/", 1)[1]
            update_lock(lock_path, f"rtk.assets.{target}", {
                "url": f"https://github.com/{repo}/releases/download/{latest}/{file}",
                "sha256": digests[file],
            })


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=ROOT / "versions.lock")
    parser.add_argument("--apply", metavar="COMPONENT", help="write this component's update into versions.lock")
    args = parser.parse_args(argv)
    updates = find_updates(args.lock, http_fetch)
    if args.apply:
        update = next((u for u in updates if u["component"] == args.apply), None)
        if update is None:
            print(f"no update for {args.apply}", file=sys.stderr)
            return 1
        apply_update(args.lock, ROOT / "hermes-pack.yaml", update, http_fetch)
        updates = [update]
    print(json.dumps(updates, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
