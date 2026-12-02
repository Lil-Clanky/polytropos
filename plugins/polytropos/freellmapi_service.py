"""FreeLLMAPI on this machine: which kind runs it, its version and log, and start, stop, the Microsoft Store install and
start at login. Every Windows call is guarded, so this module loads and its tests run everywhere."""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, Callable

from . import freellm, programs
from ._shared import paths
from .services import LAUNCHD_LABEL, SYSTEMD_UNIT, ServiceManager
from .state import load_state

STORE_PRODUCT_ID = "9PBN6G8K2B7F"
STORE_URL = f"https://apps.microsoft.com/detail/{STORE_PRODUCT_ID}"
# desktop/electron-builder.yml: appx identityName TashAhmed.FreeLLMAPI, applicationId FreeLLMAPI; NSIS installs per user
_PACKAGES = "Packages/TashAhmed.FreeLLMAPI_*"
_AUMID = re.compile(r"TashAhmed\.FreeLLMAPI_[A-Za-z0-9]+!FreeLLMAPI")
STARTUP_LINK = "FreeLLMAPI.lnk"
SMART_APP_CONTROL = (
    "The .exe on FreeLLMAPI's GitHub page is unsigned: Smart App Control blocks it, and without Smart App Control "
    "Windows still warns (More info, then Run anyway). Use the Microsoft Store app, which is signed and updates itself. "
    "Skip the .zip, which does not update itself.")
LOG_LINES = 200
# desktop/src/tray.ts and i18n.ts: on Windows a click on the tray icon opens the dashboard; the compact panel, in the
# tray icon's menu, has Copy Key and Start at login.
LOGIN_START_HOW = ("Right-click FreeLLMAPI's tray icon, choose Show Compact Panel and turn on Start at login. The icon "
                   "can hide in the overflow area next to the clock.")
_SECRET = re.compile(
    r"(?i)(?P<bearer>bearer\s+)\S+"
    r"|\b(?:freellmapi|sk)-[A-Za-z0-9_\-]{8,}"  # FreeLLMAPI's unified and client keys, OpenAI-style keys
    r"|\b(?:AIza[0-9A-Za-z_\-]{20,}|gsk_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|nvapi-[A-Za-z0-9_\-]{20,})"
    r"|\b[A-Fa-f0-9]{32,}\b|\b[A-Za-z0-9_\-]{40,}")


class Problem(Exception):
    """A request that cannot be done, with the HTTP status the tab gets and extra fields for its answer."""

    def __init__(self, status: int, message: str, **extra: Any):
        super().__init__(message)
        self.status, self.extra = status, extra


def mask(text: str) -> str:
    """Text with key shapes replaced: Hermes's own redaction when it is there, then FreeLLMAPI's key shapes."""
    try:
        from agent.redact import redact_sensitive_text
        text = redact_sensitive_text(text, force=True)
    except Exception:  # outside Hermes, or a Hermes without it
        pass
    return _SECRET.sub(lambda m: f"{m.group('bearer')}[redacted]" if m.group("bearer") else "[redacted]", text)


def platform_name() -> str:
    return {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")


def _root() -> Path:
    return paths.data_dir() / "freellmapi"


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def windows_app() -> dict:
    """FreeLLMAPI's desktop app on Windows: the Store package (its folder name is the package family name) or the
    per-user .exe under %LOCALAPPDATA%\\Programs. kind None: not installed."""
    found = {"kind": None, "aumid": None, "exe": None}
    if sys.platform != "win32":
        return found
    try:
        packages = sorted(_local_appdata().glob(_PACKAGES), key=lambda p: p.stat().st_mtime, reverse=True)
        exes = sorted(_local_appdata().glob("Programs/*/FreeLLMAPI.exe"))
    except (OSError, RuntimeError):
        return found
    aumid = next((a for p in packages if _AUMID.fullmatch(a := f"{p.name}!FreeLLMAPI")), None)
    if aumid:
        return {**found, "kind": "store", "aumid": aumid}
    return {**found, "kind": "exe", "exe": str(exes[0])} if exes else found


def desktop_settings() -> dict | None:
    """The desktop app's saved settings that matter here: its port and whether it listens on the network."""
    for config in paths.freellmapi_desktop_configs():
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            port = data.get("port")
            return {"port": port if type(port) is int and 0 < port < 65536 else None,
                    "lan_access": data.get("lanAccess") is True, "config": str(config)}
    return None


def kind() -> str | None:
    """managed: Polytropos runs FreeLLMAPI as a service; desktop: FreeLLMAPI's desktop app; external: one Polytropos
    found running and uses as it is; None: no FreeLLMAPI here."""
    if sys.platform == "win32":  # the app or nothing: the state's 'external' is written even without the app
        return "desktop" if windows_app()["kind"] else None
    mode = load_state().shared.get("freellmapi", {}).get("mode")
    if (_root() / "current").is_symlink() or mode == "managed":
        return "managed"
    if paths.freellmapi_desktop_configs():
        return "desktop"
    return "external" if mode == "external" else None


def pinned_tag() -> str | None:
    """The FreeLLMAPI release this Polytropos pins, from versions.lock (in the plugin, or the repository root)."""
    here = Path(__file__).resolve()
    for lock in (here.parent / "versions.lock", here.parents[2] / "versions.lock"):
        if lock.is_file():
            try:
                return str(tomllib.loads(lock.read_text(encoding="utf-8"))["freellmapi"]["tag"])
            except (OSError, ValueError, KeyError, TypeError):
                return None
    return None


def log_place() -> dict | None:
    """Where the managed service writes its log: a file on macOS (launchd), the user journal on Linux (systemd)."""
    if sys.platform == "darwin":
        return {"kind": "file", "where": str(paths.state_dir() / "freellmapi.log")}
    if sys.platform.startswith("linux"):
        return {"kind": "journal", "where": f"journalctl --user -u {SYSTEMD_UNIT}"}
    return None


def account() -> dict | None:
    """The dashboard account Polytropos created at install: its email, where its password is, and where a password
    reset code goes. Never the password itself."""
    file = _root() / freellm.ADMIN_FILE
    try:
        email = json.loads(file.read_text(encoding="utf-8")).get("email")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(email, str):
        return None
    return {"email": email, "password_file": str(file), "reset_code": log_place()}


def account_text() -> str | None:
    """The install's note about the dashboard account, for the terminal."""
    acc = account()
    if acc is None:
        return None
    where = (acc["reset_code"] or {}).get("where") or "FreeLLMAPI's log"
    return (f"FreeLLMAPI's dashboard account is {acc['email']}; its password is in {acc['password_file']}, which only "
            f"you can read. A password reset code from its sign-in page appears in {where}.")


def _tail(path: Path, lines: int) -> list[str]:
    with path.open("rb") as handle:  # opened per request, so Windows can still rotate it
        handle.seek(0, os.SEEK_END)
        handle.seek(max(0, handle.tell() - 256 * 1024))
        return handle.read().decode("utf-8", errors="replace").splitlines()[-lines:]


def logs(*, run: Callable = subprocess.run, lines: int = LOG_LINES) -> dict:
    """The managed service's last log lines, with key shapes masked."""
    place = log_place()
    if kind() != "managed" or place is None:
        return {"available": False, "reason": "Only a FreeLLMAPI that Polytropos runs as a service has a log here.",
                "lines": []}
    try:
        if place["kind"] == "file":
            text = _tail(Path(place["where"]), lines)
        else:
            res = run(["journalctl", "--user", "-u", SYSTEMD_UNIT, "-n", str(lines), "--no-pager", "-o", "cat"],
                      capture_output=True, text=True, timeout=10, check=False)
            text = (res.stdout or "").splitlines()[-lines:]
    except FileNotFoundError:
        return {"available": False, "where": place["where"], "lines": [],
                "reason": "The service has written no log yet." if place["kind"] == "file" else
                "journalctl is not available."}
    except (OSError, subprocess.SubprocessError) as error:
        return {"available": False, "reason": f"The log could not be read ({type(error).__name__}).",
                "where": place["where"], "lines": []}
    return {"available": True, "where": place["where"], "lines": [mask(line) for line in text]}


def _explorer() -> str:
    return str(Path(os.environ.get("SystemRoot") or r"C:\Windows") / "explorer.exe")


def _detached(argv: list[str], popen: Callable, env: dict | None = None) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, env=env,
          **({"creationflags": flags} if sys.platform == "win32" else {"start_new_session": True}))


def start(*, services: ServiceManager | None = None, popen: Callable = subprocess.Popen,
          run: Callable = subprocess.run) -> dict:
    """Start (or restart) FreeLLMAPI: the service Polytropos runs, or the desktop app on Windows and macOS."""
    found = kind()
    if found == "managed":
        try:
            fl = freellm.FreeLLM(services=services)
            if fl.detect().is_freellmapi:  # it booted with its declarative config: a restart must not apply it again
                fl.settle_config()
            fl.ensure_config()  # the service boots only with its declarative config
            (services or ServiceManager()).start()
        except Exception as error:  # launchctl or systemctl refused: their message, never a traceback
            raise Problem(500, f"The service did not start: {mask(str(error))[:300]}")
        return {"ok": True, "message": "FreeLLMAPI is starting."}
    if sys.platform == "win32":
        app = windows_app()
        if app["kind"] is None:
            raise Problem(409, "FreeLLMAPI's desktop app is not installed.", fix="freellmapi.install_store")
        argv = [_explorer(), "shell:AppsFolder\\" + app["aumid"]] if app["kind"] == "store" else [app["exe"]]
        try:  # the third-party .exe gets no keys from Hermes's environment; explorer.exe is the system's own program
            _detached(argv, popen, None if app["kind"] == "store" else programs.child_env())
        except OSError as error:
            raise Problem(500, f"FreeLLMAPI did not start ({type(error).__name__}).")
        return {"ok": True, "message": "FreeLLMAPI is starting. Its tray icon can hide in the overflow area next to "
                                       "the clock."}
    if sys.platform == "darwin" and found == "desktop":
        res = run(["open", "-a", "FreeLLMAPI"], capture_output=True, text=True, timeout=30, check=False)
        if res.returncode != 0:
            raise Problem(500, "macOS could not open FreeLLMAPI.")
        return {"ok": True, "message": "FreeLLMAPI is starting."}
    raise Problem(409, "Polytropos cannot start this FreeLLMAPI. Start it the way you installed it.")


def stop_hint() -> str:
    """The command that stops the service by hand."""
    if sys.platform == "darwin":
        return f"launchctl bootout gui/{os.getuid()}/{LAUNCHD_LABEL}"
    return f"systemctl --user stop {SYSTEMD_UNIT}"


def stop(*, services: ServiceManager | None = None, fl: freellm.FreeLLM | None = None) -> dict:
    if kind() != "managed":
        raise Problem(409, "Only a FreeLLMAPI that Polytropos runs as a service can be stopped here.")
    try:
        # launchctl bootout and systemctl --user stop can fail without a word (no GUI domain, no user bus), so this
        # waits until FreeLLMAPI's port is free, as an update does
        (fl or freellm.FreeLLM(services=services))._stop()
    except freellm.BuildError:
        raise Problem(500, f"FreeLLMAPI still runs. Stop it by hand: {stop_hint()}")
    except Exception as error:
        raise Problem(500, f"The service did not stop: {mask(str(error))[:300]}")
    return {"ok": True, "message": "FreeLLMAPI stopped. Cloud turns fail until it runs again."}


def restart(*, services: ServiceManager | None = None) -> dict:
    if kind() != "managed":
        raise Problem(409, "Only a FreeLLMAPI that Polytropos runs as a service can be restarted here.")
    return start(services=services)  # ServiceManager.start restarts a running service


def startup_folder() -> Path:
    return (Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
            / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")


def _run_key_mentions(needle: str) -> bool | None:
    """Whether a value under HKCU\\...\\Run names the program, where Electron's login item lives; None: unknown."""
    try:
        import winreg
    except ImportError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            index = 0
            while True:
                try:
                    _, value, _ = winreg.EnumValue(key, index)
                except OSError:
                    return False
                if needle in str(value).lower():
                    return True
                index += 1
    except OSError:
        return None


def login_start(app: dict | None = None, *, run_key: Callable[[str], bool | None] = _run_key_mentions) -> dict | None:
    """Whether FreeLLMAPI starts when the user signs in to Windows. The .exe uses its own tray switch (a Run key); the
    Store build's switch probably does nothing (electron/electron#42016), so it needs a Startup-folder shortcut."""
    if sys.platform != "win32":
        return None
    app = app or windows_app()
    if app["kind"] is None:
        return None
    shortcut = (startup_folder() / STARTUP_LINK).is_file()
    if app["kind"] == "store":
        return {"kind": "store", "enabled": shortcut, "fix": None if shortcut else "freellmapi.login_start"}
    found = run_key("freellmapi.exe")
    return {"kind": "exe", "enabled": True if shortcut else found, "fix": None,
            "how": LOGIN_START_HOW}


def _ps(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"  # a PowerShell literal: nothing inside it runs


def enable_login_start(*, run: Callable = subprocess.run) -> dict:
    """Put a shortcut to the Store app in the user's Startup folder."""
    if sys.platform != "win32":
        raise Problem(409, "This sets up start at login on Windows only.")
    app = windows_app()
    if app["kind"] != "store":
        raise Problem(409, LOGIN_START_HOW if app["kind"] == "exe"
                      else "FreeLLMAPI's desktop app is not installed.")
    link = startup_folder() / STARTUP_LINK
    target = "shell:AppsFolder\\" + app["aumid"]
    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({_ps(str(link))}); "
              f"$s.TargetPath = {_ps(_explorer())}; $s.Arguments = {_ps(target)}; $s.Save()")
    try:
        link.parent.mkdir(parents=True, exist_ok=True)
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
             base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
            capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise Problem(500, f"Windows did not create the shortcut ({type(error).__name__}).")
    if not link.is_file():
        raise Problem(500, "Windows did not create the shortcut.")
    return {"ok": True, "message": "FreeLLMAPI now starts when you sign in to Windows."}


def install_store(*, run: Callable = subprocess.run, which: Callable[[str], str | None] = shutil.which) -> dict:
    """Install the Store app with winget. The action asks for consent first: winget accepts the Store's terms."""
    if sys.platform != "win32":
        raise Problem(409, "The Microsoft Store install is for Windows.")
    if windows_app()["kind"]:
        return {"ok": True, "message": "FreeLLMAPI's desktop app is already installed."}
    winget = which("winget")
    if not winget:
        raise Problem(409, f"winget is not available. Install FreeLLMAPI from the Microsoft Store: {STORE_URL}",
                      url=STORE_URL)
    argv = [winget, "install", "--id", STORE_PRODUCT_ID, "--source", "msstore", "--exact",
            "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]
    try:
        res = run(argv, capture_output=True, text=True, timeout=900, check=False)
    except subprocess.TimeoutExpired:
        raise Problem(504, "winget did not finish within 15 minutes.")
    except OSError as error:
        raise Problem(500, f"winget did not start ({type(error).__name__}).")
    output = mask((res.stdout or "") + "\n" + (res.stderr or "")).replace("\r", "\n")
    tail = [line.strip() for line in output.splitlines() if line.strip()][-12:]
    if res.returncode != 0 and not windows_app()["kind"]:
        raise Problem(502, "winget could not install FreeLLMAPI.", output=tail, url=STORE_URL)
    return {"ok": True, "message": "FreeLLMAPI is installed. Start it, then connect.", "output": tail}


def info(*, services: ServiceManager | None = None) -> dict:
    """The Service part of the FreeLLMAPI view."""
    found = kind()
    out: dict[str, Any] = {"kind": found, "platform": platform_name(), "installed": found is not None,
                           "managed": None, "windows": None, "desktop": desktop_settings()}
    if found == "managed":
        services = services or ServiceManager()
        try:
            running = services.is_running()
        except Exception:  # launchctl or systemctl missing: unknown, not a crash
            running = None
        tag, pinned = freellm.FreeLLM(services=services).current_tag() or None, pinned_tag()
        out["managed"] = {"tag": tag, "pinned": pinned, "update": bool(tag and pinned and tag != pinned),
                          "running": running, "log": log_place(), "account": account()}
    if sys.platform == "win32":
        app = windows_app()
        out["windows"] = {"app": app["kind"], "login_start": login_start(app), "store_url": STORE_URL,
                          "winget": shutil.which("winget") is not None, "smart_app_control": SMART_APP_CONTROL}
    return out
