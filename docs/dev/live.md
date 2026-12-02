# Live routing: what the router does while a turn runs

Contract between the router (writer) and every client that shows a running turn: the dashboard tab, the Desktop app's
half of the pack, and anything else. Owner: the router work package. Code: `plugins/polytropos_router/live.py`
(writer), `plugins/polytropos/live.py` (reader), `shared/polytropos_shared/livefiles.py` (names, ages).

The router publishes one **turn object** per turn. Every change replaces the whole object; a client never merges
steps. Turn objects hold no message text, no keys and no URLs, like the traces.

## Identity

The polytropos plugin registers `llm_execution` middleware (`plugin.yaml`: `provides_middleware: [llm_execution]`),
which Hermes 0.23.2 and later call around every model request with its `session_id`, `turn_id`, `platform` and
`provider`. Not `llm_request` middleware: while one is registered, Hermes deep-copies every request of every provider
several times. For requests to the provider `polytropos-router` only, it passes the request on with three more
headers:

| Header | Value |
|---|---|
| `X-Polytropos-Session` | Hermes's session id |
| `X-Polytropos-Turn` | Hermes's turn id |
| `X-Polytropos-Platform` | the gateway platform, such as `desktop`, `cli`, `whatsapp` |

The router takes every `X-Polytropos-*` header out of the request before anything else, so none reaches an upstream.
It uses them when both session and turn are set. Without them (a Hermes without the middleware, or a process without
the polytropos plugin) it falls back to the turn the `pre_llm_call` hook stored for the last user message text, which
two chats with the same text can share.

## The turn object

```json
{
  "turn": "t-41", "session": "20261202_101500_ab12", "platform": "desktop", "profile": "/home/me/.hermes",
  "started": 1796170000.0, "updated": 1796170006.0, "phase": "done", "running": false,
  "tier": "complex", "reason": "classifier", "slot": "ollama/gpt-oss:120b-cloud", "local": false,
  "steps": [{"t_ms": 0, "kind": "started", "slot": null, "local": null, "why": null, "detail": null}],
  "usage": {"in": 1520, "out": 342}, "duration_ms": 6011, "ttft_ms": 3920, "thinking_ms": 2417
}
```

| Field | Type | Meaning |
|---|---|---|
| `turn` | string | Hermes's turn id; `m<ms>` when the hooks' turn has no id; `r<hex>` for a request of no known turn |
| `session`, `platform` | string or null | from the identity above; null when unknown |
| `profile` | string | the profile's Hermes home, as the traces' `profile` |
| `started`, `updated` | number | epoch seconds of the first and the newest step |
| `phase` | string | the `kind` of the newest step |
| `running` | bool | a request of the turn is open. Between two requests of a tool loop it is false for a moment, then the next request sets it again |
| `tier`, `reason` | string or null | the turn's route and how it got it (`classifier`, `classifier_error`, `default`, `hint:<platform>`); null before `decided` |
| `slot`, `local` | string or null, bool or null | the model of the newest `trying`, `thinking` or `answering` step; `local` is false for cloud models, Ollama's `-cloud` models included |
| `steps` | list | the newest 200 steps, oldest first |
| `usage` | object or null | `{"in", "out"}` tokens, summed over the turn's requests, when the upstreams sent them |
| `duration_ms` | int or null | from the turn's start to the end of its latest request |
| `ttft_ms` | int or null | from the turn's start to its first `answering` step |
| `thinking_ms` | int or null | reasoning time before the first answer chunk, summed over the turn's requests |

A step is `{"t_ms", "kind", "slot", "local", "why", "detail"}`. `t_ms` counts from the turn's start. `why` is a short
code or null, never an error's text. `detail` is an object or null.

## Phases

Each request of a turn adds steps in this order. Steps in brackets can repeat or be missing.

`started` → [`classifying` → `decided`] → [`skip`]… → (`trying` → [`skip` | `failed` → [`waiting`]])… → [`thinking`] → [`answering`] → one end: `done` | `cut` | `stopped` | `failed`

| Kind | slot, local | why | detail |
|---|---|---|---|
| `started` | null | null | null |
| `classifying` | the classifier | null | null |
| `decided` | null | why the classifier gave no tier: `ambiguous`, `guard`, `fit`, `guard_stop`, `timed out`, `connection refused`, `HTTP <status>` or an error type; null when it did | `{"tier", "reason", "classifier_ms"}`, `classifier_ms` only when the classifier ran |
| `skip` | the model | `window`, `guard`, `fit` or `canary` | `{"need", "window"}` tokens for `window`; `{"last": true}` for `canary` (tried last); else null |
| `trying` | the model | null | `{"memory": "stripped"}` (stored memories stayed out), `{"memory": "dropped"}` (recalled memory left out to fit), or null |
| `failed` (attempt) | the model | `HTTP <status>`, `connection refused`, `timed out`, `guard_stop`, `broken tool call` or an error type | `{"will_retry", "ms", "pressure"}`: `ms` how long it ran, `pressure` the memory guard's reading for `guard_stop` |
| `waiting` | null | `connection refused` | `{"seconds"}`: every model refused the connection, so the router waits, then tries them once more |
| `thinking` | the model | null | null: its first reasoning chunk (streams only) |
| `answering` | the model | null | null: its first text or tool-call chunk (streams only) |
| `done` | the model | null | end detail |
| `cut` | the model | `no finish reason`, `guard_stop` or the failure | end detail, with `pressure` for `guard_stop`: the stream broke off after text reached Hermes, or ended without a finish reason |
| `stopped` | the model, or null | null | end detail: Hermes stopped the turn (the user pressed stop, or the client closed) |
| `failed` (end) | null | `UpstreamDown`, `RouterError` or the last failure | end detail: no model answered |

An end step's detail has `"end": true` and `duration_ms` (from the start of the request), and when known `usage`,
`ttft_ms` and `thinking_ms` of that request. An attempt's `failed` has `will_retry` instead. A `skip` with `guard` can
follow `trying` when fresh memory readings refuse the model right before the call.

## Where it goes

1. **Turn files.** `<state dir>/live/<prefix>-<key>.json`, next to `router-traces.jsonl` (`~/.local/state/polytropos`,
   `%LOCALAPPDATA%\polytropos` on Windows). `prefix` is the first 12 hex digits of the SHA-256 of `profile`, so a
   reader opens only its own profile's files; the folder is shared by all profiles. Written only with
   `save_traces: true`, replaced whole (a temp file, then `os.replace`), mode 0600. A turn is written at most every
   100 ms, except at `classifying`, `decided`, `trying`, `waiting`, `thinking`, `answering` and the end, which are
   written at once. A finished turn stays 10 minutes after its last step; a running one whose process died, 30
   minutes. The router removes older files at the end of a request, and keeps at most 200.
2. **Desktop session event** `plugin.polytropos.route`, payload the turn object, at every write. Only for requests
   with a session. The polytropos plugin hands its `ctx.emit_to_session` to the router (`bridge.set_emitter`); a
   failing emit is dropped and the process stops trying. Hermes delivers session events to Desktop viewers under
   `hermes serve` (the Desktop's backend); the gateway, `hermes chat` and the dashboard's chat drop them.
3. **Trace line**, at the end of each request, with `ended`, `ended_why`, `pressure`, `ttft_ms`, `thinking_ms`,
   `classifier_why`, and `t`/`ms`/`pressure` in `failed` and `t` in `skipped` entries (see `docs/reference.md`).

## GET /api/plugins/polytropos/live

```json
{"turns": [{"turn": "t-41", "phase": "answering", "running": true, "...": "..."}], "now": 1796170004.2}
```

The turns of the dashboard's profile that still count, running turns first, then newest `started` first, at most 50.
`now` is the server's epoch seconds, for ages without clock skew. No parameters.

Polling: every 1 s while the last answer held a turn with `running: true`, every 10 s otherwise, and only while the
page is visible (`document.visibilityState === "visible"`); poll at once when it becomes visible again.

## Desktop

```js
ctx.onEvent('plugin.polytropos.route', (event) => {
  // event: {type, session_id, payload, seq, replayed, profile, ...}; payload is the turn object
  if (event.session_id !== mySessionId) return
  // keep the newest per payload.turn: replace when payload.updated >= the one shown
})
```

Events can arrive replayed after a reconnect (`replayed: true`); the newest `updated` wins. A client that missed the
events, such as a page opened in mid-turn, gets the same objects from `GET /live`.

## Example

A turn on the `complex` route `ollama/qwen3:8b`, `freellmapi/auto`, `ollama/gpt-oss:120b-cloud`: the local model is
too small for the request, FreeLLMAPI is rate-limited, the next cloud model thinks and answers.

```json
{
  "turn": "t-41", "session": "20261202_101500_ab12", "platform": "desktop", "profile": "/home/me/.hermes",
  "started": 1796170000.0, "updated": 1796170006.0, "phase": "done", "running": false,
  "tier": "complex", "reason": "classifier", "slot": "ollama/gpt-oss:120b-cloud", "local": false,
  "steps": [
    {"t_ms": 0, "kind": "started", "slot": null, "local": null, "why": null, "detail": null},
    {"t_ms": 1, "kind": "classifying", "slot": "freellmapi/router-classifier", "local": false, "why": null, "detail": null},
    {"t_ms": 412, "kind": "decided", "slot": null, "local": null, "why": null,
     "detail": {"tier": "complex", "reason": "classifier", "classifier_ms": 411}},
    {"t_ms": 415, "kind": "skip", "slot": "ollama/qwen3:8b", "local": true, "why": "window",
     "detail": {"need": 19210, "window": 8192}},
    {"t_ms": 416, "kind": "trying", "slot": "freellmapi/auto", "local": false, "why": null,
     "detail": {"memory": "stripped"}},
    {"t_ms": 646, "kind": "failed", "slot": "freellmapi/auto", "local": false, "why": "HTTP 429",
     "detail": {"will_retry": true, "ms": 230}},
    {"t_ms": 647, "kind": "trying", "slot": "ollama/gpt-oss:120b-cloud", "local": false, "why": null,
     "detail": {"memory": "stripped"}},
    {"t_ms": 1503, "kind": "thinking", "slot": "ollama/gpt-oss:120b-cloud", "local": false, "why": null, "detail": null},
    {"t_ms": 3920, "kind": "answering", "slot": "ollama/gpt-oss:120b-cloud", "local": false, "why": null, "detail": null},
    {"t_ms": 6011, "kind": "done", "slot": "ollama/gpt-oss:120b-cloud", "local": false, "why": null,
     "detail": {"end": true, "duration_ms": 6011, "usage": {"in": 1520, "out": 342}, "ttft_ms": 3920,
                "thinking_ms": 2417}}
  ],
  "usage": {"in": 1520, "out": 342}, "duration_ms": 6011, "ttft_ms": 3920, "thinking_ms": 2417
}
```
