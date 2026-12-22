"""The graph component's own tests are JavaScript (tests/js); they run here when node is installed."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_graph_component_in_node():
    out = subprocess.run([NODE, str(ROOT / "tests" / "js" / "graph_layout.test.mjs")],
                         capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
