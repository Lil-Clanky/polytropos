"""p2-onboarding in the Desktop half: tests/data/desktop/p2-onboarding.mjs runs plugin.js with the stand-ins for React
and the SDK of test_desktop_build.py, and p2-onboarding-setup.mjs with those of test_p2_desktop_ui.py, whose hooks keep
state, for the page's welcome and Setup tab. The node tests need node on PATH and skip without it."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
STAND_INS = Path(__file__).resolve().parent / "data" / "desktop"
SRC = ROOT / "plugins" / "polytropos"
NODE = shutil.which("node")


def _run(tmp_path: Path, react: str, sdk: str, script: str) -> str:
    source = PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", f"./{react}"), ("@hermes/plugin-sdk", f"./{sdk}")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for name in (react, sdk, script):
        shutil.copyfile(STAND_INS / name, tmp_path / name)
    done = subprocess.run([NODE, script], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
    return done.stdout


@pytest.mark.skipif(NODE is None, reason="node is not on PATH")
def test_the_desktop_half_marks_its_step_and_reminds_of_setup(tmp_path):
    assert "p2-onboarding desktop smoke ok" in _run(tmp_path, "react.mjs", "sdk.mjs", "p2-onboarding.mjs")


@pytest.mark.skipif(NODE is None, reason="node is not on PATH")
def test_the_desktop_page_has_the_welcome_and_the_setup_checklist(tmp_path):
    assert "p2-onboarding setup smoke ok" in _run(tmp_path, "dk_react.mjs", "dk_sdk.mjs", "p2-onboarding-setup.mjs")


def _lines(path: Path, name: str) -> list[str]:
    found = re.search(name + r" = (\[.*?\]);", path.read_text(encoding="utf-8"), re.S)
    assert found, f"{name} in {path.name}"
    return json.loads(re.sub(r",\s*\]$", "]", found.group(1)))


def test_the_desktop_welcome_says_what_the_web_welcome_says():
    desktop = _lines(SRC / "desktop" / "src" / "85-onboarding.js", "ONB_LINES")
    assert desktop == _lines(SRC / "dashboard" / "src" / "73-slot-onboarding.js", "OnbLines") and len(desktop) == 3
