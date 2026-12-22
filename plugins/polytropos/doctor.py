"""The checks behind `hermes polytropos doctor`."""

import fnmatch
import importlib
import ipaddress
import json
import os
import platform as _platform
import re
import shlex
import shutil
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import board, ponytail
from ._shared import canary, guard, paths
from .freellm import PORT, FreeLLM, api_key
from .programs import LINUX_OLLAMA, WINDOWS_OLLAMA, installed_version, is_current, programs, rtk_skipped
from .services import ServiceManager
from .settings import shown_url
from .state import load_state

try:
    from hermes_yaml import safe_load
except ImportError:  # outside Hermes
    from yaml import safe_load

ADVICE_RAM = 16 * 1024**3  # the spec gives advice for 16 GB only
ADVICE_PARAMS_B = 3.0
ADVICE_WINDOW = 8192
_SIZE_TAG = re.compile(r"(?<![a-z0-9])(\d+(?:\.\d+)?)b(?![a-z0-9])", re.IGNORECASE)
_KEY_PATTERNS = ("*key*.json", "*keys*.json", "*.env.bak", ".env.backup*", "*.env.backup*")
_SLEEP_LINE = re.compile(r"^\s*sleep\s+(\d+)", re.MULTILINE)


@dataclass(frozen=True)
class CheckResult:
    status: str  # ok | warn | fail | info
    label: str
    detail: str = ""  # also why a fix must stay manual
    fix: str = ""  # one command to run, or empty: actions.fix_of turns `hermes polytropos ...` into an action
    id: str = ""  # run_checks sets it: the check's name, then this sub-id when the check gave one
    part: str = ""  # a part of parts.py; run_checks fills in the check's own part when empty


@dataclass
class DoctorContext:
    hermes_home: Path
    home: Path
    platform: str
    lock: dict
    pack: dict
    run: Callable
    http_get: Callable  # (url, headers) -> (status, body); 0 refused, -1 not HTTP
    hermes_version: str | None
    tested_hermes: tuple[str, ...] = ()  # empty: the versions under [hermes] tested in versions.lock
    machine: str = field(default_factory=_platform.machine)
    which: Callable[[str], str | None] = shutil.which


def _router():
    # shortcut: imports the router plugin by package name, Task 17 makes that name resolve in a real Hermes home once the spike shows how plugins load
    return importlib.import_module("polytropos_router.config")


def _router_config(ctx: DoctorContext):
    return _router().load_config(ctx.hermes_home)


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", text))


def check_hermes(ctx: DoctorContext) -> list[CheckResult]:
    v = ctx.hermes_version
    if not v:
        return [CheckResult("fail", "Hermes was not found",
                            "hermes --version printed no version. Install Hermes Agent, then run the doctor again")]
    tested = ctx.tested_hermes or tuple(ctx.lock.get("hermes", {}).get("tested", ()))
    if v in tested:
        return [CheckResult("ok", f"Hermes v{v} (tested)")]
    newest = max(tested, key=_version_tuple, default="0")
    kind = "newer than" if _version_tuple(v) > _version_tuple(newest) else "older than"
    return [CheckResult("warn", f"Hermes v{v} is {kind} the tested versions ({', '.join(tested)})")]


_GITHUB_HTTPS = re.compile(r"^https://github\.com/(?P<owner>[^/\s]+)/(?P<repo>[^/\s#]+?)(?:\.git)?$")


def _repo_subdir(source: str, subdir: str | None = None) -> tuple[str, str | None]:
    """Same normalisation as hermes_cli/plugin_packs.py:430-440 (_source_to_repo_subdir)."""
    base, _, sub = source.partition("#")
    sub = (subdir if subdir is not None else sub).strip("/") or None
    m = _GITHUB_HTTPS.match(base.strip())
    return (f"{m.group('owner')}/{m.group('repo')}" if m else base.strip()), sub


def install_records(hermes_home: Path) -> dict:
    """Hermes's plugin install records by the (repo, subdir) of their source. OSError or ValueError if unreadable."""
    try:
        metadata = json.loads((hermes_home / "plugins" / ".install-metadata.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(metadata, dict):
        raise ValueError("expected a JSON object")
    # Records are keyed by the installed folder name, which the manifest decides, so match on source.
    return {_repo_subdir(str(r.get("source") or "")): (name, r) for name, r in metadata.items() if isinstance(r, dict)}


def check_plugins(ctx: DoctorContext) -> list[CheckResult]:
    """Each pack entry against its install record. An entry without a ref counts as not installed: the own plugins
    have none when the general plugin has no record."""
    try:
        installed = install_records(ctx.hermes_home)
    except (OSError, ValueError) as e:
        return [CheckResult("fail", "plugin install metadata is unreadable",
                            str(e) if type(e) is ValueError else type(e).__name__)]
    results, good = [], []
    for entry in ctx.pack.get("plugins", []):
        key = _repo_subdir(str(entry["repo"]), entry.get("subdir") or "")
        pinned = str(entry["ref"]).lower()
        label = key[0] + (f"#{key[1]}" if key[1] else "")
        part = entry.get("name") or (key[1] or key[0]).rsplit("/", 1)[-1].replace("_", "-")
        if entry.get("name") == "ponytail" and key not in installed:  # Hermes does not accept its plugin.json yet
            clone = ponytail.folder(ctx.hermes_home)  # [127]: the clone that install recorded, see ponytail.py
            at = ponytail.head(clone) if ponytail.recorded(load_state(), ctx.hermes_home) else None
            if at == pinned:
                good.append("ponytail")
            elif at:
                results.append(CheckResult("warn", f"plugin ponytail is at {at[:7]}, the pack pins {pinned[:7]}",
                                           fix="hermes polytropos install --only ponytail", id=part, part=part))
            elif clone.is_dir():  # [50] p2-ponytail: removed, the fix above installs the pinned commit as a clone
                results.append(CheckResult("info", "plugin ponytail was installed without Hermes's installer",
                                           "Neither Hermes nor Polytropos keeps a record of it, so its commit is not "
                                           "checked. To have Polytropos keep it at the pinned commit, remove it, then "
                                           "run hermes polytropos install --only ponytail",
                                           fix="hermes plugins remove ponytail", id=part, part=part))
            else:
                results.append(CheckResult("info", f"plugin {label} is not installed", "Polytropos works without it",
                                           fix="hermes polytropos install --only ponytail", id=part, part=part))
            continue
        if key not in installed or not pinned:
            folder = ctx.hermes_home / "plugins" / (key[1] or key[0]).rsplit("/", 1)[-1]
            if folder.is_symlink() and folder.is_dir():  # a linked checkout: no record, on purpose
                good.append(f"{folder.name} (linked)")
            elif key[0] == "Lil-Clanky/polytropos":
                results.append(CheckResult("fail", f"plugin {label} is not installed",
                                           "Install Polytropos again, as Install in its README says", id=part, part=part))
            else:
                results.append(CheckResult("fail", f"plugin {label} is not installed", id=part, part=part,
                                           fix=f"hermes plugins install {entry['repo']} --ref {pinned}"))
            continue
        name, record = installed[key]
        revision = str(record.get("revision") or "").lower()
        if revision != pinned:  # [50] ponytail: Hermes cannot move it, so the detail says what does
            results.append(CheckResult("warn", f"plugin {name} is at {revision[:7] or 'an unknown commit'}, "
                                               f"the pack pins {pinned[:7]}", ponytail.MOVE if part == "ponytail" else "",
                                       "hermes plugins remove ponytail" if part == "ponytail" else "",  # p2-ponytail
                                       id=part, part=part))
        else:
            good.append(name)
    return ([CheckResult("ok", "plugins: " + ", ".join(good))] if good else []) + results


def freellmapi_root(hermes_home: Path) -> str:
    """FreeLLMAPI's root for this profile: the address setup wrote, else the port FreeLLMAPI uses now [139]."""
    return board.freellmapi_base(hermes_home)


def loopback(url: str) -> bool:
    """Whether the URL's host is this machine."""
    host = urlsplit(url).hostname or ""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# freellmapi work package [125]: why /readyz answers 503 (server/src/routes/status.ts), and what to do
NOT_READY = {
    "no_upstreams_configured": ("it has no provider keys", "Add a provider key on the Polytropos tab"),
    "all_upstreams_unhealthy": ("every provider key fails its health check", "Test the keys on the Polytropos tab"),
    "all_upstreams_rate_limited": ("every provider is rate limited", ""),
    "db_unreachable": ("it cannot reach its database", "Restart FreeLLMAPI"),
}


def _start_fix(ctx: DoctorContext, fl: FreeLLM, services: ServiceManager) -> str:
    """How to start this machine's FreeLLMAPI (freellmapi work package)."""
    if ctx.platform == "win32":
        return ("Open FreeLLMAPI's desktop app; install it from the Microsoft Store if it is missing: "
                "https://apps.microsoft.com/detail/9PBN6G8K2B7F")
    if fl.current_tag():  # the service Polytropos runs
        return services.manual_start_hint()
    return "Open FreeLLMAPI's desktop app" if paths.freellmapi_desktop_configs() else "hermes polytropos install --only freellmapi"


def _not_ready(ctx: DoctorContext, root: str) -> list[CheckResult]:
    status, body = ctx.http_get(root.rstrip("/") + "/readyz", {})
    if status != 503:
        return []
    try:
        reason = json.loads(body).get("reason")
    except (TypeError, ValueError, AttributeError):
        reason = None
    what, fix = NOT_READY.get(reason, ("it is not ready", ""))
    return [CheckResult("warn", f"FreeLLMAPI cannot serve cloud turns: {what}", fix=fix)]


def check_freellmapi(ctx: DoctorContext) -> list[CheckResult]:
    services = ServiceManager(platform=ctx.platform, run=ctx.run, home=ctx.home)
    root = freellmapi_root(ctx.hermes_home)
    where, port = shown_url(root).split("://", 1)[-1], urlsplit(root).port or PORT
    fl = FreeLLM(run=ctx.run, http_get=ctx.http_get, services=services, url=root)
    found = fl.detect()
    if not loopback(root) and not found.is_freellmapi:  # what holds a port on another machine is not this one's to say
        return [CheckResult("fail", f"FreeLLMAPI does not answer at {where}",
                            "Polytropos runs no FreeLLMAPI on another machine. Start it where it runs, or change "
                            "upstreams.freellmapi.base_url of the polytropos-router entry in config.yaml")]
    if not found.listening:
        label = f"FreeLLMAPI is not running on {where}"
        if ctx.platform == "win32":  # Polytropos runs no FreeLLMAPI there
            return [CheckResult("fail", label, "On Windows FreeLLMAPI runs as its own desktop app",
                                fix=_start_fix(ctx, fl, services))]
        if load_state().shared.get("freellmapi", {}).get("mode") == "external":
            return [CheckResult("fail", label, "FreeLLMAPI runs in external mode, so Polytropos does not start it. "
                                               "Start it where it runs")]  # an install would replace it
        return [CheckResult("fail", label, fix=_start_fix(ctx, fl, services))]
    if not found.is_freellmapi:
        return [CheckResult("fail", f"port {port} is used by a program that is not FreeLLMAPI",
                            f"FreeLLMAPI cannot start while it is taken. Stop that program or free port {port}, then "
                            "run hermes polytropos install --only freellmapi")]
    key = api_key()  # never printed
    if not key:
        return [CheckResult("warn", "this profile has no FREELLMAPI_API_KEY",
                            fix="hermes config set FREELLMAPI_API_KEY <key>")]
    status, _ = ctx.http_get(f"{root}/v1/models", {"Authorization": f"Bearer {key}"})  # the router sends it there too
    if status == 401:
        return [CheckResult("warn", "FreeLLMAPI does not accept this profile's FREELLMAPI_API_KEY",
                            fix="hermes config set FREELLMAPI_API_KEY <key>")]
    if status != 200:  # 0 and -1 are http_get's codes for no answer, never an HTTP status
        return [CheckResult("warn", f"FreeLLMAPI answers on {where} but /v1/models is not healthy",
                            f"it returned HTTP {status}" if status > 0 else "FreeLLMAPI did not answer")]
    mode = load_state().shared.get("freellmapi", {}).get("mode") or "mode unknown"
    tag = fl.current_tag() if mode == "managed" else ""  # an external FreeLLMAPI's tag is not known
    return [CheckResult("ok", f"FreeLLMAPI{' ' + tag if tag else ''}, {mode}, {where}")] + _not_ready(ctx, root)


def check_node(ctx: DoctorContext) -> list[CheckResult]:
    ok, found = FreeLLM(run=ctx.run).node_ok()
    if ok:
        return [CheckResult("ok", f"Node {found}")]
    if ctx.platform == "win32":  # FreeLLMAPI's desktop app brings its own runtime
        return [CheckResult("info", found, "on Windows FreeLLMAPI runs as its desktop app, which needs no Node")]
    if load_state().shared.get("freellmapi", {}).get("mode") == "external":
        return [CheckResult("info", found, "FreeLLMAPI runs in external mode, so Polytropos does not run it")]
    return [CheckResult("fail", found, "Install Node 22 or 24 for FreeLLMAPI, for example from "
                                       "https://nodejs.org/en/download")]


def check_router(ctx: DoctorContext) -> list[CheckResult]:
    cfg, errors = _router_config(ctx)
    results = [CheckResult("fail", "router config",
                           f"{str(e).rstrip('.')}. Fix the polytropos-router entry in config.yaml") for e in errors]
    floor = _router()
    for slot in floor.cloud_slots_below_floor(cfg):
        results.append(CheckResult("warn", f"cloud model {slot.upstream}/{slot.model} reports a window of "
                                           f"{floor.window(cfg, slot):,} tokens",
                                   f"Hermes refuses models below {floor.FLOOR:,} tokens"))
    notes = []
    for up in cfg.upstreams.values():
        status, _ = ctx.http_get(up.base_url.rstrip("/") + "/models", {})
        if status <= 0:  # the tab shows this line too: without the URL's user, password or query
            results.append(CheckResult("warn", f"upstream {up.name} does not answer on {shown_url(up.base_url)}/models"))
        elif up.local and not _answers_as_ollama(ctx, up.base_url):
            notes.append(CheckResult("info", f"local upstream {up.name} does not answer as Ollama",
                                     "the fit check covers Ollama only, so this upstream gets the memory, swap and "
                                     "disk checks without it"))
    return (results or [CheckResult("ok", f"router config, {len(cfg.upstreams)} upstreams answer")]) + notes


def _answers_as_ollama(ctx: DoctorContext, base_url: str) -> bool:
    status, body = ctx.http_get(guard.ollama_root(base_url) + "/api/version", {})
    try:
        return status == 200 and isinstance(json.loads(body).get("version"), str)
    except (ValueError, AttributeError):  # not JSON, or JSON that is not an object
        return False


def check_old_router_section(ctx: DoctorContext) -> list[CheckResult]:
    try:
        data = safe_load((ctx.hermes_home / "config.yaml").read_text())
    except Exception:  # a missing or unparsable file is the router check's business
        return []
    if isinstance(data, dict) and "router" in data:
        return [CheckResult("info", "config.yaml has a top-level router: section",
                            "Polytropos ignores it and reads plugins.entries.polytropos-router")]
    return []


def check_programs(ctx: DoctorContext) -> list[CheckResult]:
    results, present, shared = [], [], load_state().shared
    if skipped := rtk_skipped(ctx.platform, ctx.machine):  # [43]
        results.append(CheckResult("info", "rtk has no release for this machine", skipped, id="rtk", part="rtk"))
    for p in programs(ctx.lock, platform=ctx.platform, machine=ctx.machine):
        outside = False  # an rtk earlier on PATH than Polytropos's copy, which install leaves alone
        if p.name == "rtk" and (on_path := ctx.which("rtk")):  # the rtk its Hermes plugin runs, as check_rtk finds it
            outside = Path(on_path) != Path(p.version_cmd[0])
            p = replace(p, version_cmd=[on_path, "--version"])
        found = installed_version(p, ctx.run)
        if p.name == "graphify" and found and (copy := graphify_skill(ctx.hermes_home, found)):
            results.append(CheckResult(
                "warn", f"this profile's graphify skill is from graphify {copy}, and graphify {found} is installed",
                "The skill tells the agent how to use graphify, so it should match it",
                "hermes polytropos install --only graphify", id="graphify-skill", part="graphify"))
        if is_current(p, found):
            present.append(f"{p.name} {found}")
            continue
        status = "info" if p.optional and found is None else "warn"
        detail, fix = "", f"hermes polytropos install --only {p.name}"
        if found is None:
            what = f"{p.name} is not installed"
            if p.name == "ollama" and not p.asset_url:  # its install script has no checksum to pin, and asks for sudo
                detail, fix = "Polytropos installs Ollama on macOS only. Run Ollama's own install command", (
                    WINDOWS_OLLAMA if ctx.platform == "win32" else LINUX_OLLAMA)
        elif not found:  # stack-canary runs, but install recorded no commit for it
            what = f"{p.name} runs, but its commit is unknown"
        else:
            what = f"{p.name} {found} differs from pinned {p.version}"
            if outside or shared.get(p.name, {}).get("installed_by_us") is False:  # install would not change it
                status, detail, fix = "info", "It was installed outside Polytropos, which leaves it as it is", ""
        results.append(CheckResult(status, what, detail, fix, id=p.name, part=p.name))
    return ([CheckResult("ok", ", ".join(present))] if present else []) + results


def graphify_skill(hermes_home: Path, found: str) -> str | None:
    """The graphify version of the profile's copy of graphify's skill, when it is not the installed one: after another
    profile updated graphify, this profile keeps the old skill until an install here refreshes it."""
    try:
        copy = (hermes_home / "skills" / "graphify" / ".graphify_version").read_text(encoding="utf-8").strip()
    except OSError:  # no copy, or not one that graphify stamped
        return None
    return copy if copy and copy != found else None


def _listed(value, name: str) -> bool:
    return isinstance(value, list) and name in value


def _path_fix(platform: str, folder: Path) -> tuple[str, str]:
    """p2-rtk-graphify: a command that adds the folder to the user's PATH once, run again it changes nothing, and how
    the gateway gets it. Hermes's systemd unit puts ~/.local/bin on PATH when it restarts; launchd's plist keeps the
    PATH of the shell that installed it; Windows's scheduled task reads the user's Path from the registry, which the
    command extends without expanding its %VARIABLES%."""
    if platform == "win32":
        d = str(folder).replace("'", "''")
        return ("$d='" + d + "'; $k=[Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment',$true); "
                "$p=[string]$k.GetValue('Path','','DoNotExpandEnvironmentNames'); "
                "if (-not ($p.Split(';') | Where-Object { $_ -and [Environment]::ExpandEnvironmentVariables($_).TrimEnd('\\') -eq $d })) "
                "{ $k.SetValue('Path', ((@($p.TrimEnd(';'), $d) -ne '') -join ';'), 'ExpandString') }; $k.Close()",
                "Then restart the gateway: its scheduled task reads the new Path when it starts. Terminals see it "
                "after you sign in again")
    profile = "~/.zprofile" if platform == "darwin" else "~/.profile"
    line = shlex.quote(f'export PATH="{folder}:$PATH"')
    fix = f"grep -qsF {shlex.quote(str(folder))} {profile} || printf '%s\\n' {line} >> {profile}"
    if platform == "darwin":
        return fix, ("Then open a new terminal and run hermes gateway install --force: launchd keeps the PATH of the "
                     "shell that installed the gateway")
    return fix, ("A gateway that runs as a systemd service gets it when it restarts (hermes gateway restart); the "
                 "command adds it for one started from a terminal, from the next login")


def check_rtk(ctx: DoctorContext) -> list[CheckResult]:
    """Whether rtk can rewrite the agent's commands here: its Hermes plugin must be in the profile and enabled, and it
    registers nothing when it finds no rtk on PATH. check_rtk_live checks whether it rewrote commands lately."""
    exe = ctx.home / ".local" / "bin" / ("rtk.exe" if ctx.platform == "win32" else "rtk")
    on_path = ctx.which("rtk")
    if not on_path and not exe.is_file():
        return []  # the programs check reports a missing rtk
    if not (ctx.hermes_home / "plugins" / "rtk-rewrite").is_dir():
        return [CheckResult("warn", "rtk's Hermes plugin is not in this profile",
                            "Without it rtk rewrites none of the agent's commands here",
                            "hermes polytropos install --only rtk")]
    plugins = _config(ctx).get("plugins")
    plugins = plugins if isinstance(plugins, dict) else {}
    if _listed(plugins.get("disabled"), "rtk-rewrite") or not _listed(plugins.get("enabled"), "rtk-rewrite"):
        return [CheckResult("warn", "rtk's Hermes plugin is not enabled in this profile",
                            "Hermes loads it only when plugins.enabled lists it. Restart the gateway afterwards",
                            "hermes plugins enable rtk-rewrite")]
    if not on_path:
        fix, then = _path_fix(ctx.platform, exe.parent)  # p2-rtk-graphify
        return [CheckResult("warn", "rtk is not on PATH, so its Hermes plugin rewrites nothing",
                            f"The plugin looks for rtk on the gateway's PATH. The command adds {exe.parent} to your "
                            f"PATH. {then}", fix)]
    return [CheckResult("ok", "rtk's Hermes plugin is enabled and finds rtk")]


def check_rtk_live(ctx: DoctorContext) -> list[CheckResult]:
    """p2-rtk-graphify: whether rtk's Hermes plugin rewrote the agent's commands lately, as the Token savers view tells
    (rtk_panel.liveness). Only once check_rtk finds the plugin enabled and rtk on PATH; not in QUICK, as it starts rtk."""
    if [r.status for r in check_rtk(ctx)] != ["ok"]:
        return []
    from . import rtk_panel
    live = rtk_panel.live_status(ctx.hermes_home, ctx.which("rtk"))
    state, text = live.get("state"), live.get("text", "")
    if state == "stopped":
        return [CheckResult("warn", "rtk's Hermes plugin is not rewriting the agent's commands", text,
                            "hermes gateway restart", part="rtk")]
    if state == "ok":
        return [CheckResult("ok", "rtk rewrote the agent's commands lately", text, part="rtk")]
    if state == "unknown":
        return [CheckResult("info", "Whether rtk rewrites the agent's commands cannot be told yet", text, part="rtk")]
    return []  # idle: the agent ran nothing that rtk rewrites


def _config(ctx: DoctorContext) -> dict:
    try:
        data = safe_load((ctx.hermes_home / "config.yaml").read_text())
    except Exception:  # a missing or unparsable file is the router check's business
        return {}
    return data if isinstance(data, dict) else {}


def _local_slots(cfg):
    seen = {}
    for slots in cfg.routes.values():
        for s in slots:
            if cfg.upstreams[s.upstream].local:
                seen[s] = cfg.upstreams[s.upstream]
    return seen


def check_canary(ctx: DoctorContext) -> list[CheckResult]:
    cfg, _ = _router_config(ctx)
    matrix, local = canary.load_matrix(), canary.load_local_results()
    ollama = next((p for p in programs(ctx.lock, platform=ctx.platform, machine=ctx.machine)
                   if p.name == "ollama"), None)
    version = installed_version(ollama, ctx.run) if ollama else None
    results = []
    for slot, up in _local_slots(cfg).items():
        if up.runtime != "ollama" or version is None:
            continue
        verdict = matrix.verdict(version, slot.model)
        if verdict == "fail":
            good = matrix.passing_versions(slot.model)
            hint = f"passes on Ollama {good[0]}" if good else "no tested Ollama version passes"
            results.append(CheckResult("warn", f"Ollama {version} + {slot.model} fails the stack-canary tool checks; "
                                               "the router skips it for tool turns", hint))
        elif verdict == "unknown":
            results.append(CheckResult("info", f"Ollama {version} + {slot.model} has no stack-canary verdict"))
    for slots in cfg.routes.values():
        for s in slots:
            if local.get(f"{s.upstream}/{s.model}") == "fail":
                results.append(CheckResult("warn", f"{s.upstream}/{s.model} failed the local tool checks; "
                                                   "the router skips it for tool turns"))
    return list(dict.fromkeys(results))


def _params_b(model: str) -> float | None:
    m = _SIZE_TAG.search(model)
    return float(m.group(1)) if m else None


def check_fit(ctx: DoctorContext) -> list[CheckResult]:
    ram = guard.total_ram_bytes(platform=ctx.platform, run=ctx.run)
    if ram is None:
        return [CheckResult("info", "RAM could not be read")]
    gb = ram / 1024**3
    if ram > ADVICE_RAM:
        return [CheckResult("info", f"{gb:.0f} GB RAM, no sizing advice for this amount")]
    cfg, _ = _router_config(ctx)
    results = []
    for slot, up in _local_slots(cfg).items():
        if not _router().on_machine(cfg, slot):  # an Ollama cloud model takes no memory here, as in the router
            continue
        size = _params_b(slot.model)
        if (size is not None and size > ADVICE_PARAMS_B) or up.context_window > ADVICE_WINDOW:
            results.append(CheckResult(
                "warn", f"{slot.upstream}/{slot.model} may be too large for {gb:.0f} GB RAM",
                f"advice for 16 GB is a model of {ADVICE_PARAMS_B:g}B or smaller with a window of {ADVICE_WINDOW}. "
                "Such a window serves short requests without tools, and an agent turn with Hermes's default tools "
                "needs a window of about 20,000 tokens by the router's estimate"))
    return results or [CheckResult("info", f"{gb:.0f} GB RAM, local models fit the advice")]


def check_key_files(ctx: DoctorContext) -> list[CheckResult]:
    results = []
    for folder in (ctx.home / "Downloads", ctx.home / "Desktop", ctx.home):
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        found = sorted(
            f"{e.name} ({e.stat().st_mode & 0o777:04o})" for e in entries
            if e.is_file() and any(fnmatch.fnmatch(e.name.lower(), pat) for pat in _KEY_PATTERNS))
        if found:
            shown = "~" if folder == ctx.home else f"~/{folder.name}"
            results.append(CheckResult("warn", f"{len(found)} files in {shown} look like key exports "
                                               "(file names checked, contents not opened)", ", ".join(found)))
    return results or [CheckResult("ok", "no files that look like key exports (file names checked)")]


def _hermes_root(ctx: DoctorContext) -> Path:
    home = ctx.hermes_home
    return home.parent.parent if home.parent.name == "profiles" else home


def check_profiles(ctx: DoctorContext) -> list[CheckResult]:
    try:
        profiles = sorted(p for p in (_hermes_root(ctx) / "profiles").iterdir() if p.is_dir())
    except OSError:
        return []
    return [CheckResult("info", f"profile {p.name}: Polytropos is "
                                f"{'installed' if (p / 'plugins' / 'polytropos').is_dir() else 'not installed'}")
            for p in profiles]


PONYTAIL_MODES = ("off", "lite", "full", "ultra")
PONYTAIL_TOKENS = 700  # its ruleset for one level is about 2.9 KB of text


def ponytail_config(platform: str, environ=os.environ, home: Path | None = None) -> Path:
    """The config.json that ponytail reads its default level from, as its _config_dir finds it. Every agent that
    ponytail serves for this user shares it."""
    if environ.get("XDG_CONFIG_HOME"):
        return Path(environ["XDG_CONFIG_HOME"]) / "ponytail" / "config.json"
    home = home or Path.home()
    if platform == "win32":
        return Path(environ.get("APPDATA") or home / "AppData" / "Roaming") / "ponytail" / "config.json"
    return home / ".config" / "ponytail" / "config.json"


def ponytail_mode(platform: str, environ=os.environ, home: Path | None = None,
                  hermes_home: Path | None = None) -> tuple[str, str]:
    """ponytail's default level and where it comes from: PONYTAIL_DEFAULT_MODE (in the profile's .env or the
    environment), then defaultMode in its config.json, then full."""
    from . import cli, ponytail_card  # [50] p2-ponytail: one reading of the level, the Ponytail view's
    level = ponytail_card.level(hermes_home or cli.hermes_home(), platform, environ, home)
    return level["mode"], {"env": "PONYTAIL_DEFAULT_MODE", "file": level["file"]["path"]}.get(level["source"],
                                                                                              "ponytail's default")


def check_ponytail(ctx: DoctorContext) -> list[CheckResult]:
    if not (ctx.hermes_home / "plugins" / "ponytail").is_dir():
        return []
    from . import ponytail_card  # [50] p2-ponytail: the level as the Ponytail view shows it, the profile's .env too
    level = ponytail_card.level(ctx.hermes_home, ctx.platform, home=ctx.home)
    mode, env, file = level["mode"], level["env"], level["file"]
    label = (f"ponytail adds about {PONYTAIL_TOKENS} tokens to each turn, at level {mode}" if mode != "off"
             else "ponytail is off, so it adds nothing to the turns")
    if env:
        detail = (f"PONYTAIL_DEFAULT_MODE={mode} in {env['where']} sets the level, so defaultMode in {file['path']} "
                  "does not count, and the level switch in the dashboard's Ponytail view is off. Remove "
                  "PONYTAIL_DEFAULT_MODE to choose the level there")
    else:
        detail = (f"Its level comes from defaultMode in {file['path']}, which every agent that ponytail serves for "
                  f"this user shares: {', '.join(PONYTAIL_MODES)}. Change it with the level switch in the dashboard's "
                  "Ponytail view. PONYTAIL_DEFAULT_MODE in the gateway's environment overrides that file"
                  + (f". {file['problem']}" if file["problem"] else ""))
    return [CheckResult("info", label, detail)]


def check_sleep(ctx: DoctorContext) -> list[CheckResult]:
    if ctx.platform != "darwin":  # p2-local-models: Windows and Linux [38]
        from . import sleepcheck
        return sleepcheck.check(ctx)
    if not list((ctx.home / "Library" / "LaunchAgents").glob("ai.hermes.gateway*.plist")):
        return []
    out = ctx.run(["pmset", "-g"], capture_output=True, text=True, check=False).stdout or ""
    m = _SLEEP_LINE.search(out)
    if m and int(m.group(1)) > 0:
        return [CheckResult("warn", f"the Mac sleeps after {m.group(1)} minutes, which stops the gateway from "
                                    "receiving messages", "It needs your password, so run it yourself in Terminal",
                            "sudo pmset -a sleep 0")]
    return [CheckResult("ok", "the Mac does not sleep while the gateway runs")]


def _redact():
    try:
        from agent.redact import redact_sensitive_text  # Hermes's own secret finder (a public plugin API)
    except ImportError:  # outside Hermes
        return None
    return lambda text: redact_sensitive_text(text, force=True)  # force: also when the user turned redaction off


def check_memory(ctx: DoctorContext) -> list[CheckResult]:
    """The memory part, and secrets in the built-in memory, which goes to every model in every system prompt."""
    try:
        data = safe_load((ctx.hermes_home / "config.yaml").read_text()) or {}
    except Exception:  # the router check reports a broken file
        data = {}
    data = data if isinstance(data, dict) else {}
    out = []
    redact = _redact()
    for name in ("MEMORY.md", "USER.md"):
        path = ctx.hermes_home / "memories" / name
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        if redact is not None and redact(text) != text:  # the file name only, never what was found
            out.append(CheckResult("warn", f"{name} may hold a secret, and it goes to every model with each turn",
                                   f"{path}. Remove the secret: ask Hermes to forget it, or edit the file",
                                   part="polytropos"))  # Hermes's own memory, with the key warnings: not Holographic
    memory = data.get("memory") if isinstance(data.get("memory"), dict) else {}
    provider = memory.get("provider")
    if provider != "holographic":
        return out + ([CheckResult("info", f"memory provider: {provider}")] if provider else [])
    store = (data.get("plugins") or {}).get("hermes-memory-store") if isinstance(data.get("plugins"), dict) else None
    store = store if isinstance(store, dict) else {}
    if not (ctx.hermes_home / "plugins" / "holographic" / "plugin.yaml").is_file():
        out.append(CheckResult("warn", "memory.provider is holographic, but the Holographic plugin is not installed",
                               fix="hermes polytropos install --only memory"))
    else:
        out.append(CheckResult("ok", "Holographic is the memory provider"))
    model, url = store.get("embedding_model"), str(store.get("embedding_url") or "")
    if str(store.get("embeddings", "off")).lower() in ("on", "true", "yes", "1") and model:
        status, tags = ctx.http_get(f"{guard.ollama_root(url)}/api/tags", {})
        try:
            names = {m.get("name") for m in json.loads(tags or b"{}").get("models") or []}
        except (ValueError, AttributeError):
            names = set()
        if status <= 0:
            out.append(CheckResult("warn", f"the embedding endpoint does not answer at {shown_url(url)}, so "
                                           "Holographic finds facts by their words only"))
        elif not _answers_as_ollama(ctx, url):  # another kind of endpoint: its models are not the doctor's to list
            out.append(CheckResult("info", f"Holographic's embeddings come from {shown_url(url)}, which is not Ollama"))
        elif model not in names:
            out.append(CheckResult("warn", f"the embedding model {model} is not in Ollama",
                                   fix=f"ollama pull {model}"))
        else:
            out.append(CheckResult("ok", f"embedding model {model} is in Ollama"))
    vault_dir = (((data.get("plugins") or {}).get("entries") or {}).get("polytropos") or {}).get("settings", {}) \
        if isinstance(data.get("plugins"), dict) else {}
    folder = vault_dir.get("vault") if isinstance(vault_dir, dict) else None
    if folder:
        out.append(CheckResult("ok", f"notes folder {folder}") if Path(folder).is_dir() else
                   CheckResult("warn", f"the notes folder {folder} is gone", fix="hermes polytropos install "
                                                                                 "--only memory --vault <folder>"))
    return out


def stale_router(hermes_home: Path) -> tuple[str, str] | None:
    """(the router version that chats run, the installed one) when the newest trace line, written after the router's
    files changed, names another build (paths.build_id), or for a line from before builds another version; with the
    builds added when the versions are the same. Hermes keeps the plugin code it loaded until the gateway restarts, and says
    nowhere which code that is, so the router's own trace lines are the only witness. Without traces: None."""
    folder = board._plugin_folder(hermes_home, "polytropos-router")
    installed = board.plugin_version(folder) if folder else None
    build, changed = paths.build_id(folder) if installed else ("", 0.0)  # its code, and when that last changed
    last = next((r for r in reversed(board.traces(str(hermes_home))) if r.get("v")), None) if changed else None
    when = last.get("time") if last else None
    if not isinstance(when, (int, float)) or when < changed:
        return None
    old = str(last["v"])
    if (last["build"] == build) if last.get("build") else old == installed:  # a line before the build stamp: versions
        return None
    # --- p2-parts [30]: a gateway that started after that line loaded the router's files as they are now, so a
    # restart clears the notice before the next turn writes a line. Hermes creates gateway.pid once, at its start.
    try:
        if (hermes_home / "gateway.pid").stat().st_mtime > when:
            return None
    except OSError:  # no gateway of this profile's own, or it stopped: the trace line decides
        pass
    # --- end p2-parts
    if old == installed:  # two builds of one version
        return f"{old} (build {last['build']})", f"{installed} (build {build})"
    return old, installed


def check_gateway_code(ctx: DoctorContext) -> list[CheckResult]:
    stale = stale_router(ctx.hermes_home)
    if stale is None:
        return []
    return [CheckResult("warn", f"chats still run router {stale[0]}, and {stale[1]} is installed",
                        "The gateway keeps the plugin code it loaded until it restarts. A restart interrupts the "
                        "chats that are running", "hermes gateway restart")]


CHECKS = (check_hermes, check_plugins, check_freellmapi, check_node, check_router, check_old_router_section,
          check_gateway_code, check_programs, check_rtk, check_rtk_live, check_canary, check_fit, check_key_files,
          check_profiles, check_ponytail, check_sleep, check_memory)
# No network beyond this machine and well under a second together, so the dashboard can poll them. The router and
# memory checks may ask a cloud endpoint, and the programs checks start a process per program. The FreeLLMAPI check
# polls only a FreeLLMAPI on this machine: attention.quick_checks leaves one elsewhere to the full run.
QUICK = (check_hermes, check_plugins, check_freellmapi, check_old_router_section, check_gateway_code, check_rtk,
         check_key_files)
PARTS = {"freellmapi": "freellmapi", "node": "freellmapi", "router": "polytropos-router",
         "old_router_section": "polytropos-router", "gateway_code": "polytropos-router", "rtk": "rtk",
         "canary": "stack-canary", "fit": "ollama", "ponytail": "ponytail", "memory": "holographic"}


def check_name(check: Callable) -> str:
    return check.__name__.removeprefix("check_")


def run_checks(ctx: DoctorContext, checks: tuple | None = None) -> list[CheckResult]:
    """Every check (or only these), each result with its id and part. A check that raises becomes one fail."""
    results: list[CheckResult] = []
    seen: Counter = Counter()
    for check in CHECKS if checks is None else checks:
        name = check_name(check)
        try:
            found = check(ctx)
        except Exception as e:  # one broken check must not hide the others
            found = [CheckResult("fail", f"check {name} failed", f"{type(e).__name__}: {e}")]
        for r in found:
            key = f"{name}.{r.id}" if r.id else name
            seen[key] += 1
            results.append(replace(r, id=key if seen[key] == 1 else f"{key}.{seen[key]}",
                                   part=r.part or PARTS.get(name, "polytropos")))
    return results


def format_report(results: list[CheckResult]) -> str:
    lines = ["Polytropos doctor"]
    for r in results:
        lines.append(f"  {r.status:<6}{r.label}" + (f": {r.detail}" if r.detail else ""))
        if r.fix:
            lines.append(f"        {r.fix}")
    return "\n".join(lines)


# --- p2-polymetis-ui [103]: Polymetis's own checks, quick enough for the attention list (polymetis_panel.py)
from .polymetis_panel import check_polymetis  # noqa: E402

CHECKS += (check_polymetis,)
QUICK += (check_polymetis,)
PARTS["polymetis"] = "polymetis"
# --- end p2-polymetis-ui
