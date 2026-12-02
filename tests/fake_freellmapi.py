"""Loopback fake of the FreeLLMAPI routes Polytropos calls, shaped from FreeLLMAPI v0.16.36's source (and the same in
v0.16.57): server/src/routes/status.ts, proxy.ts, auth.ts, settings.ts, keys.ts and health.ts.

Auth as FreeLLMAPI does it: /livez and /readyz are open; /v1/* takes the unified key, and a client-profile key only on
/v1/models (401 on /v1/providers and /v1/quota-forecast, 403 permission_error on /v1/usage); /api/* takes a dashboard
session as a bearer token, from /api/auth/login or (desktop app only) /api/auth/desktop-session."""

import json
import re
import secrets
import socketserver
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread

UNIFIED = "freellmapi-" + "ab12" * 12  # db/index.ts: freellmapi-<24 random bytes as hex>
CLIENT = "sk-cp-clientprofilekey123"


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # no reverse DNS lookup
        self.server_name, self.server_port = self.server_address[:2]


class FakeFreeLLMAPI:
    def __init__(self):
        self.lock = Lock()
        self.requests: list[dict] = []
        self.desktop = True  # FREEAPI_DESKTOP=1: the desktop app hands out sessions to loopback callers
        self.accounts = {"me@example.com": "correct horse"}
        self.sessions: set[str] = set()
        self.failed_logins = 0
        self.live = {"status": "ok", "version": "0.4.1", "uptime_s": 5, "stored_keys_decryptable": True}
        self.live_code = 200
        self.ready = (200, {"status": "ok", "ready_upstreams": 3})
        self.version = "0.16.36"
        self.models = [{"id": "auto", "object": "model", "available": True},
                       {"id": "groq/llama-3.3-70b", "object": "model", "available": True, "execution_status": "ready"}]
        self.providers = [{"platform": "groq", "name": "Groq", "status": "healthy", "keys": 1,
                           "requests_remaining_pct": 80},  # status.ts: a whole percent, 0 to 100
                          {"platform": "kilo", "name": "Kilo Gateway", "status": "rate_limited", "keys": 1,
                           "resume_at": "2026-12-02T12:30:00.000Z", "last_error": "429 from upstream"}]
        self.counts = {"healthy": 1, "rate_limited": 1, "invalid": 0, "unknown": 0}
        self.forecast = {"generated_at": "2026-12-02T12:00:00.000Z",
                         "low_balance_threshold": {"pct": 0.1, "absolute": 20, "absolute_min_limit": 200},
                         "pools": []}
        self.usage = {"object": "usage", "month": "2026-12", "resetsAt": "2027-01-01T00:00:00.000Z", "requests": 42,
                      "tokens": 9000, "byPlatform": [{"platform": "groq", "requests": 40, "tokens": 8000},
                                                     {"platform": "removed", "requests": 2, "tokens": 1000}],
                      "byKey": [{"keyId": 1, "platform": "groq", "label": "main", "enabled": True, "requests": 40,
                                 "tokens": 8000, "requestCap": None, "tokenCap": 100000}]}
        self.quota_states: list[dict] = []
        self.check_status = "healthy"  # what FreeLLMAPI's test of a stored key finds
        # keys.ts: id, platform, label, status, enabled, keyless, maskedKey, maskedProxyUrl, lastHealthError, ...
        self.keys: list[dict] = [{"id": 1, "platform": "groq", "label": "main", "status": "healthy", "enabled": True,
                                  "keyless": False, "maskedKey": "gsk_...cdef", "maskedProxyUrl": "",
                                  "lastHealthError": None, "lastCheckedAt": "2026-12-02T11:00:00.000Z"},
                                 {"id": 2, "platform": "kilo", "label": "", "status": "unknown", "enabled": True,
                                  "keyless": True, "maskedKey": "no-...-key", "maskedProxyUrl": "",
                                  "lastHealthError": None, "lastCheckedAt": None}]
        self.platforms = {"groq": False, "kilo": True, "ovh": True, "aihorde": True, "google": False,
                          "openrouter": False}  # platform -> keyless
        self.keyless_offer = [{"platform": "ovh", "name": "OVH AI Endpoints"}]
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.fake = self
        self._thread = Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()

    def seen(self, method: str, path: str) -> list[dict]:
        with self.lock:
            return [r for r in self.requests if r["method"] == method and r["path"] == path]

    # --- routes

    def handle(self, method: str, path: str, auth: str | None, body) -> tuple[int, object]:
        bearer = auth[7:] if auth and auth.startswith("Bearer ") else None
        if path == "/livez":
            return self.live_code, self.live
        if path == "/readyz":
            return self.ready
        if path.startswith("/v1/"):
            return self._v1(path, bearer)
        if path.startswith("/api/auth/"):
            return self._auth(method, path, body)
        if path.startswith("/api/"):
            if bearer not in self.sessions:
                return 401, {"error": {"message": "Authentication required", "type": "authentication_error"}}
            return self._api(method, path, body)
        return 404, {"error": {"message": "Not found"}}

    def _v1(self, path, bearer):
        if bearer not in (UNIFIED, CLIENT):
            return 401, {"error": {"message": "Invalid API key", "type": "authentication_error"}}
        if path == "/v1/models":
            return 200, {"object": "list", "data": self.models}
        if bearer != UNIFIED:
            if path == "/v1/usage":
                return 403, {"error": {"message": "Usage needs the unified key", "type": "permission_error"}}
            return 401, {"error": {"message": "Invalid API key", "type": "authentication_error"}}
        if path == "/v1/providers":
            return 200, {"providers": self.providers, "counts": self.counts}
        if path == "/v1/quota-forecast":
            return 200, self.forecast
        if path == "/v1/usage":
            return 200, self.usage
        return 404, {"error": {"message": "Not found"}}

    def _new_session(self) -> str:
        token = secrets.token_hex(16)
        self.sessions.add(token)
        return token

    def _auth(self, method, path, body):
        if path == "/api/auth/status":
            return 200, {"needsSetup": not self.accounts, "authenticated": False, "email": None,
                         "desktop": self.desktop}
        if path == "/api/auth/desktop-session" and method == "POST":
            if not self.desktop:
                return 403, {"error": {"message": "Desktop sign-in is not available",
                                       "type": "desktop_signin_forbidden"}}
            return 200, {"token": self._new_session()}
        if path == "/api/auth/login" and method == "POST":
            if self.failed_logins >= 5:
                return 429, {"error": {"message": "Too many attempts", "type": "rate_limit_error"}}
            body = body if isinstance(body, dict) else {}
            if self.accounts.get(body.get("email")) == body.get("password") and body.get("password"):
                return 200, {"token": self._new_session(), "email": body["email"]}
            self.failed_logins += 1
            return 401, {"error": {"message": "Invalid email or password", "type": "authentication_error"}}
        return 404, {"error": {"message": "Not found"}}

    def _api(self, method, path, body):
        if path == "/api/settings/api-key":
            return 200, {"apiKey": UNIFIED}
        if path == "/api/settings/version":
            return 200, {"version": self.version}
        if path == "/api/keys/providers" and method == "GET":
            rows = []
            for platform, keyless in self.platforms.items():
                keys = [k for k in self.keys if k["platform"] == platform]
                rows.append({"platform": platform, "name": platform.title(), "kind": "chat", "keyless": keyless,
                             "configured": bool(keys), "keyCount": len(keys),
                             "enabledKeyCount": sum(1 for k in keys if k["enabled"])})
            configured = sum(1 for r in rows if r["configured"])
            return 200, {"providers": rows, "summary": {"total": len(rows), "configured": configured,
                                                        "unconfigured": len(rows) - configured}}
        if path == "/api/keys" and method == "GET":
            return 200, self.keys
        if path == "/api/keys" and method == "POST":
            body = body if isinstance(body, dict) else {}
            platform, key = body.get("platform"), (body.get("key") or "").strip()
            if platform not in self.platforms:
                return 400, {"error": {"message": "Invalid enum value"}}
            if not self.platforms[platform] and not key:
                return 400, {"error": {"message": "key is required"}}
            if key.startswith("bad"):  # FreeLLMAPI never echoes a key; a careless message would
                return 400, {"error": {"message": f"Invalid key format: {key}"}}
            row = {"id": max([k["id"] for k in self.keys], default=0) + 1, "platform": platform,
                   "label": body.get("label") or "", "status": "unknown", "enabled": True,
                   "keyless": self.platforms[platform], "maskedKey": (key[:4] + "...") if key else "no-key",
                   "maskedProxyUrl": "", "lastHealthError": None, "lastCheckedAt": None}
            self.keys.append(row)
            return (201 if key else 200), {"id": row["id"], "platform": platform, "label": row["label"],
                                           "maskedProxyUrl": "", "maskedKey": row["maskedKey"], "status": "unknown",
                                           "enabled": True, "modelsAvailable": 4, "notice": None}
        match = re.fullmatch(r"/api/keys/platform/([^/]+)", path)
        if match and method == "PATCH":
            platform = match.group(1)
            if platform not in self.platforms:
                return 400, {"error": {"message": f"Invalid platform '{platform}'"}}
            enabled = (body or {}).get("enabled")
            if not isinstance(enabled, bool):
                return 400, {"error": {"message": "enabled must be a boolean"}}
            rows = [k for k in self.keys if k["platform"] == platform]
            for row in rows:
                row["enabled"] = enabled
            return 200, {"success": True, "enabled": enabled, "updatedKeys": len(rows)}
        if path == "/api/keys/keyless-available":
            return 200, {"providers": self.keyless_offer}
        if path == "/api/keys/keyless-available/enable" and method == "POST":
            enabled = [p["platform"] for p in self.keyless_offer]
            self.keyless_offer = []
            return 200, {"enabled": enabled}
        if path == "/api/keys/keyless-available/dismiss" and method == "POST":
            self.keyless_offer = []
            return 200, {"ok": True}
        match = re.fullmatch(r"/api/health/check/(\d+)", path)
        if match and method == "POST":  # services/health.ts: an id without a key row is status 'error', not a 404
            known = any(k["id"] == int(match.group(1)) for k in self.keys)
            return 200, {"keyId": int(match.group(1)), "status": self.check_status if known else "error"}
        if path == "/api/health":
            return 200, {"platforms": [], "keys": [], "quotaStates": self.quota_states, "degradation": None,
                         "keyStore": {"decryptable": True}}
        return 404, {"error": {"message": "Not found"}}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _serve(self, method: str) -> None:
        fake: FakeFreeLLMAPI = self.server.fake
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = None
        path = self.path.split("?", 1)[0]
        with fake.lock:
            fake.requests.append({"method": method, "path": path, "auth": self.headers.get("Authorization"),
                                  "host": self.headers.get("Host"), "body": body})
            status, payload = fake.handle(method, path, self.headers.get("Authorization"), body)
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._serve("GET")

    def do_POST(self):
        self._serve("POST")

    def do_PATCH(self):
        self._serve("PATCH")
