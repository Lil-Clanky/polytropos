"""Where the pinned parts' newest releases come from: GitHub, PyPI and npm. scripts/check_updates.py moves the pins
with it, and the dashboard's update check says with it what is new. Standard library only, without imports from the
package, so the script can load this file on its own."""

import json
import re
import urllib.request
from typing import Callable

GITHUB = "https://api.github.com/repos/"
OWN_REPO = "Lil-Clanky/polytropos"
Fetch = Callable[[str], bytes]

# component -> (lock section, GitHub repo or None for a package registry, key holding the current value)
COMPONENTS = {
    "freellmapi": ("freellmapi", "tashfeenahmed/freellmapi", "tag"),
    "freellmapi-cli": ("freellmapi", None, "cli_version"),
    "rtk": ("rtk", "rtk-ai/rtk", "version"),
    "graphify": ("graphify", None, "version"),
    "ast-grep": ("ast-grep", None, "version"),
    "ponytail": ("plugins.ponytail", "DietrichGebert/ponytail", "tag"),
    "superpowers": ("plugins.superpowers", "obra/superpowers", "tag"),
    "opencode": ("optional.opencode", None, "version"),
    "qmd": ("optional.qmd", None, "version"),
    "context7": ("optional.context7", None, "version"),
}
# Left out: Ollama follows the stack-canary matrix rather than its newest release, stack-canary pins a commit of a
# repository without releases, and scripts/release.py moves Polymetis's ref in hermes-pack.yaml at each release.


def http_fetch(url: str, timeout: float = 30) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "polytropos-check"}),
                                timeout=timeout) as r:
        return r.read()


def parse_version(tag: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", tag))


def newer(a: str, b: str) -> bool:
    return parse_version(a) > parse_version(b)


def latest_release(repo: str, fetch: Fetch) -> str:
    """The tag of a repository's newest release, in one request."""
    return json.loads(fetch(f"{GITHUB}{repo}/releases/latest"))["tag_name"]


def latest_tag(repo: str, fetch: Fetch) -> str:
    try:
        return latest_release(repo, fetch)
    except (OSError, KeyError, ValueError):
        names = [t["name"] for t in json.loads(fetch(f"{GITHUB}{repo}/tags")) if parse_version(t["name"])]
        if not names:
            raise ValueError(f"{repo} has no version tags")
        return max(names, key=parse_version)


def pypi_version(package: str, fetch: Fetch) -> str:
    return json.loads(fetch(f"https://pypi.org/pypi/{package}/json"))["info"]["version"]


def npm_version(package: str, fetch: Fetch) -> str:
    return json.loads(fetch(f"https://registry.npmjs.org/{package}/latest"))["version"]


def section(lock: dict, name: str) -> dict:
    table = lock
    for part in COMPONENTS[name][0].split("."):
        table = table[part]
    return table


def pinned(lock: dict, name: str) -> str:
    return section(lock, name)[COMPONENTS[name][2]]


def latest_version(name: str, lock: dict, fetch: Fetch) -> str:
    """A component's newest upstream release."""
    repo = COMPONENTS[name][1]
    if repo:
        return latest_tag(repo, fetch)
    if name == "freellmapi-cli":
        return npm_version("freellmapi", fetch)
    if COMPONENTS[name][0].startswith("optional."):  # the optional programs are npm packages
        return npm_version(section(lock, name)["package"], fetch)
    return pypi_version(section(lock, name)["package"], fetch)
