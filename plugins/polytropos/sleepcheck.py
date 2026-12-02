"""The doctor's sleep check on Windows and Linux [38]: a machine that sleeps while Hermes's gateway runs in the
background stops receiving messages until someone wakes it. Read-only: the fix is a command to run by hand.
doctor.check_sleep keeps macOS and hands the other platforms here."""

import re
import subprocess

from .doctor import CheckResult

TARGETS = ("sleep.target", "suspend.target", "hibernate.target", "hybrid-sleep.target")
MASK = "sudo systemctl mask " + " ".join(TARGETS)
_SLEEPING = ("suspend", "hibernate", "hybrid-sleep", "suspend-then-hibernate", "sleep")


def check(ctx) -> list[CheckResult]:
    if ctx.platform == "win32":
        return windows(ctx)
    if ctx.platform.startswith("linux"):
        return linux(ctx)
    return []


def _output(ctx, argv: list[str]) -> str | None:
    """The command's output. powercfg writes in the OEM code page, and the labels of a German or French Windows hold
    letters that UTF-8 refuses: they become replacement marks, since only the hexadecimal values count."""
    hidden = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if ctx.platform == "win32" else {}
    try:
        done = ctx.run(argv, capture_output=True, text=True, errors="replace", check=False, timeout=5, **hidden)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return done.stdout or ""


def _windows_gateway(ctx) -> bool:
    """Hermes runs the gateway in the background: its scheduled task's script, or its Startup-folder entry."""
    return any((ctx.hermes_home / "gateway-service").glob("Hermes_Gateway*.cmd")) or any(
        (ctx.home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup")
        .glob("Hermes_Gateway*"))


def standby(text: str) -> tuple[int, int] | None:
    """powercfg's Sleep after, on power and on battery, in seconds. The labels are in the system's language, but the
    values are always the last two hexadecimal numbers, after the minimum, maximum and step."""
    numbers = re.findall(r"0x([0-9a-fA-F]+)", text)
    return (int(numbers[-2], 16), int(numbers[-1], 16)) if len(numbers) >= 5 else None


def windows(ctx) -> list[CheckResult]:
    if not _windows_gateway(ctx):
        return []
    found = standby(_output(ctx, ["powercfg", "/query", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"]) or "")
    if found is None:
        return [CheckResult("info", "Polytropos could not read when Windows goes to sleep",
                            "powercfg gave no answer it understands; check Settings, System, Power")]
    ac, dc = found
    if ac:
        return [CheckResult("warn", f"Windows sleeps after {ac // 60} minutes on power, which stops the gateway from "
                                    "receiving messages", "Messages wait until someone wakes the PC",
                            "powercfg /change standby-timeout-ac 0")]
    battery = f" On battery it sleeps after {dc // 60} minutes." if dc else ""
    return [CheckResult("ok", "Windows does not sleep on power while the gateway runs", battery.strip())]


def _linux_gateway(ctx) -> bool:
    return any((ctx.home / ".config" / "systemd" / "user").glob("hermes-gateway*.service"))


def linux(ctx) -> list[CheckResult]:
    if not _linux_gateway(ctx):
        return []
    states = (_output(ctx, ["systemctl", "is-enabled", *TARGETS]) or "").split()
    if states[:2] == ["masked", "masked"]:  # sleep.target and suspend.target: nothing can suspend the machine
        return [CheckResult("ok", "this machine cannot suspend, so the gateway keeps receiving messages")]
    gnome = (_output(ctx, ["gsettings", "get", "org.gnome.settings-daemon.plugins.power",
                           "sleep-inactive-ac-type"]) or "").strip().strip("'")
    if gnome in _SLEEPING:
        return [CheckResult("warn", "the desktop suspends this machine when it is idle on power, which stops the "
                                    "gateway from receiving messages", "Messages wait until someone wakes it",
                            "gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'")]
    idle = re.search(r'"([\w-]+)"', _output(ctx, ["busctl", "get-property", "org.freedesktop.login1",
                                                  "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
                                                  "IdleAction"]) or "")
    if idle and idle[1] in _SLEEPING:
        return [CheckResult("warn", f"logind {idle[1].replace('-', ' ')}s this machine when it is idle, which stops "
                                    "the gateway from receiving messages", "It needs your password, so run it "
                                                                            "yourself in a terminal", MASK)]
    return [CheckResult("ok", "nothing suspends this machine when it is idle",
                        "A closed laptop lid or the power button still can")]
