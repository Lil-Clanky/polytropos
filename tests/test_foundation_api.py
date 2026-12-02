"""foundation: /status names the plugin version the dashboard process imported (api_version), so the tab can ask for a
restart after an update: the page in the browser is new at once, the API only after hermes dashboard restarts."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos"


def test_status_names_the_version_this_process_runs(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_foundation_test", PLUGIN / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    # no probes of FreeLLMAPI, Ollama or memory: only what the route adds
    monkeypatch.setattr(api.board, "status", lambda home, key, hermes_version=None: {"time": 0})
    monkeypatch.setattr(api.recall, "status", lambda home, config: {"provider": None})
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    data = TestClient(app).get("/api/plugins/polytropos/status").json()
    version = str(yaml.safe_load((PLUGIN / "plugin.yaml").read_text(encoding="utf-8"))["version"])
    assert data["api_version"] == version == api._API_VERSION
    # the bundle carries the manifest's version, and shows the restart banner when the two differ
    assert json.loads((PLUGIN / "dashboard" / "manifest.json").read_text(encoding="utf-8"))["version"] == version
