"""[139] The doctor, status, /polytropos and the guard hook use the FreeLLMAPI address that setup wrote."""

import http.server
import threading
from pathlib import Path

import pytest
import yaml

from polytropos import attention, board, cli, doctor, freellm, hooks, slash
from polytropos._shared import guard
from polytropos.freellm import PORT, FreeLLM
from polytropos.programs import load_lock
from test_cli import FakeRun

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
    assert (f"http://127.0.0.1:{MOVED}/v1/models", {"Authorization": "Bearer sk-address-test-key"}) in seen
    assert seen[-1] == (f"http://127.0.0.1:{MOVED}/readyz", {})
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


def on_another_machine(home):
    """The router's FreeLLMAPI on another machine, as an external one may run."""
    config = yaml.safe_load((home / "config.yaml").read_text())
    config["plugins"]["entries"]["polytropos-router"]["upstreams"]["freellmapi"]["base_url"] = "http://nas.local:3001/v1"
    (home / "config.yaml").write_text(yaml.safe_dump(config))


@pytest.mark.parametrize("status", [0, -1])  # refused, or no answer within the timeout
def test_a_freellmapi_on_another_machine_gets_no_fix_for_this_one(home, status):
    on_another_machine(home)
    ctx = doctor.DoctorContext(home, home.parent, "linux", load_lock(ROOT / "versions.lock"), {}, lambda *a, **k: None,
                               lambda url, headers: (status, b""), "0.23.3")
    [result] = doctor.check_freellmapi(ctx)
    assert result.status == "fail" and result.label == "FreeLLMAPI does not answer at nas.local:3001"
    assert not result.fix and "port" not in result.detail and "upstreams.freellmapi.base_url" in result.detail


def test_the_quick_checks_leave_a_freellmapi_on_another_machine_to_the_full_run(home, monkeypatch):
    on_another_machine(home)
    hosts = []

    def http_get(url, headers):
        hosts.append(url.split("/")[2])
        return -1, b""  # as a host that does not answer, after its timeout

    effects = cli.Effects  # attention.cli is cli
    monkeypatch.setattr(attention.cli, "Effects", lambda: effects(run=FakeRun(), http_get=http_get))
    board.save_doctor(home, [{"id": "freellmapi", "part": "freellmapi", "status": "fail",
                              "label": "FreeLLMAPI does not answer at nas.local:3001", "detail": "", "fix": ""}])
    view = attention.view(home, "0.23.2")
    assert not [host for host in hosts if host.startswith("nas.local")]
    assert [i["title"] for i in view["items"] if i["id"] == "freellmapi"] == [
        "FreeLLMAPI does not answer at nas.local:3001"]  # what the last full run found


class Redirect(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):
        Redirect.seen.append((self.path, self.headers.get("Authorization")))
        self.send_response(301)
        self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, *args):
        pass


def test_the_key_goes_to_freellmapis_address_only(monkeypatch):
    Redirect.seen = []
    server = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("HTTP_PROXY", "http_proxy"):  # a proxy that is not there: the key goes past it
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1/models"
        assert freellm._default_get(url, {"Authorization": "Bearer sk-redirect-test"})[0] == 301  # not healthy
    finally:
        server.shutdown()
        server.server_close()
    assert Redirect.seen == [("/v1/models", "Bearer sk-redirect-test")]  # /elsewhere never got it
