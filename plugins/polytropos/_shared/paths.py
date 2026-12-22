"""Directories used by Polytropos, and the port of FreeLLMAPI. Each call reads the environment."""

import hashlib
import json
import os
import sys
from pathlib import Path

FREELLMAPI_DESKTOP_PORT = 31415  # FreeLLMAPI's desktop app, desktop/src/main.ts DEFAULT_PORT
_CONFIG = "FreeLLMAPI/config.json"  # the desktop app's settings under %APPDATA%, desktop/src/config.ts


def build_id(folder: Path) -> tuple[str, float]:
    """A plugin's code as it is on disk: the first 12 hex digits of a SHA-256 over its *.py files and plugin.yaml, by
    relative path, and the newest modification time among them. A file that cannot be read is left out: it never
    raises. The router stamps its traces with it, and the doctor compares, because a version stays the same between
    builds of one release."""
    folder = Path(folder)
    try:
        files = [p for p in folder.rglob("*.py") if "__pycache__" not in p.parts] + [folder / "plugin.yaml"]
    except OSError:
        files = [folder / "plugin.yaml"]
    digest, newest = hashlib.sha256(), 0.0
    for path in sorted(files, key=lambda p: p.relative_to(folder).as_posix()):
        try:
            data, mtime = path.read_bytes(), path.stat().st_mtime
        except OSError:
            continue
        digest.update(path.relative_to(folder).as_posix().encode() + b"\0" + data)
        newest = max(newest, mtime)
    return digest.hexdigest()[:12], newest


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")


def _xdg(var: str, default: str) -> Path:
    if os.environ.get(var):
        return Path(os.environ[var]) / "polytropos"
    # Windows has no XDG folders: data, state and cache share one per-user folder there.
    return (_local_appdata() if sys.platform == "win32" else Path.home() / default) / "polytropos"


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def state_dir() -> Path:
    return _xdg("XDG_STATE_HOME", ".local/state")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def default_hermes_home() -> Path:
    """Hermes's own default (hermes_constants.py): %LOCALAPPDATA%\\hermes on Windows, ~/.hermes elsewhere."""
    return _local_appdata() / "hermes" if sys.platform == "win32" else Path.home() / ".hermes"


def hermes_home() -> Path:
    return Path(os.environ["HERMES_HOME"]) if os.environ.get("HERMES_HOME") else default_hermes_home()


def _saved_port(config: Path) -> int | None:
    try:
        port = json.loads(config.read_text(encoding="utf-8"))["port"]
    except (KeyError, TypeError, ValueError, OSError):  # no file yet, or not the shape config.ts writes
        return None
    return port if type(port) is int and 0 < port < 65536 else None


def freellmapi_desktop_configs() -> list[Path]:
    """The config.json files of FreeLLMAPI's desktop app, the one it reads first in front. Its folder is Electron's
    userData: %APPDATA%\\FreeLLMAPI, ~/Library/Application Support/FreeLLMAPI or ~/.config/FreeLLMAPI."""
    try:
        if sys.platform == "win32":
            # The Store (MSIX) app, identityName TashAhmed.FreeLLMAPI in desktop/electron-builder.yml, reads and writes
            # its own copy of %APPDATA% in its package folder. That copy comes first, so a plain file that an earlier
            # .exe install left does not win; of several packages the newest copy counts.
            stored = sorted(_local_appdata().glob(f"Packages/TashAhmed.FreeLLMAPI_*/LocalCache/Roaming/{_CONFIG}"),
                            key=lambda config: config.stat().st_mtime, reverse=True)
            plain = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / _CONFIG
            return [*stored, plain] if plain.is_file() else stored
        base = (Path.home() / "Library" / "Application Support" if sys.platform == "darwin"
                else Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"))
        return [base / _CONFIG] if (base / _CONFIG).is_file() else []
    except (OSError, RuntimeError):  # an unreadable folder, or no home: this runs when the plugins load
        return []


def freellmapi_port() -> int:
    """3001, where Polytropos runs FreeLLMAPI and where FreeLLMAPI listens when you run it yourself. With FreeLLMAPI's
    desktop app (and no FreeLLMAPI that Polytropos runs) the app's port: it moves to the next free port when its port is
    taken and saves the one it got as "port" in its config.json (config.ts)."""
    try:
        if sys.platform != "win32" and (data_dir() / "freellmapi" / "current").is_symlink():
            return 3001  # Polytropos runs FreeLLMAPI as a service here, also when the desktop app is installed too
    except (OSError, RuntimeError):
        pass
    configs = freellmapi_desktop_configs()
    if not configs:  # no desktop app: a FreeLLMAPI run from its source listens on 3001
        return 3001
    return next((port for config in configs if (port := _saved_port(config))), FREELLMAPI_DESKTOP_PORT)
