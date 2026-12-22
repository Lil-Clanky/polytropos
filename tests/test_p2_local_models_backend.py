"""The local models package's backend: the boards the Models view shows, the RAM advice, the router settings that add
a local upstream, the guard's Windows limits as settings [137] and the sleep check on Windows and Linux [38]. No
network: every runtime is a fake."""

import io
import json
import struct
import sys
from types import SimpleNamespace

import pytest
import yaml

from polytropos import board, localmodels as lm, settings, sleepcheck, state
from polytropos._shared import canary, guard
from polytropos_router.config import parse_config

GB = 1024**3
INFO = {"llama.block_count": 28, "llama.attention.head_count_kv": 8, "llama.embedding_length": 3072,
        "llama.attention.head_count": 24}  # 114,688 bytes of context per token
PER_TOKEN = 2 * 28 * 8 * 128 * 2


def fake_ollama(models, loaded=(), version="0.40.16", caps=None):
    def get(url, key=None, timeout=3.0):
        if url.endswith("/api/version"):
            return (200, {"version": version}) if version else (None, None)
        if url.endswith("/api/tags"):
            return 200, {"models": models}
        if url.endswith("/api/ps"):
            return 200, {"models": list(loaded)}
        return None, None

    def post(url, body, timeout=3.0):
        return {"model_info": INFO, "capabilities": (caps or {}).get(body["model"], ["completion", "tools"])}
    return get, post


def router(routes=None, upstreams=None):
    ups = upstreams or {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1", "api_key_env": "FREELLMAPI_API_KEY"},
                        "ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama",
                                   "context_window": 32768}}
    return parse_config({"upstreams": ups, "routes": routes or {"simple": ["ollama/llama3.2:3b", "freellmapi/auto"],
                                                                "complex": ["freellmapi/auto"]}})


def board_of(cfg, models, **kw):
    get, post = fake_ollama(models, **{k: v for k, v in kw.items() if k in ("loaded", "version", "caps")})
    return lm.local_board(cfg, config=kw.get("config"), get=get, post=post,
                          memory=lambda: {"total": 16 * GB, "available": 9 * GB},
                          server=kw.get("server", lambda: None), matrix=kw.get("matrix", lambda: None),
                          results=kw.get("results", dict), which=lambda tool: None, platform="linux")


def memory_store(embeddings="on", model="nomic-embed-text"):
    return {"plugins": {"hermes-memory-store": {"embeddings": embeddings, "embedding_model": model}}}


def test_local_root_takes_a_loopback_http_address_only():
    assert lm.local_root("http://127.0.0.1:11434/v1/") == "http://127.0.0.1:11434"
    assert lm.local_root("http://localhost") == "http://localhost:11434"
    assert lm.local_root("http://[::1]:8080") == "http://[::1]:8080"
    for bad in ("https://127.0.0.1:11434", "http://10.0.0.2:11434", "http://user:pw@127.0.0.1:11434",
                "http://127.0.0.1:11434/api", "http://127.0.0.1:11434/?k=v", "http://127.0.0.1:99999", "ollama"):
        assert lm.local_root(bad) is None, bad


def test_model_and_slot_names_refuse_options_and_paths():
    assert lm.model_name("qwen3:8b") and lm.model_name("hf.co/user/repo:Q4_K_M")
    assert not lm.model_name("-rf") and not lm.model_name("../x") and not lm.model_name("a b")
    assert lm.slot_name("ollama/qwen3:8b") and not lm.slot_name("--model") and not lm.slot_name("ollama")


def test_advice_says_will_not_fit_tight_or_fits():
    no = lm.advice(14 * GB, None, total=16 * GB, available=12 * GB)
    assert no["verdict"] == "no" and "will not fit" in no["text"] and "after the download" in no["text"]
    tight = lm.advice(5 * GB, 3 * GB, total=16 * GB, available=12 * GB, loaded=6 * GB)
    assert tight["verdict"] == "tight" and "unloaded" in tight["text"]
    swap = lm.advice(5 * GB, 3 * GB, total=32 * GB, available=6 * GB)
    assert swap["verdict"] == "tight" and "memory guard" in swap["text"]
    fits = lm.advice(5 * GB, 3 * GB, total=32 * GB, available=20 * GB)
    assert fits["verdict"] == "fits" and fits["need"] == 8 * GB and "with its context" in fits["text"]
    assert lm.advice(None, None, total=16 * GB, available=None)["verdict"] == "unknown"
    # sizes in decimal GB, as the page writes them; a machine that does not tell its free RAM is judged on its total
    unknown_free = lm.advice(5 * GB, 3 * GB, total=32 * GB, available=None, window=16384)
    assert unknown_free == {"verdict": "fits", "need": 8 * GB, "text": "It needs about 8.6 GB with its context at "
                            "16,384 tokens, and this machine has 34.4 GB in all: it fits."}
    assert "of which Polytropos keeps 4.3 GB for the system" in no["text"]
    assert (lm._gb(4 * GB), lm._gb(2_000_000_000), lm._gb(None)) == ("4.3 GB", "2.0 GB", "unknown")


def test_advice_on_windows_counts_the_guards_limit():
    limits = guard.Limits(load_warning_pct=80, load_critical_pct=90)
    found = lm.advice(4 * GB, 2 * GB, total=32 * GB, available=10 * GB, platform="win32", limits=limits)
    assert found["verdict"] == "tight" and "from 80%" in found["text"] and "This machine" in found["text"]


def test_max_window_is_the_largest_preset_that_fits():
    assert lm.max_window(5 * GB, PER_TOKEN, 16 * GB) == 65536
    assert lm.max_window(11 * GB, PER_TOKEN, 16 * GB) == 8192
    assert lm.max_window(12 * GB, PER_TOKEN, 16 * GB) is None
    assert lm.max_window(None, PER_TOKEN, 16 * GB) is None


def test_local_board_lists_models_with_fit_tools_routes_and_runtime():
    models = [{"name": "llama3.2:3b", "size": 2 * GB, "details": {"parameter_size": "3.2B", "family": "llama"}},
              {"name": "nomic-embed-text:latest", "size": 274 * 1024**2},
              {"name": "qwen3:8b", "size": 5 * GB}, {"name": "gpt-oss:120b-cloud"}]
    tested = {"ollama/qwen3:8b": "fail"}
    matrix = canary.Matrix([canary.Cell("0.40.16", "llama3.2:3b", c, "pass") for c in canary.TOOL_CHECKS])
    found = board_of(router(), models, loaded=[{"name": "llama3.2:3b", "size": 2 * GB}], matrix=lambda: matrix,
                     results=lambda: tested, caps={"nomic-embed-text:latest": ["embedding"]}, config=memory_store())
    runtime = found["runtimes"][0]
    assert runtime == {"kind": "ollama", "upstream": "ollama", "url": "http://127.0.0.1:11434", "running": True,
                       "version": "0.40.16", "window": 32768, "loaded": ["llama3.2:3b"], "installed": True}
    rows = {r["name"]: r for r in found["models"]}
    llama = rows["llama3.2:3b"]
    assert (llama["slot"], llama["routes"], llama["loaded"], llama["kv"]) == (
        "ollama/llama3.2:3b", ["simple #1"], True, PER_TOKEN * 32768)
    assert (llama["tools"], llama["tools_source"], llama["fits"]) == ("pass", "matrix", True)
    assert (rows["qwen3:8b"]["tools"], rows["qwen3:8b"]["tools_source"]) == ("fail", "here")
    assert rows["nomic-embed-text:latest"]["embedding"] and rows["nomic-embed-text:latest"]["slot"] == "ollama/nomic-embed-text"
    assert rows["gpt-oss:120b-cloud"]["cloud"] and rows["gpt-oss:120b-cloud"]["tools_source"] == "not in matrix"
    assert found["problems"] == [] and found["ram"]["total"] == 16 * GB
    assert found["routes"] == ["simple", "complex"]  # the routes the Models view can add a model to
    assert lm.best(found["models"])["name"] == "llama3.2:3b"  # tools pass beats a failed larger one
    assert rows["nomic-embed-text:latest"]["held_by"] == ["memory"] and llama["held_by"] == []
    assert found["suggest"] is None  # Ollama holds chat models already


def test_what_holds_an_ollama_model_besides_the_routes():
    cfg = parse_config({"upstreams": {
        "freellmapi": {"base_url": "http://127.0.0.1:3001/v1", "api_key_env": "FREELLMAPI_API_KEY"},
        "ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama",
                   "context_window": 32768}},
        "routes": {"simple": ["ollama/Llama3.2:3B", "freellmapi/auto"], "complex": ["freellmapi/auto"]},
        "classifier": "ollama/qwen3:8b"})
    assert lm.placed(cfg, "llama3.2:3b") == ["simple #1"] and lm.placed(cfg, "llama3.2:1b") == []
    assert lm.held_by(cfg, None, "qwen3:8b") == ["classifier"]
    assert lm.held_by(cfg, memory_store(), "nomic-embed-text:latest") == ["memory"]  # :latest is the same model
    assert lm.held_by(cfg, memory_store(embeddings="off"), "nomic-embed-text") == []  # recall by words only
    assert lm.held_by(cfg, memory_store(embeddings=True), "NOMIC-embed-text") == ["memory"]
    assert lm.held_by(router(), memory_store(), "qwen3:8b") == []  # the classifier is FreeLLMAPI's
    assert lm.held_by(None, None, "qwen3:8b") == []


def test_an_ollama_without_a_chat_model_gets_a_small_one_offered():
    cloud_only = parse_config({})
    embed = [{"name": "nomic-embed-text:latest", "size": 274 * 1024**2}, {"name": "gpt-oss:120b-cloud"}]
    caps = {"nomic-embed-text:latest": ["embedding"]}
    assert board_of(cloud_only, embed, caps=caps)["suggest"] == {"model": "llama3.2:3b", "tools": None,
                                                                 "tools_source": "no matrix"}
    passing = canary.Matrix([canary.Cell("0.40.16", "llama3.2:3b", c, "pass") for c in canary.TOOL_CHECKS])
    assert board_of(cloud_only, [], matrix=lambda: passing)["suggest"] == {"model": "llama3.2:3b", "tools": "pass",
                                                                          "tools_source": "matrix"}
    failing = canary.Matrix([canary.Cell("0.40.16", "llama3.2:3b", c, "fail") for c in canary.TOOL_CHECKS])
    assert board_of(cloud_only, [], matrix=lambda: failing)["suggest"] is None  # never offer a model that fails
    assert board_of(cloud_only, [{"name": "qwen3:8b", "size": 5 * GB}])["suggest"] is None
    assert board_of(cloud_only, [], version=None)["suggest"] is None  # Ollama is not running


def test_local_board_without_a_matrix_or_an_ollama_upstream():
    cloud_only = parse_config({})
    found = board_of(cloud_only, [{"name": "qwen3:8b", "size": 5 * GB}])
    runtime, row = found["runtimes"][0], found["models"][0]
    assert runtime["upstream"] is None and runtime["running"] and row["slot"] is None and row["kv"] is None
    assert row["tools_source"] == "no matrix" and row["fits"] is None
    down = board_of(cloud_only, [], version=None)
    assert down["runtimes"][0]["running"] is False and down["models"] == []
    assert down["runtimes"][0]["installed"] is False and down["install"]


def test_a_local_slot_with_window_0_is_a_problem_with_a_fix():
    ups = {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1", "api_key_env": "FREELLMAPI_API_KEY"},
           "ollama": {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama"}}
    assert lm.window_zero(router(upstreams=ups)) == [{"upstream": "ollama", "slots": ["ollama/llama3.2:3b"],
                                                       "window": 32768}]
    assert lm.window_zero(router()) == []


def test_hermes_llamacpp_server_shows_its_models_and_never_its_key():
    asked = []

    def get(url, key=None, timeout=3.0):
        asked.append((url, key))
        if url.endswith("/models"):
            return 200, {"data": [{"id": "qwen3-4b", "status": {"value": "loaded"}},
                                  {"id": "gemma-3-1b", "status": {"value": "unloaded"}}]}
        return 200, {"default_generation_settings": {"n_ctx": 16384}}
    managed = lambda: ("http://127.0.0.1:18434", "sk-runtime-secret")  # noqa: E731
    # a loaded model's window is the one the server granted; an unloaded one's, the one Hermes's presets plan for it
    found = lm.hermes_server(managed=managed, get=get, planned=lambda: {"gemma-3-1b": 8192, "qwen3-4b": 4096})
    assert found == {"url": "http://127.0.0.1:18434", "answers": True, "models": [
        {"id": "qwen3-4b", "state": "loaded", "window": 16384}, {"id": "gemma-3-1b", "state": "unloaded",
                                                                  "window": 8192}]}
    assert asked[1][0] == "http://127.0.0.1:18434/props?model=qwen3-4b&autoload=false" and len(asked) == 2
    assert all(key == "sk-runtime-secret" for _, key in asked)  # the key goes in requests only
    found_board = board_of(router(), [], server=lambda: found)
    assert "sk-runtime-secret" not in json.dumps(found_board)
    llama = found_board["runtimes"][1]
    assert (llama["kind"], llama["upstream"], llama["loaded"]) == ("llamacpp", None, ["qwen3-4b"])
    assert [(r["name"], r["window"]) for r in found_board["models"] if r["runtime"] == "llamacpp"] == [
        ("qwen3-4b", 16384), ("gemma-3-1b", 8192)]
    unplanned = lm.hermes_server(managed=managed, get=get, planned=dict)
    assert unplanned["models"][1] == {"id": "gemma-3-1b", "state": "unloaded", "window": None}
    assert lm.hermes_server(managed=lambda: None) is None


CATALOG = {"data": [
    {"id": "auto", "name": "Auto (router picks the best available model)", "context_window": 128000, "available": True},
    {"id": "fusion", "name": "Fusion (panel)", "context_window": 128000, "available": True},
    {"id": "claude-sonnet-4-5", "name": "Sonnet slot (auto-routed to a free model)", "available": True},
    {"id": "auto:mine", "name": "Auto: Mine (named fallback chain)", "available": False, "unavailable_reason": "no_models"},
    {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash", "owned_by": "google", "context_window": 1048576,
     "available": True, "execution_status": "ready", "supported_parameters": ["tools", "temperature"]},
    {"id": "llama-3.1-8b", "name": "Llama 3.1 8B", "context_window": 8192, "available": True,
     "execution_status": "exhausted", "supported_parameters": ["temperature"]},
    {"id": "deepseek-r1", "available": False, "unavailable_reason": "no_key", "execution_status": "needsKey"},
    {"id": "mistral-small", "available": False, "unavailable_reason": "disabled", "execution_status": "needsKey"}]}


def test_cloud_board_keeps_freellmapis_details_and_shows_usable_models():
    cfg = router(routes={"simple": ["freellmapi/llama-3.1-8b"], "complex": ["freellmapi/auto:smart"]})
    found = lm.cloud_board(cfg, "k", get=lambda url, key, timeout: (200, CATALOG),
                           results=lambda: {"freellmapi/gemini-2.5-flash": "pass"})
    ids = [m["id"] for m in found["models"]]
    assert ids == ["auto", "auto:fast", "auto:smart", "fusion", "claude-sonnet-4-5", "gemini-2.5-flash", "llama-3.1-8b"]
    rows = {m["id"]: m for m in found["models"]}
    gemini = rows["gemini-2.5-flash"]
    assert {k: gemini[k] for k in ("kind", "status", "ready", "window", "small", "tools", "tested", "owner", "routes",
                                   "name")} == {"kind": "model", "status": "ready", "ready": True, "window": 1048576,
                                                "small": False, "tools": True, "tested": "pass", "owner": "google",
                                                "routes": [], "name": "Gemini 2.5 Flash"}
    assert rows["llama-3.1-8b"]["small"] and not rows["llama-3.1-8b"]["ready"] and rows["llama-3.1-8b"]["routes"]
    assert rows["auto:smart"]["kind"] == "router" and rows["auto:smart"]["routes"] == ["complex #1"]
    assert rows["claude-sonnet-4-5"]["kind"] == "alias"
    # FreeLLMAPI says needsKey of a model it turned off: its reason tells it apart, so no key is asked for
    assert found["counts"] == {"ready": 1, "exhausted": 1, "needsKey": 1, "disabled": 1} and found["total"] == 10
    everything = lm.cloud_board(cfg, "k", everything=True, get=lambda url, key, timeout: (200, CATALOG),
                                results=dict)
    assert {"deepseek-r1", "auto:mine", "mistral-small"} <= {m["id"] for m in everything["models"]}
    statuses = {m["id"]: (m["status"], m["ready"]) for m in everything["models"]}
    assert statuses["mistral-small"] == ("disabled", False) and statuses["deepseek-r1"] == ("needsKey", False)
    refused = lm.cloud_board(cfg, None, get=lambda url, key, timeout: (401, None))
    assert refused == {"available": False, "reason": "No FREELLMAPI_API_KEY in this profile", "models": [],
                       "counts": {}, "total": 0}


def test_plan_writes_the_defaults_out_and_puts_the_model_first():
    entry = {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama", "context_window": 32768}
    section = lm.plan({}, name="ollama", entry=entry, slot="ollama/qwen3:8b", freellmapi="http://127.0.0.1:3001")
    assert section == {"upstreams": {"freellmapi": {"base_url": "http://127.0.0.1:3001/v1",
                                                    "api_key_env": "FREELLMAPI_API_KEY"}, "ollama": entry},
                       "routes": {"simple": ["ollama/qwen3:8b", "freellmapi/auto:fast"],
                                  "complex": ["freellmapi/auto:smart"]},
                       "classifier": "freellmapi/auto:fast"}
    lm.check(section)  # the router takes it
    again = lm.plan(section, name="ollama", entry={**entry, "context_window": 8192}, slot="ollama/qwen3:8b",
                    freellmapi="x")
    assert again["routes"]["simple"] == ["ollama/qwen3:8b", "freellmapi/auto:fast"]
    assert again["upstreams"]["ollama"]["context_window"] == 8192 and again["upstreams"]["freellmapi"]["base_url"] == \
        "http://127.0.0.1:3001/v1"
    keyed = {"upstreams": {"ollama": {"base_url": "https://x/v1", "api_key_env": "OTHER"}}, "routes": {}}
    with pytest.raises(lm.Refused, match="something else"):
        lm.plan(keyed, name="ollama", entry=entry, slot=None, freellmapi="x")
    with pytest.raises(lm.Refused, match="would refuse"):
        lm.check({"upstreams": {"ollama": entry}, "routes": {"simple": ["nowhere/x"]}})


@pytest.fixture
def hermes_config(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(yaml.safe_dump({"model": {"provider": "custom"}}))
    hc = type(__import__("sys"))("hermes_cli.config")
    hc.load_config = lambda: yaml.safe_load((home / "config.yaml").read_text())
    hc.save_config = lambda config: (home / "config.yaml").write_text(yaml.safe_dump(config))
    monkeypatch.setitem(__import__("sys").modules, "hermes_cli", type(__import__("sys"))("hermes_cli"))
    monkeypatch.setitem(__import__("sys").modules, "hermes_cli.config", hc)
    return home


def test_save_router_writes_config_and_records_it_for_uninstall(hermes_config):
    entry = {"base_url": "http://127.0.0.1:11434/v1", "local": True, "runtime": "ollama", "context_window": 32768}
    section = lm.plan({}, name="ollama", entry=entry, slot=None, freellmapi="http://127.0.0.1:3001")
    assert lm.save_router(hermes_config, section) == ["upstreams", "routes", "classifier"]
    written = yaml.safe_load((hermes_config / "config.yaml").read_text())
    assert written["plugins"]["entries"]["polytropos-router"]["upstreams"]["ollama"] == entry
    assert written["model"] == {"provider": "custom"}
    recorded = state.load_state().profiles[str(hermes_config)]["config_changes"]
    assert [(c["key"].rsplit(".", 1)[1], c["old"]) for c in recorded] == [
        ("upstreams", None), ("routes", None), ("classifier", None)]
    assert lm.save_router(hermes_config, section) == []  # nothing new to write
    with state.lock(), pytest.raises(lm.Refused, match="another command"):
        lm.save_router(hermes_config, {**section, "classifier": None})


def gguf(*pairs, version=3) -> bytes:
    """The head of a GGUF file: (key, type, value), type 4 u32, 6 f32, 7 bool, 8 string, 10 u64, or 9 an array of
    (item type, items)."""
    def text(value):
        return struct.pack("<Q", len(value.encode())) + value.encode()
    numbers = {4: "<I", 6: "<f", 7: "<?", 10: "<Q"}
    out = b"GGUF" + struct.pack("<IQQ", version, 0, len(pairs))
    for key, kind, value in pairs:
        out += text(key) + struct.pack("<I", kind)
        if kind == 9:
            out += struct.pack("<IQ", value[0], len(value[1])) + b"".join(
                text(x) if value[0] == 8 else struct.pack(numbers[value[0]], x) for x in value[1])
        else:
            out += text(value) if kind == 8 else struct.pack(numbers[kind], value)
    return out


WEIGHTS_HEAD = gguf(
    ("general.architecture", 8, "llama"), ("general.tags", 9, (8, ["text-generation", "chat"])),
    ("llama.block_count", 4, 28), ("llama.embedding_length", 4, 3072), ("llama.attention.head_count", 4, 24),
    ("llama.attention.head_count_kv", 4, 8), ("llama.rope.freq_base", 6, 500000.0),
    ("llama.norms", 9, (6, [1.0, 2.0])), ("general.quantized", 7, True), ("general.file_type", 10, 15),
    ("tokenizer.ggml.tokens", 9, (8, ["<s>"] * 1000)), ("tokenizer.ggml.model", 8, "gpt2"))


def test_gguf_metadata_reads_the_numbers_at_the_head_of_a_weights_file():
    info = lm.gguf_metadata(WEIGHTS_HEAD)
    assert info["general.architecture"] == "llama" and info["llama.block_count"] == 28
    assert (info["llama.rope.freq_base"], info["general.quantized"], info["general.file_type"]) == (500000.0, True, 15)
    assert info["tokenizer.ggml.model"] == "gpt2"  # read past the arrays, which it skips
    assert not {"general.tags", "llama.norms", "tokenizer.ggml.tokens"} & set(info)
    assert guard.kv_cache_bytes(info, 1) == PER_TOKEN  # the keys /api/show calls model_info
    cut = lm.gguf_metadata(WEIGHTS_HEAD[:WEIGHTS_HEAD.index(b"llama.attention.head_count_kv") + 10])
    assert cut["llama.attention.head_count"] == 24 and "llama.attention.head_count_kv" not in cut  # the head ends
    assert lm.gguf_metadata(b"GGUF" + struct.pack("<IQQ", 1, 0, 1)) == {}  # version 1 counts in 32 bits
    assert lm.gguf_metadata(b"<html>Not Found</html>" * 3) == {}


def test_registry_model_reads_the_manifest_and_the_head_of_the_weights():
    digest, asked = "sha256:" + "ab" * 32, []

    def fetch(url):
        asked.append(url)
        return {"layers": [{"mediaType": "application/vnd.ollama.image.model", "size": 5_000_000_000,
                            "digest": digest},
                           {"mediaType": "application/vnd.ollama.image.template", "size": 1_000,
                            "digest": "sha256:" + "cd" * 32}]}

    def read(url):
        asked.append(url)
        return WEIGHTS_HEAD
    found = lm.registry_model("qwen3:8b", fetch=fetch, read=read)
    assert found["size"] == 5_000_001_000 and guard.kv_cache_bytes(found["info"], 1) == PER_TOKEN
    assert asked == ["https://registry.ollama.ai/v2/library/qwen3/manifests/8b",
                     f"https://registry.ollama.ai/v2/library/qwen3/blobs/{digest}"]
    assert lm.registry_model("someone/model", fetch=fetch, read=read)["size"] == 5_000_001_000
    assert asked[2] == "https://registry.ollama.ai/v2/someone/model/manifests/latest"
    assert lm.registry_model("hf.co/user/repo:Q4", fetch=fetch, read=read) == {"size": None, "info": {}}
    assert len(asked) == 4  # another registry is never asked
    offline = lambda url: (_ for _ in ()).throw(OSError("offline"))  # noqa: E731
    assert lm.registry_model("qwen3:8b", fetch=offline, read=read) == {"size": None, "info": {}}
    assert lm.registry_model("qwen3:8b", fetch=fetch, read=offline) == {"size": 5_000_001_000, "info": {}}
    odd = lambda url: {"layers": [{"mediaType": "application/vnd.ollama.image.model", "size": 4, "digest": "../x"}]}  # noqa: E731
    assert lm.registry_model("qwen3:8b", fetch=odd, read=offline) == {"size": 4, "info": {}}  # no such digest is read


def test_download_advice_counts_the_context_at_the_window_and_names_a_window_that_fits(tmp_path):
    def advise(total, info=INFO, window=32768):
        return lm.download_advice(tmp_path, "qwen3:8b", window=window, lookup=lambda model: {"size": 5 * GB,
                                                                                           "info": info},
                                  memory=lambda: {"total": total, "available": total - 2 * GB}, loaded=lambda root: [],
                                  platform="linux")
    no = advise(12 * GB)
    assert (no["verdict"], no["kv"], no["window"], no["max_window"]) == ("no", PER_TOKEN * 32768, 32768, 16384)
    assert no["text"] == ("It needs about 9.1 GB with its context at 32,768 tokens, and this machine has 12.9 GB in "
                          "all, of which Polytropos keeps 4.3 GB for the system: it will not fit. With a window of "
                          "16,384 tokens it fits.")
    assert advise(12 * GB, window=16384)["verdict"] == "fits"
    assert advise(32 * GB)["verdict"] == "fits" and advise(32 * GB)["max_window"] is None
    blind = advise(12 * GB, info={})  # the head did not tell the layers: the weights alone, and a caveat
    assert blind["kv"] is None and blind["max_window"] is None and "after the download" in blind["text"]
    assert advise(8 * GB)["max_window"] is None  # not even the weights fit


class Streamed(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_pull_says_stages_and_tenths_and_stops_on_ollamas_error():
    lines = [{"status": "pulling manifest"}] + [
        {"status": "pulling 6a0746a1ec1a", "digest": "sha256:x", "total": 4 * GB, "completed": c * GB // 2}
        for c in range(9)] + [{"status": "verifying sha256 digest"}, {"status": "success"}]
    said = []
    lm.pull("http://127.0.0.1:11434", "qwen3:8b", said.append,
            open_=lambda request, timeout: Streamed(b"\n".join(json.dumps(x).encode() for x in lines)))
    assert said[0] == "Reading the model's manifest" and said[-1] == "Downloaded"
    assert [s for s in said if s.startswith("Downloading")] == [
        f"Downloading: {p}% of 4.3 GB" for p in (0, 10, 20, 30, 50, 60, 70, 80, 100)]
    with pytest.raises(RuntimeError, match="file does not exist"):
        lm.pull("http://x", "nope", said.append,
                open_=lambda request, timeout: Streamed(b'{"error": "pull model manifest: file does not exist"}'))


def test_delete_tells_a_missing_model():
    import urllib.error

    def missing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)
    assert lm.delete("http://127.0.0.1:11434", "nope", open_=missing) is False
    assert lm.delete("http://127.0.0.1:11434", "qwen3:8b", open_=lambda request, timeout: Streamed(b"")) is True

    def failing(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "boom", {}, None)
    with pytest.raises(RuntimeError, match="HTTP 500"):
        lm.delete("http://127.0.0.1:11434", "qwen3:8b", open_=failing)

    def refused(request, timeout):
        raise ConnectionRefusedError
    with pytest.raises(RuntimeError, match="Ollama does not answer: ConnectionRefusedError"):
        lm.delete("http://127.0.0.1:11434", "qwen3:8b", open_=refused)


def test_machine_reports_ram_the_guard_hermes_and_the_last_sleep_check(tmp_home):
    home = tmp_home / ".hermes"
    home.mkdir()
    board.save_doctor(home, [{"id": "sleep", "status": "warn", "label": "Windows sleeps after 30 minutes",
                              "fix": "powercfg /change standby-timeout-ac 0"}])
    found = lm.machine(home, platform="win32", memory=lambda: {"total": 16 * GB, "available": 4 * GB},
                       signals=lambda: guard.Signals("normal", None, 50 * GB),
                       hermes=lambda h: {"pressure": "ok"}, which=lambda tool: None)
    assert found["load_pct"] == 75 and found["guard"]["limits"] == {"warning_pct": 90, "critical_pct": 95}
    assert found["guard"]["allowed"] and found["hermes"] == {"pressure": "ok"} and found["sleep"]["status"] == "warn"
    assert found["awake"] == {"works": True, "needs": None}
    linux = lm.machine(home, platform="linux", memory=lambda: {"total": None, "available": None},
                       signals=lambda: guard.Signals("unknown", None, None), hermes=lambda h: None,
                       which=lambda tool: None)
    assert linux["guard"]["limits"] is None and linux["awake"] == {"works": False, "needs": "systemd-inhibit"}


# --- the guard's Windows limits as settings [137]

def test_configured_limits_follow_the_profiles_settings(tmp_home):
    home = tmp_home / ".hermes"
    home.mkdir()
    own = {"plugins": {"entries": {"polytropos": {"settings": {"guard_load_warning_pct": 85,
                                                               "guard_load_critical_pct": 97}}}}}
    (home / "config.yaml").write_text(yaml.safe_dump(own))
    assert (guard.configured_limits(home).load_warning_pct, guard.configured_limits(home).load_critical_pct) == (85, 97)
    signals = guard.read_signals(platform="win32", memory_status=lambda: (86, 16 * GB), disk_path=tmp_home)
    assert signals.pressure == "warning"  # 86% is past the profile's 85%, not the default 90%
    own["plugins"]["entries"]["polytropos"]["settings"]["guard_load_warning_pct"] = 98  # not below critical
    (home / "config.yaml").write_text(yaml.safe_dump(own))
    import os
    os.utime(home / "config.yaml", ns=(1, 10**18))
    assert guard.configured_limits(home) == guard.Limits()
    assert guard.configured_limits(tmp_home / "nowhere") == guard.Limits()


def test_configured_limits_read_through_hermes_yaml_without_pyyaml(tmp_home, monkeypatch):
    home = tmp_home / ".hermes"
    home.mkdir()
    own = {"plugins": {"entries": {"polytropos": {"settings": {"guard_load_warning_pct": 70,
                                                               "guard_load_critical_pct": 80}}}}}
    (home / "config.yaml").write_text(yaml.safe_dump(own))
    monkeypatch.setitem(sys.modules, "hermes_yaml", SimpleNamespace(safe_load=yaml.safe_load))
    monkeypatch.setitem(sys.modules, "yaml", None)  # Hermes reads YAML through ruamel and ships no PyYAML
    monkeypatch.setattr(guard, "_limits_read", {})
    limits = guard.configured_limits(home)
    assert (limits.load_warning_pct, limits.load_critical_pct) == (70, 80)


def test_settings_show_and_check_the_guard_limits():
    view = settings.view({}, models=[], polymetis_skills=[], polymetis_installed=False, memory_provider=None)
    assert view["polytropos"]["limits"] == {"guard_load_warning_pct": 90, "guard_load_critical_pct": 95}
    assert view["polytropos"]["values"] == {"guard_hook": True, "awake": True}
    key = settings.POLYTROPOS + ".guard_load_warning_pct"
    assert settings.changes("polytropos", {}, {"guard_load_warning_pct": 80}) == [(key, None, 80)]
    for bad in ({"guard_load_warning_pct": 96}, {"guard_load_critical_pct": 100}, {"guard_load_warning_pct": True},
                {"guard_load_warning_pct": 40}):
        with pytest.raises(settings.Invalid):
            settings.changes("polytropos", {}, bad)
    assert settings.changes("polytropos", {}, {"awake": False, "guard_load_critical_pct": 98}) == [
        (settings.POLYTROPOS + ".awake", None, False), (settings.POLYTROPOS + ".guard_load_critical_pct", None, 98)]


# --- the sleep check on Windows and Linux [38]

POWERCFG = """Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced)
  Subgroup GUID: 238c9fa8-0aad-41ed-83f4-97be242c8f20  (Sleep)
    Power Setting GUID: 29f6c1db-86da-48c5-9fdb-f2b67b1f44da  (Sleep after)
      Minimum Possible Setting: 0x00000000
      Maximum Possible Setting: 0xffffffff
      Possible Settings increment: 0x00000001
      Possible Settings units: Seconds
    Current AC Power Setting Index: 0x{ac:08x}
    Current DC Power Setting Index: 0x00000384
"""


def ctx_for(tmp_path, platform, answers):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return SimpleNamespace(stdout=answers.get(argv[0], ""))
    return SimpleNamespace(platform=platform, hermes_home=tmp_path / ".hermes", home=tmp_path, run=run), calls


def test_windows_sleep_check_reads_powercfg_when_the_gateway_runs_in_the_background(tmp_path):
    ctx, calls = ctx_for(tmp_path, "win32", {"powercfg": POWERCFG.format(ac=1800)})
    assert sleepcheck.check(ctx) == [] and calls == []  # no gateway service: nothing to keep awake
    (tmp_path / ".hermes" / "gateway-service").mkdir(parents=True)
    (tmp_path / ".hermes" / "gateway-service" / "Hermes_Gateway.cmd").write_text("")
    [warn] = sleepcheck.check(ctx)
    assert (warn.status, warn.fix) == ("warn", "powercfg /change standby-timeout-ac 0") and "30 minutes" in warn.label
    ctx, _ = ctx_for(tmp_path, "win32", {"powercfg": POWERCFG.format(ac=0)})
    [ok] = sleepcheck.check(ctx)
    assert ok.status == "ok" and "15 minutes" in ok.detail
    ctx, _ = ctx_for(tmp_path, "win32", {"powercfg": "Zugriff verweigert"})
    assert sleepcheck.check(ctx)[0].status == "info"


def test_windows_sleep_check_reads_powercfg_in_the_oem_code_page(tmp_path):
    """A German Windows writes powercfg's labels in code page 850, which UTF-8 refuses; the values still count."""
    german = POWERCFG.format(ac=1800).replace("Possible", "Mögliche").replace("Current", "Aktueller").encode("cp850")

    def run(argv, **kw):  # subprocess decodes as UTF-8 under PYTHONUTF8=1, with the errors the caller asks for
        return SimpleNamespace(stdout=german.decode("utf-8", kw.get("errors", "strict")))
    (tmp_path / ".hermes" / "gateway-service").mkdir(parents=True)
    (tmp_path / ".hermes" / "gateway-service" / "Hermes_Gateway.cmd").write_text("")
    ctx = SimpleNamespace(platform="win32", hermes_home=tmp_path / ".hermes", home=tmp_path, run=run)
    [warn] = sleepcheck.check(ctx)
    assert warn.status == "warn" and "30 minutes" in warn.label

    def refusing(argv, **kw):
        raise UnicodeDecodeError("utf-8", b"\x94", 0, 1, "invalid start byte")
    ctx = SimpleNamespace(platform="win32", hermes_home=tmp_path / ".hermes", home=tmp_path, run=refusing)
    assert sleepcheck.check(ctx)[0].status == "info"  # never a crash of the doctor


def test_linux_sleep_check(tmp_path):
    unit = tmp_path / ".config" / "systemd" / "user"
    unit.mkdir(parents=True)
    (unit / "hermes-gateway.service").write_text("")
    masked = "masked\nmasked\nmasked\nmasked\n"
    assert sleepcheck.check(ctx_for(tmp_path, "linux", {"systemctl": masked})[0])[0].status == "ok"
    [gnome] = sleepcheck.check(ctx_for(tmp_path, "linux", {"systemctl": "static\n", "gsettings": "'suspend'\n"})[0])
    assert gnome.status == "warn" and gnome.fix.startswith("gsettings set")
    [logind] = sleepcheck.check(ctx_for(tmp_path, "linux", {"busctl": 's "suspend"\n'})[0])
    assert logind.status == "warn" and logind.fix == sleepcheck.MASK
    assert sleepcheck.check(ctx_for(tmp_path, "linux", {"busctl": 's "ignore"\n'})[0])[0].status == "ok"
    assert sleepcheck.check(ctx_for(tmp_path, "darwin", {})[0]) == []


def test_cloud_board_asks_freellmapi_at_the_root_it_is_given():
    """The dashboard passes the port FreeLLMAPI uses now; the router default keeps the port of its import."""
    seen = []
    lm.cloud_board(router(), "k", get=lambda url, key, timeout: (seen.append(url), (None, None))[1], results=dict,
                   root="http://127.0.0.1:31415")
    assert seen == ["http://127.0.0.1:31415/v1/models"]
