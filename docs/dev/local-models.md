# Local and cloud models: the Models view and its actions

Contract between the server side and the dashboard page for the models on this machine, FreeLLMAPI's catalog, this
machine's settings and the card on Hermes's Models page. Owner: the local models work package (p2-local-models).
It builds on [actions.md](actions.md) (actions and jobs), [dashboard.md](dashboard.md) (registries, kit, smoke
tests) and [tally.md](tally.md) (the card). User-facing behaviour: [reference.md, Local and cloud models](../reference.md#local-and-cloud-models).

| Side | Files |
|---|---|
| Server | `plugins/polytropos/localmodels.py` (boards, advice, downloads, writing the router section), `plugins/polytropos/actions_local_models.py` (the actions), `plugins/polytropos/sleepcheck.py` (the doctor's sleep check on Windows and Linux), `shared/polytropos_shared/hermes_runtime.py` (Hermes's llama.cpp key, for the router and `canary run`), the routes in one block at the end of `plugins/polytropos/dashboard/plugin_api.py` |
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
| `ollama/advice?model=<name>&window=<n>` | 120 s per name and window | the fit of a model and its context before its download. `window` is one of 8192, 16384, 32768, 65536 and 131072; without it, the router's window for Ollama, else 32768. 400 for a name that is not an Ollama model name, or another window |

Each cache starts again once the profile's `config.yaml` changes (`localmodels.cached`, keyed on its modification time
and size), so a route, a window, the classifier or memory recall's model saved anywhere, in Settings, from the Models
view or by hand, shows at once. The actions also call `localmodels.forget(home)`, which drops the boards after a
change that leaves `config.yaml` as it was, such as a download or a delete.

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
             "tool_calls": true, "routes": ["simple #1"], "held_by": [], "tools": "pass", "tools_source": "here",
             "ollama": "0.12.6"}],
 "suggest": null}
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
| `models[].held_by` | what else uses an Ollama model, which its deletion would switch off: `classifier` (the router classifies with it, on any Ollama upstream) and `memory` (memory recall searches by meaning with it: `plugins.hermes-memory-store.embedding_model` while `embeddings` is on). Names compare as Ollama does: in any case, and without a tag as `:latest`. Always `[]` for `llamacpp` |
| `models[].state` | `llamacpp` only: the server's state of the model |
| `models[].window` | for `llamacpp` without an upstream: the window the server granted a loaded model, else the one Hermes's presets (`hermes_cli.local_runtime.presets.read_preset_decisions`) plan for it, else null |
| `suggest` | while the first running Ollama holds no chat model (cloud and embedding models aside): `{"model": "llama3.2:3b", "tools", "tools_source"}`, a small model to offer for download [124]. null when the public matrix says it fails on that Ollama version, and when no Ollama runs |

### GET /cloud-models

```json
{"available": true, "total": 8, "counts": {"ready": 2, "exhausted": 1, "needsKey": 1, "disabled": 1},
 "models": [{"id": "gemini-2.5-flash", "slot": "freellmapi/gemini-2.5-flash", "name": "Gemini 2.5 Flash",
             "owner": "google", "kind": "model", "status": "ready", "ready": true, "window": 1048576, "small": false,
             "tools": true, "tested": "pass", "routes": ["simple #2"]}]}
```

`available: false` comes with `reason`, in words. `kind` is `router` (`auto`, `auto:<chain>`, `fusion`), `alias`
(`claude-*-4-5`) or `model`. `auto:fast` and `auto:smart` follow `auto` with its status: FreeLLMAPI takes them and
does not list them. `status` is `disabled` for a model FreeLLMAPI turned off (its `unavailable_reason`; its
`execution_status` says `needsKey` then too), else FreeLLMAPI's `execution_status`, else its `unavailable_reason`. `small` is a window
under 64,000 tokens. `counts` counts the models only, by status, over the whole catalog; `total` counts every row.
Without `all=true`, `models` holds the ready rows and those a route holds. The catalog comes from FreeLLMAPI at the port
it uses now (`board.freellmapi_base`), not the router default's port from when the dashboard imported it.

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

`{"model", "size", "kv", "window", "loaded", "max_window", "verdict": "fits"|"tight"|"no"|"unknown", "need", "text"}`,
from ollama.com's registry (`localmodels.registry_model`): `size` the sum of the manifest's layers, null when it
cannot be read or the model is from another registry (a name whose first part holds a dot, such as `hf.co/...`).
`kv` the bytes the context takes at `window`, from the layer numbers in the first 512 KiB of the weights layer
(`application/vnd.ollama.image.model`), read with an HTTP Range request and parsed as GGUF (version 2 and later,
arrays skipped): the keys Ollama's `/api/show` calls `model_info`. null when that head does not hold them. `need` is
`size + kv`; `loaded` the bytes loaded now. `max_window` is set with the verdict `no` only: the largest window preset
at which the model and its context fit, or null when none does; `text`, one sentence for the page, then ends with
"With a window of N tokens it fits."

## Actions

Through `POST /actions/<id>` and its job, as in [actions.md](actions.md). Every argument is checked: a string must
match, a number must be one of its list.

| Id | Args | Confirm | Runs when | Does |
|---|---|---|---|---|
| `ollama.add_local` | `url` (http on this machine), `window` (8192, 16384, 32768, 65536 or 131072), `model` (a pulled name, or `none`) | yes | the router plugin is installed | adds or updates the Ollama upstream (`local: true`, `runtime: ollama`, no `api_key_env`) and puts `model`, else the best pulled chat model, first on `simple` |
| `llamacpp.add_local` | `window`, `model` (an id of Hermes's server, or `none`) | yes | the router plugin is installed | the same for Hermes's own llama.cpp server, at the smaller of the model's window (`models[].window` above) and `window`; refused when neither is known |
| `ollama.pull` | `model`, `url`, `window` (a preset), `force` (`yes`) | yes | Ollama is installed or an upstream | says the size and the fit at `window` (else the router's window for Ollama, else 32768), as `/ollama/advice` does; stops with "will not fit this machine at a N-token window" before the download unless `force`; streams Ollama's stages and each tenth of a large file; then the fit from Ollama's `/api/show`, and the router's window when it is another |
| `ollama.delete` | `model`, `url` | yes | as `ollama.pull` | deletes a model nothing uses; refused, with what holds it, while a route holds it, the router's classifier runs on it, or memory recall searches by meaning with it (`models[].held_by`) |
| `ollama.start` | none | no | macOS, with the Ollama that `install --only ollama` linked into `~/.local/bin` | writes the LaunchAgent `io.github.lil-clanky.polytropos.ollama` (machine-wide, not a profile's file record; uninstall boots it out and deletes it when the last profile releases `ollama`) and bootstraps it, so Ollama runs now and after every login |
| `canary.run` | `model` (`<upstream>/<model>`) | yes | stack-canary is installed | runs `canary run`, with `--model` when given: that model only, local ones too |

The page never sends `force`: a model that will not fit gets the command to run instead. It sends `window` with
`ollama.pull`, the one the fit was checked at. Writing the router section
goes through the router's own `parse_config` first, under Hermes's config lock, and is recorded in `state.json` like
setup's changes. A section without `upstreams` gets FreeLLMAPI's upstream, at the port FreeLLMAPI uses now
(`board.freellmapi_base`), routes and classifier written out, since an `upstreams` section replaces the router's
defaults.

## Hermes's llama.cpp key

Hermes keeps a key for the llama.cpp server it runs. `shared/polytropos_shared/hermes_runtime.py` is the one place that
reads it, from `hermes_cli.local_runtime.endpoint.managed_root()`; `key_for(base_url)` gives it only for an address
equal to that server's (case, a trailing `/` and `/v1` aside), else None. The router (`client._runtime_key`) and
`canary run` (`cli._runtime_key`) call it for a `runtime: llamacpp` upstream without `api_key_env`: another llama.cpp
server, on this machine or elsewhere, never gets the key. The router sends it as the request's key; `canary run`
puts it in `POLYTROPOS_RUNTIME_KEY`, in stack-canary's environment only. No board, response, log line, argv or
`config.yaml` holds it.

## Settings

`GET /settings` adds `polytropos.limits`: `{"guard_load_warning_pct": 90, "guard_load_critical_pct": 95}`, the saved
values or the defaults. `PUT /settings/polytropos` takes both keys, whole numbers from 50 to 99, the first below the
second (the merged pair is checked); a wrong value is a 400 naming the key. The guard reads them on Windows only,
again when `config.yaml` changes.

The route editor keeps the values it sends to `PUT /settings/router` as before: `routes`, `default_route`,
`channel_hints` and `classifier`. It reads `/local-models` and `/cloud-models?all=true` only to choose which models
to offer and to mark a held one that cannot answer. The models of an upstream neither board covers (not
`freellmapi`, not a runtime's upstream) are offered as they are, in the group *Other upstreams*.

## The card on Hermes's Models page

Slot `models:top`, listed in `manifest.json`. It reads `GET /tally?days=7|30|90` ([tally.md](tally.md)): the split
from `totals.local` and `totals.cloud`, the top five of `totals.served_by`, `totals.failed`, and `totals.models` for
the names Hermes asked for. A 404 renders nothing.

## Limits

- Models a download added stay in Ollama after uninstall.
- Before a download the fit uses the registry's manifest and the head of the weights file, after it Ollama's
  `/api/show`. A model whose layer numbers neither gives (another registry, metadata past the first 512 KiB, or a
  per-layer array of head counts) has no context size, so its fit counts the weights alone and says so.
- The context size is the guard's estimate (`guard.kv_cache_bytes`: an f16 cache of every layer at the full window);
  a model with sliding-window layers or a quantized cache takes less.
- `held_by` reads memory recall's model by its name in the profile's `config.yaml`, where install writes it, and not
  its `embedding_url`: a model of the same name that recall reaches elsewhere holds the local one too.
