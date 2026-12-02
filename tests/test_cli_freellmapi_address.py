"""[139] The doctor, status, /polytropos and the guard hook use the FreeLLMAPI address that setup wrote."""

from pathlib import Path

import pytest
import yaml

from polytropos import doctor, hooks, slash
from polytropos._shared import guard
from polytropos.freellm import PORT, FreeLLM
from polytropos.programs import load_lock

ROOT = Path(__file__).resolve().parent.parent
MOVED = 8899  # a FreeLLMAPI in Docker on another port, say


@pytest.fixture
def home(tmp_home):
    home = tmp_home / ".hermes"
    home.mkdir()
    router = {"upstreams": {"freellmapi": {"base_url": f"http://127.0.0.1:{MOVED}/v1",
                                           "api_key_env": "FREELLMAPI_API_KEY"}},
              "routes": {"complex": ["freellmapi/auto"], "simple": ["freellmapi/auto"]}}
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polytropos-router": router}}}))
    return home


def only_at_moved(seen):
    def http_get(url, headers):
        seen.append((url, headers))
        return (200, b'{"data": []}') if f":{MOVED}/" in url else (0, b"")
    return http_get


def test_the_doctor_checks_freellmapi_where_setup_points_the_router(home, monkeypatch):
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-address-test-key")
    seen = []
    ctx = doctor.DoctorContext(home, home.parent, "linux", load_lock(ROOT / "versions.lock"), {}, lambda *a, **k: None,
                               only_at_moved(seen), "0.23.3")
    [result] = doctor.check_freellmapi(ctx)
    assert result.status == "ok" and result.label.endswith(f"127.0.0.1:{MOVED}")
    assert seen[-1] == (f"http://127.0.0.1:{MOVED}/v1/models", {"Authorization": "Bearer sk-address-test-key"})
    assert all(f":{PORT}/" not in url for url, _ in seen)


def test_status_and_the_slash_command_show_that_address(home, monkeypatch):
    monkeypatch.setenv("FREELLMAPI_API_KEY", "sk-address-test-key")
    seen = []
    monkeypatch.setattr(slash, "FreeLLM", lambda url: FreeLLM(url=url, http_get=only_at_moved(seen)))
    monkeypatch.setattr(guard, "read_signals", lambda **kw: guard.Signals("normal", 0, 100 * 1024**3))
    assert slash.handle("").splitlines()[0] == f"FreeLLMAPI: healthy on 127.0.0.1:{MOVED}"


def test_the_guard_hook_takes_freellmapi_on_its_new_port_for_no_local_model(home):
    assert not hooks._is_local(f"http://127.0.0.1:{MOVED}/v1")
    assert not hooks._is_local(f"http://127.0.0.1:{PORT}/v1")
    assert hooks._is_local("http://127.0.0.1:11434/v1")
