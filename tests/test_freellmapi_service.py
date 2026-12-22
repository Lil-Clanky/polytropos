"""FreeLLMAPI on this machine: the kind that runs it, the Windows desktop app (with every Windows call mocked), the
managed service's log and account, the declarative config of a new install, and what install and the doctor say."""

import argparse
import base64
import json
import os
import re
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from polytropos import cli, freellm
from polytropos import doctor as d
from polytropos import freellmapi_api as fl
from polytropos import freellmapi_service as svc
from polytropos._shared import paths
from polytropos.freellm import Detected, FreeLLM, Pin
from polytropos.freellmapi_providers import OFF_BY_DEFAULT
from polytropos.programs import load_lock
from polytropos.state import State, load_state, save_state, set_mode

ROOT = Path(__file__).resolve().parent.parent
LOCK = load_lock(ROOT / "versions.lock")
AUMID = "TashAhmed.FreeLLMAPI_8wekyb3d8bbwe!FreeLLMAPI"
posix = pytest.mark.skipif(sys.platform == "win32", reason="a managed release is a symlink")


def windows(monkeypatch, tmp_home):
    monkeypatch.setattr(svc.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_home / "AppData" / "Roaming"))
    return tmp_home / "AppData" / "Local"


def store_app(local: Path) -> None:
    (local / "Packages" / AUMID.split("!")[0]).mkdir(parents=True)


def mode(name: str) -> None:
    state = State()
    set_mode(state, "freellmapi", name)
    save_state(state)


def desktop_config(tmp_home, monkeypatch, data: dict) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))
    # where paths.freellmapi_desktop_configs looks on the platform in force now: set sys.platform before calling this
    base = tmp_home / "Library" / "Application Support" if sys.platform == "darwin" else tmp_home / ".config"
    config = base / "FreeLLMAPI" / "config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(data), encoding="utf-8")
    return config


# --- the Windows desktop app

def test_the_windows_app_is_the_store_package_or_the_exe(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    assert svc.windows_app() == {"kind": None, "aumid": None, "exe": None}
    local = windows(monkeypatch, tmp_home)
    assert svc.windows_app()["kind"] is None and svc.kind() is None  # not installed
    exe = local / "Programs" / "FreeLLMAPI" / "FreeLLMAPI.exe"  # NSIS, per user
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    assert svc.windows_app() == {"kind": "exe", "aumid": None, "exe": str(exe)}
    (local / "Packages" / "TashAhmed.FreeLLMAPI_bad name").mkdir(parents=True)  # not a package family name
    assert svc.windows_app()["kind"] == "exe"
    store_app(local)
    assert svc.windows_app() == {"kind": "store", "aumid": AUMID, "exe": None}
    assert svc.kind() == "desktop"


def test_start_opens_the_app_the_way_windows_does(tmp_home, monkeypatch):
    local = windows(monkeypatch, tmp_home)
    monkeypatch.setenv("SystemRoot", "C:\\Windows")
    started = []
    popen = lambda argv, **kw: started.append((argv, kw))  # noqa: E731
    with pytest.raises(svc.Problem) as missing:
        svc.start(popen=popen)
    assert missing.value.status == 409 and missing.value.extra == {"fix": "freellmapi.install_store"}
    exe = local / "Programs" / "FreeLLMAPI" / "FreeLLMAPI.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-profile-key")  # Hermes loads the profile's .env into its own
    assert svc.start(popen=popen)["ok"] is True
    argv, kw = started[-1]
    assert argv == [str(exe)] and kw["env"]["PATH"] == os.environ["PATH"] and "OPENROUTER_API_KEY" not in kw["env"]
    store_app(local)
    assert svc.start(popen=popen)["ok"] is True
    argv, kw = started[-1]
    assert argv[0].endswith("explorer.exe") and argv[1] == f"shell:AppsFolder\\{AUMID}"
    assert "creationflags" in kw and kw["stdin"] == svc.subprocess.DEVNULL
    with pytest.raises(svc.Problem):
        svc.stop()  # only the service Polytropos runs
    with pytest.raises(svc.Problem):
        svc.restart()


def test_the_store_install_runs_winget_only_after_consent(tmp_home, monkeypatch):
    with pytest.raises(fl.Problem) as ask:
        fl.run_action("freellmapi.install_store", tmp_home, {})
    assert ask.value.status == 400 and "accepts the Microsoft Store's terms" in ask.value.extra["confirm"]
    assert fl.ACTIONS["freellmapi.install_store"].long is True
    windows(monkeypatch, tmp_home)
    ran = []

    def winget(argv, **kw):
        ran.append(argv)
        return SimpleNamespace(returncode=0, stdout="Found FreeLLMAPI [9PBN6G8K2B7F]\r\nToken sk-abcdefgh12345678\n",
                               stderr="")
    result = svc.install_store(run=winget, which=lambda name: "C:\\winget.exe")
    assert ran == [["C:\\winget.exe", "install", "--id", "9PBN6G8K2B7F", "--source", "msstore", "--exact",
                    "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"]]
    assert result["ok"] is True and "Token [redacted]" in result["output"]
    with pytest.raises(svc.Problem) as no_winget:
        svc.install_store(run=winget, which=lambda name: None)
    assert no_winget.value.status == 409 and no_winget.value.extra["url"] == svc.STORE_URL
    with pytest.raises(svc.Problem) as failed:
        svc.install_store(run=lambda argv, **kw: SimpleNamespace(returncode=1, stdout="", stderr="0x8a15000f"),
                          which=lambda name: "winget")
    assert failed.value.status == 502 and failed.value.extra["output"] == ["0x8a15000f"]
    monkeypatch.setattr(svc.sys, "platform", "darwin")
    with pytest.raises(svc.Problem):
        svc.install_store(run=winget, which=lambda name: "winget")
    assert len(ran) == 1


def test_start_at_login_needs_a_startup_shortcut_for_the_store_app(tmp_home, monkeypatch):
    local = windows(monkeypatch, tmp_home)
    monkeypatch.setenv("SystemRoot", "C:\\Windows")
    store_app(local)
    assert svc.login_start() == {"kind": "store", "enabled": False, "fix": "freellmapi.login_start"}
    scripts = []

    def powershell(argv, **kw):
        scripts.append(base64.b64decode(argv[-1]).decode("utf-16-le"))
        (svc.startup_folder() / svc.STARTUP_LINK).write_bytes(b"lnk")  # what WScript.Shell's Save() does
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    assert svc.enable_login_start(run=powershell)["ok"] is True
    assert f"'shell:AppsFolder\\{AUMID}'" in scripts[0] and "CreateShortcut('" in scripts[0]
    assert svc.login_start() == {"kind": "store", "enabled": True, "fix": None}
    (svc.startup_folder() / svc.STARTUP_LINK).unlink()
    with pytest.raises(svc.Problem) as nothing:
        svc.enable_login_start(run=lambda argv, **kw: SimpleNamespace(returncode=1, stdout="", stderr=""))
    assert nothing.value.status == 500
    exe = {"kind": "exe", "aumid": None, "exe": "C:\\FreeLLMAPI.exe"}
    assert svc.login_start(exe, run_key=lambda needle: needle == "freellmapi.exe") == {
        "kind": "exe", "enabled": True, "fix": None, "how": svc.LOGIN_START_HOW}
    assert svc.login_start(exe, run_key=lambda needle: None)["enabled"] is None  # the registry could not be read
    monkeypatch.setattr(svc.sys, "platform", "linux")
    assert svc.login_start() is None


def test_powershell_literals_cannot_run_anything():
    assert svc._ps("C:\\Users\\O'Brien\\x.lnk") == "'C:\\Users\\O''Brien\\x.lnk'"


def test_the_service_part_on_windows(tmp_home, monkeypatch):
    local = windows(monkeypatch, tmp_home)
    monkeypatch.setattr(svc.shutil, "which", lambda name: None)
    store_app(local)
    info = svc.info()
    assert info["kind"] == "desktop" and info["installed"] is True and info["managed"] is None
    assert info["windows"] == {"app": "store", "login_start": {"kind": "store", "enabled": False,
                                                               "fix": "freellmapi.login_start"},
                               "store_url": svc.STORE_URL, "winget": False, "smart_app_control": svc.SMART_APP_CONTROL}
    assert "Smart App Control" in svc.SMART_APP_CONTROL and "\u2014" not in svc.SMART_APP_CONTROL


# --- macOS and Linux

def test_kind_follows_the_service_the_desktop_app_or_the_state(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))
    assert svc.kind() is None and svc.desktop_settings() is None
    mode("external")
    assert svc.kind() == "external"
    config = desktop_config(tmp_home, monkeypatch, {"port": 31416, "lanAccess": True})
    assert svc.kind() == "desktop"
    assert svc.desktop_settings() == {"port": 31416, "lan_access": True, "config": str(config)}
    assert paths.freellmapi_port() == 31416  # [72]: the app's own port, no second FreeLLMAPI
    mode("managed")
    assert svc.kind() == "managed"
    monkeypatch.setattr(svc.sys, "platform", "darwin")
    mode("external")
    assert svc.kind() == "external"  # the Linux config does not count on macOS
    mac = tmp_home / "Library" / "Application Support" / "FreeLLMAPI" / "config.json"
    mac.parent.mkdir(parents=True)
    mac.write_text('{"lanAccess": false}', encoding="utf-8")
    assert svc.kind() == "desktop" and svc.desktop_settings()["port"] is None
    assert paths.freellmapi_port() == paths.FREELLMAPI_DESKTOP_PORT


@posix
def test_the_managed_service_keeps_port_3001_next_to_a_desktop_app(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    desktop_config(tmp_home, monkeypatch, {"port": 31416})
    root = paths.data_dir() / "freellmapi"
    (root / "releases" / "v0.16.36").mkdir(parents=True)
    (root / "current").symlink_to(root / "releases" / "v0.16.36")
    assert paths.freellmapi_port() == 3001 and svc.kind() == "managed"
    services = SimpleNamespace(is_running=lambda: True)
    info = svc.info(services=services)
    assert info["managed"]["tag"] == "v0.16.36" and info["managed"]["pinned"] == LOCK["freellmapi"]["tag"]
    assert info["managed"]["running"] is True and info["managed"]["log"]["kind"] == "journal"
    assert info["managed"]["update"] == (LOCK["freellmapi"]["tag"] != "v0.16.36")


def test_starting_the_service_restores_a_missing_declarative_config(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    mode("managed")
    root = paths.data_dir() / "freellmapi"
    (root / "data").mkdir(parents=True)
    (root / "data" / "freeapi.db").write_bytes(b"SQLite")
    monkeypatch.setattr(freellm, "_default_get", lambda url, headers: (0, b""))  # nothing answers on its port
    started = []
    services = SimpleNamespace(start=lambda: started.append(True), is_running=lambda: False)
    assert svc.start(services=services)["ok"] is True
    assert started == [True] and json.loads((root / freellm.DECLARATIVE_CONFIG).read_text()) == {}

    def refused():
        raise RuntimeError("Failed to restart polytropos-freellmapi.service: Bearer abcdefgh12345678abcdefgh")
    with pytest.raises(svc.Problem) as failed:
        svc.start(services=SimpleNamespace(start=refused, is_running=lambda: False))
    assert failed.value.status == 500 and "abcdefgh12345678" not in str(failed.value)
    assert "Failed to restart" in str(failed.value)


def test_start_and_restart_settle_the_declarative_config_of_a_service_that_answers(tmp_home, monkeypatch):
    """A service that answers applied the file when it booted. The boot that start or restart causes gets {}, so it
    does not turn off again a provider the user turned on since. While nothing answers, no boot applied it yet."""
    monkeypatch.setattr(svc.sys, "platform", "linux")
    mode("managed")
    config = paths.data_dir() / "freellmapi" / freellm.DECLARATIVE_CONFIG
    freellm.write_private(config, {"keys": [{"platform": p, "enabled": False} for p in OFF_BY_DEFAULT]})
    booted = []
    services = SimpleNamespace(start=lambda: booted.append(json.loads(config.read_text())), is_running=lambda: True)
    monkeypatch.setattr(freellm, "_default_get", lambda url, headers: (0, b""))  # it still boots
    assert svc.start(services=services)["ok"] is True and booted[-1]["keys"]
    monkeypatch.setattr(freellm, "_default_get", lambda url, headers: (200, b'{"data": []}'))
    assert svc.restart(services=services)["ok"] is True and booted[-1] == {}


def test_stop_says_so_when_freellmapi_still_runs(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    mode("managed")
    quiet = SimpleNamespace(stop=lambda: None, is_running=lambda: True)  # systemctl --user could not reach the bus
    still = FreeLLM(root=tmp_home / "fl", node="node", services=quiet, http_get=lambda url, headers: (200, b"{}"))
    still.stop_timeout = 0
    with pytest.raises(svc.Problem) as running:
        svc.stop(fl=still)
    assert running.value.status == 500 and "systemctl --user stop polytropos-freellmapi.service" in str(running.value)
    gone = FreeLLM(root=tmp_home / "fl", node="node", services=quiet, http_get=lambda url, headers: (0, b""))
    assert svc.stop(fl=gone)["ok"] is True


def test_the_service_command_does_what_the_tab_does(tmp_home, monkeypatch, capsys):
    parser = argparse.ArgumentParser()
    cli.setup_parser(parser)

    def service(*argv):
        return cli.handle(parser.parse_args(["service", *argv]), cli.Effects(ask=lambda q: pytest.fail(q)))
    monkeypatch.setattr(svc.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))  # no desktop app either
    assert service("stop") == 1 and "Only a FreeLLMAPI that Polytropos runs" in capsys.readouterr().out
    assert service("logs") == 1 and "has a log here" in capsys.readouterr().out
    monkeypatch.setattr(svc, "restart", lambda: {"ok": True, "message": "FreeLLMAPI is starting."})
    monkeypatch.setattr(svc, "logs", lambda: {"available": True, "where": "w", "lines": ["one", "two"]})
    assert service("restart") == 0 and capsys.readouterr().out == "FreeLLMAPI is starting.\n"
    assert service("logs") == 0 and capsys.readouterr().out == "one\ntwo\n"
    with pytest.raises(SystemExit):
        parser.parse_args(["service", "delete"])


def test_the_log_is_the_managed_services_with_keys_masked(tmp_home, monkeypatch):
    monkeypatch.setattr(svc.sys, "platform", "linux")
    assert svc.logs()["available"] is False  # not ours
    mode("managed")
    journal = ["FreeLLMAPI listening on 127.0.0.1:3001", "auth: Bearer freellmapi-" + "ab12" * 12,
               "upstream key gsk_" + "x" * 30 + " refused", "  Password-reset code: K7Q2M9X4PA"]
    asked = []

    def journalctl(argv, **kw):
        asked.append(argv)
        return SimpleNamespace(returncode=0, stdout="\n".join(journal) + "\n", stderr="")
    got = svc.logs(run=journalctl)
    assert asked == [["journalctl", "--user", "-u", "polytropos-freellmapi.service", "-n", "200", "--no-pager",
                      "-o", "cat"]]
    assert got["available"] is True and got["where"].startswith("journalctl --user -u")
    assert got["lines"] == ["FreeLLMAPI listening on 127.0.0.1:3001", "auth: Bearer [redacted]",
                            "upstream key [redacted] refused", "  Password-reset code: K7Q2M9X4PA"]  # [79]

    def missing(argv, **kw):
        raise FileNotFoundError(argv[0])
    assert svc.logs(run=missing)["reason"] == "journalctl is not available."
    monkeypatch.setattr(svc.sys, "platform", "darwin")
    assert svc.logs()["reason"] == "The service has written no log yet."
    log = paths.state_dir() / "freellmapi.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(f"line {n}\n" for n in range(300)) + "key sk-" + "z" * 20 + "\n", encoding="utf-8")
    lines = svc.logs()["lines"]
    assert len(lines) == svc.LOG_LINES and lines[0] == "line 101" and lines[-1] == "key [redacted]"


# --- the declarative config of a new managed install

ZOD_EMAIL = re.compile(r"^(?!\.)(?!.*\.\.)([A-Za-z0-9_'+\-\.]*)[A-Za-z0-9_+-]@([A-Za-z0-9][A-Za-z0-9\-]*\.)+[A-Za-z]{2,}$")


def test_a_new_install_gets_an_account_and_keeps_the_logging_providers_off(tmp_home):
    f = FreeLLM(root=paths.data_dir() / "freellmapi", node="node")
    path = f.ensure_config()
    config = json.loads(path.read_text())
    admin = json.loads((f.root / freellm.ADMIN_FILE).read_text())
    assert config == {"admin": admin, "keys": [{"platform": p, "enabled": False} for p in OFF_BY_DEFAULT]}
    assert admin["email"] == freellm.ADMIN_EMAIL and ZOD_EMAIL.match(admin["email"])  # FreeLLMAPI's zod check
    assert len(admin["password"]) >= 8  # its minimum
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == stat.S_IMODE((f.root / freellm.ADMIN_FILE).stat().st_mode) == 0o600
    assert f.ensure_config() == path and json.loads(path.read_text()) == config  # kept
    text = svc.account_text()
    assert freellm.ADMIN_EMAIL in text and "reset code" in text and admin["password"] not in text
    assert svc.account()["email"] == freellm.ADMIN_EMAIL and "password" not in svc.account()
    f.settle_config()  # after the first boot: a later boot must not turn a provider off again
    assert json.loads(path.read_text()) == {}
    f.settle_config()
    assert json.loads(path.read_text()) == {}


def test_an_existing_database_keeps_its_account_and_providers(tmp_home):
    f = FreeLLM(root=tmp_home / "fl", node="node")
    (f.root / "data").mkdir(parents=True)
    (f.root / "data" / "freeapi.db").write_bytes(b"SQLite")  # adopted, or installed before
    assert json.loads(f.ensure_config().read_text()) == {}
    assert not (f.root / freellm.ADMIN_FILE).exists()


# --- install and the doctor

class FakeFreeLLM:
    def __init__(self, tmp_home, tag=""):
        self.tag, self.pins = tag, []
        self.services = SimpleNamespace(path=lambda: tmp_home / "service.unit")
        self.root = tmp_home / "fl"  # no current link on disk, so install builds

    def detect(self):
        return Detected(listening=False, is_freellmapi=False, healthy=False, managed=False)

    def current_tag(self):
        return self.tag

    def install(self, pin):
        self.pins.append(pin)
        self.services.path().write_text("unit")
        freellm.write_private(paths.data_dir() / "freellmapi" / freellm.ADMIN_FILE,
                              {"email": freellm.ADMIN_EMAIL, "password": "s3cret-password-value"})


def install(fake, monkeypatch, platform="linux", http_get=lambda url, headers: (0, b"")):
    monkeypatch.setattr(cli.sys, "platform", platform)
    monkeypatch.setattr(cli.platform, "machine", lambda: "AMD64" if platform == "win32" else "x86_64")
    parser = argparse.ArgumentParser()
    cli.setup_parser(parser)
    fx = cli.Effects(run=lambda *a, **kw: pytest.fail("ran a command"), ask=lambda q: pytest.fail(q), freellm=fake,
                     http_get=http_get)
    return cli.handle(parser.parse_args(["install", "--only", "freellmapi"]), fx)


def test_install_in_wsl_uses_the_windows_app_that_answers_through_mirrored_networking(tmp_home, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))  # no config.json of the app on this side
    asked = []

    def app(url, headers):
        asked.append(url)
        return 401, b'{"error": {"message": "Invalid API key"}}'
    fake = FakeFreeLLM(tmp_home)
    assert install(fake, monkeypatch, http_get=app) == 0
    assert fake.pins == [] and load_state().shared["freellmapi"]["mode"] == "external"
    assert asked == [f"http://127.0.0.1:{cli.DESKTOP_PORT}/v1/models"]
    out = capsys.readouterr().out
    assert "mirrored networking" in out and f"give it http://127.0.0.1:{cli.DESKTOP_PORT} as" in out
    assert install(FakeFreeLLM(tmp_home, tag="v0.16.36"), monkeypatch, http_get=app) == 0  # a service of ours stays
    assert "mirrored" not in capsys.readouterr().out


def test_install_uses_the_desktop_app_instead_of_a_second_freellmapi(tmp_home, monkeypatch, capsys):
    monkeypatch.setattr(cli.sys, "platform", "linux")  # as install() below, so the app's config is where Linux looks
    desktop_config(tmp_home, monkeypatch, {"port": 31416})
    fake = FakeFreeLLM(tmp_home)
    assert install(fake, monkeypatch) == 0
    assert fake.pins == [] and load_state().shared["freellmapi"]["mode"] == "external"
    out = capsys.readouterr().out
    assert "desktop app is installed here" in out and "127.0.0.1:31416." in out
    assert install(FakeFreeLLM(tmp_home, tag="v0.16.36"), monkeypatch) == 0  # ours stays ours: not the app's
    assert "desktop app" not in capsys.readouterr().out


def test_install_says_where_the_dashboard_account_and_its_reset_code_are(tmp_home, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))
    fake = FakeFreeLLM(tmp_home)
    assert install(fake, monkeypatch) == 0
    assert fake.pins == [Pin(LOCK["freellmapi"]["tag"], LOCK["freellmapi"]["commit"])]
    out = capsys.readouterr().out
    assert f"dashboard account is {freellm.ADMIN_EMAIL}" in out and "reset code" in out
    assert "s3cret-password-value" not in out


def test_install_on_windows_recommends_the_store_app(tmp_home, monkeypatch, capsys):
    assert install(SimpleNamespace(), monkeypatch, "win32") == 0
    out = capsys.readouterr().out
    for part in ("https://apps.microsoft.com/detail/9PBN6G8K2B7F", "Smart App Control", "More info, then Run anyway",
                 "skip the .zip", "overflow area", "Copy Key", "Start at login"):
        assert part in out
    assert "\u2014" not in cli.WINDOWS_FREELLMAPI + cli.DESKTOP_FREELLMAPI


@pytest.fixture
def ctx(tmp_home):
    home = tmp_home / ".hermes"
    (home / "plugins").mkdir(parents=True)
    return d.DoctorContext(hermes_home=home, home=tmp_home, platform="linux", lock=LOCK, pack={"plugins": []},
                           run=lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr=""),
                           http_get=lambda url, headers: (0, b""), hermes_version="0.23.2")


def test_the_doctor_says_how_to_start_this_freellmapi(ctx, tmp_home, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_home / ".config"))
    assert d.check_freellmapi(ctx)[0].fix == "hermes polytropos install --only freellmapi"
    desktop_config(tmp_home, monkeypatch, {"port": 31416})
    if sys.platform != "win32":
        assert d.check_freellmapi(ctx)[0].fix == "Open FreeLLMAPI's desktop app"
    ctx.platform = "win32"
    assert "Microsoft Store" in d.check_freellmapi(ctx)[0].fix


@posix
def test_the_doctor_starts_the_service_by_hand_when_polytropos_runs_it(ctx):
    root = paths.data_dir() / "freellmapi"
    (root / "releases" / "v0.16.36").mkdir(parents=True)
    (root / "current").symlink_to(root / "releases" / "v0.16.36")
    assert d.check_freellmapi(ctx)[0].fix == "systemctl --user restart polytropos-freellmapi.service"


def test_the_doctor_says_why_freellmapi_is_not_ready(ctx, monkeypatch):
    monkeypatch.setenv("FREELLMAPI_API_KEY", "freellmapi-doctor-key")

    def get(url, headers):
        if url.endswith("/readyz"):
            return 503, json.dumps({"status": "unavailable", "reason": reason}).encode()
        return 200, b'{"data": []}'
    ctx.http_get = get
    for reason, text in (("no_upstreams_configured", "it has no provider keys"),
                         ("all_upstreams_rate_limited", "every provider is rate limited"), ("new_reason", "not ready")):
        ok, warn = d.check_freellmapi(ctx)
        assert ok.status == "ok" and warn.status == "warn" and text in warn.label
