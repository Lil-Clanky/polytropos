"""`hermes polytropos <command>`: doctor, setup, default, install, adopt, update, rollback, canary, status, uninstall,
purge."""

import argparse
import contextlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from . import board, doctor, filechanges, freellmapi_service, ponytail, programs, purge, recall, vault
from ._shared import canary, guard, paths, tallyfile
from .freellm import DESKTOP_PORT, PORT, REPO_URL, FreeLLM, Pin, PortBusy, _default_get, _is_json, secret
from .services import ServiceManager
from .settings import shown_url
from .state import Busy as StateBusy, lock as lock_state
from .state import (State, config_changes, load_state, record_config_change, release_shared, save_state, set_mode,
                    use_shared)

try:
    from hermes_yaml import safe_load
except ImportError:  # outside Hermes
    from yaml import safe_load

if TYPE_CHECKING:  # the router package is importable only after register() runs
    from polytropos_router.config import RouterConfig

OWN_REPO = "Lil-Clanky/polytropos"
ROUTER_KEY = "plugins.entries.polytropos-router."
# None removes the key: Hermes prefers a configured model.context_length over the router's own window.
ROUTER_DEFAULT = [("model.provider", "polytropos-router"), ("model.default", "auto"), ("model.context_length", None)]
PACK_PLUGINS = ("polytropos-router", "polymetis", "ponytail", "superpowers", "polytropos")
PONYTAIL_QUESTION = "ponytail is not installed. Install it from its pinned commit?"
DASHBOARD_NEXT = "To see the parts, the doctor and each routing decision, run hermes dashboard and open the Polytropos tab."
BUSY = ("Another hermes polytropos command is installing, updating or changing settings on this machine, here or in the "
        "dashboard. Run this one again when it ends.")
PLUGIN_UPDATES = ("Hermes updates the Polytropos plugins themselves. After an install from the plugin catalog, run "
                  "hermes plugins update. After a pack install, run hermes plugins pack install --force with the "
                  "hermes-pack.yaml of the newer release. Then run hermes polytropos update again, so the TUI widget "
                  "matches the new plugin.")
# FreeLLMAPI's README: the Store app is signed and updates itself; the Releases .exe is the same app, unsigned.
# desktop/src/tray-platform.ts: on Windows a click on the tray icon opens the dashboard. freellmapi work package [64] [80]
WINDOWS_FREELLMAPI = (
    "On Windows FreeLLMAPI runs as its own desktop app, and Polytropos uses it as it is. Install it from the "
    "Microsoft Store (https://apps.microsoft.com/detail/9PBN6G8K2B7F): it is signed and updates itself. The .exe on "
    "FreeLLMAPI's GitHub page is unsigned, so Smart App Control blocks it, and without Smart App Control Windows "
    "warns first (More info, then Run anyway); skip the .zip, which does not update itself. Open the app: it serves "
    f"the API on 127.0.0.1:{DESKTOP_PORT}, or the next free port. Its tray icon can hide in the overflow area next to "
    "the clock. Click it to open the dashboard: the Keys page shows the unified API key. Right-click it and choose "
    "Show Compact Panel for Copy Key and Start at login; the Store app needs the Polytropos tab's Start at login "
    "instead.")
DESKTOP_FREELLMAPI = (  # freellmapi work package [72]: macOS and Linux; {port} is the one the app saved
    "FreeLLMAPI's desktop app is installed here, so Polytropos uses it instead of running a second FreeLLMAPI. Keep "
    "it open: it serves the API on 127.0.0.1:{port}.")
# [72] in WSL: the Windows app, which WSL reaches at 127.0.0.1 only through mirrored networking; Polytropos finds no
# config.json of it there, so the router needs its address from setup
APP_FREELLMAPI = (
    f"FreeLLMAPI's desktop app answers on 127.0.0.1:{DESKTOP_PORT}, so Polytropos uses it instead of running a second "
    "FreeLLMAPI. In WSL this is the Windows app, which WSL reaches through mirrored networking. Run hermes polytropos "
    f"setup and give it http://127.0.0.1:{DESKTOP_PORT} as FreeLLMAPI's URL.")
_HERE = Path(__file__).resolve()


def hermes_home() -> Path:
    """The active profile's home inside Hermes; $HERMES_HOME or ~/.hermes outside it."""
    try:
        from hermes_constants import get_hermes_home
    except ImportError:  # outside Hermes
        return paths.hermes_home()
    return Path(get_hermes_home())


@dataclass
class Effects:
    """Every external effect of a command, so tests can replace them."""

    run: Callable = programs.run_command
    ask: Callable[[str], str] = input
    http_get: Callable[[str, dict], tuple[int, bytes]] = _default_get
    download: Callable[[str, Path], None] | None = None
    freellm: FreeLLM | None = None
    yes: bool = False  # --yes: no question waits for a terminal, as when the dashboard runs a command

    def fl(self) -> FreeLLM:
        if self.freellm is None:
            self.freellm = FreeLLM(run=self.run, http_get=self.http_get, services=ServiceManager(run=self.run))
        return self.freellm


def _answer(fx: Effects, prompt: str) -> str:
    """What the user typed; with --yes the default, which an empty answer stands for."""
    if fx.yes:
        print(f"{prompt}(--yes: the default)")
        return ""
    try:
        return fx.ask(prompt).strip()
    except EOFError:
        return ""


def _yes(fx: Effects, question: str, needs: str | None = None) -> bool | None:
    """True on y or yes. None when there is no terminal to ask, which callers may take as no. --yes answers yes,
    except to a question that names in needs the flag it takes instead: a large download, a system program or deleted
    data never follows from --yes alone."""
    if fx.yes:
        print(f"{question} " + ("Yes (--yes)." if needs is None else f"No: --yes does not answer this. Use {needs}."))
        return needs is None
    try:
        return fx.ask(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return None


def _ask_router_default(fx: Effects, needs: str | None = None) -> bool | None:
    return _yes(fx, "Make the Polytropos router the default model (provider polytropos-router, model auto)?", needs)


def _point_to_tab(fx: Effects) -> None:
    if not fx.yes:  # [133]; --yes is how the tab runs a command, and there the tab is open already
        print(DASHBOARD_NEXT)


def _repo_file(name: str) -> Path | None:
    return next((d / name for d in (_HERE.parent, _HERE.parents[2]) if (d / name).is_file()), None)


def _lock() -> dict | None:
    path = _repo_file("versions.lock")
    if path is None:
        print("versions.lock was not found next to the plugin or in a Polytropos checkout.")
        return None
    return programs.load_lock(path)


def _pin(lock: dict) -> Pin:
    return Pin(lock["freellmapi"]["tag"], lock["freellmapi"]["commit"])


def _programs(lock: dict) -> list[programs.Program]:
    return programs.programs(lock, platform=sys.platform, machine=platform.machine())


def _no_rtk() -> str | None:
    return programs.rtk_skipped(sys.platform, platform.machine())


def _read_config(home: Path) -> dict:
    try:
        data = safe_load((home / "config.yaml").read_text())
    except Exception:  # a missing or unreadable file holds no values
        return {}
    return data if isinstance(data, dict) else {}


def _get(config: dict, key: str):
    node = config
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _value(value) -> str:
    """The text that `hermes config set` parses back into value."""
    return value if isinstance(value, str) else json.dumps(value)


def _run(fx: Effects, command: list[str], env: dict | None = None, cwd: Path | None = None) -> bool:
    """Run a command and say whether it worked. A command that cannot start says why."""
    try:
        return fx.run(command, check=False, env=env, cwd=cwd).returncode == 0
    except OSError as err:
        print(f"{command[0]} could not run: {err}")
        return False


# --- doctor ---

def _hermes_version(fx: Effects) -> str | None:
    try:  # no input, so a question from Hermes fails at once instead of waiting unseen
        out = fx.run(["hermes", "--version"], capture_output=True, text=True, timeout=30, check=False,
                     stdin=subprocess.DEVNULL).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"\d+\.\d+\.\d+", out)
    return match.group(0) if match else None


def _expected_plugins(home: Path, lock: dict) -> dict:
    """The lock's plugins, and both own plugins at the commit of the general plugin's install record. Without that
    record (a run from a checkout) their ref is empty and the check reports both as not installed."""
    try:
        own = doctor.install_records(home).get((OWN_REPO, "plugins/polytropos"))
    except (OSError, ValueError):  # the plugin check reports it
        own = None
    revision = str(own[1].get("revision") or "") if own else ""
    return {"plugins": [{"repo": OWN_REPO, "ref": revision, "subdir": f"plugins/{name}"}
                        for name in ("polytropos", "polytropos_router")]
            + [{"repo": entry["repo"], "ref": entry["commit"], "name": name}
               for name, entry in lock.get("plugins", {}).items()]}


def doctor_context(home: Path, lock: dict, fx: Effects, hermes_version: str | None) -> doctor.DoctorContext:
    return doctor.DoctorContext(home, Path.home(), sys.platform, lock, _expected_plugins(home, lock), fx.run,
                                fx.http_get, hermes_version)


def _doctor(args, fx: Effects) -> int:
    lock = _lock()
    if lock is None:
        return 1
    home, as_json = hermes_home(), getattr(args, "json", False)
    results = doctor.run_checks(doctor_context(home, lock, fx, _hermes_version(fx)))
    if not as_json:
        print(doctor.format_report(results))
        _point_to_tab(fx)
    try:  # the dashboard shows the last run
        board.save_doctor(home, [asdict(r) for r in results])
    except OSError as err:
        print(f"The doctor's results were not saved for the dashboard: {err.strerror or type(err).__name__}",
              file=sys.stderr if as_json else sys.stdout)
    if as_json:  # only JSON on stdout, and no question after it
        from . import actions  # here only: every Hermes process that loads the plugin loads this module
        print(json.dumps(actions.report(home, [asdict(r) for r in results]), indent=2))
    if any(r.status == "fail" for r in results):
        return 1
    if as_json or _get(_read_config(home), "model.provider") == "polytropos-router":
        return 0
    if not doctor.api_key():  # without the key the router cannot answer
        print("To use the Polytropos router, store FreeLLMAPI's unified API key with: "
              "hermes config set FREELLMAPI_API_KEY <key>")
        return 0
    answer = _ask_router_default(fx, needs="hermes polytropos default")  # a check changes no model on --yes
    if answer is None:
        print("To make the Polytropos router the default model, run: hermes polytropos default")
    elif answer:
        if not _locked(lambda: _write_config(home, load_state(), ROUTER_DEFAULT, fx)):
            return 1
        print("The Polytropos router is now the default model.")
    return 0


# --- setup ---

def _setup(args, fx: Effects) -> int:
    if not doctor.api_key():  # [133]: the dashboard is FreeLLMAPI's root, also in its desktop app (window.ts)
        where = shown_url(doctor.freellmapi_root(hermes_home()))
        tray =", or click the tray icon of its desktop app" if sys.platform == "win32" else ""
        print(f"This profile has no FREELLMAPI_API_KEY. Open FreeLLMAPI's dashboard at {where}{tray}, copy the unified "
              "API key and store it with this command, then run hermes polytropos setup again:")
        print("  hermes config set FREELLMAPI_API_KEY <key>")
        return 1
    home, state = hermes_home(), load_state()
    try:
        default = doctor._router().DEFAULT_CONFIG
    except ImportError:
        print("The polytropos-router plugin is not installed in this profile, so setup has nothing to set up. Install "
              "Polytropos again, as Install in its README says.")
        return 1
    url = f"http://127.0.0.1:{PORT}"
    if state.shared.get("freellmapi", {}).get("mode") == "external":
        written = doctor.freellmapi_root(home)  # the address setup wrote before, else this machine's port
        if not (doctor.loopback(written) and paths.freellmapi_desktop_configs()):  # a desktop app's saved port wins
            url = written
        url = re.sub(r"/v1$", "", (_answer(fx, f"FreeLLMAPI URL [{shown_url(url)}]: ") or url).rstrip("/"))
    entry = _get(_read_config(home), ROUTER_KEY.rstrip("."))
    changes = _router_settings(entry if isinstance(entry, dict) else {}, default, url)
    if _ask_router_default(fx):
        changes += ROUTER_DEFAULT
    if not _write_config(home, state, changes, fx):
        return 1
    print("The router settings are written.")
    if not any(key.startswith(ROUTER_KEY + "routes.") for key, _ in changes):
        print("The router's routes were set already, so setup left them and the classifier as they are.")
    if not _offer_local_ollama(home, state, fx):
        return 1
    if _get(_read_config(home), "model.provider") != "polytropos-router":
        print("To make the Polytropos router the default model, run: hermes polytropos default")
    _point_to_tab(fx)
    return 0


def _router_settings(entry: dict, default: "RouterConfig", url: str) -> list[tuple[str, object]]:
    """What setup writes: the router's default routes and classifier only where the profile has none, so routes and a
    classifier chosen in Settings stay, and FreeLLMAPI's address. In this order every step leaves a config that
    parses."""
    slot = lambda s: f"{s.upstream}/{s.model}"  # noqa: E731
    changes: list[tuple[str, object]] = []
    if entry.get("routes") is None:  # the router reads a null as a missing key; the default route goes first
        changes += [(ROUTER_KEY + f"routes.{tier}", [slot(s) for s in slots])
                    for tier, slots in sorted(default.routes.items(), key=lambda t: t[0] != default.default_route)]
    # Without upstreams the router uses its default classifier, and once setup writes one, a missing classifier means
    # none, so setup writes the one the router used. A classifier that is set, or switched off, stays.
    if "classifier" not in entry and entry.get("upstreams") is None and default.classifier:
        changes.append((ROUTER_KEY + "classifier", slot(default.classifier)))
    upstreams = entry.get("upstreams")
    if isinstance(upstreams, dict) and isinstance(upstreams.get("freellmapi"), dict):  # its other keys stay too
        changes.append((ROUTER_KEY + "upstreams.freellmapi.base_url", f"{url}/v1"))
    else:
        changes.append((ROUTER_KEY + "upstreams.freellmapi", {"base_url": f"{url}/v1",
                                                              "api_key_env": "FREELLMAPI_API_KEY"}))
    return changes


def _default(args, fx: Effects) -> int:
    """Make the router this profile's default model. Only the model keys change, and uninstall puts them back."""
    home = hermes_home()
    if _get(_read_config(home), "model.provider") == "polytropos-router":
        print("The Polytropos router is the default model already.")
        return 0
    if board._plugin_folder(home, "polytropos-router") is None:
        print("The polytropos-router plugin is not installed in this profile. Install Polytropos again, as Install in "
              "its README says, then run hermes polytropos default again.")
        return 1
    if not doctor.api_key():  # without the key the router cannot answer
        print("This profile has no FREELLMAPI_API_KEY, so the router could not answer. Store FreeLLMAPI's unified API "
              "key with hermes config set FREELLMAPI_API_KEY <key>, then run hermes polytropos default again.")
        return 1
    if not _write_config(home, load_state(), ROUTER_DEFAULT, fx, again="hermes polytropos default"):
        return 1
    print("The Polytropos router is now the default model.")
    return 0


def _write_config(home: Path, state: State, changes: list[tuple[str, object]], fx: Effects,
                  again: str = "hermes polytropos setup") -> bool:
    """Set each key through `hermes config set`, or remove it for None, and record its old value for uninstall.
    Stops at a failed key."""
    current, profile = _read_config(home), str(home)
    for key, new in changes:
        old = _get(current, key)
        if old == new:
            continue
        command = ["hermes", "config", "unset", key] if new is None else ["hermes", "config", "set", key, _value(new)]
        if not _run(fx, command):
            print(f"{'Removing' if new is None else 'Setting'} {key} failed. Run this command yourself, then run "
                  f"{again} again:")
            print(f"  {shlex.join(command)}")
            return False
        if key == "model.provider":  # Hermes drops the old provider's route keys; recorded first, restored last
            for route_key in ("model.base_url", "model.api_mode"):
                if _get(current, route_key) is not None:
                    record_config_change(state, profile, route_key, _get(current, route_key), None)
        # what Hermes wrote, which uninstall compares with: `hermes config set` turns "on" into true and "500" into 500
        written = _get(_read_config(home), key)
        record_config_change(state, profile, key, old, written if written != old else new)
        save_state(state)
    return True


# --- install and adopt ---

def _app_answers(fx: Effects) -> bool:
    """Whether FreeLLMAPI answers at the desktop app's port (freellmapi work package [72])."""
    status, body = fx.http_get(f"http://127.0.0.1:{DESKTOP_PORT}/v1/models", {})
    return status in (200, 401) and _is_json(body)


def _own_freellmapi(state: State, profile: str, tag: str) -> None:
    use_shared(state, "freellmapi", profile, version=tag, installed_by_us=True)
    state.shared["freellmapi"]["installed_by_us"] = True  # an earlier external record must not hide it from uninstall
    set_mode(state, "freellmapi", "managed")


def _added_by(command: list[str], home: Path) -> Path | str | None:
    """What an integration command adds or changes: a folder or file, or the config key of an MCP server."""
    if command[:3] == ["hermes", "skills", "install"]:  # official/<category>/<name> goes to skills/<category>/<name>
        return home / "skills" / Path(*command[3].split("/")[1:])
    if command[:3] == ["hermes", "mcp", "add"]:
        return f"mcp_servers.{command[3]}"
    if command[1:] == ["init", "--agent", "hermes"]:  # rtk's Hermes plugin (rtk's src/hooks/constants.rs)
        return home / "plugins" / "rtk-rewrite"
    if command[:2] == ["graphify", "install"]:  # programs.install copies graphify's skill into the profile
        return home / "skills" / "graphify"
    if command[-1:] == ["setup-opencode"]:  # FreeLLMAPI's CLI merges its provider into OpenCode's config (tools.ts)
        config_home = os.environ.get("XDG_CONFIG_HOME", "").strip() or Path.home() / ".config"
        return Path(config_home) / "opencode" / "opencode.json"
    return None


def _outdated(command: list[str], target: Path | str, version: str) -> bool:
    """A profile's copy of graphify's skill from another graphify version. After one profile's update the program is
    current, so the other profiles refresh their copies through this."""
    if command[:2] != ["graphify", "install"] or isinstance(target, str):
        return False
    try:
        return (target / ".graphify_version").read_text(encoding="utf-8").strip() != version
    except OSError:  # no stamp: not a copy that graphify wrote
        return False


def _snapshot(target: Path | str, home: Path):
    """A config value, a file's modification time or whether a folder exists, to compare around an install."""
    if isinstance(target, str):
        return _get(_read_config(home), target)
    return target.stat().st_mtime_ns if target.is_file() else target.exists()


def _record_integrations(state: State, profile: str, changed: list[tuple[list[str], Path | str, object]]) -> None:
    for command, target, old in changed:
        if isinstance(target, str):  # an MCP server entry, undone with the other config changes
            if old is None:  # an entry that was there before stays the user's, and its value (keys too) unrecorded
                record_config_change(state, profile, target, None, _snapshot(target, Path(profile)))
            continue
        items = state.profiles.setdefault(profile, {}).setdefault("integrations", [])
        if {"ran": command, "added": str(target)} not in items:
            items.append({"ran": command, "added": str(target)})
    save_state(state)


def _install_program(p: programs.Program, state: State, profile: str, fx: Effects, *,
                     add_integrations: bool = True) -> bool:
    home = Path(profile)
    # Only what this install changes is recorded, so uninstall leaves the user's own setup alone.
    touched = [(command, target, _snapshot(target, home)) for command in p.install_cmds
               if (target := _added_by(command, home)) is not None]
    existing = [c for c, t, old in touched if isinstance(t, str) and old is not None]  # Hermes would ask to overwrite
    # The program serves the whole machine and its integrations belong to each profile, so a profile that lacks one
    # gets it.
    lacking = [c for c, t, old in touched
               if (old is None or old is False) and (isinstance(t, str) or t.is_relative_to(home))]
    outdated = [c for c, t, old in touched if old is True and _outdated(c, t, p.version)]
    # Update never adds an integration the profile lacks, so one the user removed stays removed.
    skipped = existing + ([] if add_integrations else [c for c, t, old in touched if old is None or old is False])
    refresh = [c for c in p.install_cmds if c in outdated or (add_integrations and c in lacking)]
    step = "installed"
    try:
        before = programs.installed_version(p, fx.run)
        if programs.needs_install(p, fx.run):
            programs.install(replace(p, install_cmds=[c for c in p.install_cmds if c not in skipped]), fx.run,
                             download=fx.download, hermes_home=home)
            print(f"{p.name} {p.version} is installed.")
        elif refresh:
            step = "set up for this profile"
            programs.install(replace(p, asset_url="", install_cmds=refresh), fx.run, hermes_home=home)
            print(f"{p.name} is set up for this profile.")
    except (subprocess.CalledProcessError, OSError, ValueError) as err:
        print(f"{p.name} was not {step}: {err}")
        return False
    finally:  # also after a failed step, for what the earlier steps changed
        _record_integrations(state, profile, [(c, t, old) for c, t, old in touched if _snapshot(t, home) != old])
    use_shared(state, p.name, profile, version=p.version, installed_by_us=before is None)
    save_state(state)
    return True


def _ponytail(home: Path, lock: dict, state: State, fx: Effects, *, asked: bool) -> bool:
    """Install a missing ponytail at its pin, after a yes unless asked already, as the clone that ponytail.py describes.
    The clone Polytropos recorded moves to a new pin; any other ponytail stays as it is, whoever installed it. False
    when a clone or a move failed."""
    pin = lock["plugins"]["ponytail"]
    if ponytail.folder(home).is_dir():
        if ponytail.recorded(state, home):
            return _move_ponytail(home, pin, state, fx)
        try:
            record = doctor.install_records(home).get(doctor._repo_subdir(pin["repo"]))
        except (OSError, ValueError):  # the doctor reports unreadable records
            record = None
        revision = str(record[1].get("revision") or "").lower() if record else ""
        if revision and revision != pin["commit"]:
            print(f"ponytail is at {revision[:7]}, and Polytropos pins {pin['commit'][:7]}. {ponytail.MOVE}.")
        return True
    if not asked and not _yes(fx, PONYTAIL_QUESTION):
        return True
    try:
        ponytail.install(home, pin, fx.run)
    except (subprocess.CalledProcessError, OSError, ponytail.CloneError) as err:
        print(f"ponytail was not installed: {err}")
        return False
    ponytail.record(state, home, pin)
    save_state(state)
    if not _run(fx, ["hermes", "plugins", "enable", "ponytail"]):
        print("ponytail is in this profile but not enabled. Enable it with: hermes plugins enable ponytail")
    print(f"ponytail is installed at {pin['commit'][:7]}. Restart the gateway with hermes gateway restart to load it.")
    return True


def _move_ponytail(home: Path, pin: dict, state: State, fx: Effects) -> bool:
    at = ponytail.head(ponytail.folder(home))
    if at == pin["commit"].lower():
        return True
    try:
        ponytail.move(home, pin, fx.run)
    except (subprocess.CalledProcessError, OSError, ponytail.CloneError) as err:
        print(f"ponytail was not moved to {pin['commit'][:7]}: {err}")
        return False
    ponytail.record(state, home, pin)
    save_state(state)
    print(f"ponytail moved from {at[:7] if at else 'an unknown commit'} to {pin['commit'][:7]}. Restart the gateway "
          "with hermes gateway restart to load it.")
    return True


def _install(args, fx: Effects) -> int:
    lock = _lock()
    if lock is None:
        return 1
    home, state = hermes_home(), load_state()
    profile, progs, only, no_rtk = str(home), _programs(lock), set(args.only or ()), _no_rtk()
    known = ["freellmapi", "ponytail"] + ["rtk"] * bool(no_rtk) + [p.name for p in progs] + ["memory"]
    if only - set(known):
        print(f"Unknown name: {', '.join(sorted(only - set(known)))}. Known names: {', '.join(known)}.")
        return 1
    failed = 0
    if no_rtk and (not only or "rtk" in only):  # [43]: said once, and no failure
        print(no_rtk)
    if (not only or "freellmapi" in only) and sys.platform == "win32":  # nothing to build or run as a service
        use_shared(state, "freellmapi", profile, version="", installed_by_us=False)
        set_mode(state, "freellmapi", "external")
        save_state(state)
        print(WINDOWS_FREELLMAPI)
    elif not only or "freellmapi" in only:
        fl, pin = fx.fl(), _pin(lock)
        found = fl.detect()
        # freellmapi work package [72]: FreeLLMAPI's desktop app, also while it is closed, and no service of ours
        desktop = bool(paths.freellmapi_desktop_configs()) and not fl.current_tag()
        if found.listening and not found.is_freellmapi and not desktop:  # the app moves to a free port by itself
            print(f"Port {PORT} is used by a program that is not FreeLLMAPI, so FreeLLMAPI cannot run there. "
                  f"Stop that program or free port {PORT}, then run hermes polytropos install again.")
            return 1
        app = not (found.listening or desktop) and _app_answers(fx) and not fl.current_tag()  # [72] WSL
        if found.managed:
            use_shared(state, "freellmapi", profile, version=fl.current_tag() or pin.tag, installed_by_us=True)
            if found.is_freellmapi:  # it answers: it applied the declarative config, also when install's wait ran out
                fl.settle_config()
            print("FreeLLMAPI already runs as the Polytropos service.")
        elif found.is_freellmapi or desktop or app:
            use_shared(state, "freellmapi", profile, version="", installed_by_us=False)
            set_mode(state, "freellmapi", "external")
            print(DESKTOP_FREELLMAPI.format(port=paths.freellmapi_port()) if desktop else APP_FREELLMAPI if app else
                  f"A FreeLLMAPI already answers on port {PORT}, so Polytropos uses it as it is. To let Polytropos "
                  "run it as a service, stop it and run: hermes polytropos adopt --from <its checkout>")
        elif (fl.root / "current").exists() and (tag := fl.current_tag()):  # a release of ours that does not run
            _own_freellmapi(state, profile, tag)
            if not _start_release(fl, tag):
                failed += 1
            if tag != pin.tag:
                print(f"Polytropos pins FreeLLMAPI {pin.tag}. To move FreeLLMAPI there after a backup of its data, "
                      "run: hermes polytropos update freellmapi")
        else:
            try:
                fl.install(pin)
                print(f"FreeLLMAPI {pin.tag} runs as a service on 127.0.0.1:{PORT}.")
                if note := freellmapi_service.account_text():  # freellmapi work package [79]
                    print(note)
            except Exception as err:  # build, node, port or service errors stop this step only
                print(f"FreeLLMAPI was not installed: {err}")
                failed += 1
            if fl.services.path().exists():  # also after a late failure, so the service is not taken for external
                _own_freellmapi(state, profile, pin.tag)
        save_state(state)
    if (not only or "ponytail" in only) and not _ponytail(home, lock, state, fx, asked="ponytail" in only):
        failed += 1
    for p in progs:  # an optional program is a download or a system program: named, never --yes alone
        chosen = p.name in only if only else not p.optional or args.all_optional or _yes(
            fx, f"Install {p.name}?", needs=f"--only {p.name} or --all-optional")
        if chosen and p.name == "ollama" and not p.asset_url:  # [135]: the user runs Ollama's own installer
            _ollama_next(p, fx)
        elif chosen and not _install_program(p, state, profile, fx):
            failed += 1
        elif chosen and p.name == "ollama":
            _ollama_next(p, fx)  # [37] macOS: how to keep it running and give it to the router
    # memory only when named or answered: never with --all-optional, it changes how the agent remembers, and it pulls
    # an embedding model
    if ("memory" in only if only else _yes(fx, "Set up memory (Holographic, local embeddings, a notes folder)?",
                                           needs="--only memory")) \
            and not _install_memory(args, home, state, fx, lock):
        failed += 1
    # --- p2-desktop: the TUI widget [180], with every full install; uninstall removes it through the file changes
    if not only:
        from . import desktop_view
        try:
            print(desktop_view.install_widget(state, profile, home))
            save_state(state)
        except (OSError, ValueError) as err:
            print(f"The TUI widget was not installed: {err}")
            failed += 1
    # --- end p2-desktop
    if failed:
        print("Some parts were not installed. Fix the errors above and run hermes polytropos install again.")
        return 1
    print("Install finished." + (" Next, run hermes polytropos setup." if not only or "freellmapi" in only else ""))
    _point_to_tab(fx)
    return 0


def _start_release(fl: FreeLLM, tag: str) -> bool:
    """Start the release that Polytropos built before, as hermes polytropos service start does. Install never builds
    over it: only update moves its data to a new release, after a backup that rollback can restore."""
    try:
        fl.ensure_config()  # the service boots only with its declarative config
        fl.services.start()
        if fl._wait_ready():
            print(f"FreeLLMAPI {tag} runs as a service on 127.0.0.1:{PORT}.")
            return True
        print(f"FreeLLMAPI {tag} did not answer on port {PORT} within {fl.ready_timeout:.0f} s.")
    except Exception as err:  # launchctl or systemctl refused
        print(f"FreeLLMAPI {tag} did not start: {err}")
    print(f"Start it by hand with: {fl.services.manual_start_hint()}")
    return False


def _ollama_next(p: programs.Program, fx: Effects) -> None:
    """Ollama's next step. On Linux and Windows its install script has no checksum to pin and asks for sudo, so the
    user runs it, and that is no failure of install [135]. On macOS, where Polytropos installs it, how to keep it
    running [37]. Once Ollama is there, the next step is a local model in the routes."""
    found = programs.installed_version(p, fx.run)
    if found is None:
        if not p.asset_url:  # on macOS, where Polytropos installs it, the install said what went wrong
            print("Polytropos installs Ollama on macOS only. Install it "
                  + (f"in PowerShell with: {programs.WINDOWS_OLLAMA}" if sys.platform == "win32"
                     else f"with: {programs.LINUX_OLLAMA}"))
        return
    if p.asset_url and _ollama_here() is None:  # macOS
        print("Ollama does not answer yet. Open the Ollama app, or for the Ollama that Polytropos installed click "
              "Start Ollama and keep it running under Models in the Polytropos tab, which also starts it at every "
              "login.")
    # p2-local-models [124]: the Models view adds Ollama and downloads a model in a click
    print(f"Ollama {found} is installed. To give the router a local model, open Models in the Polytropos tab and "
          "click Use local Ollama models; it offers a small model to download when Ollama has none. By hand: pull "
          "one, such as ollama pull llama3.2:3b, and add Ollama as an upstream with that model in the routes, as the "
          "example under Router in Polytropos's reference shows (docs/reference.md#router).")


MEMORY_STORE = "plugins.hermes-memory-store."
EMBEDDINGS_ON = MEMORY_STORE + "embeddings"
EMBEDDING_KEYS = {MEMORY_STORE + key for key in ("embedding_url", "embedding_model", "embedding_key_env")}
NO_KEY_VAR ="POLYTROPOS_NO_EMBEDDING_KEY"  # left unset: Holographic then sends no key to the local Ollama
NOT_A_PROVIDER = (None, "", "builtin", "default", "none")


def _ollama(root: str, path: str, body: dict | None = None, *, method: str = "GET", timeout: float = 5.0):
    """Ask the local Ollama API: the JSON reply, or None when it does not answer."""
    import urllib.request
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{root}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as reply:
            return json.loads(reply.read() or b"{}")
    except (OSError, ValueError):
        return None


def _ollama_has(root: str, model: str) -> bool:
    names = {str(m.get("name") or m.get("model")) for m in (_ollama(root, "/api/tags") or {}).get("models") or []}
    return model in names or (model.endswith(":latest") and model.removesuffix(":latest") in names)


def _router_strips_memories(home: Path) -> bool:
    router = board._plugin_folder(home, "polytropos-router")
    version = board.plugin_version(router) if router else None
    return bool(version) and doctor._version_tuple(version) >= (0, 4, 0)


OLLAMA_HERE = "http://127.0.0.1:11434"  # Ollama's own default address


def _ollama_here() -> str | None:
    """The version of the Ollama that answers at its default address on this machine, else None."""
    reply = _ollama(OLLAMA_HERE, "/api/version", timeout=2.0)
    return str(reply.get("version") or "?") if isinstance(reply, dict) else None


def _offer_local_ollama(home: Path, state: State, fx: Effects) -> bool:
    """[124]: give the router the Ollama that runs here, as Use local Ollama models in the tab does. False only when a
    write failed. lm.save_router would take the state lock that the CLI holds already, so _write_config writes."""
    from . import localmodels as lm  # here only, like desktop_view
    cfg = board.router_config(home)
    if board._ollama_upstreams(cfg) or (version := _ollama_here()) is None:
        return True
    if not _yes(fx, f"Ollama {version} runs on this machine. Add it to the router, with its best downloaded model "
                    "first on the simple route?",
                needs="the button Use local Ollama models under Models in the Polytropos tab"):
        if not fx.yes:
            print("To add it later, open Models in the Polytropos tab and click Use local Ollama models.")
        return True
    _, rows = lm.ollama("ollama", OLLAMA_HERE, lm.WINDOW, get=board.http_get, post=board.http_post,
                        total=lm.ram()["total"], places={}, matrix=lm.cached_matrix(),
                        results=canary.load_local_results())
    pick = lm.best(rows)
    entry = {"base_url": f"{OLLAMA_HERE}/v1", "local": True, "runtime": "ollama", "context_window": lm.WINDOW}
    try:
        section = lm.plan(_get(_read_config(home), ROUTER_KEY.rstrip(".")), name="ollama", entry=entry,
                          slot=pick["slot"] if pick else None, freellmapi=board.freellmapi_url(cfg))
        lm.check(section)
    except lm.Refused as refused:
        print(f"Ollama was not added to the router: {refused}")
        return True
    changes = [(ROUTER_KEY + "upstreams.ollama", section["upstreams"]["ollama"])]  # the upstream before its route
    if pick:
        changes.append((ROUTER_KEY + "routes.simple", section["routes"]["simple"]))
    if not _write_config(home, state, changes, fx):
        return False
    print(f"The router uses Ollama at {OLLAMA_HERE}" + (f", with {pick['slot']} first on the simple route." if pick else
          f". It has no chat model yet: run ollama pull {lm.SMALL}, then add it to a route under Models in the tab."))
    return True


def _install_memory(args, home: Path, state: State, fx: Effects, lock: dict) -> bool:
    """The memory part: Holographic as the profile's memory provider, its embeddings from the local Ollama, and with
    --vault a folder of notes that the agent can search. Never part of --all-optional: it changes how the agent
    remembers."""
    profile = str(home)
    if not _router_strips_memories(home):
        print("The memory part needs the Polytropos router 0.4.0 or later in this profile: it keeps stored memories "
              "away from cloud models. Install the pack's newest version first, then run this again.")
        return False
    provider = _get(_read_config(home), "memory.provider")
    if provider not in NOT_A_PROVIDER and provider != "holographic":
        print(f"This profile uses the memory provider {provider}, and a profile has one. Polytropos sets up "
              "Holographic only where none is set. To switch, run hermes config set memory.provider holographic, "
              "then run this again.")
        return False
    plugin = home / "plugins" / "holographic"
    if not (plugin / "plugin.yaml").is_file():  # from the plugin catalog of the Hermes that runs, at its pin
        # --enable: Hermes prepares a memory provider's Python packages (numpy, for search by meaning) only for an
        # install it makes the provider; --yes-deps answers that question where no terminal can (--yes, the tab)
        command = ["hermes", "plugins", "install", "holographic", "--enable"] + (["--yes-deps"] if fx.yes else [])
        if not _run(fx, command):
            print("Holographic was not installed. Run this yourself and try again: hermes plugins install holographic")
            return False
        _record_integrations(state, profile, [(command, plugin, False)])
    changes: list[tuple[str, object]] = [("memory.provider", "holographic"), (MEMORY_STORE + "prefetch_max_tokens", 500)]
    cfg = board.router_config(home)
    ollama = next((up for up in (cfg.upstreams.values() if cfg else []) if up.local and up.runtime == "ollama"), None)
    model = (lock.get("memory") or {}).get("embedding_model")
    root = guard.ollama_root(ollama.base_url) if ollama else (OLLAMA_HERE if _ollama_here() else None)
    if root is None or not model:
        print("No Ollama answers on this machine, so Holographic finds facts by their words only. Start Ollama, or "
              "add it under Models in the Polytropos tab, then run hermes polytropos install --only memory again.")
    else:
        had = _ollama_has(root, model)
        if not had:
            print(f"Pulling the embedding model {model} into Ollama at {root} (about 274 MB)…")
            if _ollama(root, "/api/pull", {"model": model, "stream": False}, method="POST", timeout=1800) is None \
                    or not _ollama_has(root, model):
                print(f"Ollama did not pull {model}, so Holographic finds facts by their words only. Pull it with "
                      f"ollama pull {model} and run this again.")
                model = None
        if model:
            use_shared(state, "embedding-model", profile, version=model, installed_by_us=not had)
            state.shared["embedding-model"]["ollama"] = root  # uninstall puts the router's settings back first
            # Holographic's defaults are OpenAI's address and OPENAI_API_KEY. The empty key variable comes first and
            # embeddings last, so no step, here or undone newest first, pairs a key with an address it was not for
            changes += [(MEMORY_STORE + "embedding_key_env", NO_KEY_VAR), (MEMORY_STORE + "embedding_url", f"{root}/v1"),
                        (MEMORY_STORE + "embedding_model", model), (MEMORY_STORE + "embeddings", True)]
    if not _write_config(home, state, changes, fx, again="hermes polytropos install --only memory"):
        return False
    folder = args.vault or _answer(fx, "A folder of Markdown notes the agent may search, such as an Obsidian vault "
                                       "(Enter for none): ")
    if folder and folder.lower() not in ("n", "no") and not _install_vault(Path(folder), home, state, fx):
        return False
    save_state(state)
    print("Memory is set up: Holographic keeps facts in this profile, and stored memories stay out of requests to "
          "cloud models. Restart the gateway with hermes gateway restart.")
    return True


def _install_vault(folder: Path, home: Path, state: State, fx: Effects,
                   again: str = "hermes polytropos install --only memory") -> bool:
    """Index a folder of Markdown notes with qmd, in this profile's own qmd index, for the notes tools."""
    folder = folder.expanduser().resolve()
    if not folder.is_dir():
        print(f"{folder} is not a folder, so no vault was set up.")
        return False
    if shutil.which("qmd") is None:
        print("The vault needs qmd. Install it with hermes polytropos install --only qmd, then run this again.")
        return False
    index = vault.index_name(home)
    add = ["qmd", "--index", index, "collection", "add", str(folder), "--name", vault.COLLECTION, "--mask", "**/*.md"]
    shown = fx.run(["qmd", "--index", index, "collection", "show", vault.COLLECTION], capture_output=True, text=True,
                   check=False, env=programs.child_env())
    there = re.search(r"(?m)^\s*Path:\s*(.+?)\s*$", shown.stdout or "") if shown.returncode == 0 else None
    if there and Path(there.group(1)) != folder:  # another folder from an earlier set-up: qmd would keep indexing it
        remove = ["qmd", "--index", index, "collection", "remove", vault.COLLECTION]
        if not _run(fx, remove, programs.child_env()):
            print("qmd did not let go of the earlier notes folder. Run this yourself and try again: "
                  + shlex.join(remove))
            return False
        there = None
    if not there and not _run(fx, add, programs.child_env()):
        print("qmd did not add the vault. Run this yourself and try again: " + shlex.join(add))
        return False
    if not _run(fx, ["qmd", "--index", index, "update"], programs.child_env()):
        print(f"qmd did not index the vault. Run qmd --index {index} update yourself.")
    items = state.profiles.setdefault(str(home), {}).setdefault("integrations", [])
    if not any(item["ran"][:1] == ["qmd"] for item in items):
        items.append({"ran": add, "added": f"qmd:{index}:{vault.COLLECTION}"})
    return _write_config(home, state, [("plugins.entries.polytropos.settings.vault", str(folder)),
                                       ("plugins.entries.polytropos.settings.vault_index", index)], fx, again=again)


def _vault(args, fx: Effects) -> int:
    """Point this profile's notes tools at a folder. Unlike install --only memory nothing else changes: not
    Holographic, its recall budget or the embedding model."""
    home = hermes_home()
    if not _router_strips_memories(home):
        print("The notes folder needs the Polytropos router 0.4.0 or later in this profile: it keeps notes away from "
              "cloud models. Install the pack's newest version first, then run this again.")
        return 1
    state, again = load_state(), "hermes polytropos vault " + shlex.quote(args.folder)
    if not _install_vault(Path(args.folder), home, state, fx, again=again):
        return 1
    save_state(state)
    print("The agent searches these notes after a gateway restart: hermes gateway restart.")
    return 0


def _remove_embedding_model(entry: dict, fx: Effects, remove: bool = False) -> None:
    """Delete the embedding model the memory part pulled, after a yes or --remove-embedding-model: another program may
    use it too."""
    model, root = entry.get("version"), entry.get("ollama")
    if not model or not root:
        return
    if not (remove or _yes(fx, f"Delete the embedding model {model} from Ollama?", needs="--remove-embedding-model")):
        print(f"The embedding model {model} stays in Ollama. Remove it with ollama rm {model}.")
        return
    if _ollama(root, "/api/delete", {"model": model}, method="DELETE", timeout=30) is None:
        print(f"Ollama did not delete {model}. Remove it with ollama rm {model}.")


def _adopt(args, fx: Effects) -> int:
    lock = _lock()
    if lock is None:
        return 1
    if sys.platform == "win32":
        print("On Windows Polytropos does not run FreeLLMAPI as a service, so it adopts no checkout. Open "
              "FreeLLMAPI's desktop app instead; hermes polytropos install says where to get it.")
        return 1
    pin = _pin(lock)
    try:
        fx.fl().adopt(args.from_path.expanduser(), pin)
    except Exception as err:  # port, data, node, build or service errors
        print(f"FreeLLMAPI was not adopted: {err}")
        if isinstance(err, PortBusy):  # adopt never stops or disables anything itself
            if sys.platform == "darwin":
                print("If launchd runs the old FreeLLMAPI, find its label with: launchctl list | grep -i freellm")
                print("Then stop it and keep it from starting again:")
                print("  launchctl bootout gui/$(id -u)/<label>")
                print("  launchctl disable gui/$(id -u)/<label>")
            else:
                print("If systemd runs the old FreeLLMAPI, stop it and keep it from starting again with: "
                      "systemctl --user disable --now <unit>")
            print("If a terminal or a dashboard runs it, stop it there. Then run hermes polytropos adopt again.")
        return 1
    state = load_state()
    _own_freellmapi(state, str(hermes_home()), pin.tag)
    save_state(state)
    print(f"FreeLLMAPI {pin.tag} now runs as the Polytropos service with the data from {args.from_path}.")
    return 0


# --- update and rollback ---

def _update_programs(lock: dict, state: State, profile: str, fx: Effects) -> int:
    """The programs that Polytropos installed, the optional ones only for a profile that installed them, at the new
    pins. A program that was there before, or that Polytropos has no record of, stays as its owner keeps it."""
    if no_rtk := _no_rtk():  # [43]
        print(no_rtk)
    chosen = []
    for p in _programs(lock):
        entry = state.shared.get(p.name, {})
        if p.optional and profile not in entry.get("profiles", []):
            continue
        if entry.get("installed_by_us") is False:
            print(f"{p.name} was installed outside Polytropos, so update leaves it as it is.")
            continue
        if entry.get("installed_by_us") is not True:
            print(f"Polytropos has no record of installing {p.name}, so update leaves it as it is. "
                  f"hermes polytropos install --only {p.name} installs it at its pin.")
            continue
        chosen.append(p)
    return sum(not _install_program(p, state, profile, fx, add_integrations=False) for p in chosen)


def _canary_check(fx: Effects) -> Callable[[], bool]:
    """The update's extra health check, run once the new release answers on /v1/models: stack-canary's tool checks
    on the first cloud model it can reach. Only a fail result rolls the update back. A check that cannot run says
    why and lets the update stand."""
    def check() -> bool:
        try:
            cfg, _ = doctor._router().load_config(hermes_home())
        except ImportError:  # the router plugin is not installed, or its code does not import
            print("The tool-call check was skipped: the router plugin could not be loaded.")
            return True
        slot = next((s for slots in cfg.routes.values() for s in slots
                     if not cfg.upstreams[s.upstream].local and doctor.loopback(cfg.upstreams[s.upstream].base_url)),
                    None)
        if not slot:
            print("The tool-call check was skipped: the router has no cloud model on this machine to test.")
            return True
        verdict = run_canary(cfg, run=fx.run, models=[slot.model]).get(f"{slot.upstream}/{slot.model}")
        if verdict is None:  # run_canary said why
            print("The tool-call check was skipped, so the update stands.")
        return verdict != "fail"
    return check


def _update_freellmapi(lock: dict, state: State, profile: str, fx: Effects) -> int:
    pin = _pin(lock)
    mode = state.shared.get("freellmapi", {}).get("mode")
    if mode != "managed":
        print(f"FreeLLMAPI does not run as the Polytropos service. Polytropos pins {pin.tag}; update it yourself."
              if mode == "external" else "FreeLLMAPI is not installed. Run hermes polytropos install first.")
        return 0
    result = fx.fl().update(pin, check=_canary_check(fx))
    print(f"FreeLLMAPI: {result.message}")
    if result.ok:
        use_shared(state, "freellmapi", profile, version=pin.tag, installed_by_us=True)
        save_state(state)
    return 0 if result.ok else 1


def _update_widget(state: State, profile: str, home: Path) -> bool:
    """[180]: the TUI widget as the installed plugin has it. A profile from 0.3.x has neither the file nor its record and
    gets it; one the user deleted after an install has a record and stays deleted, as removed integrations do."""
    from . import desktop_view
    widget = desktop_view.widget_file(home)
    recorded = any(c.get("path") == str(widget.absolute())
                   for c in state.profiles.get(profile, {}).get("file_changes", []))
    if recorded and not widget.is_file():
        return True
    try:
        print(desktop_view.install_widget(state, profile, home))
        save_state(state)
    except (OSError, ValueError) as err:
        print(f"The TUI widget was not updated: {err}")
        return False
    return True


def _update(args, fx: Effects) -> int:
    """Moves the programs and FreeLLMAPI to the pins in the installed plugin's versions.lock, and checks ponytail as
    install does. It never updates the Polytropos plugins themselves: Hermes does that, so every new plugin commit is
    one that Hermes installs."""
    if (lock := _lock()) is None:
        return 1
    home, state, everything = hermes_home(), load_state(), args.component == "all"
    profile = str(home)
    managed = state.shared.get("freellmapi", {}).get("mode") == "managed"
    old = fx.fl().current_tag() if managed and args.component != "programs" else ""
    new = _pin(lock).tag
    if old == new and args.component == "freellmapi":
        print(f"FreeLLMAPI is already on {new}.")
        return 0
    question = {"all": "Update ponytail, the programs and FreeLLMAPI to the versions Polytropos pins?",
                "programs": "Update the programs to the versions Polytropos pins?",
                "freellmapi": f"Update FreeLLMAPI to {new}?"}[args.component]
    if old and old != new:  # FreeLLMAPI keeps no changelog file, so GitHub's comparison stands in for it
        print(f"FreeLLMAPI {old} is installed, and Polytropos pins FreeLLMAPI {new}.")
        print(f"What changed in FreeLLMAPI: {REPO_URL.removesuffix('.git')}/compare/{old}...{new}")
        if args.component == "freellmapi":
            question = f"Update FreeLLMAPI from {old} to {new}?"
    if not _yes(fx, question):
        print("Nothing changed.")
        return 0
    failed = 0
    if everything and not _ponytail(home, lock, state, fx, asked=False):
        failed += 1
    if args.component in ("programs", "all"):
        failed += _update_programs(lock, state, profile, fx)
    if args.component in ("freellmapi", "all"):
        failed += _update_freellmapi(lock, state, profile, fx)
    if everything and not _update_widget(state, profile, home):
        failed += 1
    if everything:
        print(PLUGIN_UPDATES)
    return 1 if failed else 0


def _rollback(args, fx: Effects) -> int:
    if not (args.discard_changes or _yes(fx, "Restore FreeLLMAPI from the backup of its last update? The database and "
                                             "keys go back to that backup, so changes made since the update are lost.",
                                         needs="--discard-changes")):
        print("Nothing changed.")
        return 0
    result = fx.fl().rollback()
    print(result.message)
    return 0 if result.ok else 1


# --- uninstall ---

def _remove_program(p: programs.Program, fx: Effects) -> None:
    local = Path.home() / ".local"
    first = p.install_cmds[0] if p.install_cmds else []
    if p.asset_url:  # rtk and the macOS Ollama were unpacked into ~/.local
        (local / "bin" / Path(p.version_cmd[0]).name).unlink(missing_ok=True)  # rtk.exe on Windows
        with contextlib.suppress(OSError):  # the rtk.exe.old that an update set aside on Windows, unless it still runs
            (local / "bin" / f"{Path(p.version_cmd[0]).name}.old").unlink(missing_ok=True)
        shutil.rmtree(local / "lib" / "polytropos" / p.name, ignore_errors=True)
    elif first[:3] == ["uv", "tool", "install"]:
        spec = first[3]
        name = (spec.rsplit("@", 1)[0].rsplit("/", 1)[-1].removesuffix(".git") if spec.startswith("git+")
                else spec.split("==")[0])
        fx.run(["uv", "tool", "uninstall", name], check=True, env=programs.child_env())
    elif first[:3] == ["npm", "install", "-g"]:
        fx.run(["npm", "uninstall", "-g", first[3].rsplit("@", 1)[0]], check=True, env=programs.child_env())
    else:
        print(f"Polytropos cannot remove {p.name} on this system. Remove it yourself.")


def _remove_ollama_agent(fx: Effects) -> None:
    """Stop the LaunchAgent that the tab's Start Ollama loaded and delete its file, before the binary goes: a loaded
    job outlives its file, and its KeepAlive would restart a deleted binary until logout."""
    plist = programs.ollama_agent()
    if sys.platform == "darwin" and plist.exists():
        _run(fx, ["launchctl", "bootout", f"gui/{os.getuid()}/{programs.OLLAMA_AGENT}"])  # fails when not loaded
        plist.unlink()


def _undo_integration(item: dict, home: Path, fx: Effects) -> bool:
    """Undo one recorded integration of this profile. False keeps the record, so the next uninstall tries again."""
    ran, added, env = item["ran"], Path(item["added"]), None
    if ran[-1:] == ["setup-opencode"]:  # no safe undo: it merged its entries into the user's own OpenCode files
        data_home = os.environ.get("XDG_DATA_HOME", "").strip() or Path.home() / ".local" / "share"
        print(f"FreeLLMAPI's setup-opencode added the freellmapi provider to {added} and set a freellmapi model as "
              f"OpenCode's default, and it stored FreeLLMAPI's key under freellmapi in "
              f"{Path(data_home) / 'opencode' / 'auth.json'}. If OpenCode should stop using FreeLLMAPI, remove that "
              "provider and that entry and change the model there by hand.")
        return True
    if ran[:3] == ["hermes", "skills", "install"]:
        command = ["hermes", "skills", "uninstall", added.name, "--yes"]
    elif ran[:3] == ["hermes", "plugins", "install"]:  # Holographic; its databases are the user's and stay
        found = recall.stores(home, _read_config(home))
        if found:
            print("Holographic's stored facts stay in " + ", ".join(str(p) for p in found[:3])
                  + (f" and {len(found) - 3} more" if len(found) > 3 else "") + "; delete those files to forget them.")
        command = ["hermes", "plugins", "remove", ran[3]]
    elif ran[:1] == ["qmd"]:  # the vault's collection in this profile's qmd index
        index = ran[ran.index("--index") + 1]
        print(f"Your notes stay in their folder. qmd's index file {vault.index_file(index)} stays without them.")
        command, env = ["qmd", "--index", index, "collection", "remove", vault.COLLECTION], programs.child_env()
    elif ran[1:] == ["init", "--agent", "hermes"]:
        command = [*ran, "--uninstall"]  # rtk's own undo removes its Hermes plugin and its config entry
        env = {**programs.child_env(), "HERMES_HOME": str(home)}  # rtk works on $HERMES_HOME, else on ~/.hermes
    elif ran == ["graphify", "hook", "install"]:  # Keep fresh on commit, in a repository: never delete that folder
        return _undo_graphify_hook(added, fx)
    elif added.is_relative_to(home):
        shutil.rmtree(added, ignore_errors=True)
        return True
    else:  # graphify's skill in the default home, from an install by 0.3.0 or earlier; that profile may use it
        print(f"{shlex.join(ran)} added {added}, which is outside this profile. "
              "Remove it yourself if no other profile uses it.")
        return True
    if not (done := _run(fx, command, env)):
        print(f"Undoing {shlex.join(ran)} failed. Run this command yourself: {shlex.join(command)}")
    return done


def _undo_graphify_hook(repo: Path, fx: Effects) -> bool:
    """graphify's own uninstall of its git hooks and merge driver, while graphify is still here: uninstall undoes the
    integrations before it removes the programs. It keeps the user's own hook lines."""
    if not repo.is_dir():
        return True
    if shutil.which("graphify") is None:
        print(f"graphify's git hooks stay in {repo}: remove its lines from the files in .git/hooks and its merge driver "
              "from .git/config and .gitattributes there yourself.")
        return True
    if not _run(fx, ["graphify", "hook", "uninstall"], programs.child_env(), cwd=repo):
        print(f"Undoing graphify's hooks failed. Run this in {repo} yourself: graphify hook uninstall")
        return False
    return True


def _remove_freellmapi(fl: FreeLLM) -> None:
    fl.services.remove()
    shutil.rmtree(fl.root / "releases", ignore_errors=True)
    (fl.root / "current").unlink(missing_ok=True)


def _model_group(key: str) -> bool:
    """The model keys that go together: Hermes uses base_url and api_mode for whichever provider is named."""
    return key.startswith("model.") and key != "model.api_key"


def _uninstall(args, fx: Effects) -> int:
    home, state = hermes_home(), load_state()
    profile, failed, kept = str(home), 0, []
    changes = config_changes(state, profile)
    provider = next((change for change in changes if change["key"] == "model.provider"), None)
    now = _get(_read_config(home), "model.provider")
    ours = provider is not None and now == provider["new"]  # then the whole model section goes back as it was
    if provider is not None and now not in (provider["old"], provider["new"]):
        print("model.provider was changed after Polytropos set it, so uninstall leaves the model section as it is.")
        changes = [change for change in changes if not _model_group(change["key"])]
    # Holographic's embeddings go off first; while they stay on, so do their address and key variable, because
    # without them Holographic would send facts and messages to OpenAI's address with OPENAI_API_KEY
    held = None
    for change in sorted(reversed(changes), key=lambda c: c["key"] != EMBEDDINGS_ON):
        key, old = change["key"], change["old"]
        if held and key in EMBEDDING_KEYS:
            if held == "failed":
                kept.insert(0, change)  # the next uninstall tries again, after embeddings
            continue
        current = _get(_read_config(home), key)  # read each time: setting model.provider drops other model keys
        if change.get("old_dropped"):
            print("The model section from before the setup held an api_key, which uninstall does not write back. "
                  "If your model needs it, set it again with hermes config set model.api_key.")
        if key == "model.api_key" and current != change["new"]:  # only setup's pointer goes; a key set since stays
            continue
        if current == old:
            continue
        if current != change["new"] and not (ours and _model_group(key)):  # changed since Polytropos's last write
            print(f"{key} was changed after Polytropos set it, so uninstall leaves it as it is.")
            if key == EMBEDDINGS_ON and str(current).lower() in ("on", "true", "yes", "1"):  # still on
                held = "kept"
                print("Holographic's embedding address, model and key variable stay with it.")
            continue
        if None not in (old, current) and isinstance(current, dict) != isinstance(old, dict):
            _run(fx, ["hermes", "config", "unset", key])  # Hermes refuses to set a mapping to a plain value, and back
        command = ["hermes", "config", "unset", key] if old is None else ["hermes", "config", "set", key, _value(old)]
        if not _run(fx, command):
            if isinstance(old, dict):  # a block can hold an API key, which no output may show
                print(f"Restoring {key} failed. Its old value stays recorded in {paths.state_dir() / 'state.json'}, "
                      "and the next hermes polytropos uninstall tries again.")
            else:
                print(f"Restoring {key} failed. Run this command yourself: {shlex.join(command)}")
            kept.insert(0, change)
            failed += 1
            held = "failed" if key == EMBEDDINGS_ON else held
    record = state.profiles.setdefault(profile, {})
    left = [item for item in record.get("integrations", []) if not _undo_integration(item, home, fx)]
    failed += len(left)
    if record.get(ponytail.NAME) is not None:  # [127]: the clone that install made, through Hermes like a plugin
        if not ponytail.folder(home).is_dir() or _run(fx, ["hermes", "plugins", "remove", "ponytail"]):
            del record[ponytail.NAME]
        else:
            print("Removing ponytail failed. Run this command yourself: hermes plugins remove ponytail")
            failed += 1
    files = []
    for change in reversed(record.get("file_changes", [])):  # [54] newest first, as the config changes
        try:
            said = filechanges.undo(change)
        except OSError as err:
            print(f"Restoring {filechanges.where(change)} failed: {type(err).__name__}. The next uninstall tries again.")
            files.insert(0, change)
            failed += 1
            continue
        if said:
            print(said)
    record.update(config_changes=kept, integrations=left, file_changes=files)
    state.profiles[profile] = {key: value for key, value in record.items() if value}
    if not state.profiles[profile]:
        del state.profiles[profile]
    save_state(state)
    lock = _repo_file("versions.lock")
    progs = {p.name: p for p in _programs(programs.load_lock(lock))} if lock else {}
    fl = fx.fl()
    for part, entry in list(state.shared.items()):
        if profile not in entry.get("profiles", []) or not release_shared(state, part, profile):
            continue  # another profile still uses it
        try:
            if part == "ollama":  # the last profile that used Ollama lets it go, also one it did not install
                _remove_ollama_agent(fx)
            if entry.get("installed_by_us"):
                if part == "freellmapi":
                    _remove_freellmapi(fl)
                elif part in progs:
                    _remove_program(progs[part], fx)
                elif part == "embedding-model":
                    _remove_embedding_model(entry, fx, args.remove_embedding_model)
                else:
                    print(f"Polytropos cannot remove {part} without versions.lock. Remove it yourself.")
        except (subprocess.CalledProcessError, OSError, RuntimeError) as err:
            print(f"{part} was not removed: {err}")
            entry["profiles"].append(profile)  # keep the record, so the next uninstall tries again
            failed += 1
            continue
        del state.shared[part]
    save_state(state)
    if args.purge_data:
        if "freellmapi" in state.shared:
            print(f"FreeLLMAPI is still in use or was not removed, so {fl.root} stays.")
        elif fx.yes or _answer(fx, f"Type yes to delete {fl.root} with FreeLLMAPI's database, keys and backups: ") \
                == "yes":  # --purge-data is the flag that deleting the data takes; --yes then answers for it
            shutil.rmtree(fl.root, ignore_errors=True)
            print(f"Deleted {fl.root}.")
        else:
            print(f"Nothing was deleted. {fl.root} stays.")
    elif fl.root.is_dir():  # also when it holds only the tab's session with FreeLLMAPI's dashboard, as on Windows
        print(f"{fl.root} stays, with {', '.join(sorted(p.name for p in fl.root.iterdir())) or 'nothing in it'}. "
              "To delete it, run hermes polytropos uninstall --purge-data.")
    link = freellmapi_service.startup_folder() / freellmapi_service.STARTUP_LINK
    if sys.platform == "win32" and link.is_file():  # the tab's Start at login made it; the desktop app stays as well
        print(f"The shortcut {link} stays, so FreeLLMAPI still starts when you sign in. Delete it yourself if you do "
              "not want that.")
    _say_what_stays(home)
    names = [n for n in PACK_PLUGINS if (home / "plugins" / n).is_dir()]
    if names:
        print("Remove the pack plugins with these commands, then restart the gateway with hermes gateway restart:")
        for name in names:
            print(f"  hermes plugins remove {name}")
    return 1 if failed else 0


def _say_what_stays(home: Path) -> None:
    """[187]: the data that uninstall leaves, and purge, which goes with the polytropos plugin."""
    state = paths.state_dir()
    if purge.folder(home).is_dir() or (state / board.TRACES).exists():
        print(f"This profile's data stays: {purge.folder(home)}, with the doctor's results, job logs, achievements and "
              f"the views' own settings, and its lines in the routing log, running turns and tally in {state}. To "
              "delete them, run hermes polytropos purge before you remove the polytropos plugin, which takes that "
              "command with it.")
    if doctor.api_key():  # whether it is set only, never its value
        print(f"FREELLMAPI_API_KEY stays in {home / '.env'}. Delete that line if this profile no longer uses "
              "FreeLLMAPI.")
    if (Path.home() / ".ollama" / "models").is_dir():
        print("Models downloaded into Ollama stay in ~/.ollama/models. While Ollama is installed, ollama list shows "
              "them and ollama rm <model> deletes one.")


# --- status and canary ---

def _status(args, fx: Effects) -> int:
    from . import slash  # slash imports this module

    print(slash.handle(""))
    _point_to_tab(fx)
    return 0


def run_canary(cfg: "RouterConfig", *, run=programs.run_command, models: list[str] | None = None,
               slots: list[str] | None = None) -> dict[str, str]:
    """Run stack-canary's tool checks once on each cloud model in the routes (or only those in models), store
    "<upstream>/<model>" -> pass or fail with the local results and return the new entries. With slots
    ("<upstream>/<model>"), only those, local ones too, whether a route holds them or not (p2-local-models [7])."""
    results = {}
    for up in cfg.upstreams.values():
        names = list(dict.fromkeys(s.model for slots in cfg.routes.values() for s in slots
                                   if s.upstream == up.name and (models is None or s.model in models)))
        if slots is not None:
            names = list(dict.fromkeys(s.partition("/")[2] for s in slots if s.partition("/")[0] == up.name))
        if up.local and slots is None or not names:
            continue
        if not doctor.loopback(up.base_url):
            print(f"Skipped {up.name}: stack-canary tests only endpoints on this machine, and {shown_url(up.base_url)} "
                  "is not one.")  # the dashboard's canary.run job shows this line in the browser
            continue
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.json"
            argv = ["canary", "run", "--openai-endpoint", up.base_url]
            argv += ["--api-key-env", up.api_key_env] if up.api_key_env else []  # stack-canary reads the key itself
            # p2-local-models: Hermes's own llama.cpp server takes the key Hermes keeps for it, at its address only
            own = None if up.api_key_env or up.runtime != "llamacpp" else _runtime_key(up.base_url)
            argv += ["--api-key-env", "POLYTROPOS_RUNTIME_KEY"] if own else []
            for name in names:
                argv += ["--model", name]
            argv += ["--attempts", "1", "--summary-json", str(summary)]
            env = programs.child_env()  # plus, of all keys, only the one this upstream names
            if up.api_key_env and (key := secret(up.api_key_env)):
                env[up.api_key_env] = key
            if own:
                env["POLYTROPOS_RUNTIME_KEY"] = own
            try:
                run(argv, check=False, cwd=tmp, env=env)
            except FileNotFoundError:
                print("stack-canary is not installed, so nothing was tested. "
                      "Install it with: hermes polytropos install")
                break
            except OSError as err:  # there but not runnable
                print(f"stack-canary gave no result for {up.name}: {err}")
                continue
            try:
                rows = [r for r in json.loads(summary.read_text())["results"] if isinstance(r, dict)]
            except (OSError, ValueError, KeyError, TypeError) as err:
                print(f"stack-canary gave no result for {up.name}: {err}")
                continue
        for name in names:
            status = {r.get("check"): r.get("status") for r in rows if r.get("model") == name}
            passed = all(status.get(check) == "pass" for check in canary.TOOL_CHECKS)
            results[f"{up.name}/{name}"] = "pass" if passed else "fail"
    if results:
        canary.save_local_results({**canary.load_local_results(), **results})
    return results


def _runtime_key(base_url: str) -> str | None:
    from ._shared import hermes_runtime  # p2-local-models
    return hermes_runtime.key_for(base_url)


def _canary(args, fx: Effects) -> int:
    try:
        cfg, errors = doctor._router().load_config(hermes_home())
    except ImportError:
        print("The polytropos-router plugin is not installed, so there are no routes to test.")
        return 1
    for error in errors:
        print(f"The router config has an error, so the default routes are tested: {error}")
    slots = getattr(args, "model", None)  # p2-local-models: --model upstream/model [7]
    results = run_canary(cfg, run=fx.run, slots=slots)
    if not results:
        print("No model was tested." if slots else "No cloud model was tested.")
        return 1
    print("stack-canary tool checks A1 to A6, one attempt each:")
    for slot, verdict in sorted(results.items()):
        print(f"  {verdict:<6}{slot}")
    return 1 if "fail" in results.values() else 0


# --- purge [187]

def _purge(args, fx: Effects) -> int:
    """Delete what Polytropos keeps about this profile's use. What uninstall needs stays, and the command is the flag
    that deleting this data takes, so --yes answers for it."""
    home, state = hermes_home(), paths.state_dir()
    data, profile = purge.folder(home), str(home)
    print(f"This deletes what {data} holds about this profile's use: the doctor's last results, the dashboard's job "
          "logs, the achievements, ponytail's ledger and debt trend, rtk's ledger for this profile, graphify's query log "
          "and the Memory view's notes cache. It also deletes this profile's lines in the routing log "
          f"{state / board.TRACES}, its running turns in {state / 'live'}, its quota glance for the TUI widget in "
          f"{state / 'glance'} and its daily tally in {state / 'tally'}, so badges and levels do not come back.")
    if fx.yes:
        print("Type yes to delete them: yes (--yes)")
    elif _answer(fx, "Type yes to delete them: ") != "yes":
        print("Nothing was deleted.")
        return 0
    try:
        print(f"Deleted the use data in {data}." if purge.data(home) else f"Nothing to delete in {data}.")
        print(f"Lines deleted from the routing log: {purge.traces(profile, state)}. Running turns deleted: "
              f"{purge.live(profile, state)}.")
        print(f"Deleted the daily tally {tallyfile.path(profile, state)}." if purge.tally(profile, state)
              else "There was no daily tally.")
        if purge.glance(profile, state):
            print("Deleted the quota glance of the TUI widget.")
    except OSError as err:
        print(f"Purge stopped: {type(err).__name__}: {err}. Run hermes polytropos purge again for the rest.")
        return 1
    print(f"These stay: {state / 'state.json'}, which uninstall needs to put back what Polytropos changed; "
          f"ponytail's marker word and the welcome's answers in {data / 'ponytail.json'} and "
          f"{data / 'onboarding.json'}; "
          "FreeLLMAPI's database and keys; the lines and turns of other profiles; and the canary results and caches "
          f"in {paths.data_dir() / 'canary'} and {paths.cache_dir()}, which every profile shares. Backups that hermes "
          f"backup made earlier still hold {data}.")
    return 0


def _service(args, fx: Effects) -> int:
    """freellmapi work package [136]: what the tab's Service part does, from a terminal."""
    if args.service_command == "logs":
        got = freellmapi_service.logs()
        print("\n".join(got["lines"]) if got["available"] else got["reason"])
        return 0 if got["available"] else 1
    try:
        print(getattr(freellmapi_service, args.service_command)()["message"])
    except freellmapi_service.Problem as problem:
        print(problem)
        return 1
    return 0


_COMMANDS = {"doctor": _doctor, "setup": _setup, "default": _default, "install": _install, "adopt": _adopt,
             "update": _update, "rollback": _rollback, "canary": _canary, "status": _status, "uninstall": _uninstall,
             "purge": _purge, "service": _service, "vault": _vault}
# They change state.json, the programs or the FreeLLMAPI service, so they run one at a time on this machine.
_LOCKED = {"setup", "default", "install", "adopt", "update", "rollback", "uninstall", "service", "vault"}


def _locked(work: Callable):
    """work() while no other command changes Polytropos's record; None, after saying so, while one does."""
    try:
        with lock_state():
            return work()
    except StateBusy:
        print(BUSY)
        return None


def setup_parser(parser: argparse.ArgumentParser) -> None:
    # The dest must differ from Hermes's own `command`, which names `polytropos` itself.
    sub = parser.add_subparsers(dest="polytropos_command", required=True, metavar="<command>")
    p = sub.add_parser("doctor", help="check the Polytropos setup")
    p.add_argument("--json", action="store_true", help="print the results as JSON")
    sub.add_parser("setup", help="write the router settings for FreeLLMAPI")
    sub.add_parser("default", help="make the Polytropos router the default model")
    p = sub.add_parser("install", help="install FreeLLMAPI, ponytail and the pinned programs")
    p.add_argument("--all-optional", action="store_true", help="also install every optional program")
    p.add_argument("--only", nargs="+", metavar="NAME", help="install only these parts")
    p.add_argument("--vault", metavar="FOLDER", help="with --only memory: a folder of Markdown notes to search")
    p = sub.add_parser("service", help="start, stop or restart FreeLLMAPI, or print its service's last log lines")
    p.add_argument("service_command", choices=("start", "stop", "restart", "logs"))  # freellmapi work package [136]
    p = sub.add_parser("adopt", help="run an existing FreeLLMAPI checkout as the Polytropos service")
    p.add_argument("--from", dest="from_path", type=Path, required=True, metavar="PATH",  # Hermes's --source uses "source"
                   help="the FreeLLMAPI checkout whose data to take over")
    p = sub.add_parser("update", help="update the programs and FreeLLMAPI to the pinned versions")
    p.add_argument("component", nargs="?", choices=("freellmapi", "programs", "all"), default="all")
    p = sub.add_parser("rollback", help="restore FreeLLMAPI from the backup of its last update")
    p.add_argument("part", choices=("freellmapi",))
    p.add_argument("--discard-changes", action="store_true",
                   help="restore without asking, and lose what changed in FreeLLMAPI since the update")
    p = sub.add_parser("canary", help="run the stack-canary tool checks on the cloud models")
    p.add_argument("canary_command", choices=("run",))
    p.add_argument("--model", action="append", metavar="UPSTREAM/MODEL",  # p2-local-models [7]
                   help="test only this model, a local one too, whether a route holds it or not (repeatable)")
    sub.add_parser("status", help="show FreeLLMAPI health, the guard verdict, Polymetis and the last router decision")
    p = sub.add_parser("uninstall", help="remove what Polytropos installed and restore the config")
    p.add_argument("--purge-data", action="store_true",
                   help="also delete FreeLLMAPI's database and keys after you type yes, or with --yes")
    p.add_argument("--remove-embedding-model", action="store_true",
                   help="also delete the embedding model that the memory part pulled into Ollama, without asking")
    sub.add_parser("purge", help="delete this profile's routing log, daily tally, achievements, ledgers, job logs and "
                                 "doctor results, after you type yes")
    p = sub.add_parser("vault", help="let the agent search a folder of Markdown notes, such as an Obsidian vault")
    p.add_argument("folder", metavar="FOLDER")
    for p in sub.choices.values():  # every command takes it, so the dashboard can run any of them
        p.add_argument("--yes", action="store_true",
                       help="answer yes to the questions that are safe to answer so; a large download, a system "
                            "program or deleting data still takes its own flag")


def handle(args: argparse.Namespace, fx: Effects | None = None) -> int:
    fx = fx or Effects()
    fx.yes = fx.yes or getattr(args, "yes", False)
    command = _COMMANDS[args.polytropos_command]
    if args.polytropos_command not in _LOCKED:
        return command(args, fx)
    code = _locked(lambda: command(args, fx))
    return 1 if code is None else code
