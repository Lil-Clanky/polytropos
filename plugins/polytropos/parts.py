"""Every part that Polytropos installs or works with, one entry each: the parts list and update center of the
dashboard. Versions come from the pins and from what is installed, never from the network. Only the updates.check
action asks GitHub, PyPI and npm what is new, and its answer counts for a day.

Polytropos updates only what it installed itself: the programs and FreeLLMAPI. Hermes updates the plugins, as its
plugin catalog requires [179], so for those the list says how Hermes moves each one. That depends on Hermes's install
record: the pack install pins every plugin, and Hermes's update refuses a pinned one."""

import json
import os
import platform as _platform
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from . import actions, board, doctor, freellm, ponytail, programs, releases, rtk_panel
from ._shared import paths
from .settings import shown_url
from .state import load_state

LOCK = Path(__file__).with_name("versions.lock")
VERSIONS_TTL = 300.0  # seconds: each version takes a process, and versions change only through an install
UPDATES_TTL = 24 * 3600
UPDATES_FILE = "updates.json"
HERMES_UPDATES = "Hermes updates this plugin: run hermes plugins update {name}, or use Update on the Plugins page"
PINNED = "Hermes's update leaves a pinned plugin as it is, and the pack install pins each one. Move it with: {command}"
PACK_UPDATES = ("Hermes updates the pack's plugins: run hermes plugins update polytropos and hermes plugins update "
                "polytropos-router, or use Update on the Plugins page")
PACK_PINNED = ("Hermes updates the pack's plugins, but its update leaves a pinned plugin as it is, and the pack install "
               "pins each one: run hermes plugins pack install --force with the hermes-pack.yaml of Polytropos "
               "{release}")

# id -> (name, kind, scope, what it does)
PARTS = {
    "polytropos": ("Polytropos", "plugin", "profile", "The hermes polytropos command, this tab, the doctor and the "
                                                      "memory guard"),
    "polytropos-router": ("Polytropos router", "plugin", "profile", "Routes each turn to a local or a free cloud model"),
    "freellmapi": ("FreeLLMAPI", "service", "user", "Pools the free tiers of many model providers behind one API"),
    "ollama": ("Ollama", "service", "machine", "Runs local models on this machine"),
    "polymetis": ("Polymetis", "plugin", "profile", "Decides per session which skills a model gets"),
    "holographic": ("Holographic", "plugin", "profile", "Hermes's memory provider, keeping facts in this profile"),
    "embedding-model": ("Embedding model", "model", "machine", "Lets Holographic find facts by meaning, in the local "
                                                               "Ollama"),
    "qmd": ("qmd", "program", "user", "Local search over notes and documents"),
    "ponytail": ("ponytail", "plugin", "profile", "Shorter replies and smaller code changes"),
    "rtk": ("rtk", "program", "user", "Compresses command output to save tokens"),
    "graphify": ("graphify", "program", "user", "Builds a graph of a codebase or a folder of documents"),
    "ast-grep": ("ast-grep", "program", "user", "Structural code search"),
    "opencode": ("OpenCode", "program", "user", "Coding agent for the terminal, set up to use FreeLLMAPI"),
    "context7": ("context7", "mcp", "profile", "MCP server with library documentation"),
    "stack-canary": ("stack-canary", "program", "user", "Tests whether a model's tool calls work"),
    "superpowers": ("superpowers", "plugin", "profile", "A set of working skills"),
    "whatsapp-human-pace": ("whatsapp-human-pace", "plugin", "profile", "Holds WhatsApp messages for a while and "
                                                                        "makes the replies read like a person's"),
}


def _lock() -> dict:
    try:
        return programs.load_lock(LOCK)
    except (OSError, ValueError):  # a broken install: the doctor says so
        return {}


def _programs(lock: dict) -> list[programs.Program]:
    """The programs for this machine. Where rtk has no release, the others still count and rtk is left out."""
    try:
        return programs.programs(lock, platform=sys.platform, machine=_platform.machine())
    except KeyError:  # a lock without a program's section
        return []


def _seen(p: programs.Program) -> programs.Program:
    """rtk as its Hermes plugin and Token savers find it: on PATH, else where Polytropos installs it. install keeps
    checking its own copy, which the pin and rtk init concern."""
    exe = rtk_panel.find_rtk() if p.name == "rtk" else None
    return replace(p, version_cmd=[exe, "--version"]) if exe else p


def program_versions(lock: dict) -> dict[str, str | None]:
    """Each program's installed version, None when it is missing. They run at once, and the answer stays a while."""
    def make():
        progs = _programs(lock)
        if not progs:
            return {}
        with ThreadPoolExecutor(max_workers=len(progs)) as pool:
            return dict(zip((p.name for p in progs), pool.map(programs.installed_version, map(_seen, progs))))
    return board.cached(("program-versions",), make, ttl=VERSIONS_TTL)


def updates(now: float | None = None) -> dict | None:
    """The last answer of updates.check, while it is less than a day old."""
    try:
        data = json.loads((paths.cache_dir() / UPDATES_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    now = time.time() if now is None else now
    if not isinstance(data, dict) or not isinstance(data.get("checked"), (int, float)) \
            or now - data["checked"] > UPDATES_TTL:
        return None
    return data


def _actions(*ids: str) -> list[str]:
    return [i for i in ids if i in actions.REGISTRY]


def _listed(cfg: dict, key: str, name: str) -> bool:
    value = board.dig(cfg, f"plugins.{key}")
    return isinstance(value, list) and (name in value or name.replace("-", "_") in value)


def _enabled(cfg: dict, name: str) -> bool:
    """Hermes loads a plugin of its own kind only when plugins.enabled names it, and never when plugins.disabled
    does."""
    return _listed(cfg, "enabled", name) and not _listed(cfg, "disabled", name)


def _entry(part: str, **fields) -> dict:
    name, kind, scope, what = PARTS[part]
    entry = {"id": part, "name": name, "kind": kind, "what": what, "installed": False, "enabled": None,
             "version": None, "pinned": None, "update_available": None, "scope": scope, "platform_ok": True,
             "where": None, "actions": [], "notes": []}
    entry.update(fields)
    return entry


def _records(home: Path) -> dict[str, dict]:
    """Hermes's install records by plugin folder name; none when they are unreadable, which the doctor reports."""
    try:
        return {name: record for name, record in doctor.install_records(home).values()}
    except (OSError, ValueError):
        return {}


def _followed(record: dict | None) -> bool:
    """Whether hermes plugins update moves this install: one from Hermes's catalog, or one without a pin."""
    return record is not None and (record.get("pinned") is not True
                                   or bool(record.get("catalog") or record.get("catalog_name")))


def _plugin(home: Path, cfg: dict, part: str, *, pinned: str | None = None, enabled: bool | None = None,
            note: str = "") -> dict:
    """*note* says how the plugin moves to its pin, shown when it is behind."""
    folder = board._plugin_folder(home, part)
    version = board.plugin_version(folder) if folder else None
    update = releases.newer(pinned, version) if pinned and version else None
    return _entry(part, installed=folder is not None, version=version, pinned=pinned, update_available=update,
                  enabled=(_enabled(cfg, part) if enabled is None else enabled) if folder else None,
                  where="/plugins", notes=[note] if update and note else [])


def _own(home: Path, cfg: dict, found: dict | None, records: dict) -> list[dict]:
    version = board.plugin_version(Path(__file__).parent)
    latest = (found or {}).get("polytropos")
    pack = _entry("polytropos", installed=True, enabled=_enabled(cfg, "polytropos"), version=version,
                  update_available=releases.newer(latest, version) if latest and version else None, where="/plugins",
                  actions=_actions("doctor.run", "updates.check", "update.programs"))
    if pack["update_available"]:
        how = PACK_UPDATES if _followed(records.get("polytropos")) else PACK_PINNED.format(release=latest)
        pack["notes"].append(f"Polytropos {latest} is out. {how}. Then update the programs here")
    router = _plugin(home, cfg, "polytropos-router", pinned=version,  # released together with the pack
                     enabled=not _listed(cfg, "disabled", "polytropos-router"),  # a provider loads unless disabled
                     note=HERMES_UPDATES.format(name="polytropos-router")
                     if _followed(records.get("polytropos-router")) else PACK_PINNED.format(release=version))
    if router["installed"] and board.dig(cfg, "model.provider") != "polytropos-router":
        router["notes"].append("The router is not the default model, so no turn uses it. hermes polytropos default "
                               "makes it the default")
        router["actions"] = _actions("router.make_default")
    stale = doctor.stale_router(home)
    if stale:  # Hermes says nowhere which plugin code a gateway runs; the router's trace lines do
        router["notes"].append(f"Chats still run router {stale[0]}, and {stale[1]} is installed. Restart the gateway "
                               "to load it, which interrupts the chats that are running: hermes gateway restart")
    return [pack, router]


def _answers(base: str) -> bool:
    """Whether a FreeLLMAPI answers at base, as the tab's health reads it."""
    status, live = board.http_get(f"{base}/livez", None, 2.0)
    return status == 200 and isinstance(live, dict) and "status" in live


def _freellmapi(home: Path, lock: dict, shared: dict) -> dict:
    entry, pin = shared.get("freellmapi") or {}, (lock.get("freellmapi") or {}).get("tag")
    base = board.freellmapi_base(home)
    # one that runs without a record is not Polytropos's: install would record it as external, not build another
    mode = entry.get("mode") or ("external" if _answers(base) else None)
    # the release that runs, as the tab and the doctor read it: a rollback moves it, and an external one's is unknown
    version = (freellm.FreeLLM(node="node").current_tag() or None) if mode == "managed" else None
    part = _entry("freellmapi", installed=mode in ("managed", "external"), version=version, pinned=pin,
                  update_available=releases.newer(pin, version) if pin and version else None,
                  where=shown_url(base))
    if mode == "managed":
        part["actions"] = _actions("update.freellmapi", "rollback.freellmapi")
    elif mode == "external":
        part["notes"].append("It runs outside Polytropos, so Polytropos leaves its updates to you"
                             + (": its desktop app updates itself" if sys.platform == "win32" else ""))
    else:
        part["actions"] = _actions("install.freellmapi")
    return part


def _program(p: programs.Program, found: str | None, home: Path, cfg: dict, shared: dict) -> dict:
    installed, by_us = found is not None, (shared.get(p.name) or {}).get("installed_by_us")
    exe = _seen(p).version_cmd[0]
    if Path(exe) != Path(p.version_cmd[0]):  # an rtk earlier on PATH than Polytropos's copy: update leaves it alone
        by_us = False
    # Ollama counts on presence, and a stack-canary without a recorded commit cannot be compared
    update = None if not installed or p.name == "ollama" or found == "" else not programs.is_current(p, found)
    part = _entry(p.name, installed=installed, version=found or None, pinned=p.version, update_available=update,
                  where="/mcp" if p.name == "context7" else shutil.which(exe) if installed else None)
    if p.name == "rtk":
        plugin = (home / "plugins" / "rtk-rewrite").is_dir()
        part["enabled"] = plugin and _enabled(cfg, "rtk-rewrite")
        if installed and not plugin:
            part["notes"].append("Its Hermes plugin is not in this profile, so it rewrites nothing here")
            part["actions"] = _actions("install.rtk")
    if p.name == "context7":
        part["enabled"] = isinstance(board.dig(cfg, "mcp_servers.context7"), dict)
    if p.name == "graphify" and found and (copy := doctor.graphify_skill(home, found)):
        part["notes"].append(f"This profile's graphify skill is from graphify {copy}")
        part["actions"] = _actions("install.graphify")
    if not installed:
        part["actions"] = _actions(f"install.{p.name}")
        if p.name == "ollama" and sys.platform != "darwin":
            part["notes"].append("Polytropos installs Ollama on macOS only. Install it with: "
                                 + (programs.WINDOWS_OLLAMA if sys.platform == "win32" else programs.LINUX_OLLAMA))
    elif update and not part["actions"]:  # an install of this program would also move it to its pin
        if by_us is True:
            part["actions"] = _actions("update.programs")  # moves every program that Polytropos installed to its pin
        else:  # maybe the user's own
            part["notes"].append("It was installed outside Polytropos, which leaves it as it is" if by_us is False
                                 else "Polytropos has no record of installing it, so it leaves it as it is")
    return part


def _memory(home: Path, cfg: dict, lock: dict, shared: dict) -> list[dict]:
    holographic = _plugin(home, cfg, "holographic", enabled=board.dig(cfg, "memory.provider") == "holographic")
    model, entry = (lock.get("memory") or {}).get("embedding_model"), shared.get("embedding-model") or {}
    store = board.dig(cfg, "plugins.hermes-memory-store")
    store = store if isinstance(store, dict) else {}
    used = store.get("embedding_model") or entry.get("version")
    embedding = _entry("embedding-model", installed=bool(entry), version=used or None, pinned=model,
                       enabled=str(store.get("embeddings", "off")).lower() in ("on", "true", "yes", "1")
                       if entry else None, update_available=used != model if used and model else None,
                       where=shown_url(str(entry.get("ollama") or store.get("embedding_url") or "")) or None)
    if not holographic["installed"] or not holographic["enabled"]:
        holographic["actions"] = _actions("install.memory")
    if not embedding["installed"]:
        embedding["actions"] = _actions("install.memory")
    return [holographic, embedding]


def _ponytail(home: Path, cfg: dict, pin: dict) -> dict:
    part = _plugin(home, cfg, "ponytail", pinned=pin.get("tag"), note=ponytail.MOVE)  # Hermes cannot move it
    if not part["installed"]:  # [127]: install clones it, see ponytail.py
        part["notes"].append("Polytropos works without it")
        part["actions"] = _actions("ponytail.install")
        return part
    if part["update_available"] and ponytail.recorded(load_state(), home):  # the clone Polytropos made moves
        part["notes"], part["actions"] = [], _actions("ponytail.install")
    mode, _ = doctor.ponytail_mode(sys.platform)
    part["notes"].append(f"Level {mode}: it adds about {doctor.PONYTAIL_TOKENS} tokens to each turn" if mode != "off"
                         else "Level off: it adds nothing to the turns")
    return part


def view(home: Path) -> dict:
    """{"parts": [...], "updates_checked": when updates.check last answered within a day, or null}."""
    lock, cfg, shared, found, records = _lock(), board.config(home), load_state().shared, updates(), _records(home)
    plugins, versions = lock.get("plugins") or {}, program_versions(lock) if lock else {}
    superpowers = plugins.get("superpowers") or {}
    built = [*_own(home, cfg, found, records), _freellmapi(home, lock, shared), _plugin(home, cfg, "polymetis"),
             *_memory(home, cfg, lock, shared), _ponytail(home, cfg, plugins.get("ponytail") or {}),
             _plugin(home, cfg, "superpowers", pinned=superpowers.get("tag"),
                     note=HERMES_UPDATES.format(name="superpowers") if _followed(records.get("superpowers")) else
                     PINNED.format(command=f"hermes plugins install {superpowers.get('repo')} --force --ref "
                                           f"{superpowers.get('commit')}")),
             _plugin(home, cfg, "whatsapp-human-pace")]
    built += [_program(p, versions.get(p.name), home, cfg, shared) for p in (_programs(lock) if lock else [])]
    by_id = {part["id"]: part for part in built}
    for name, data in ((found or {}).get("parts") or {}).items():  # newer upstream releases than the pins
        if name in by_id and isinstance(data, dict) and data.get("newer"):
            by_id[name]["notes"].append(f"{data.get('latest')} is out upstream, and Polytropos pins "
                                        f"{data.get('pinned')}. A Polytropos release moves the pin")
    for part in PARTS:  # a part this machine cannot list still gets its line
        if part not in by_id:
            ok = part != "rtk" or actions._rtk_here(home) is None
            by_id[part] = _entry(part, platform_ok=ok, notes=[] if ok else ["rtk has no release for this machine"])
    return {"parts": [by_id[part] for part in PARTS], "updates_checked": found["checked"] if found else None}


@actions.action("updates.check", "Check for updates", "polytropos")
def check_updates(args: dict, job, fetch: releases.Fetch | None = None) -> dict:
    """The newest Polytropos release, in one request to GitHub, and the newest release of each part whose pin
    scripts/check_updates.py moves. A request that fails leaves its part out. The answer counts for a day."""
    fetch = fetch or (lambda url: releases.http_fetch(url, timeout=10))
    say = job.say if job else (lambda line: None)
    data = {"checked": time.time(), "polytropos": None, "parts": {}, "errors": []}
    try:
        data["polytropos"] = releases.latest_release(releases.OWN_REPO, fetch)
        say(f"Polytropos: the newest release is {data['polytropos']}")
    except Exception as error:  # offline, or GitHub's rate limit: the rest still counts
        data["errors"].append(f"Polytropos: {type(error).__name__}")
    lock = _lock()
    for name in releases.COMPONENTS:
        try:
            pin, latest = releases.pinned(lock, name), releases.latest_version(name, lock, fetch)
        except Exception as error:
            data["errors"].append(f"{name}: {type(error).__name__}")
            continue
        data["parts"][name] = {"pinned": pin, "latest": latest, "newer": releases.newer(latest, pin)}
        say(f"{name}: pinned {pin}, newest {latest}")
    for error in data["errors"]:
        say(f"Not checked: {error}")
    path = paths.cache_dir() / UPDATES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)
    return data
