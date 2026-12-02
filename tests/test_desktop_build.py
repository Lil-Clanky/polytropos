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


def _src(folder: Path, files: dict) -> Path:
    (folder / "src").mkdir(parents=True)
    for name, text in files.items():
        (folder / "src" / name).write_text(text, encoding="utf-8")
    return folder


def test_src_files_leave_imports_to_the_build(tmp_path):
    desktop = _src(tmp_path, {"00-head.js": 'import React from "react";\n'})
    with pytest.raises(build_desktop.BuildError, match="no import or export"):
        build_desktop.build(desktop, ())


def test_a_shared_dashboard_file_may_not_declare_a_desktop_name(tmp_path, monkeypatch):
    desktop = _src(tmp_path / "desktop", {"00-head.js": "const React = HermesReact;\n",
                                          "30-words.js": "function ago(t) {\n  return t;\n}\n"})
    dashboard = _src(tmp_path / "dashboard", {"12-format.js": "function ago(t) { return t; }\nconst SKIP = {};\n"})
    monkeypatch.setattr(build_desktop, "DASHBOARD_SRC", dashboard / "src")
    assert "function ago" in build_desktop.build(desktop, ())  # the Desktop's own files build
    with pytest.raises(build_desktop.BuildError, match="ago is declared in both 12-format.js and 30-words.js"):
        build_desktop.build(desktop, ("12-format.js",))
    with pytest.raises(build_desktop.BuildError, match="no such file"):
        build_desktop.build(desktop, ("13-hooks.js",))


def test_check_exits_1_when_stale_and_2_when_a_src_file_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(build_desktop, "build", lambda *args: "something else")
    assert build_desktop.main(["--check"]) == 1
    assert "differs: plugins/polytropos/desktop/plugin.js" in capsys.readouterr().out

    def refused(*args):
        raise build_desktop.BuildError("ago is declared in both 12-format.js and 30-words.js")
    monkeypatch.setattr(build_desktop, "build", refused)
    assert build_desktop.main(["--check"]) == 2
    assert "ago is declared in both" in capsys.readouterr().err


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
