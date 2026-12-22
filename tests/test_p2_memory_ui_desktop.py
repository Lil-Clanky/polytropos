"""P2-memory-ui: the memory graph pane of the Desktop half. The build shares the graph and the memory model with the
Desktop, the pane carries an exact copy of the graph's CSS (a Desktop plugin has no stylesheet), and in node, with the
Desktop smoke's stand-ins, it registers docked beside the chat, asks only while it shows and marks new facts
(tests/data/p2-memory-ui/pane.mjs). The node part skips without node, as tests/test_desktop_build.py does."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import build_desktop

ROOT = Path(__file__).resolve().parent.parent
DESKTOP = ROOT / "plugins" / "polytropos" / "desktop"
DASHBOARD_SRC = ROOT / "plugins" / "polytropos" / "dashboard" / "src"
PANE = DESKTOP / "src" / "55-memory-pane.js"
MODEL = DASHBOARD_SRC / "58-memory-ui-model.js"
DATA = Path(__file__).resolve().parent / "data"
NODE = shutil.which("node")


def test_the_build_shares_the_graph_and_the_memory_model():
    assert {"20-graph.js", "58-memory-ui-model.js"} <= set(build_desktop.SHARED)
    plugin = (DESKTOP / "plugin.js").read_text(encoding="utf-8")
    assert plugin.index("function PolyGraph") < plugin.index("function MemGraphModel") < plugin.index("function MemPane(")


def test_the_pane_carries_the_graphs_own_css():
    found = re.search(r"^const MemGraphCss = String\.raw`\n(.*?)\n`;", PANE.read_text(encoding="utf-8"), re.S | re.M)
    assert found, "55-memory-pane.js has no MemGraphCss"
    graph_css = (DASHBOARD_SRC / "20-graph.css").read_text(encoding="utf-8")
    assert found.group(1).strip() == graph_css.strip(), "copy dashboard/src/20-graph.css into MemGraphCss again"


@pytest.mark.skipif(NODE is None, reason="node is not on PATH")
def test_the_pane_registers_asks_only_while_it_shows_and_marks_new_facts(tmp_path):
    source = (DESKTOP / "plugin.js").read_text(encoding="utf-8")
    for name, stand_in in (("react", "./react.mjs"), ("@hermes/plugin-sdk", "./sdk.mjs")):
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for path in (DATA / "desktop" / "react.mjs", DATA / "desktop" / "sdk.mjs", DATA / "p2-memory-ui" / "pane.mjs", PANE,
                 MODEL):
        shutil.copyfile(path, tmp_path / path.name)
    done = subprocess.run([NODE, "pane.mjs"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "memory pane smoke ok" in done.stdout
