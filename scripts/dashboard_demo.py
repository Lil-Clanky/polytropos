"""A Hermes dashboard with the Polytropos tab and made-up data, to try the tab on this machine.

    python scripts/dashboard_demo.py --hermes PATH_TO_HERMES [--root .sandbox/dashboard] [--port 9200] [--webapp]

It starts two stand-in servers that play FreeLLMAPI and Ollama, builds a sandbox Hermes home with the pack's plugins
linked from this checkout (edits to the tab's JavaScript and CSS show after a browser reload; Python edits need a
restart of this script), writes a week of made-up router traces, a notes folder and Holographic facts for the Memory
view, and starts `hermes dashboard`. Every --every seconds it sends a real turn through Hermes and the router to the
stand-ins, so the routing log moves. Nothing reaches the machine's own Hermes home, FreeLLMAPI or Ollama: the sandbox
has its own HOME and HERMES_HOME. Ctrl+C stops it all.
With --webapp it also serves Hermes's Desktop in a browser (`hermes webapp`, on the port + 12), so the Desktop half
can be tried there.
"""

import argparse
import hashlib
import itertools
import json
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hermes_sandbox import REPO, run_oneshot, sandbox_env  # noqa: E402

PROVIDERS = ["groq", "cerebras", "google", "mistral", "openrouter"]
ROUTED = ["groq/llama-3.3-70b-versatile", "cerebras/qwen-3-235b-a22b", "google/gemini-2.5-flash",
          "mistral/mistral-small-latest"]
LOCAL_MODELS = {  # name: (size in bytes, parameter size, family); the embedding model as versions.lock names it
    "llama3.2:3b": (2_019_393_189, "3.2B", "llama"), "qwen3:4b": (2_620_788_260, "4.0B", "qwen3"),
    "gemma3:1b": (815_319_791, "1.0B", "gemma3"), "nomic-embed-text:v1.5": (274_302_450, "137M", "nomic-bert")}
CLASSIFY = re.compile(r"code|debug|plan|refactor|research|write|analy", re.I)
PROMPTS = ["hi, how are you today?", "what time is it in Tokyo?", "write a small python function that adds numbers",
           "plan a three-day trip to Lisbon", "thanks!", "debug this: list index out of range",
           "remind me what we talked about", "research the best e-bike for city use",
           "where do I live and how do I get to work?"]


# --- the stand-ins

class StandIns:
    """FreeLLMAPI and Ollama as far as the router and the tab ask them. Every request is kept in ``seen``."""

    def __init__(self, freellmapi_port: int, ollama_port: int):
        self.seen: list[dict] = []
        self.used = {p: random.randint(40, 400) for p in PROVIDERS}
        self.used["openrouter"] = 186  # one pool nearly used up, so the tab shows what LOW looks like
        self.models = dict(LOCAL_MODELS)
        self.calls = itertools.count()
        self.fl = FlDashboard(self)  # p2-freellmapi-ui: FreeLLMAPI's dashboard API, for the FreeLLMAPI view
        self.servers = [self._server(freellmapi_port, "freellmapi"), self._server(ollama_port, "ollama")]

    def _server(self, port: int, role: str) -> ThreadingHTTPServer:
        server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        server.daemon_threads = True
        server.role, server.stand_ins = role, self
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server

    def stop(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def quota(self) -> dict:
        now = time.time()
        pools = []
        for platform, limit in zip(PROVIDERS, (14_400, 1_000, 1_500, 2_000, 200)):
            used = min(limit, self.used[platform])
            remaining = limit - used
            pools.append({"platform": platform, "pool": f"{platform}::account", "used": used, "remaining": remaining,
                          "limit": limit, "remaining_pct": round(100 * remaining / limit),
                          "reset_at": time.strftime("%Y-%m-%dT23:59:59Z", time.gmtime(now)),
                          "low_balance": remaining / limit < 0.1 or remaining <= 20,
                          "seconds_until_reset": int(86400 - now % 86400),
                          "rate_per_min": round(random.uniform(0.2, 3.5), 2),
                          "estimated_exhaustion_at": None})
        pools.sort(key=lambda p: not p["low_balance"])
        return {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                "low_balance_threshold": {"pct": 0.1, "absolute": 20, "absolute_min_limit": 200}, "pools": pools}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status: int, body, headers: dict | None = None, kind: str = "application/json") -> None:
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        role, si, path = self.server.role, self.server.stand_ins, self.path.split("?")[0].rstrip("/")
        if path == "/_seen":  # what the stand-ins got, to check what reached a "cloud" and a "local" model
            return self._send(200, [s for s in si.seen if s["role"] == role][-40:])
        if fl_route(self, "GET"):  # p2-freellmapi-ui
            return
        if role == "freellmapi":
            if path == "/livez":
                return self._send(200, {"status": "ok", "version": "0.16.36", "uptime_s": 4242,
                                        "stored_keys_decryptable": True})
            if path == "/readyz":
                return self._send(200, {"status": "ok", "ready_upstreams": 4})
            if path == "/v1/models":
                rows = [{"id": "auto", "object": "model", "available": True},
                        {"id": "fusion", "object": "model", "available": True}]
                rows += [{"id": m, "object": "model", "execution_status": "ready"} for m in ROUTED]
                rows += [{"id": "openrouter/deepseek-r1:free", "object": "model", "execution_status": "needsKey"},
                         {"id": "cerebras/llama-4-scout", "object": "model", "execution_status": "exhausted"}]
                return self._send(200, {"object": "list", "data": rows})
            if path == "/v1/providers":
                providers = [{"platform": "groq", "name": "Groq", "status": "healthy", "keys": 2,
                              "requests_remaining_pct": 72},
                             {"platform": "cerebras", "name": "Cerebras", "status": "rate_limited", "keys": 1,
                              "resume_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 900))},
                             {"platform": "google", "name": "Google AI Studio", "status": "healthy", "keys": 1},
                             {"platform": "mistral", "name": "Mistral", "status": "healthy", "keys": 1},
                             {"platform": "openrouter", "name": "OpenRouter", "status": "invalid", "keys": 1,
                              "last_error": "401 from the provider"}]
                return self._send(200, {"providers": providers,
                                        "counts": {"healthy": 3, "rate_limited": 1, "invalid": 1, "unknown": 0}})
            if path == "/v1/quota-forecast":
                return self._send(200, si.quota())
            if path == "/keys":
                return self._send(200, "<h1>FreeLLMAPI stand-in</h1><p>Here you would add a provider key.</p>",
                                  kind="text/html")
        if role == "ollama":
            if path == "/api/version":
                return self._send(200, {"version": "0.12.6"})
            if path == "/api/tags":
                return self._send(200, {"models": [
                    {"name": n, "model": n, "size": s, "details": {"parameter_size": p, "family": f,
                                                                   "quantization_level": "Q4_K_M"}}
                    for n, (s, p, f) in si.models.items()]})
            if path == "/api/ps":
                return self._send(200, {"models": [{"name": "llama3.2:3b", "model": "llama3.2:3b",
                                                    "size": 2_900_000_000, "size_vram": 0}]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        role, si, path = self.server.role, self.server.stand_ins, self.path.split("?")[0].rstrip("/")
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if fl_route(self, "POST", body):  # p2-freellmapi-ui: before seen, which must never hold a pasted key
            return
        si.seen.append({"role": role, "path": path, "body": body, "auth": self.headers.get("Authorization")})
        del si.seen[:-200]
        if path == "/v1/chat/completions":
            return self._chat(body)
        if role == "ollama":
            if path == "/api/show":
                return self._send(200, {"model_info": {"llama.block_count": 28, "llama.attention.head_count_kv": 8,
                                                       "llama.embedding_length": 3072,
                                                       "llama.attention.head_count": 24}})
            if path == "/api/pull":
                si.models.setdefault(_tagged(body.get("model") or body.get("name")), (274_302_450, "137M", "bert"))
                return self._send(200, {"status": "success"})
            if path == "/api/delete" or path == "/api/generate":
                return self._send(200, {})
            if path == "/v1/embeddings":
                texts = body.get("input") if isinstance(body.get("input"), list) else [body.get("input") or ""]
                return self._send(200, {"object": "list", "data": [
                    {"object": "embedding", "index": i, "embedding": _vector(str(t))} for i, t in enumerate(texts)]})
        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        self._send(200, {})

    # --- p2-freellmapi-ui
    def do_PATCH(self):  # FreeLLMAPI's provider switch
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not fl_route(self, "PATCH", body):
            self._send(404, {"error": "not found"})
    # --- end p2-freellmapi-ui

    def _chat(self, body: dict) -> None:
        role, si = self.server.role, self.server.stand_ins
        messages = body.get("messages") or []
        system = str((messages[0] or {}).get("content") or "") if messages else ""
        last = next((m for m in reversed(messages) if m.get("role") == "user"), {})
        text = last.get("content") if isinstance(last.get("content"), str) else ""
        headers, calls = {}, None
        offered = {(t.get("function") or {}).get("name") for t in body.get("tools") or [] if isinstance(t, dict)}
        if system.startswith("You are a model-routing classifier"):
            answer = "complex" if CLASSIFY.search(text) else "simple"
        else:
            n = next(si.calls)
            if role == "ollama" and n % 5 == 4:  # now and then the local model fails, and the router falls back
                return self._send(500, {"error": {"message": "stand-in: model runner crashed"}})
            answer = ("[demo stand-in] A short answer from the local model." if role == "ollama"
                      else "[demo stand-in] A short answer from a free cloud model.")
            if "where do I live" in text and messages[-1] is last and "tool_call" in offered:
                # look in the notes, the way a model reaches a plugin tool behind Hermes's tool search
                answer, calls = "", [{"id": f"call_{n}", "type": "function", "function": {
                    "name": "tool_call", "arguments": json.dumps(
                        {"calls": [{"name": "notes_search", "arguments": {"query": "work"}}]})}}]
        if role == "freellmapi":
            via = ROUTED[next(si.calls) % len(ROUTED)]
            headers["X-Routed-Via"] = via
            si.used[via.partition("/")[0]] += 1
        usage = {"prompt_tokens": max(1, len(json.dumps(messages)) // 4), "completion_tokens": len(answer) // 4}
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        model = body.get("model") or "auto"
        if not body.get("stream"):
            message = {"role": "assistant", "content": answer or None, **({"tool_calls": calls} if calls else {})}
            return self._send(200, {"id": "demo", "object": "chat.completion", "created": int(time.time()),
                                    "model": model, "usage": usage, "choices": [
                                        {"index": 0, "finish_reason": "tool_calls" if calls else "stop",
                                         "message": message}]}, headers)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()

        def send(payload: dict | str) -> None:
            data = ("data: " + (payload if isinstance(payload, str) else json.dumps(payload)) + "\n\n").encode()
            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))

        def chunk(delta: dict, finish=None) -> dict:
            return {"id": "demo", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

        send(chunk({"role": "assistant", "content": ""}))
        for word in re.findall(r"\S+\s*", answer):
            send(chunk({"content": word}))
        if calls:
            send(chunk({"tool_calls": [{"index": i, **call} for i, call in enumerate(calls)]}))
        send(chunk({}, "tool_calls" if calls else "stop"))
        if (body.get("stream_options") or {}).get("include_usage"):
            send({"id": "demo", "object": "chat.completion.chunk", "created": int(time.time()), "model": model,
                  "choices": [], "usage": usage})
        send("[DONE]")
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def _tagged(name) -> str:
    name = str(name or "")
    return name if ":" in name else f"{name}:latest"


def _vector(text: str) -> list[float]:
    seed = hashlib.sha256(text.encode()).digest()
    return [((seed[i % 32] + i) % 97) / 97 - 0.5 for i in range(64)]


# --- p2-freellmapi-ui
# FreeLLMAPI's dashboard API (server/src/routes/auth.ts, settings.ts, keys.ts, health.ts and analytics.ts's summary),
# /v1/usage and its root page, as far as the FreeLLMAPI view asks them, shaped like tests/fake_freellmapi.py. Sessions
# come the way the desktop app hands them to a loopback caller. A key pasted into the key helper is never kept, logged
# or sent back.
FL_UNIFIED = "freellmapi-" + "5eed" * 12  # db/index.ts's shape; Connect saves it in the sandbox's .env
FL_PLATFORMS = {  # platform: (FreeLLMAPI's label, needs no key, kind); a part of FreeLLMAPI's list
    "groq": ("Groq", False, "chat"), "cerebras": ("Cerebras", False, "chat"),
    "google": ("Google AI Studio", False, "chat"), "mistral": ("Mistral", False, "chat"),
    "openrouter": ("OpenRouter", False, "chat"), "cloudflare": ("Cloudflare Workers AI", False, "chat"),
    "zhipu": ("Zhipu AI (Z.ai)", False, "chat"), "cohere": ("Cohere", False, "chat"),
    "nvidia": ("NVIDIA NIM", False, "chat"), "huggingface": ("HuggingFace Router", False, "chat"),
    "kilo": ("Kilo Gateway (no key needed)", True, "chat"), "ovh": ("OVH AI Endpoints (no key needed)", True, "chat"),
    "aihorde": ("AI Horde (no key needed, slow)", True, "chat"),
    "tavily": ("Tavily (1,000 searches/month)", False, "search"),
    "parallel": ("Parallel (no key needed)", True, "search")}
FL_WINDOWS = {"groq": "rolling_window", "cerebras": "fixed_calendar", "google": "fixed_calendar",
              "mistral": "provider_reported", "openrouter": "fixed_calendar"}  # each request pool's reset


def _fl_iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))


class FlDashboard:
    """The stand-in's FreeLLMAPI dashboard: sessions, key rows (as /v1/providers has them), the keyless offer and this
    month's use."""

    def __init__(self, stand_ins: "StandIns"):
        self.si, self.lock, self.sessions = stand_ins, threading.Lock(), set()
        checked, failing = _fl_iso(time.time() - 3600), {"cerebras": "rate_limited", "openrouter": "invalid"}
        self.keys = [{"id": n, "platform": p, "label": label, "status": failing.get(p, "healthy"), "enabled": True,
                      "keyless": False, "maskedKey": "****", "maskedProxyUrl": "",
                      "lastHealthError": "401 from the provider" if p == "openrouter" else None,
                      "lastCheckedAt": checked}
                     for n, (p, label) in enumerate([("groq", "main"), ("groq", "spare"), ("cerebras", ""),
                                                     ("google", ""), ("mistral", ""), ("openrouter", "")], 1)]
        self.offer = ["ovh", "aihorde"]  # the keyless providers FreeLLMAPI offers to turn on
        self.month = {k["id"]: random.randint(600, 5000) for k in self.keys}  # requests before the demo started

    def handle(self, method: str, path: str, auth: str | None, body) -> tuple | None:
        if path == "" and method == "GET":
            page = "<h1>FreeLLMAPI stand-in</h1><p>FreeLLMAPI's own dashboard would be here.</p>"
            return 200, page, None, "text/html"
        if path == "/v1/usage" and method == "GET":
            return 200, self.usage()
        if not path.startswith("/api/"):
            return None
        body = body if isinstance(body, dict) else {}
        with self.lock:
            if path.startswith("/api/auth/"):
                return self._auth(method, path, body)
            if not (auth or "").startswith("Bearer ") or auth[7:] not in self.sessions:
                return 401, {"error": {"message": "Authentication required", "type": "authentication_error"}}
            return self._api(method, path, body) or (404, {"error": {"message": "Not found"}})

    def _auth(self, method: str, path: str, body: dict) -> tuple:
        if path == "/api/auth/status":
            return 200, {"needsSetup": False, "authenticated": False, "email": None, "desktop": True}
        if path == "/api/auth/desktop-session" and method == "POST":
            token = os.urandom(16).hex()
            self.sessions.add(token)
            return 200, {"token": token}
        if path == "/api/auth/login" and method == "POST":  # no password account: the desktop session is the way in
            return 401, {"error": {"message": "Invalid email or password", "type": "authentication_error"}}
        return 404, {"error": {"message": "Not found"}}

    def _api(self, method: str, path: str, body: dict) -> tuple | None:
        if path == "/api/settings/api-key" and method == "GET":
            return 200, {"apiKey": FL_UNIFIED}
        if path == "/api/settings/version" and method == "GET":
            return 200, {"version": "0.16.36"}
        if path == "/api/keys/providers" and method == "GET":
            rows = [{"platform": p, "name": name, "kind": kind, "keyless": keyless,
                     "configured": any(k["platform"] == p for k in self.keys),
                     "keyCount": sum(k["platform"] == p for k in self.keys),
                     "enabledKeyCount": sum(k["platform"] == p and k["enabled"] for k in self.keys)}
                    for p, (name, keyless, kind) in FL_PLATFORMS.items()]
            configured = sum(r["configured"] for r in rows)
            return 200, {"providers": rows, "summary": {"total": len(rows), "configured": configured,
                                                        "unconfigured": len(rows) - configured}}
        if path == "/api/keys" and method == "GET":
            return 200, self.keys
        if path == "/api/keys" and method == "POST":
            platform, key = body.get("platform"), str(body.get("key") or "").strip()
            if platform not in FL_PLATFORMS:
                return 400, {"error": {"message": "Invalid enum value"}}
            if not key and not FL_PLATFORMS[platform][1]:
                return 400, {"error": {"message": "key is required"}}
            row = self._row(platform, str(body.get("label") or ""), keyless=not key)
            return (201 if key else 200), {"id": row["id"], "platform": platform, "label": row["label"],
                                           "maskedProxyUrl": "", "maskedKey": row["maskedKey"], "status": "unknown",
                                           "enabled": True, "modelsAvailable": 4, "notice": None}
        if path.startswith("/api/keys/platform/") and method == "PATCH":
            platform, enabled = path.rpartition("/")[2], body.get("enabled")
            if platform not in FL_PLATFORMS:
                return 400, {"error": {"message": f"Invalid platform '{platform}'"}}
            if not isinstance(enabled, bool):
                return 400, {"error": {"message": "enabled must be a boolean"}}
            rows = [k for k in self.keys if k["platform"] == platform]
            for row in rows:
                row["enabled"] = enabled
            return 200, {"success": True, "enabled": enabled, "updatedKeys": len(rows)}
        if path == "/api/keys/keyless-available" and method == "GET":
            return 200, {"providers": [{"platform": p, "name": FL_PLATFORMS[p][0]} for p in self.offer]}
        if path == "/api/keys/keyless-available/enable" and method == "POST":
            enabled = list(self.offer)
            for platform in enabled:
                self._row(platform, "", keyless=True)
            return 200, {"enabled": enabled}
        if path == "/api/keys/keyless-available/dismiss" and method == "POST":
            self.offer = []
            return 200, {"ok": True}
        if (match := re.fullmatch(r"/api/health/check/(\d+)", path)) and method == "POST":
            row = next((k for k in self.keys if k["id"] == int(match.group(1))), None)
            if row is None:  # services/health.ts: an id without a key row is status 'error', not a 404
                return 200, {"keyId": int(match.group(1)), "status": "error"}
            if row["status"] == "unknown":  # a key just added; the stand-in's providers take every key
                row["status"] = "healthy"
            row["lastCheckedAt"] = _fl_iso(time.time())
            return 200, {"keyId": row["id"], "status": row["status"]}
        if path == "/api/health" and method == "GET":
            return 200, {"platforms": [], "keys": [], "quotaStates": self.quota_states(), "degradation": None,
                         "keyStore": {"decryptable": True}}
        if path == "/api/analytics/summary" and method == "GET":  # routes/analytics.ts; here every range is this month
            return 200, {"totalRequests": sum(self.month.values()) + sum(self.si.used.values())}
        return None

    def _row(self, platform: str, label: str, *, keyless: bool) -> dict:
        row = {"id": max((k["id"] for k in self.keys), default=0) + 1, "platform": platform, "label": label,
               "status": "unknown", "enabled": True, "keyless": keyless, "maskedKey": "" if keyless else "****",
               "maskedProxyUrl": "", "lastHealthError": None, "lastCheckedAt": None}
        self.keys.append(row)
        self.offer = [p for p in self.offer if p != platform]
        return row

    def quota_states(self) -> list[dict]:
        """Every request pool of /v1/quota-forecast with its reset window, and the token pools the forecast leaves out:
        Groq's per minute, Cerebras's with a balance FreeLLMAPI does not know, Mistral's refilling one."""
        now = time.time()
        day_end = _fl_iso(now - now % 86400 + 86400)
        rows = [{"platform": p["platform"], "quotaPoolKey": p["pool"], "metric": "requests", "limit": p["limit"],
                 "remaining": p["remaining"], "resetAt": day_end, "resetStrategy": FL_WINDOWS[p["platform"]]}
                for p in self.si.quota()["pools"]]
        used = self.si.used
        return rows + [
            {"platform": "groq", "quotaPoolKey": "groq::account", "metric": "tokens", "limit": 500_000,
             "remaining": max(0, 500_000 - used["groq"] * 700), "resetAt": _fl_iso(now - now % 60 + 60),
             "resetStrategy": "rolling_window"},
            {"platform": "cerebras", "quotaPoolKey": "cerebras::account", "metric": "tokens", "limit": 1_000_000,
             "remaining": None, "resetAt": day_end, "resetStrategy": "fixed_calendar"},
            {"platform": "mistral", "quotaPoolKey": "mistral::account", "metric": "tokens", "limit": 1_000_000,
             "remaining": max(0, 1_000_000 - used["mistral"] * 900), "resetAt": None, "resetStrategy": "token_bucket"}]

    def usage(self) -> dict:
        """This month's requests and tokens per provider and per key; today's stand-in traffic counts on each
        provider's first key."""
        now = time.gmtime()
        year, month = (now.tm_year + 1, 1) if now.tm_mon == 12 else (now.tm_year, now.tm_mon + 1)
        with self.lock:
            first, by_key = {}, []
            for k in self.keys:
                lead = first.setdefault(k["platform"], k["id"]) == k["id"]
                requests = self.month.get(k["id"], 0) + (self.si.used.get(k["platform"], 0) if lead else 0)
                by_key.append({"keyId": k["id"], "platform": k["platform"], "label": k["label"],
                               "enabled": k["enabled"], "requests": requests, "tokens": requests * 640,
                               "requestCap": None, "tokenCap": 2_000_000 if k["id"] == 2 else None})
        by_platform = [{"platform": p, "requests": sum(k["requests"] for k in by_key if k["platform"] == p),
                        "tokens": sum(k["tokens"] for k in by_key if k["platform"] == p)} for p in first]
        by_platform.append({"platform": "removed", "requests": 37, "tokens": 23_680})  # keys deleted this month
        return {"object": "usage", "month": time.strftime("%Y-%m", now),
                "resetsAt": f"{year:04d}-{month:02d}-01T00:00:00.000Z",
                "requests": sum(r["requests"] for r in by_platform), "tokens": sum(r["tokens"] for r in by_platform),
                "byPlatform": by_platform, "byKey": by_key}


def fl_route(handler: BaseHTTPRequestHandler, method: str, body=None) -> bool:
    """Answer a request to the FreeLLMAPI stand-in that FlDashboard knows; False for every other request."""
    if handler.server.role != "freellmapi":
        return False
    path = handler.path.split("?")[0].rstrip("/")
    answer = handler.server.stand_ins.fl.handle(method, path, handler.headers.get("Authorization"), body)
    if answer is None:
        return False
    handler._send(*answer)
    return True
# --- end p2-freellmapi-ui


# --- the sandbox home

def router_settings(freellmapi: str, ollama: str) -> dict:
    return {"upstreams": {"freellmapi": {"base_url": f"{freellmapi}/v1", "api_key_env": "FREELLMAPI_API_KEY"},
                          "ollama": {"base_url": f"{ollama}/v1", "local": True, "runtime": "ollama",
                                     "context_window": 32768}},
            "routes": {"simple": ["ollama/llama3.2:3b", "freellmapi/auto"], "complex": ["freellmapi/auto"]},
            "classifier": "freellmapi/auto", "default_route": "complex", "channel_hints": {"whatsapp": "simple"},
            "save_traces": True}


def pack_ref(repo: str) -> str | None:
    pack = yaml.safe_load((REPO / "hermes-pack.yaml").read_text())
    return next((p.get("ref") for p in pack.get("plugins") or [] if p.get("repo") == repo), None)


def polymetis(root: Path) -> Path | None:
    """Polymetis at the pack's pin, cloned once into the sandbox; None when that fails, as offline."""
    folder = root / "src" / "polymetis"
    ref = pack_ref("Lil-Clanky/polymetis")
    if not (folder / "plugin.yaml").is_file():
        folder.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(["git", "clone", "-q", "https://github.com/Lil-Clanky/polymetis", str(folder)],
                              capture_output=True, text=True)
        if done.returncode:
            print(f"Polymetis was not cloned, so the Skills view stays empty: {done.stderr.strip()[:200]}")
            return None
    if ref:
        subprocess.run(["git", "-C", str(folder), "-c", "advice.detachedHead=false", "checkout", "-q", ref],
                       capture_output=True)
    return folder


NOTES = {  # the demo's notes folder: [[wikilinks]] (five to notes that do not exist), #tags, front matter, a Markdown link
    "Home.md": "---\naliases: [my place]\ntags: [place]\n---\nI live on the Oudegracht in [[Utrecht]] and cycle to [[Work]] "
               "on the bike from [[E-bike research|my e-bike notes]].\n",
    "Work.md": "The office is at the [[Utrecht]] Science Park, 25 minutes by bike from [[Home]]. Team: [[Ana]], [[Joost]]. "
               "#work\n",
    "Utrecht.md": "City notes. The market is on Saturday, see [[Groceries]]. #place\n",
    "Ana.md": "Ana leads [[Project Lisbon]] since October and prefers calls in the morning. #people\n",
    "Joost.md": "Joost runs the [[Homelab]] at work. Birthday in March. #people\n",
    "Project Lisbon.md": "---\ntags: [project, travel]\n---\nThree days in May with [[Ana]]. Money in [[Budget 2026]]. "
                         "Days: [[Lisbon day 1]], [[Lisbon day 2]], [[Lisbon day 3]].\n",
    "Trips/Lisbon day 1.md": "Alfama on foot, tram 28, dinner in Bairro Alto. Back to [[Project Lisbon]]. #travel\n",
    "Trips/Lisbon day 2.md": "Belem and the queue at [[Pasteis de Belem]]. #travel #food\n",
    "Trips/Lisbon day 3.md": "Sintra by train, back in time for the flight. See the [[Packing list]]. #travel\n",
    "Packing list.md": "- passport\n- rain jacket\n- the charger stays home with the [[E-bike research|e-bike]]\n#travel\n",
    "Budget 2026.md": "Travel 1,200 euro, [[E-bike research|e-bike]] 2,500 euro, [[Homelab]] 400 euro. #money\n",
    "E-bike research.md": "Comparing the [[Cortina E-Common]], the [[VanMoof S5]] and the [[Gazelle Ultimate]] for 25 km a "
                          "day in town. #research #bike\n",
    "Homelab.md": "A Mac mini with [[Hermes]] and [[Ollama]]. See [[Local models]]. #tech\n",
    "Hermes.md": "The agent. It routes with [[Polytropos]] and remembers with [[Holographic]]. #tech\n",
    "Polytropos.md": "Sends each turn to a [[Local models|local model]] or to a free cloud model through [[FreeLLMAPI]]. "
                     "#tech\n",
    "FreeLLMAPI.md": "One key for the free tiers of Groq, Cerebras, Google and Mistral. #tech\n",
    "Ollama.md": "llama3.2:3b for short chats, nomic-embed-text for search by meaning. #tech\n",
    "Local models.md": "Which model does which job: see [[Ollama]]. qwen3:4b for tool calls. #tech\n",
    "Holographic.md": "Keeps facts from chats, with trust, names and history. Related: [[Second brain]]. #tech #memory\n",
    "Second brain.md": "How I keep notes: daily notes, a [[Reading list]] and [[Ideas]]. #memory\n",
    "Reading list.md": "- The Pragmatic Programmer\n- [[Thinking in Systems]]\n#books\n",
    "Ideas.md": "A Hermes skill that plans bike routes around [[Utrecht]]. #ideas\n",
    "Groceries.md": "Saturday market: bread, cheese, fruit. #home\n",
    "Recipes/Shakshuka.md": "Eggs, tomatoes and peppers, after the market (see [[Groceries]]). #food\n",
    "Recipes/Pastel de nata.md": "Bake them at home after [[Project Lisbon]]. #food\n",
    "Daily/2026-11-28.md": "Called [[Ana]] about the flights for [[Project Lisbon]]. #daily\n",
    "Daily/2026-11-30.md": "Set up [[Polytropos]] on the [[Homelab]]. #daily\n",
    "Daily/2026-12-01.md": "Test ride on the [[VanMoof S5]], notes in [[E-bike research]]. #daily\n",
    "Daily/2026-12-02.md": "Dentist at 14:00. [[Joost]] asked about the [[Homelab]]. #daily\n",
    "Inbox.md": "To sort: who wrote [[Thinking in Systems]]? Ask [[Ana]] about the hotel. Commute: [Work](Work.md)\n",
}


def seed_notes(folder: Path) -> None:
    """The demo's notes folder, written once: a later edit in it stays."""
    if folder.exists():
        return
    for rel, text in NOTES.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_text(text, encoding="utf-8")


def make_home(root: Path, freellmapi: str, ollama: str, polymetis_checkout: Path | None = None, *,
              webapp_port: int | None = None) -> Path:
    """The sandbox home with the plugins linked from this checkout, so the tab's files are the ones you edit. With
    ``webapp_port`` the home's gateway also serves the Desktop in a browser there."""
    home = root / "hermes"
    (home / "plugins").mkdir(parents=True, exist_ok=True)
    (root / "home").mkdir(exist_ok=True)
    links = {"polytropos": REPO / "plugins" / "polytropos", "polytropos_router": REPO / "plugins" / "polytropos_router"}
    if (pm := polymetis_checkout or polymetis(root)) is not None:
        links["polymetis"] = pm
    for name, target in links.items():
        link = home / "plugins" / name
        if link.is_symlink() or link.exists():
            if link.is_symlink():
                link.unlink()
            else:
                continue  # a real folder someone put there stays
        link.symlink_to(target, target_is_directory=True)
    enabled = ["polytropos"] + (["polymetis"] if "polymetis" in links else [])
    seed_notes(root / "notes")  # the Memory view draws them as a graph, also without Holographic
    # vault_index as vault.index_name names it, so a later `install --only memory --vault` keeps this index
    vault = {"vault": str(root / "notes"),
             "vault_index": "polytropos-" + hashlib.sha256(str(home).encode()).hexdigest()[:10]}
    config = {"model": {"provider": "polytropos-router", "default": "auto"},
              "plugins": {"enabled": enabled, "entries": {
                  "polytropos-router": router_settings(freellmapi, ollama),
                  "polytropos": {"settings": {"awake": False, **vault}},
                  "polymetis": {"settings": {"log": True}}}},
              "updates": {"check": False}}
    path = home / "config.yaml"
    if path.is_file():  # keep what the tab's settings changed; refresh only the stand-ins' addresses
        old = yaml.safe_load(path.read_text()) or {}
        old.setdefault("plugins", {}).setdefault("entries", {}).setdefault("polytropos-router", {})
        old["plugins"]["entries"]["polytropos-router"]["upstreams"] = router_settings(freellmapi, ollama)["upstreams"]
        mine = old["plugins"]["entries"].setdefault("polytropos", {}).setdefault("settings", {})
        for key, value in vault.items():  # a home made before the notes folder gets it; one set in the tab stays
            mine.setdefault(key, value)
        config = old
    if webapp_port:
        config["webapp"] = {"enabled": True, "host": "127.0.0.1", "port": webapp_port}
    else:
        config.pop("webapp", None)  # a demo without --webapp leaves no listener on a fixed port
    path.write_text(yaml.safe_dump(config, sort_keys=False))
    (home / ".env").write_text("FREELLMAPI_API_KEY=sandbox-fake-key\n")
    return home


# --- made-up history

def seed_traces(path: Path, profile: str, now: float, days: int = 7) -> None:
    """A week of router traces that look like a 16 GB laptop with llama3.2:3b and FreeLLMAPI. Written once."""
    if path.exists():
        return
    rng = random.Random(7)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines, t = [], now - days * 86400
    while True:
        t += rng.expovariate(1 / (240 if (now - t) > 86400 else 150))
        if t >= now - 60:
            break
        hour = time.localtime(t).tm_hour
        if hour < 7 and rng.random() < 0.85:
            continue  # the nights are quiet
        session = f"s-{int(t // 1800)}"
        whatsapp = rng.random() < 0.18
        tier = "simple" if whatsapp or rng.random() < 0.45 else "complex"
        reason = "hint:whatsapp" if whatsapp else ("classifier" if rng.random() < 0.93 else "classifier_error")
        record = {"time": round(t, 3), "v": "0.4.0", "profile": profile, "session": session,
                  "platform": "whatsapp" if whatsapp else rng.choice(["cli", "cli", "desktop", "tui"]),
                  "turn": f"t-{int(t)}", "tier": tier, "reason": reason, "slot": None, "served_by": None,
                  "retried": False, "fell_back_from": [], "failed": [], "skipped": [], "memory_mode": "strip",
                  "duration_ms": 0}
        need = rng.choice([1_200, 3_500, 9_000, 19_000, 24_000, 41_000])
        local = tier == "simple" and need <= 32_768 and rng.random() < 0.8
        if tier == "simple" and not local:
            why = "window" if need > 32_768 else rng.choice(["guard", "fit", "window"])
            record["skipped"].append({"slot": "ollama/llama3.2:3b", "why": why,
                                      **({"need": need, "window": 32_768} if why == "window" else {})})
        if local and rng.random() < 0.08:
            record["failed"].append({"slot": "ollama/llama3.2:3b", "why": "HTTP 500"})
            record["fell_back_from"].append("ollama/llama3.2:3b")
            local = False
        if rng.random() < 0.012:
            record.update(error="UpstreamDown", failed=[{"slot": "freellmapi/auto", "why": "connection refused"}] * 2)
        elif local:
            record.update(slot="ollama/llama3.2:3b", usage={"in": need // 3, "out": rng.randint(20, 400)})
        else:
            if rng.random() < 0.06:
                record["failed"].append({"slot": "freellmapi/auto", "why": "HTTP 429"})
            record.update(slot="freellmapi/auto", served_by=rng.choice(ROUTED),
                          usage={"in": need, "out": rng.randint(40, 900)})
            if rng.random() < 0.3:
                record["memory"] = "stripped"
        if reason == "classifier":
            record["classifier_ms"] = rng.randint(380, 1400)
        record["tokens_est"] = need
        record["duration_ms"] = rng.randint(900, 4000) if local else rng.randint(1200, 9000)
        lines.append(json.dumps(record))
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)


def seed_polymetis(home: Path, now: float) -> bool:
    """Three weeks of Polymetis choices in its older log file, once its data folder exists."""
    folders = sorted(home.glob("plugin-data/agent-plugin-polymetis-*"))
    if not folders or (folders[-1] / "decisions.jsonl.1").exists():
        return bool(folders)
    rng = random.Random(11)
    index = [s.get("name") for f in folders[-1].glob("index-*.json")
             for s in json.loads(f.read_text()) if isinstance(s, dict)] or ["plan", "github-pr-workflow", "pdf"]
    lines, t = [], now - 21 * 86400
    while t < now - 3600:
        t += rng.expovariate(1 / 1500)
        level = rng.choice(["none", "none", "lean", "lean", "lean", "full"])
        candidates = [[s, round(rng.uniform(2, 14), 1)] for s in rng.sample(index, min(4, len(index)))]
        tip = [candidates[0][0]] if level == "lean" and candidates and candidates[0][1] > 5 else []
        used = tip if tip and rng.random() < 0.55 else []
        lines.append(json.dumps({
            "time": t, "session": f"x{int(t // 3600)}", "chat": f"c{int(t // 3600) % 40:02d}",
            "turn": rng.randint(1, 9), "platform": rng.choice(["cli", "whatsapp", "desktop"]),
            "provider": "polytropos-router", "model": "auto", "answered_by": [rng.choice(ROUTED)],
            "level": level, "level_reason": "match" if level == "lean" else "no_match",
            "arm": "normal", "apply": [], "offered_skills": len(index), "offered_tools": 24,
            "candidates": candidates[:5], "tip": tip, "tip_given": False, "local": None, "chosen": tip,
            "used_skills": used, "used_tools": {"terminal": rng.randint(0, 3)}, "tool_errors": 0, "api_calls": 2,
            "tokens_in": rng.randint(9000, 30000), "tokens_out": rng.randint(100, 900),
            "duration_ms": rng.randint(2000, 20000), "outcome": "completed", "correction": False, "repeat": False}))
    (folders[-1] / "decisions.jsonl.1").write_text("\n".join(lines) + "\n")
    return True


FACTS = [  # (text, names, trust or None for Holographic's default, origin, ended); names match notes, so they bridge
    ("I live in Utrecht, on the Oudegracht", ["Utrecht"], None, "said", False),
    ("I cycle to work at the Utrecht Science Park, 25 minutes each way", ["Utrecht"], None, "said", False),
    ("Ana leads Project Lisbon", ["Ana", "Project Lisbon"], None, "said", False),
    ("Ana does not lead Project Lisbon", ["Ana", "Project Lisbon"], None, "said", False),  # contradicts the one above
    ("Ana leads project Lisbon", ["Ana", "Project Lisbon"], None, "inferred", False),  # a near duplicate
    ("Ana prefers calls in the morning", ["Ana"], None, "said", False),
    ("Joost runs the Homelab at work", ["Joost", "Homelab"], None, "said", False),
    ("Joost's birthday is in March", ["Joost"], None, "said", False),
    ("Project Lisbon is three days in May", ["Project Lisbon"], None, "said", False),
    ("The travel budget for Project Lisbon was 1,000 euro", ["Project Lisbon"], None, "said", True),  # ended
    ("The travel budget for Project Lisbon is 1,200 euro", ["Project Lisbon"], None, "said", False),
    ("The flight to Lisbon leaves from Amsterdam", ["Project Lisbon"], None, "said", False),
    ("The user probably wants a VanMoof S5", ["VanMoof S5"], 0.25, "inferred", False),  # weak trust
    ("I ride about 25 km a day in town", [], None, "said", False),
    ("The e-bike budget is 2,500 euro", [], None, "said", False),
    ("The Homelab is a Mac mini with Hermes and Ollama", ["Homelab", "Hermes", "Ollama"], None, "said", False),
    ("Hermes routes turns with Polytropos", ["Hermes", "Polytropos"], None, "said", False),
    ("Ollama runs llama3.2:3b for short chats", ["Ollama"], None, "said", False),
    ("FreeLLMAPI holds the keys for the free cloud models", ["FreeLLMAPI"], None, "said", False),
    ("I go to the Saturday market in Utrecht", ["Utrecht"], None, "said", False),
    ("My dentist appointment is at 14:00 on 2 December", [], None, "said", False),
    ("I am reading Thinking in Systems", [], 0.35, "inferred", False),
    ("The old setup sent every turn to the cloud", ["Hermes"], None, "said", True),  # ended
]

# exit 1 when a Hermes process, once it booted onto the packages Hermes installed for its plugins, has no numpy
NUMPY = ("import importlib.util as u\nif u.find_spec('hermes_bootstrap'): import hermes_bootstrap\n"
         "raise SystemExit(u.find_spec('numpy') is None)")
SEED = """
import json, sys
from plugins.memory import import_provider_module
store = import_provider_module("holographic", "store").MemoryStore(sys.argv[1])
try:
    for text, names, trust, origin, ended in json.loads(sys.argv[2]):
        fid, made = store.add_fact_status(text, trust=trust, entities=names, source={"via": "demo", "origin": origin})
        if made and ended:
            store.end_fact(fid)
finally:
    store.close()
"""


def seed_memory(home: Path, env: dict, hermes: Path) -> None:
    """Holographic as the sandbox's memory, set up as the tab's Set up memory does (embeddings from the Ollama
    stand-in), and FACTS in its store, once. If that fails, the Memory view shows the notes only."""
    db, python = home / "memory_store.db", hermes.parent / ("python.exe" if os.name == "nt" else "python")
    if not (home / "plugins" / "holographic" / "plugin.yaml").is_file():
        done = subprocess.run([str(hermes), "polytropos", "install", "--only", "memory", "--yes"], env=env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)
        if done.returncode:
            print(f"Holographic was not set up, so the Memory view shows only the notes: {done.stdout.strip()[-300:]}")
            return
    elif python.is_file() and subprocess.run([str(python), "-I", "-c", NUMPY], env=env, capture_output=True,
                                             stdin=subprocess.DEVNULL, timeout=120).returncode:
        # a home set up before the memory part installed Holographic's packages: numpy, for search by meaning
        done = subprocess.run([str(hermes), "plugins", "install", "holographic", "--force", "--enable", "--yes-deps"],
                              env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)
        if done.returncode:
            print(f"Holographic's packages were not installed, so it finds facts by their words only: "
                  f"{(done.stdout + done.stderr).strip()[-300:]}")
    if db.is_file():  # seeded before, or the agent wrote it: either way it stays
        return
    if not python.is_file():
        print(f"No Python next to {hermes}, so Holographic starts without facts.")
        return
    # -I: without the working folder on sys.path, whose plugins/ folder would hide Hermes's own plugins package
    done = subprocess.run([str(python), "-I", "-c", SEED, str(db), json.dumps(FACTS)], env=env, capture_output=True,
                          text=True, timeout=300)
    if done.returncode:
        print(f"No facts were written into Holographic: {done.stderr.strip()[-300:]}")


# --- running it

def wrapper(root: Path, hermes: Path) -> Path:
    """A `hermes` on the sandbox's PATH, for the commands the tab starts, such as the doctor."""
    folder = root / "bin"
    folder.mkdir(exist_ok=True)
    script = folder / "hermes"
    script.write_text(f'#!/bin/sh\nexec "{hermes}" "$@"\n')
    script.chmod(0o755)
    return folder


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hermes", type=Path, required=True, help="the hermes command to run")
    parser.add_argument("--root", type=Path, default=REPO / ".sandbox" / "dashboard")
    parser.add_argument("--port", type=int, default=9200)
    parser.add_argument("--every", type=float, default=30, help="seconds between real turns; 0 for none")
    parser.add_argument("--polymetis", type=Path, help="a Polymetis checkout to link instead of the pack's pin")
    parser.add_argument("--webapp", action="store_true",
                        help="also serve Hermes's Desktop in a browser (the first build needs node and the network)")
    parser.add_argument("--webapp-dist", type=Path, help="a prebuilt Webapp bundle to serve instead of building one")
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    stand_ins = StandIns(args.port + 10, args.port + 11)
    home = make_home(root, f"http://127.0.0.1:{args.port + 10}", f"http://127.0.0.1:{args.port + 11}",
                     args.polymetis.resolve() if args.polymetis else None,
                     webapp_port=args.port + 12 if args.webapp else None)
    env = sandbox_env(home)
    env["PATH"] = f"{wrapper(root, args.hermes.resolve())}{os.pathsep}{env.get('PATH', '')}"
    seed_memory(home, env, args.hermes.absolute())
    seed_traces(Path(env["HOME"]) / ".local" / "state" / "polytropos" / "router-traces.jsonl", str(home), time.time())
    (root / "logs").mkdir(exist_ok=True)
    log = open(root / "logs" / "dashboard.log", "ab")
    gateway = None
    if args.webapp:
        if args.webapp_dist:
            env["HERMES_WEBAPP_DIST"] = str(args.webapp_dist.resolve())  # Hermes serves it as is and never builds
        built = subprocess.run([str(args.hermes), "webapp", "--build-only"], env=env, stdin=subprocess.DEVNULL,
                               stdout=log, stderr=subprocess.STDOUT)
        if built.returncode:
            print(f"The Webapp bundle could not be built; see {root / 'logs' / 'dashboard.log'}.")
            log.close()
            stand_ins.stop()
            return 1
        gateway = subprocess.Popen([str(args.hermes), "gateway", "run"], env=env, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, start_new_session=True)
    dashboard = subprocess.Popen([str(args.hermes), "dashboard", "--isolated", "--no-open", "--port", str(args.port)],
                                 env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 start_new_session=True)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    print(f"Sandbox home: {home}\nFreeLLMAPI stand-in: http://127.0.0.1:{args.port + 10}  "
          f"Ollama stand-in: http://127.0.0.1:{args.port + 11}\n"
          f"Dashboard (when it says ready in {root / 'logs' / 'dashboard.log'}): "
          f"http://localhost:{args.port}/polytropos", flush=True)
    if args.webapp:  # never `hermes webapp` here: its one-use sign-in link must not land in the demo's log
        dist = f" HERMES_WEBAPP_DIST={env['HERMES_WEBAPP_DIST']}" if args.webapp_dist else ""
        print(f"Desktop in a browser: http://127.0.0.1:{args.port + 12}. Sign in with a one-use link that\n"
              f"  env HERMES_HOME={home} HOME={env['HOME']}{dist} {args.hermes} webapp\n"
              "opens, then turn Polytropos on in Capabilities, Plugins (the browser keeps that choice).", flush=True)

    def traffic() -> None:  # a real turn now and then, on its own thread so that a stop never waits for one
        prompts, seeded = itertools.cycle(PROMPTS), False
        while not stop.wait(args.every):
            prompt = next(prompts)
            try:
                done = run_oneshot(home, prompt, provider="polytropos-router", model="auto", hermes=args.hermes,
                                   env=env, timeout_s=300, keep_gateway=args.webapp)
                print(f"turn: {prompt!r} -> exit {done.returncode}", flush=True)
            except Exception as error:  # a slow or broken turn must not end the demo
                print(f"turn: {prompt!r} -> {type(error).__name__}", flush=True)
            seeded = seeded or seed_polymetis(home, time.time())

    if args.every:
        threading.Thread(target=traffic, daemon=True).start()
    try:
        while not stop.wait(1):
            if dashboard.poll() is not None:
                print(f"The dashboard stopped with exit code {dashboard.returncode}; see the log.")
                return 1
            if gateway and gateway.poll() is not None:
                print(f"The gateway stopped with exit code {gateway.returncode}; see the log.")
                return 1
    finally:
        for process in filter(None, (dashboard, gateway)):
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        stand_ins.stop()
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
