"""Settings refuses to save, instead of saying Saved, when the change could not be recorded: [188] on a managed Hermes
install, with Hermes's own reason, and while a Polytropos command changes the record in state.json."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
MESSAGE = ("Cannot {action}: this Hermes installation is managed by nix.\n"
           "Use your package manager to upgrade or reinstall Hermes.")


@pytest.fixture
def settings(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom"}}))
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    hc, saved = type(sys)("hermes_cli.config"), []  # stand-ins for Hermes's config functions
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = saved.append
    hc.is_managed = lambda: True
    hc.format_managed_message = lambda action="modify this Hermes installation": MESSAGE.format(action=action)
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", hc)
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_managed",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    monkeypatch.setattr(api.board, "router_config", lambda h: None)
    monkeypatch.setattr(api, "models_view", lambda h: {"local": [], "cloud": {}})
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api")
    return SimpleNamespace(client=TestClient(app), api=api, hermes=hc, saved=saved)


def test_settings_refuse_to_save_on_a_managed_install(settings):
    refused = settings.client.put("/api/settings/router", json={"show_steps": False})
    assert refused.status_code == 409 and refused.json()["detail"] == (
        "Cannot save settings: this Hermes installation is managed by nix. Use your package manager to upgrade or "
        "reinstall Hermes.")
    assert settings.saved == [] and not (settings.api.board.paths.state_dir() / "state.json").exists()  # nor uninstall
    settings.hermes.is_managed = lambda: False
    assert settings.client.put("/api/settings/router", json={"show_steps": False}).status_code == 200
    assert len(settings.saved) == 1


def test_settings_refuse_to_save_while_a_command_changes_the_record(settings):
    settings.hermes.is_managed = lambda: False
    with settings.api.state.lock():  # as hermes polytropos install holds it, in a terminal or a dashboard job
        refused = settings.client.put("/api/settings/router", json={"show_steps": False})
    assert refused.status_code == 409 and refused.json()["detail"] == (
        "Polytropos is installing, updating or changing settings in another command right now. Save again when it "
        "ends.")
    assert settings.saved == []  # nothing written, so nothing that uninstall could not put back
    assert settings.client.put("/api/settings/router", json={"show_steps": False}).status_code == 200
