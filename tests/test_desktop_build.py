"""The Desktop half: plugin.js is what scripts/build_desktop.py makes of its src files, small enough for every Desktop,
imports only what the Desktop provides, parses as a module, and registers and shows its parts with stand-ins for React
and the SDK. The last two need node on PATH and skip without it."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_desktop

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
STAND_INS = Path(__file__).resolve().parent / "data" / "desktop"
NODE = shutil.which("node")
LIMIT = 512 * 1024  # a Desktop without the readPluginSource bridge reads no more of plugin.js than this
SPECIFIER = re.compile(r"""(?:from\s*|import\s*\(\s*|import\s+)(['"])([^'"]+)\1""")  # the Desktop loader's pattern
needs_node = pytest.mark.skipif(NODE is None, reason="node is not on PATH")


def _node(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([NODE, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60)


def test_plugin_js_is_built_from_src():
    assert PLUGIN.read_text(encoding="utf-8") == build_desktop.build(), "run python scripts/build_desktop.py"


def test_plugin_js_fits_every_desktop():
    assert PLUGIN.stat().st_size < LIMIT


def test_plugin_js_imports_only_react_and_the_sdk():
    found = {m.group(2) for m in SPECIFIER.finditer(PLUGIN.read_text(encoding="utf-8"))}
    assert found == {"react", "@hermes/plugin-sdk"}


def test_src_files_leave_imports_to_the_build(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "00-head.js").write_text('import React from "react";\n', encoding="utf-8")
    monkeypatch.setattr(build_desktop, "DESKTOP", tmp_path)
    with pytest.raises(SystemExit, match="no import or export"):
        build_desktop.build()


@needs_node
def test_plugin_js_parses_as_a_module(tmp_path):
    copy = tmp_path / "plugin.mjs"
    shutil.copyfile(PLUGIN, copy)
    done = _node("--check", str(copy))
    assert done.returncode == 0, done.stderr


@needs_node
def test_plugin_registers_and_shows_its_parts(tmp_path):
    source = PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", "./react.mjs"), ("@hermes/plugin-sdk", "./sdk.mjs")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for name in ("react.mjs", "sdk.mjs", "smoke.mjs"):
        shutil.copyfile(STAND_INS / name, tmp_path / name)
    done = _node("smoke.mjs", cwd=tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "desktop smoke ok" in done.stdout
