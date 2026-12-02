# Local and cloud models: the Models view and its actions

Contract between the server side and the dashboard page for the models on this machine, FreeLLMAPI's catalog, this
machine's settings and the card on Hermes's Models page. Owner: the local models work package (p2-local-models).
It builds on [actions.md](actions.md) (actions and jobs), [dashboard.md](dashboard.md) (registries, kit, smoke
tests) and [tally.md](tally.md) (the card). User-facing behaviour: [reference.md, Local and cloud models](../reference.md#local-and-cloud-models).

| Side | Files |
|---|---|
| Server | `plugins/polytropos/localmodels.py` (boards, advice, downloads, writing the router section), `plugins/polytropos/actions_local_models.py` (the actions), `plugins/polytropos/sleepcheck.py` (the doctor's sleep check on Windows and Linux), the routes in one block at the end of `plugins/polytropos/dashboard/plugin_api.py` |
| Page | `dashboard/src/52-view-models.js` (the Models view), `57-settings-routes.js`, `57-settings-router.js`, `57-settings-machine.js` (Settings sections), `73-slot-models-local-models.js` (the `models:top` card) |
| Tests | `tests/test_p2_local_models_backend.py`, `tests/test_p2_local_models_actions.py`, `tests/smoke/local-models.js` |

Every name this package adds to the bundle starts with `Lm`, every CSS class with `poly-lm-`.

## Routes

All `GET`, under `/api/plugins/polytropos/`, behind the dashboard's login, for the profile the dashboard shows. None
returns a key; the browser never sees one.

| Route | Cached | Answer |
|---|---|---|
| `local-models` | 15 s | the runtimes and their models, below |
| `cloud-models?all=true\|false` | 30 s per `all` | FreeLLMAPI's catalog, below |
| `machine` | 5 s | RAM, the guard, Hermes's reading, the sleep check, below |
| `ollama/advice?model=<name>` | 120 s per name | the fit of a model before its download. 400 for a name that is not an Ollama model name |

`localmodels.forget(home)` drops the profile's boards. Every action below calls it, and so does
`PUT /settings/<section>` (one line in the existing route, marked `p2-local-models`), so the page shows a changed
route or window at once.

### GET /local-models

```json
{"router": true, "routes": ["simple", "complex"], "platform": "linux",
 "install": "curl -fsSL https://ollama.com/install.sh | sh",
 "ram": {"total": 32000000000, "available": 18000000000},
 "problems": [{"upstream": "ollama", "slots": ["ollama/qwen3:8b"], "window": 32768}],
 "runtimes": [{"kind": "ollama", "upstream": "ollama", "url": "http://127.0.0.1:11434", "running": true,
               "installed": true, "version": "0.12.6", "window": 0, "loaded": ["qwen3:8b"]},
              {"kind": "llamacpp", "upstream": null, "url": "http://127.0.0.1:8080", "running": true,
               "installed": true, "version": null, "window": null, "loaded": ["gemma-3-4b-it"]}],
 "models": [{"runtime": "ollama", "upstream": "ollama", "slot": "ollama/qwen3:8b", "name": "qwen3:8b",
             "size": 5200000000, "kv": 4600000000, "window": 32768, "loaded": true, "fits": true, "max_window": null,
             "params": "8.2B", "quantization": "Q4_K_M", "family": "qwen3", "cloud": false, "embedding": false,
             "tool_calls": true, "routes": ["simple #1"], "tools": "pass", "tools_source": "here", "ollama": "0.12.6"}]}
```

| Field | Meaning |
|---|---|
| `router` | false when the router plugin is not in the profile |
| `routes` | the route names, in the router's order |
| `install` | the command that installs Ollama on this platform |
| `problems` | local upstreams with `context_window` 0 that a route uses, and the window the fix sets (32,768) |
| `runtimes[].kind` | `ollama` or `llamacpp` (Hermes's own server). Without an Ollama upstream, one entry for Ollama's usual address with `upstream: null` |
| `runtimes[].installed` | Ollama answers or its binary is on the `PATH`; always true for `llamacpp` |
| `models[].slot` | `<upstream>/<model>`, null when the router does not use the runtime |
| `models[].kv` | bytes the context takes at the window; null when the window is 0 or Ollama's `/api/show` gives no layer numbers |
| `models[].fits` | true, false, or null when a number is missing. A loaded model fits |
| `models[].max_window` | the largest preset window that fits next to what is loaded, or null |
| `models[].cloud` | an Ollama `-cloud` model, which runs elsewhere |
| `models[].tools`, `tools_source` | `pass`, `fail` or null; `here` (a tool check on this machine), `matrix`, `not in matrix`, `no matrix`, `down`, `not tested` |
| `models[].routes` | `"<route> #<place>"` for each place a route holds the slot |
| `models[].state` | `llamacpp` only: the server's state of the model |

### GET /cloud-models

```json
{"available": true, "total": 7, "counts": {"ready": 2, "exhausted": 1, "needsKey": 1},
 "models": [{"id": "gemini-2.5-flash", "slot": "freellmapi/gemini-2.5-flash", "name": "Gemini 2.5 Flash",
             "owner": "google", "kind": "model", "status": "ready", "ready": true, "window": 1048576, "small": false,
             "tools": true, "tested": "pass", "routes": ["simple #2"]}]}
```

`available: false` comes with `reason`, in words. `kind` is `router` (`auto`, `auto:<chain>`, `fusion`), `alias`
(`claude-*-4-5`) or `model`. `auto:fast` and `auto:smart` follow `auto` with its status: FreeLLMAPI takes them and
does not list them. `status` is FreeLLMAPI's `execution_status`, else its `unavailable_reason`. `small` is a window
under 64,000 tokens. `counts` counts the models only, by status, over the whole catalog; `total` counts every row.
Without `all=true`, `models` holds the ready rows and those a route holds.

### GET /machine

```json
{"platform": "win32", "ram": {"total": 32000000000, "available": 18000000000}, "load_pct": 44,
 "guard": {"pressure": "normal", "allowed": true, "reason": "", "limits": {"warning_pct": 90, "critical_pct": 95}},
 "hermes": {"pressure": "ok", "system_available_mb": 17166, "system_total_mb": 30518, "sampled_at": "2026-12-02T10:00:00"},
 "sleep": {"status": "warn", "label": "...", "detail": "...", "fix": "powercfg /change standby-timeout-ac 0", "id": "sleep", "part": "polytropos"},
 "awake": {"works": true, "needs": null}}
```

`guard.limits` is null except on Windows. `hermes` is null when Hermes has no `gateway.memory_status` (before 0.23).
`sleep` is the last doctor run's sleep result, null when that run had none. `awake.needs` names the tool the sleep
hold runs (`caffeinate`, `systemd-inhibit`, null on Windows) and `works` whether it is there.

### GET /ollama/advice

`{"model", "size", "loaded", "verdict": "fits"|"tight"|"no"|"unknown", "need", "text"}`: `size` from ollama.com's
registry (null when it cannot be read), `loaded` the bytes loaded now, `text` one sentence for the page.

## Actions

Through `POST /actions/<id>` and its job, as in [actions.md](actions.md). Every argument is checked: a string must
match, a number must be one of its list.

| Id | Args | Confirm | Runs when | Does |
|---|---|---|---|---|
| `ollama.add_local` | `url` (http on this machine), `window` (8192, 16384, 32768, 65536 or 131072), `model` (a pulled name, or `none`) | yes | the router plugin is installed | adds or updates the Ollama upstream (`local: true`, `runtime: ollama`, no `api_key_env`) and puts `model`, else the best pulled chat model, first on `simple` |
| `llamacpp.add_local` | `window`, `model` (an id of Hermes's server, or `none`) | yes | the router plugin is installed | the same for Hermes's own llama.cpp server, at the window the server granted |
| `ollama.pull` | `model`, `url`, `force` (`yes`) | yes | Ollama is installed or an upstream | says the size and the fit, stops with "will not fit" before the download unless `force`, streams Ollama's stages and each tenth of a large file, then the fit at the upstream's window |
| `ollama.delete` | `model`, `url` | yes | as `ollama.pull` | deletes a model no route holds; a held one is refused with its routes |
| `ollama.start` | none | no | macOS, with the Ollama that `install --only ollama` linked into `~/.local/bin` | writes the LaunchAgent `io.github.lil-clanky.polytropos.ollama` (recorded for uninstall) and bootstraps it, so Ollama runs now and after every login |
| `canary.run` | `model` (`<upstream>/<model>`) | yes | stack-canary is installed | runs `canary run`, with `--model` when given: that model only, local ones too |

The page never sends `force`: a model that will not fit gets the command to run instead. Writing the router section
goes through the router's own `parse_config` first, under Hermes's config lock, and is recorded in `state.json` like
setup's changes. A section without `upstreams` gets FreeLLMAPI's upstream, routes and classifier written out, since
an `upstreams` section replaces the router's defaults.

## Settings

`GET /settings` adds `polytropos.limits`: `{"guard_load_warning_pct": 90, "guard_load_critical_pct": 95}`, the saved
values or the defaults. `PUT /settings/polytropos` takes both keys, whole numbers from 50 to 99, the first below the
second (the merged pair is checked); a wrong value is a 400 naming the key. The guard reads them on Windows only,
again when `config.yaml` changes.

The route editor keeps the values it sends to `PUT /settings/router` as before: `routes`, `default_route`,
`channel_hints` and `classifier`. It reads `/local-models` and `/cloud-models?all=true` only to choose which models
to offer and to mark a held one that cannot answer.

## The card on Hermes's Models page

Slot `models:top`, listed in `manifest.json`. It reads `GET /tally?days=7|30|90` ([tally.md](tally.md)): the split
from `totals.local` and `totals.cloud`, the top five of `totals.served_by`, `totals.failed`, and `totals.models` for
the names Hermes asked for. A 404 renders nothing.

## Limits

- Uninstall deletes the macOS LaunchAgent but does not run `launchctl bootout`, so that Ollama runs until logout.
- Models a download added stay in Ollama after uninstall.
- The fit uses the registry's size before a download and Ollama's `/api/show` after it; a model whose layers
  `/api/show` does not describe has no context size, so its fit is unknown.
