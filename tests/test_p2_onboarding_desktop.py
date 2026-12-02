"""p2-onboarding in the Desktop half: tests/data/desktop/p2-onboarding.mjs runs plugin.js with the stand-ins for React
and the SDK of test_desktop_build.py. Needs node on PATH and skips without it."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
STAND_INS = Path(__file__).resolve().parent / "data" / "desktop"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not on PATH")
def test_the_desktop_half_marks_its_step_and_reminds_of_setup(tmp_path):
    source = PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", "./react.mjs"), ("@hermes/plugin-sdk", "./sdk.mjs")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for name in ("react.mjs", "sdk.mjs", "p2-onboarding.mjs"):
        shutil.copyfile(STAND_INS / name, tmp_path / name)
    done = subprocess.run([NODE, "p2-onboarding.mjs"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "p2-onboarding desktop smoke ok" in done.stdout
