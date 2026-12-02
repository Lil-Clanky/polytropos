"""The Desktop's live parts and the TUI widget in node: dk_smoke.mjs renders every part P2-desktop adds to plugin.js,
with stand-ins for React and the SDK that keep state, run effects and take clicks; dk_tui.mjs reads a profile's router
files as the TUI widget does and draws its card. Both need node on PATH and skip without it."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
WIDGET = ROOT / "plugins" / "polytropos" / "tui" / "polytropos.mjs"
DATA = Path(__file__).resolve().parent / "data" / "desktop"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not on PATH")


def _node(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([NODE, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=120)


@needs_node
def test_every_live_part_renders_and_acts(tmp_path):
    source = PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", "./dk_react.mjs"), ("@hermes/plugin-sdk", "./dk_sdk.mjs")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for name in ("dk_react.mjs", "dk_sdk.mjs", "dk_smoke.mjs"):
        shutil.copyfile(DATA / name, tmp_path / name)
    done = _node("dk_smoke.mjs", cwd=tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "desktop dk smoke ok" in done.stdout


@needs_node
def test_the_tui_widget_reads_the_profiles_router_files_and_draws_its_card(tmp_path):
    (tmp_path / "files").mkdir()
    done = _node(str(DATA / "dk_tui.mjs"), str(WIDGET), str(tmp_path / "files"), cwd=tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "tui widget ok" in done.stdout
