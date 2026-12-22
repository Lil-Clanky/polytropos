"""The data behind the Polytropos tab in Hermes's dashboard, and its API."""

import datetime as dt
import json
import sys
import time
from pathlib import Path

import pytest
import yaml

from polytropos import board

ROOT = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 11, 30, 15, 0).timestamp()


def router_cfg(**routes):
    from polytropos_router.config import parse_config
    return parse_config({"upstreams": {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1"},
                                       "ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True,
                                                  "runtime": "ollama", "context_window": 8192}},
                         "routes": routes or {"simple": ["ollama/llama3.2:3b", "freellmapi/auto"],
                                              "complex": ["freellmapi/auto"]}})


def line(t, **fields):
    return {"time": t, "tier": "simple", "reason": "classifier", "slot": "freellmapi/auto", "fell_back_from": [],
            "failed": [], "skipped": [], **fields}


def write(path: Path, records: list[dict], extra: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records) + extra)


def test_traces_keep_this_profiles_lines_and_old_ones_in_order(tmp_path):
    state = tmp_path / "state"
    write(state / "router-traces.jsonl.1", [line(1, profile="/me"), line(2, profile="/other")])
    write(state / "router-traces.jsonl", [line(3), line(4, profile="/me")], extra='{"time": 5, "cut')
    assert [r["time"] for r in board.traces("/me", state)] == [1, 3, 4]  # the line without a profile is from 0.3


def test_a_file_is_parsed_again_only_when_it_changed(tmp_path, monkeypatch):
    path = tmp_path / "t.jsonl"
    write(path, [line(1)])
    assert len(board.read_jsonl(path)) == 1
    monkeypatch.setattr(board.json, "loads", lambda text: pytest.fail("parsed again"))
    assert len(board.read_jsonl(path)) == 1
    monkeypatch.undo()
    write(path, [line(1), line(2)])
    assert len(board.read_jsonl(path)) == 2


def test_summary_counts_today_and_the_week():
    cfg = router_cfg()
    today, yesterday = NOW - 3600, NOW - 86400
    records = [line(yesterday, slot="ollama/llama3.2:3b"),
               line(today, slot="ollama/llama3.2:3b", turn="t1", session="s", usage={"in": 100, "out": 20},
                    classifier_ms=600),
               line(today, turn="t1", session="s", served_by="groq/x", usage={"in": 50, "out": 5}, classifier_ms=400,
                    skipped=[{"slot": "ollama/llama3.2:3b", "why": "window", "need": 9000, "window": 8192}],
                    memory="stripped", fell_back_from=["ollama/llama3.2:3b"]),
               line(today, slot=None, error="UpstreamDown", turn="t2", session="s"),
               line(today, slot=None, ended="stopped")]  # stopped before a model took it: neither local nor cloud
    s = board.summary(records, cfg, NOW, days=2)
    assert (s["requests"], s["turns"], s["local"], s["cloud"], s["failed"], s["fallbacks"]) == (4, 2, 1, 1, 1, 1)
    assert s["skipped"] == {"window": 1} and s["memory"] == {"stripped": 1} and s["classifier_ms"] == 500
    assert s["tokens"] == {"in": 150, "out": 25}
    assert s["served_by"] == [{"name": "ollama/llama3.2:3b", "count": 1}, {"name": "groq/x", "count": 1}]
    assert [(d["local"], d["cloud"], d["failed"]) for d in s["series"]] == [(1, 0, 0), (1, 1, 1)]


def test_answered_by_names_the_slot_when_freellmapi_names_no_model():
    s = board.summary([line(NOW - 60, served_by="cache"), line(NOW - 30, served_by=[1])], router_cfg(), NOW, days=1)
    assert s["served_by"] == [{"name": "freellmapi/auto", "count": 2}]


def test_where_a_line_ran_is_what_the_router_wrote_not_todays_config():
    from polytropos_router.config import parse_config
    cfg = parse_config({"upstreams": {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1"}},  # ollama is gone
                        "routes": {"simple": ["freellmapi/auto"], "complex": ["freellmapi/auto"]}})
    records = [line(NOW - 60, slot="ollama/qwen3:8b", local=True), line(NOW - 30)]
    s = board.summary(records, cfg, NOW, days=1)
    assert (s["local"], s["cloud"]) == (1, 1) and [(d["local"], d["cloud"]) for d in s["series"]] == [(1, 1)]
    assert [r["time"] for r in board.log(records, cfg, "local")["rows"]] == [NOW - 60]
    assert [r["local"] for r in board.log(records, cfg)["rows"]] == [False, True]


def test_the_log_filters_newest_first_and_pages():
    cfg = router_cfg()
    records = [line(1, slot="ollama/llama3.2:3b"), line(2), line(3, error="UpstreamDown", slot=None),
               line(4, failed=[{"slot": "ollama/llama3.2:3b", "why": "HTTP 500"}]), line(5, slot="ollama/qwen-cloud")]
    assert [r["time"] for r in board.log(records, cfg)["rows"]] == [5, 4, 3, 2, 1]
    assert [r["time"] for r in board.log(records, cfg, "local")["rows"]] == [1]
    assert [r["time"] for r in board.log(records, cfg, "cloud")["rows"]] == [5, 4, 2]  # a -cloud model is cloud
    assert [r["time"] for r in board.log(records, cfg, "fallbacks")["rows"]] == [4]
    assert [r["time"] for r in board.log(records, cfg, "errors")["rows"]] == [3]
    page = board.log(records, cfg, skip=1, limit=2)
    assert [r["time"] for r in page["rows"]] == [4, 3] and page["more"] is True


def test_the_log_pages_by_place_whatever_the_times_say():
    cfg = router_cfg()
    # the clock stepped back after the third line; the next two lines have the same time
    records = [line(10), line(20), line(30), line(5, turn="a"), line(5, turn="b"), line(6)]
    first = board.log(records, cfg, limit=2)
    rest = board.log(records, cfg, skip=len(first["rows"]), limit=10)
    assert [(r["time"], r.get("turn")) for r in first["rows"] + rest["rows"]] == [
        (6, None), (5, "b"), (5, "a"), (30, None), (20, None), (10, None)]  # the last written first, each once


def fake_get(responses):
    seen = []

    def get(url, key=None, timeout=3.0):
        seen.append((url, key))
        return responses.get(url, (None, None))
    get.seen = seen
    return get


def test_quota_keeps_the_key_on_the_server_and_says_why_it_is_missing():
    base = "http://127.0.0.1:3001"
    forecast = {"generated_at": "x", "pools": [{"platform": "groq", "pool": "groq::account", "remaining": 5,
                                                "limit": 100, "low_balance": True}]}
    get = fake_get({"http://127.0.0.1:3001/v1/quota-forecast": (200, forecast),
                    "http://127.0.0.1:3001/v1/providers": (200, {"providers": [{"platform": "groq"}],
                                                                 "counts": {"healthy": 1}})})
    q = board.quota(base, "sk-secret", get=get)
    assert q["available"] and q["pools"][0]["low_balance"] and q["add_key"] == "http://127.0.0.1:3001/keys"
    assert "sk-secret" not in json.dumps(q) and {k for _, k in get.seen} == {"sk-secret"}
    assert board.quota(base, None, get=fake_get({}))["reason"] == "FreeLLMAPI is not running"
    assert board.quota(base, None, get=fake_get({"http://127.0.0.1:3001/v1/quota-forecast": (401, None)})
                       )["reason"] == "No FREELLMAPI_API_KEY in this profile"
    assert "no such endpoint" in board.quota(base, "k", get=fake_get(
        {"http://127.0.0.1:3001/v1/quota-forecast": (404, None)}))["reason"]
    assert board.quota("javascript:alert(1)", None, get=fake_get({}))["add_key"] is None  # a link: http and https only
    assert board.quota("https://me:S3cret@nas.example", None, get=fake_get({}))["add_key"] == "https://nas.example/keys"


def test_a_keyed_request_never_follows_a_redirect():
    import http.server
    import threading
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if self.path == "/v1/models":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{server.server_port}/elsewhere")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert board.http_get(f"http://127.0.0.1:{server.server_port}/v1/models", "sk-secret") == (302, None)
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [("/v1/models", "Bearer sk-secret")]


def test_local_models_show_size_context_fit_load_and_routes():
    cfg = router_cfg()
    root = "http://127.0.0.1:11434"
    tags = {"models": [{"name": "llama3.2:3b", "size": 2 * 10**9, "details": {"parameter_size": "3.2B"}},
                       {"name": "qwen3:4b", "size": 3 * 10**9, "details": {}}]}
    get = fake_get({f"{root}/api/tags": (200, tags), f"{root}/api/ps": (200, {"models": [{"name": "llama3.2:3b",
                                                                                          "size": 3 * 10**9}]}),
                    f"{root}/api/version": (200, {"version": "0.12.6"})})
    info = {"model_info": {"x.block_count": 28, "x.attention.head_count_kv": 8, "x.embedding_length": 3072,
                           "x.attention.head_count": 24}}
    models = board.local_models(cfg, get=get, post=lambda url, body: info, total_ram=lambda: 8 * 1024**3,
                                verdicts=lambda version, model: "pass" if model == "llama3.2:3b" else None)
    llama, qwen = models
    assert llama["loaded"] and llama["fits"] is True and llama["routes"] == ["simple #1"] and llama["tools"] == "pass"
    assert llama["kv"] == 2 * 28 * 8 * 128 * 8192 * 2 and llama["params"] == "3.2B"
    assert qwen["loaded"] is False and qwen["fits"] is False and qwen["routes"] == []  # 3 + 3 + 0.9 + 4 GB > 8 GB


def test_skills_reads_polymetis_whatever_its_folder_hash(tmp_path):
    home = tmp_path / "home"
    folder = home / "plugin-data" / "agent-plugin-polymetis-0abc"
    write(folder / "decisions.jsonl", [
        {"time": NOW - 20 * 86400, "chat": "a", "level": "lean", "tip": ["pdf"], "used_skills": ["pdf"],
         "candidates": [["pdf", 9.1]], "offered_skills": 10},
        {"time": NOW - 3600, "chat": "a", "level": "none", "tip": ["plan"], "used_skills": [],
         "candidates": [["plan", 6.0]], "offered_skills": 10, "platform": "cli"}])
    (folder / "index-cli.json").write_text(json.dumps([{"name": "pdf"}, {"name": "plan"}, {"name": "ghost"}]))
    (home / "plugins" / "polymetis").mkdir(parents=True)
    (home / "plugins" / "polymetis" / "plugin.yaml").write_text("name: polymetis\nversion: 0.1.0\n")
    (home / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": {"polymetis": {"settings": {
        "apply": ["tips"], "pin": ["pdf"]}}}}}))
    s = board.skills(home, NOW)
    assert s["installed"] and s["version"] == "0.1.0" and s["apply"] == ["tips"] and s["pin"] == ["pdf"]
    # --- p2-polymetis-ui [84]: these lines name no tip_given, so Polymetis held both tips back and none counts as used
    assert s["levels"] == {"none": 1} and s["used"] == 1
    assert s["tips"] == {"turns": 0, "hits": 0} and s["would_tip"] == {"turns": 2, "hits": 1}
    # --- end p2-polymetis-ui
    assert s["unused"] == ["ghost"] and s["index"] == 3 and s["recent"][0]["level"] == "none"
    assert board.skills(tmp_path / "nobody", NOW) == {"installed": False, "version": None, "apply": [], "pin": [],
                                                      "block": [], "records": 0, "recent": []}
    write(folder / "decisions.jsonl", [{"time": NOW - 60, "chat": {}, "level": {}, "tip": "pdf", "used_skills": 5,
                                        "candidates": [[{}], "x", ["pdf"]], "platform": ["cli"]}])
    odd = board.skills(home, NOW)  # valid JSON of the wrong shape: counted as nothing, never a crash
    assert odd["records"] == 1 and odd["levels"] == {} and odd["recent"][0]["tip"] == []
    assert odd["recent"][0]["candidates"] == [] and odd["platforms"] == {}
    write(board.paths.state_dir() / "router-traces.jsonl", [line(NOW, why={}, memory={"x": 1}, served_by=[1],
                                                                 skipped=[{"why": {}}], turn={})])
    assert board.summary(board.traces("p"), None, NOW)["requests"] == 1


def test_the_doctor_saves_its_last_run_for_the_tab(tmp_path):
    home = tmp_path / "home"
    board.save_doctor(home, [{"status": "ok", "label": "a"}], now=NOW)
    assert not home.exists()  # no Hermes home yet: nothing is made
    home.mkdir()
    assert board.last_doctor(home) is None
    board.save_doctor(home, [{"status": "ok", "label": "a"}, {"status": "warn", "label": "b"}], now=NOW)
    last = board.last_doctor(home)
    assert last["time"] == NOW and last["counts"] == {"ok": 1, "warn": 1}


def test_status_reports_the_router_the_memory_mode_and_versions(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    (home / "plugins" / "polytropos-router").mkdir(parents=True)
    (home / "plugins" / "polytropos-router" / "plugin.yaml").write_text("name: polytropos-router\nversion: 0.4.0\n")
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "polytropos-router"}, "memory": {
        "provider": "holographic"}}))
    write(board.paths.state_dir() / "router-traces.jsonl", [line(NOW, profile=str(home), v="0.4.0",
                                                                 memory_mode="strip")])
    monkeypatch.setattr(board, "router_config", lambda h: router_cfg())
    get = fake_get({"http://127.0.0.1:3001/livez": (200, {"version": "0.16.36"}),
                    "http://127.0.0.1:3001/readyz": (200, {"ready_upstreams": 3}),
                    "http://127.0.0.1:11434/api/version": (200, {"version": "0.12.6"})})
    s = board.status(home, "k", get=get, now=NOW, signals=lambda: board.guard.Signals("normal", 0, 10**12))
    assert s["freellmapi"] == {"url": "http://127.0.0.1:3001", "running": True, "healthy": True, "version": "0.16.36",
                               "ready": 3, "reason": None, "key": True}
    assert s["ollama"][0]["running"] and s["guard"]["allowed"] and s["memory"]["provider"] == "holographic"
    assert s["router"]["default"] and s["router"]["version"] == "0.4.0" and s["router"]["trace_memory_mode"] == "strip"
    assert s["versions"]["polytropos"] == board.plugin_version(ROOT / "plugins" / "polytropos")


def test_a_probe_is_kept_for_a_few_seconds():
    calls, clock = [], [0.0]
    make = lambda: calls.append(1) or len(calls)  # noqa: E731
    assert board.cached(("k", "test"), make, ttl=10, now=lambda: clock[0]) == 1
    clock[0] = 9
    assert board.cached(("k", "test"), make, ttl=10, now=lambda: clock[0]) == 1
    clock[0] = 11
    assert board.cached(("k", "test"), make, ttl=10, now=lambda: clock[0]) == 2
    board.forget(("k", "test"))  # a settings save drops what it changed
    assert board.cached(("k", "test"), make, ttl=10, now=lambda: clock[0]) == 3


def test_a_value_made_while_it_was_forgotten_is_not_kept():
    calls = []

    def make():
        calls.append(1)
        if len(calls) == 1:
            board.forget(("k", "race"))  # an action changed what make() reads, while make() read it
        return len(calls)
    assert board.cached(("k", "race"), make) == 1  # its caller still gets an answer
    assert board.cached(("k", "race"), make) == 2  # made again: the first may predate the change
    assert board.cached(("k", "race"), make) == 2


def test_the_manifest_names_the_plugin_as_hermes_needs():
    folder = ROOT / "plugins" / "polytropos" / "dashboard"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    plugin = yaml.safe_load((ROOT / "plugins" / "polytropos" / "plugin.yaml").read_text(encoding="utf-8"))
    # Hermes 0.23.2 shows a dashboard only when its name is in plugins.enabled, which holds the plugin's name
    assert manifest["name"] == plugin["name"] == "polytropos" == (ROOT / "plugins" / "polytropos").name
    assert manifest["api"] == "plugin_api.py" and manifest["tab"]["path"] == "/polytropos"
    js = (folder / "dist" / "index.js").read_text(encoding="utf-8")  # Windows would read cp1252
    assert "innerHTML" not in js and "dangerouslySetInnerHTML" not in js


def test_the_api_routes_answer(tmp_home, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    home = tmp_home / ".hermes"
    home.mkdir()
    monkeypatch.setitem(sys.modules, "hermes_constants", type(sys)("hermes_constants"))
    sys.modules["hermes_constants"].get_hermes_home = lambda: home
    import importlib.util
    spec = importlib.util.spec_from_file_location("polytropos_plugin_api_test",
                                                  ROOT / "plugins" / "polytropos" / "dashboard" / "plugin_api.py")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    app = fastapi.FastAPI()
    app.include_router(api.router, prefix="/api/plugins/polytropos")
    client = TestClient(app)
    write(board.paths.state_dir() / "router-traces.jsonl", [line(time.time(), profile=str(home))])
    assert client.get("/api/plugins/polytropos/traces").json()["rows"][0]["profile"] == str(home)
    assert client.get("/api/plugins/polytropos/traces?kind=nope").status_code == 400
    assert client.get("/api/plugins/polytropos/summary").json()["requests"] == 1
    assert client.get("/api/plugins/polytropos/skills").json()["installed"] is False
    assert client.get("/api/plugins/polytropos/doctor").json() == {"running": False, "exit_code": None, "last": None,
                                                                   "job": None, "error": None, "lines": []}

    # a save, through stand-ins for Hermes's config functions
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"api_key": "${FREELLMAPI_API_KEY}"}}))
    hc = type(sys)("hermes_cli.config")
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = lambda data: (home / "config.yaml").write_text(yaml.safe_dump(data))
    monkeypatch.setitem(sys.modules, "hermes_cli", type(sys)("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", hc)
    hp = type(sys)("hermes_cli.platforms")
    hp.get_all_platforms = lambda: {"telegram": type("P", (), {"label": "📱 Telegram"})(),
                                    "whatsapp_cloud": type("P", (), {"label": "WhatsApp Cloud"})()}
    monkeypatch.setitem(sys.modules, "hermes_cli.platforms", hp)
    monkeypatch.setattr(api.board, "router_config", lambda h: None)
    monkeypatch.setattr(api, "models_view", lambda h: {"local": [], "cloud": {}})
    url = "/api/plugins/polytropos/settings/"
    saved = client.put(url + "router", json={"show_steps": False, "default_route": "simple"})
    assert saved.status_code == 200 and sorted(saved.json()["saved"]) == [
        "plugins.entries.polytropos-router.default_route", "plugins.entries.polytropos-router.show_steps"]
    view = saved.json()["view"]  # one list of Hermes's platforms for the route and the level per platform
    assert view["router"]["platforms"][:2] == [{"name": "telegram", "label": "Telegram"},
                                               {"name": "whatsapp_cloud", "label": "WhatsApp Cloud"}]
    assert view["router"]["platforms"] == view["polymetis"]["platforms"]
    written = yaml.safe_load((home / "config.yaml").read_text())
    assert written["plugins"]["entries"]["polytropos-router"] == {"show_steps": False, "default_route": "simple"}
    assert written["model"]["api_key"] == "${FREELLMAPI_API_KEY}"
    changes = board.dig(json.loads((board.paths.state_dir() / "state.json").read_text()), "profiles")[str(home)]
    assert sorted(c["key"] for c in changes["config_changes"]) == ["plugins.entries.polytropos-router.default_route",
                                                                   "plugins.entries.polytropos-router.show_steps"]
    refused = client.put(url + "router", json={"upstreams": {"x": {"base_url": "http://evil"}}})
    assert refused.status_code == 400 and refused.json()["detail"]["field"] == "upstreams"
    assert client.put(url + "polymetis", json={"pin": ["pdf"]}).status_code == 200
    assert "polymetis" not in json.dumps(json.loads((board.paths.state_dir() / "state.json").read_text()))
