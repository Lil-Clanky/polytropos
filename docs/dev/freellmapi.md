# FreeLLMAPI in the Polytropos tab: the backend contract

This is the contract for the FreeLLMAPI views. Everything here runs in Hermes's dashboard process, for the profile of the request, and talks to FreeLLMAPI on this machine. The browser never talks to FreeLLMAPI: its CORS allows only its own dashboard, and it would need keys the browser must not see.

| Module | What it holds |
|---|---|
| `plugins/polytropos/freellmapi_api.py` | Health state, attention items, quota, usage, the dashboard session, Connect, the key helper, repoint, the privacy action and the action registry |
| `plugins/polytropos/freellmapi_service.py` | Which kind of FreeLLMAPI runs here, the Windows desktop app (detect, start, Store install, start at login), the managed service's log and account, `Problem` and `mask` |
| `plugins/polytropos/freellmapi_providers.py` | The provider list vendored from FreeLLMAPI, with Polytropos's corrections, privacy labels and key help |
| `plugins/polytropos/dashboard/plugin_api.py` | Thin routes, in the block marked `freellmapi work package` |
| `scripts/vendor_freellmapi.py` | Copies FreeLLMAPI's provider list into the module above; `check_updates.py` runs it on a FreeLLMAPI bump |
| `tests/fake_freellmapi.py` | A loopback fake of every FreeLLMAPI route Polytropos calls, with FreeLLMAPI's auth rules |

## Rules every route keeps

- Secrets stay on the server. The unified key goes into the profile's `.env` through Hermes (`hermes_cli.config.save_env_value_secure`), provider keys go to FreeLLMAPI only, and the dashboard session stays in this process and a 0600 file. No answer, log line or error message holds one. Error text from FreeLLMAPI passes through `mask()`, and a key the user just sent is replaced by `[key]`.
- Polytropos never reads FreeLLMAPI's database or `.env` (Hermes catalog rule 11). Everything goes through FreeLLMAPI's own API.
- Errors are `{"error": "<plain sentence>", ...extra}` with a 4xx or 5xx status. `extra` is listed per route. Validation errors are 400. FastAPI's own 422 can still answer a body that is not a JSON object.
- All routes are under `/api/plugins/polytropos/`, behind the dashboard's login, like the rest of the tab.

## GET /status: the FreeLLMAPI card

`/status` keeps every field it had. The `freellmapi` card changes one field and gains two.

| Field | Before | Now |
|---|---|---|
| `url`, `running`, `healthy`, `ready`, `reason`, `key` | | Unchanged |
| `version` | `/livez`'s `version`, which is always the API spec's `0.4.1` | FreeLLMAPI's release, such as `"0.16.36"`, or `null` while it is not running or the release is unknown [78] |
| `api_version` | | The spec's version from `/livez`, or `null` |
| `health` | | The health state below, or `null` when the check itself failed (then `version` and `api_version` are `null` too, and the rest of `/status` still loads) |

The release comes from the managed tag (`current` link), or from `GET /api/settings/version` through the dashboard session for the desktop app and other installs, cached for 10 minutes.

### health

```json
{
  "state": "healthy",
  "level": "ok",
  "title": "FreeLLMAPI is healthy",
  "detail": "3 providers ready.",
  "fix": null,
  "api_version": "0.4.1",
  "ready_reason": null,
  "ready_upstreams": 3,
  "unified_key": true,
  "mode": "desktop",
  "url": "http://127.0.0.1:31415",
  "links": {"dashboard": "http://127.0.0.1:31415", "keys": "http://127.0.0.1:31415/keys", "loopback_only": true},
  "port": {"configured": 31415, "expected": 31415, "explicit": false},
  "lan_access": false,
  "login_start": {"kind": "store", "enabled": false, "fix": "freellmapi.login_start"},
  "router_replaced": null,
  "low_pools": [],
  "logging_providers": ["kilo"],
  "update": null
}
```

| Field | Meaning |
|---|---|
| `state`, `level`, `title`, `detail`, `fix` | The state, see the table below. `fix` is `{"action": id, "label": text}`, `{"command": text}` or `null`. |
| `api_version` | The spec's version from `/livez` |
| `ready_reason` | `/readyz`'s reason when it answered 503: `no_upstreams_configured`, `all_upstreams_rate_limited`, `all_upstreams_unhealthy` or `db_unreachable` |
| `ready_upstreams` | `/readyz`'s count of providers that can serve now |
| `unified_key` | `true`: the profile's key is the unified key. `false`: a client-profile key (`sk-cp-...`), which works for turns only. `null`: unknown |
| `mode` | `managed` (Polytropos runs it as a service), `desktop` (FreeLLMAPI's desktop app), `external` (one Polytropos found running) or `null` (none here) |
| `url` | FreeLLMAPI's root as health checked it: the address the profile's `config.yaml` sets, else the port FreeLLMAPI uses now |
| `links` | Links into FreeLLMAPI's own dashboard, or `null` for a URL that is not http(s). See [Links from another device](#links-from-another-device) |
| `port` | `configured`: the port of `url`. `expected`: the port FreeLLMAPI uses now (the desktop app's saved port, else 3001). `explicit`: whether `config.yaml` sets `upstreams.freellmapi.base_url`. Without it the router takes FreeLLMAPI's port when its process starts, so new sessions follow a moved desktop app at once and the gateway after a restart; there is no `port_moved` state and no repoint then |
| `lan_access` | The desktop app's `lanAccess` setting, `null` without the app |
| `login_start` | Windows only, else `null`. `{"kind": "store", "enabled", "fix"}` for the Store app (`fix` is `freellmapi.login_start` until the Startup shortcut exists), `{"kind": "exe", "enabled", "fix": null, "how"}` for the `.exe`, where `enabled` can be `null` when the registry could not be read |
| `router_replaced` | `{"model", "base_url"}` when FreeLLMAPI's own Connect Hermes made a custom provider at FreeLLMAPI the default model, so turns skip the router [75]; else `null` |
| `low_pools` | Forecast pools (shape as in [quota](#get-freellmapiquota)) that FreeLLMAPI marks low or expects to run dry within an hour, except a pool that refills within the hour and an empty pool without a reset time, as the outlook rates them. Only with the unified key; cached 30 seconds |
| `logging_providers` | Enabled providers that log or may share prompts: Kilo, AI Horde, OVH |
| `update` | `{"tag", "pinned"}` when the managed release differs from the pin in `versions.lock`, else `null` |

### States

Health checks from the outside in and reports the first problem it finds, in the order of this table.

| `state` | `level` | When | `fix` |
|---|---|---|---|
| `port_moved` | fail | `config.yaml` sets FreeLLMAPI's address on this machine, nothing answers there, but FreeLLMAPI answers at the port it uses now (the desktop app's saved port, else 3001) | action `freellmapi.repoint`, label `Use port <n>` |
| `not_installed` | fail | Nothing answers and this machine has no FreeLLMAPI | Windows: action `freellmapi.install_store`. Elsewhere: command `hermes polytropos install --only freellmapi` |
| `not_running` | fail | Nothing answers | action `freellmapi.start` for the service, and for the desktop app on Windows and macOS; else `null` |
| `unhealthy` | fail | Another program answers; `/livez` fails (its `checks` are named); the stored keys cannot be decrypted; `/v1/models` answers another error; `/readyz` says `db_unreachable` | action `freellmapi.restart` for the service when its health check, model list or database fails; else `null` |
| `no_key` | fail | The profile has no `FREELLMAPI_API_KEY` | action `freellmapi.connect`, label `Connect` |
| `key_refused` | fail | `/v1/models` refuses the key (401 or 403) | action `freellmapi.connect`, label `Connect again` |
| `no_providers` | fail | `/readyz`: no provider keys | `null`: the key helper is the fix |
| `providers_failing` | fail | `/readyz`: every key fails its health check | `null` |
| `providers_limited` | warn | `/readyz`: every provider is rate limited. The detail says in how many minutes the first is back | `null` |
| `client_profile_key` | info | The key works for turns, but `/v1/providers` refuses it: a client-profile key | action `freellmapi.connect`, label `Use the unified key` |
| `healthy` | ok | None of the above | `null` |

`freellmapi_api.health()` is a pure function of FreeLLMAPI's answers, and `add_to_status()` adds the machine facts. Both take a `call` argument for tests. When the managed service answers `/livez` as FreeLLMAPI, `add_to_status()` also settles its declarative config (see [Managed install](#managed-install)).

## Attention items

`freellmapi_attention(status: dict) -> list[dict]` reads `/status` as filled in above and returns the FreeLLMAPI items for `/attention`. The orchestrator wires it in. Each item:

```json
{"id": "freellmapi.no_key", "part": "freellmapi", "level": "fail", "title": "...", "detail": "...",
 "fix": {"action": "freellmapi.connect", "label": "Connect"}}
```

`fix` is `{"action", "label"}`, `{"command"}`, both (the command for a client without the action) or `null`. An item keeps its id while its cause stays.

| `id` | `level` | When | `fix` |
|---|---|---|---|
| `freellmapi.<state>` | the state's | Any state but `healthy` | the state's |
| `freellmapi.quota.<pool>` | warn | A pool in `low_pools`. The detail gives what is left with its unit and the minutes left | `null` |
| `freellmapi.router_replaced` | warn | `router_replaced` [75] | action `router.make_default`, label `Put the router back` (another work package registers this action) |
| `freellmapi.lan_access` | warn | The desktop app listens on the network | `null`: the detail says to turn LAN access off in FreeLLMAPI's settings |
| `freellmapi.login_start` | warn | FreeLLMAPI does not start at sign-in on Windows | Store app: action `freellmapi.login_start`. `.exe`: `null`, the detail says how |
| `freellmapi.privacy` | info | Providers that log prompts are on | action `freellmapi.privacy_default` |
| `freellmapi.update` | info | The managed release is not the pinned one | action `update.freellmapi`, label `Update FreeLLMAPI`, with the command `hermes polytropos update freellmapi` |

## Actions

`freellmapi_api.ACTIONS` maps an id to an `Action(id, label, run, confirm, long, available)`. `run(home, params)` returns `{"ok": true, "message": ..., ...}` or raises `Problem(status, message, **extra)`. An action with `confirm` runs only with `{"confirm": true}` in its params; `run_action()` otherwise raises a 400 with `extra = {"confirm": "<the question>"}`. A `long` action takes minutes, so `run_action()` refuses it with a 409 that points to `POST /actions/<id>`, where it runs as a job. `available(home)` says whether it can run on this machine now. Every action clears the cached views of the profile.

| `id` | Confirm | Long | Result fields | Errors |
|---|---|---|---|---|
| `freellmapi.connect` | | | `message` | 401 or 503 with `session` (see [the session](#the-dashboard-session)); 502 when FreeLLMAPI hands out no key; 409 when Hermes refuses to write the key (a managed scope locks it) |
| `freellmapi.repoint` | | | `changed`, `message` | 409: the profile sets no FreeLLMAPI address of its own, or one not on this machine; 409 on a managed Hermes, with Hermes's message; 409 while a Polytropos command holds `state.lock` |
| `freellmapi.start` | | | `message` | 409 with `fix: "freellmapi.install_store"` when the Windows app is missing; 409 when Polytropos cannot start this kind; 409 while a Polytropos command holds `state.lock`; 500 |
| `freellmapi.stop` | yes | | `message` | 409 unless it is the Polytropos service, or while a Polytropos command holds `state.lock`; 500 when FreeLLMAPI still answers on its port 30 seconds later (launchctl and systemctl can fail without a word), with the command that stops it by hand |
| `freellmapi.restart` | | | `message` | 409 unless it is the Polytropos service, or while a Polytropos command holds `state.lock`; 500 when launchctl or systemctl refuses |
| `freellmapi.install_store` | yes | yes | `message`, `output` (the last 12 lines of winget, masked) | 409 from `run_action()`, as a long action; 409 off Windows, or without winget (with `url`); 502 with `output` and `url`; 504 after 15 minutes |
| `freellmapi.login_start` | yes | | `message` | 409 for the `.exe` (its own switch) or without the app; 500 when Windows made no shortcut |
| `freellmapi.privacy_default` | yes | | `turned_off` (platform ids), `message` | 502 with `turned_off` when FreeLLMAPI refused one |

`describe_actions(home)` lists `[{"id", "label", "confirm", "long", "available"}]`.

- **Connect** [4]. Fetches the unified key with `GET /api/settings/api-key` through the dashboard session and saves it as `FREELLMAPI_API_KEY` with Hermes's `save_env_value_secure`. A `key_refused` state means Connect again: the key was made anew.
- **Repoint** [63], [9]. Changes only `plugins.entries.polytropos-router.upstreams.freellmapi.base_url`, and only its port, to the port FreeLLMAPI uses now. The routes stay. It holds Hermes's config lock and `state.lock`, writes with Hermes's `save_config`, and records the old value in `state.json` so uninstall can put it back. A Polytropos command that ran meanwhile would write over that record, so repoint refuses while one holds `state.lock`. Without an explicit address the router follows the port by itself after a gateway restart.
- **Privacy default** [7]. `PATCH /api/keys/platform/<p>` with `{"enabled": false}` for Kilo, AI Horde and OVH, on an existing install. A new managed install has them off already, see [Managed install](#managed-install).

## Routes

### GET /freellmapi/quota

Cached 10 seconds. Needs the unified key.

```json
{
  "available": true,
  "generated_at": "2026-12-02T12:00:00.000Z",
  "threshold": {"pct": 0.1, "absolute": 20, "absolute_min_limit": 200},
  "counts": {"healthy": 1, "rate_limited": 1, "invalid": 0, "unknown": 0},
  "providers": [{"platform": "kilo", "name": "Kilo Gateway", "status": "rate_limited", "keys": 1,
                 "resume_at": "2026-12-02T12:30:00.000Z", "last_error": "429 from upstream",
                 "requests_remaining_pct": null}],
  "pools": [{"platform": "groq", "name": "Groq", "pool": "groq::account", "metric": "requests",
             "source": "forecast", "window": "fixed_calendar", "used": 10, "remaining": 990, "limit": 1000,
             "remaining_pct": 99, "balance": "known", "reset_at": "2026-12-03T00:00:00.000Z",
             "seconds_until_reset": 43200, "low_balance": false, "rate_per_min": 2,
             "estimated_exhaustion_at": null, "minutes_left": null, "runs_out_soon": false}],
  "more_pools": "ok"
}
```

- `threshold` and `counts` pass through from FreeLLMAPI.
- Units differ, as FreeLLMAPI sends them: a pool's `remaining_pct` and a provider's `requests_remaining_pct` are whole percents from 0 to 100 (`99` is 99%), while `threshold.pct` is a fraction (`0.1` is 10%). A pool is low when FreeLLMAPI says so in `low_balance`; the view needs no threshold sums.
- A pool's `metric` is its unit: `requests`, `tokens`, `credits` or `neurons`. `window` is FreeLLMAPI's reset strategy: `fixed_calendar`, `rolling_window`, `token_bucket`, `provider_reported`, `unknown`, or `null` when FreeLLMAPI reported none.
- An unknown balance is `"balance": "unknown"` with `remaining: null`, never 0.
- A `reset_at` or `estimated_exhaustion_at` in the past is `null`: FreeLLMAPI resets the pool on its next request.
- `source: "forecast"` pools come from `/v1/quota-forecast` (request pools). `source: "health"` pools are the token, credit and Neuron pools from `GET /api/health` through the dashboard session, the tightest key per pool; they have no forecast fields (`low_balance: null`). `more_pools` says whether those came: `ok`, `sign_in_needed`, `setup_needed`, `not_running` or `unavailable`.
- `name` is a display name: FreeLLMAPI's, else the vendored label without its tier, else the platform id.
- `runs_out_soon`: FreeLLMAPI expects the pool to run dry within an hour.

Not available: `{"available": false, "state": ..., "reason": "<sentence>"}` with `state` one of `no_key`, `not_running`, `client_profile_key`, `key_refused`, `error`. Status 200.

### GET /freellmapi/usage

Cached 60 seconds. Needs the unified key; FreeLLMAPI answers a client-profile key with 403.

```json
{
  "available": true, "month": "2026-12", "resets_at": "2027-01-01T00:00:00.000Z", "requests": 42, "tokens": 9000,
  "by_provider": [{"platform": "groq", "name": "Groq", "requests": 40, "tokens": 8000},
                  {"platform": "removed", "name": "Removed keys", "requests": 2, "tokens": 1000}],
  "by_key": [{"key_id": 1, "platform": "groq", "name": "Groq", "label": "main", "enabled": true, "requests": 40,
              "tokens": 8000, "request_cap": null, "token_cap": 100000}]
}
```

Not available: as for quota.

### GET /freellmapi/providers

The key helper's list, cached 10 seconds. Through the dashboard session.

```json
{
  "available": true, "session": "ok", "reason": null,
  "summary": {"total": 6, "configured": 2, "unconfigured": 4},
  "providers": [{
    "platform": "groq", "name": "Groq", "kind": "chat", "free_tier": null,
    "signup_url": "https://console.groq.com/keys", "keyless": false, "hidden": false, "search": false,
    "free": true, "retired": false, "privacy": null, "off_by_default": false,
    "key_help": "Create a key in the Groq console. ...",
    "configured": true, "key_count": 1, "enabled_key_count": 1, "enabled": true,
    "keys": [{"id": 1, "label": "main", "status": "healthy", "enabled": true, "keyless": false,
              "last_checked_at": "2026-12-02T11:00:00.000Z", "last_error": null}]
  }],
  "keyless_available": [{"platform": "ovh", "name": "OVH AI Endpoints", "keyless": true, "...": "as a provider"}]
}
```

- `free: false` marks a provider FreeLLMAPI still lists but that has no usable free tier; `key_help` then says why. `retired: true` marks one that is gone. `privacy` is `{"logs", "trains", "human_review", "note"}` or `null`.
- `keys` never hold a key, a masked key or a proxy URL.
- Without a session the list still comes, from the vendored table (hidden and retired providers left out), so the view can show where to sign up: `{"available": false, "session": "sign_in_needed" | "setup_needed" | "not_running" | "ok", "reason": "<sentence>", "summary": null, "keyless_available": [], "providers": [... with configured, key_count, enabled_key_count, enabled null and keys []]}`.

### POST /freellmapi/keys

Body `{"platform": "<id>", "key": "<one key>", "label": "<optional>"}`. Leave out `key` to accept a provider that needs none. The key is trimmed and must be 4 to 4096 printable characters without spaces; `platform` matches `[a-z0-9][a-z0-9_-]{0,63}`; `label` is at most 80 characters.

`{"ok": true, "id": 7, "platform": "google", "status": "unknown", "enabled": true, "models_available": 4, "notice": null}`

Errors: 400 (validation, or FreeLLMAPI refused the key: its message with the key replaced), 401 or 503 with `session`, 502.

### POST /freellmapi/keys/{key_id}/test

FreeLLMAPI's own key test. `{"ok": true, "id": 1, "status": "healthy"}`; a key that fails its test is `"status": "error"` (or `invalid`, `rate_limited`). FreeLLMAPI also answers `status: "error"` for an id it does not have, so then Polytropos looks in the key list and answers 404 when the key is gone, for example after it was deleted in FreeLLMAPI's own dashboard.

### POST /freellmapi/providers/{platform}

Body `{"enabled": true | false}`: switches all keys of a provider. `{"ok": true, "platform": "groq", "enabled": false, "updated_keys": 1}`. 400 for a platform FreeLLMAPI does not know.

### POST /freellmapi/keyless/{choice}

`choice` is `enable` (accept every provider FreeLLMAPI offers that needs no key) or `dismiss` (hide the offer). `{"ok": true, "enabled": ["ovh"]}`.

### POST /freellmapi/sign-in and /freellmapi/sign-out

Sign-in body `{"email", "password"}`: the dashboard account of FreeLLMAPI. The password goes to FreeLLMAPI only; Polytropos keeps the session, never the password. `{"ok": true, "message": ...}`. Errors: 401 wrong email or password, 429 after 5 wrong tries (FreeLLMAPI waits 15 minutes), 403 when FreeLLMAPI allows single sign-on only (v0.16.57), 503 not running. Sign-out forgets the session here: `{"ok": true}`.

### GET /freellmapi/service

The Service part, cached 10 seconds.

```json
{
  "kind": "managed", "platform": "linux", "installed": true,
  "managed": {"tag": "v0.16.36", "pinned": "v0.16.57", "update": true, "running": true,
              "log": {"kind": "journal", "where": "journalctl --user -u polytropos-freellmapi.service"},
              "account": {"email": "polytropos@freellmapi.invalid",
                          "password_file": "/home/me/.local/share/polytropos/freellmapi/dashboard-admin.json",
                          "reset_code": {"kind": "journal", "where": "journalctl --user -u polytropos-freellmapi.service"}}},
  "windows": null,
  "desktop": {"port": 31415, "lan_access": false, "config": "/home/me/.config/FreeLLMAPI/config.json"}
}
```

- `kind`: `managed`, `desktop`, `external` or `null`. `platform`: `windows`, `macos` or `linux`.
- `managed` is `null` unless Polytropos runs the service. `running` is `null` when launchctl or systemctl could not tell. `log.kind` is `file` (macOS) or `journal` (Linux). `account` is `null` for an install from before this change.
- `windows` is `null` off Windows, else `{"app": "store" | "exe" | null, "login_start": <as in health>, "store_url": "https://apps.microsoft.com/detail/9PBN6G8K2B7F", "winget": bool, "smart_app_control": "<the note>"}`. `app: null` is not installed; installed but closed shows as `not_running` in the health state.
- `desktop` is the desktop app's saved settings, or `null`.

### GET /freellmapi/logs

The managed service's last 200 log lines, with key shapes masked. A password reset code stays readable [79]. `{"available": true, "where": "...", "lines": ["..."]}`, or `{"available": false, "reason": "<sentence>", "lines": []}` (with `where` when the place is known).

### The terminal: hermes polytropos service

`hermes polytropos service start|stop|restart|logs` [136] runs the same functions as the tab (`freellmapi_service.start`, `stop`, `restart`, `logs`), for a machine without a browser. It prints the message, or the log lines, and exits with status 1 when the function refused, printing why. `start` also opens the desktop app on Windows and macOS. `stop` asks nothing: typing it is the consent.

### GET /freellmapi/actions and POST /freellmapi/actions/{id}

`GET` returns `{"actions": describe_actions(home)}`. `POST` runs one action with the JSON body as its params, such as `{"confirm": true}`, and returns its result or its error: 404 for an unknown id, 400 with `confirm` (the question) when it needs one. It runs short actions only. A long action (`install_store`) answers 409 here and runs as a job through `POST /actions/<id>`.

### GET /models

Unchanged in shape. Its cloud part now shares one keyed `/v1/models` call per profile with the status (cached 60 seconds, keyed by a hash of the key), so the two cannot disagree.

## The dashboard session

The key helper, Connect, the release and the extra pools need FreeLLMAPI's dashboard API (`/api/*`), which takes a dashboard session as a bearer token. No session or password goes out before FreeLLMAPI itself answers `/livez` at that address, as health tells it from another program; otherwise the call answers 503 with `session: "not_running"`, sign-in included. Polytropos gets one in this order and keeps it for FreeLLMAPI's 30 days:

1. The session it holds: in this process, else in `dashboard-session.json` in Polytropos's data folder (`~/.local/share/polytropos/freellmapi/` on Linux; mode 0600, `{"base", "token"}`), for the same FreeLLMAPI URL. FreeLLMAPI is one per machine, so its session sits next to the managed install rather than in a profile.
2. `POST /api/auth/desktop-session`: FreeLLMAPI's desktop app gives a session to a caller on this machine. Each call adds a row to FreeLLMAPI's sessions table, which is why the session is kept.
3. `POST /api/auth/login` with the account a managed install created (`dashboard-admin.json`), only for a FreeLLMAPI on this machine, and only until FreeLLMAPI refuses it. FreeLLMAPI deletes every session when the password is reset or changed, and after 5 wrong passwords it locks the email for 15 minutes, the user's own sign-in included. So after a 401 Polytropos does not send that file's password again until the file changes (its modification time or size), and after a 429 it sends none for 15 minutes. Both are kept in this process and in `dashboard-admin-refused.json` next to the session (mode 0600, `{"stamp": [mtime_ns, size]}` and `{"until": <Unix time>}`, never the password). Requests that come together try the password once.
4. Otherwise the route answers 401 with `session: "sign_in_needed"` (the view asks for the dashboard email and password and calls `/freellmapi/sign-in`; the message says when the saved install password no longer works, or that FreeLLMAPI locked sign-in for 15 minutes), 401 with `session: "setup_needed"` (FreeLLMAPI has no account yet: create it in FreeLLMAPI's own dashboard first; Polytropos never claims the setup page), or 503 with `session: "not_running"`.

A session FreeLLMAPI refuses (401) is dropped and replaced once. Polytropos keeps no password the user typed.

## Managed install

A new managed install (no database yet) writes `declarative-config.json` (mode 0600), and the service passes it as `FREEAPI_CONFIG_PATH`:

```json
{"admin": {"email": "polytropos@freellmapi.invalid", "password": "<random>"},
 "keys": [{"platform": "kilo", "enabled": false}, {"platform": "aihorde", "enabled": false},
          {"platform": "ovh", "enabled": false}]}
```

- FreeLLMAPI applies it at every boot, before it listens, and does not boot with a missing or invalid file. Once the service answers as FreeLLMAPI, the file becomes `{}`, so a later boot cannot turn a provider off again. Install, update and rollback do that when their wait for the service ends. Install on the running service does it too, and so do Start and Restart when the service answers before they restart it. `/status` does it whenever the managed service answers `/livez`, so an install whose 60-second wait ran out is settled at the next look at the tab. Start on the tab puts a missing file back: `{}` for an existing database. The bump workflow boots each new tag with this file.
- The account keeps another program from claiming FreeLLMAPI's setup page, and lets the key helper sign in. Its password is in `dashboard-admin.json` (mode 0600). Install prints where it is, and that a password reset code appears in FreeLLMAPI's log (`Password-reset code: XXXXXXXXXX`): the user journal on Linux, `~/.local/state/polytropos/freellmapi.log` on macOS [79].
- The email ends in `.invalid`, a domain that never exists, and passes FreeLLMAPI's zod email check.
- An existing database (an earlier install, or `adopt`) gets `{}` and keeps its accounts and providers.

## The desktop app

- **macOS and Linux** [72]. The app's `config.json` is in `~/Library/Application Support/FreeLLMAPI` or `$XDG_CONFIG_HOME/FreeLLMAPI` (`~/.config`). With the app and no Polytropos service, install records external mode and builds nothing, also while the app is closed, and Polytropos uses the port the app saved. A Polytropos service keeps port 3001 even when the app is installed too. Start opens the app on macOS (`open -a FreeLLMAPI`); Polytropos does not start it on Linux.
- **WSL** [72]. Hermes in WSL finds no `config.json` of FreeLLMAPI's Windows app, and WSL reaches the app's `127.0.0.1` only with mirrored networking. Before it builds, install asks `http://127.0.0.1:31415/v1/models`: when FreeLLMAPI answers there (200 or 401 with JSON), it records external mode, builds nothing and says to give setup `http://127.0.0.1:31415` as FreeLLMAPI's URL. Without mirrored networking nothing answers there, and install builds the managed FreeLLMAPI in WSL as before.
- **Windows** [8], [64], [80]. The Store app is found as `%LOCALAPPDATA%\Packages\TashAhmed.FreeLLMAPI_<id>` (its AUMID is `TashAhmed.FreeLLMAPI_<id>!FreeLLMAPI`) and started with `explorer.exe shell:AppsFolder\<AUMID>`. Its settings are in the package's `LocalCache\Roaming\FreeLLMAPI\config.json`, which wins over a `%APPDATA%\FreeLLMAPI\config.json` an earlier `.exe` left. The `.exe` is found as `%LOCALAPPDATA%\Programs\*\FreeLLMAPI.exe` and started directly. `freellmapi.install_store` runs `winget install --id 9PBN6G8K2B7F --source msstore --exact --accept-package-agreements --accept-source-agreements --disable-interactivity` after the user agreed. The `.exe` is unsigned, so Smart App Control blocks it; the install text recommends the Store app and skips the `.zip`.
- **Start at login.** The `.exe` uses its own switch (Show Compact Panel in the tray menu, Start at login), which Polytropos reads from `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. The Store build's switch does not work for packaged apps (electron/electron#42016), so `freellmapi.login_start` puts a shortcut to `shell:AppsFolder\<AUMID>` in the user's Startup folder, made with PowerShell's `WScript.Shell`.
- Every Windows call is guarded, so the modules load and their tests run on every system; the tests mock them.

## Links from another device

FreeLLMAPI's own dashboard answers only on the machine that runs it, at 127.0.0.1 unless LAN access is on. `health.links.loopback_only` is `true` for such an address. When the tab is opened from another device (the page's host is not `localhost` or a loopback address), the view should hide those links and say that FreeLLMAPI's dashboard opens on the computer that runs it [81]. Everything the tab does itself, the key helper included, works from any device, because the dashboard's process talks to FreeLLMAPI.

## The vendored provider list

`freellmapi_providers.py` holds FreeLLMAPI's chat and search provider rows (`client/src/components/keys/shared.tsx` and `client/src/lib/search.ts`) between the generated markers, under FreeLLMAPI's MIT license (also in `THIRD_PARTY_NOTICES`). No logos. Run `python scripts/vendor_freellmapi.py --tag <tag> [--from <checkout>]` by hand; `check_updates.py --apply freellmapi` runs it on a bump. A changed row layout stops the script instead of dropping rows.

Polytropos's own tables below the block stay as they are:

- `NOT_FREE`: mistral, cerebras, huggingface, ollama, opencode, reka, sail.
- `RETIRED`: sambanova, github (GitHub Models).
- `PRIVACY`: kilo, aihorde, ovh, freeinference, google, openrouter, from the providers' own terms.
- `OFF_BY_DEFAULT`: kilo, aihorde, ovh.
- `KEY_HELP`: how to get a key, with the trip-ups (such as Cloudflare's `account_id:api_token`).

The block is from v0.16.57, the pinned release. A platform that the running FreeLLMAPI lists but the table lacks gets FreeLLMAPI's name and no signup link.

## FreeLLMAPI routes Polytropos calls

| Route | Auth | For |
|---|---|---|
| `GET /livez` | none | health |
| `GET /readyz` | none | health, the doctor |
| `GET /v1/models` | unified or client-profile key | health, the Models view |
| `GET /v1/providers` | unified key (a client-profile key gets 401) | health, quota |
| `GET /v1/quota-forecast` | unified key (client-profile: 401) | quota, low pools |
| `GET /v1/usage` | unified key (client-profile: 403 `permission_error`) | usage |
| `POST /api/auth/desktop-session` | none; desktop app and loopback only | session |
| `POST /api/auth/login` | email and password; 5 failures lock it for 15 minutes | session |
| `GET /api/auth/status` | none | why there is no session |
| `GET /api/settings/api-key` | session | Connect |
| `GET /api/settings/version` | session | the release |
| `GET /api/keys/providers`, `GET /api/keys`, `GET /api/keys/keyless-available` | session | key helper |
| `POST /api/keys` | session | add a key |
| `PATCH /api/keys/platform/:platform` | session | switch a provider, privacy default |
| `POST /api/keys/keyless-available/enable`, `/dismiss` | session | keyless offer |
| `POST /api/health/check/:keyId` | session | test a key |
| `GET /api/health` | session | token, credit and Neuron pools; reset windows |

`tests/fake_freellmapi.py` serves all of them with these auth rules.

## API differences from v0.16.36 to v0.16.57

Polytropos works with both; nothing it calls changed shape.

1. Auth: OIDC sign-in routes were added. Password login can answer 403 `password_login_disabled`, which sign-in reports. `/api/auth/status` and `/me` add `authSource`, `hasLocalPassword`, `reauthenticatedUntilMs` and `oidc`; desktop sessions get `authSource: "desktop"`. `desktop-session` itself is unchanged.
2. `/v1/models`: the new `/api/settings/models-ready-only` switch makes an unfiltered list show only ready models, and `auto` and `fusion` only when their chain is ready. Any query filter brings back the full list. `auto` gains `max_context_window`.
3. `last_error` and `lastHealthError` are filtered (`visibleHealthError`); same shapes.
4. `GET /api/keys` rows add `apiUrl` and `keyCheckUnavailable`; `ainative` is hidden ("paid credits").
5. New platforms: apify, cheapllm, classifierdev, llmkiwi, nutrient, puter, roboflow, tanod, tokenreply, and the search provider tinyfish. Provider quota adds pools for roboflow, puter, cheapllm and llmkiwi.
6. The declarative config adds `oidc` and the `round-robin` key selection strategy.
7. `keyless-defaults` counts `specialistTextModels`.
8. `/v1` prefix rewrite, `POST /v1` goes to chat, unknown `/v1` paths answer JSON 404, and `/api` answers gzip only when asked (`Accept-Encoding`; urllib does not ask).
9. New settings routes: `models-ready-only` and `system-date`.
10. The desktop app's version follows the release (0.16.36 to 0.16.57); `/livez`'s `version` stays `0.4.1`, which is why the card's `version` now comes from elsewhere.
11. Unchanged: `livez`, `readyz`, `quota-forecast`, `usage`, `desktop-session`, `settings/api-key`, `settings/version`, `PATCH /api/keys/platform`, `POST /api/keys`, `POST /api/health/check`.

## Not built here

- Reading the Windows app's files from WSL (`/mnt/c/Users/...`): which Windows user, and where Windows is mounted, are guesses, and without mirrored networking the app cannot serve WSL anyway. Install's probe of port 31415 covers the case that works.
- Starting the desktop app on Linux: its AppImage, deb and rpm builds have no one place to start them from.
- The views, the router's defaults and fallback headers, setup (it still offers `127.0.0.1:3001` as the default URL in WSL), and the generic `/attention` and `/actions` wiring.

## Wiring in the integration branch

- `GET /attention` adds `freellmapi_attention(status())` to the doctor's items. When FreeLLMAPI's health reports a fail
  or warn state, the doctor's own items with part `freellmapi` are left out, so one cause shows once.
- Every action in `ACTIONS` is also registered in the generic registry (`actions.py`), with part `freellmapi`, so
  `GET /actions`, `POST /actions/<id>` and `GET /jobs/<job>` run it as a job. The POST is the confirmation. The
  `/freellmapi/actions` routes stay for the FreeLLMAPI views and run short actions only: a long one answers 409 there.
