# Live UI: the dashboard's live routing views

Contract for the parts of the dashboard tab that show a turn while it runs and replay it once it is done: the
Overview's Now card, the routing log per turn, the route map, the header dot and the strips on Hermes's Chat and
Sessions pages. Owner: the p2-live-ui work package. They read the router's live turns ([live.md](live.md)) and its
trace lines; they add one server route.

| File | What it holds |
|---|---|
| `plugins/polytropos/live_ui.py` | `titles(home, ids)`, behind `GET /sessions/titles` |
| `plugins/polytropos/dashboard/plugin_api.py` | the route, in the block marked `p2-live-ui` at its end |
| `dashboard/src/22-route-map.js`, `.css` | the route model and `RouteMap`; shared with the Desktop as below |
| `dashboard/src/58-live-ui-feed.js`, `.css` | the one poller of `/live`, the chat titles, the chat link, times |
| `dashboard/src/51-view-log.js`, `.css` | the routing log, one row per turn |
| `dashboard/src/59-live-ui-now.js`, `.css` | the Overview's Now card (`POLY.overviewCards`, id `live-now`, order 15) |
| `dashboard/src/72-slot-header.js` | the status dot, with its ring while a turn runs |
| `dashboard/src/73-slot-live-ui-chat.js`, `.css` | the strip in the slot `chat:top` |
| `dashboard/src/74-slot-live-ui-sessions.js`, `.css` | the strip in the slot `sessions:top` |

## `GET /sessions/titles?ids=<id>,<id>`

The titles Hermes gave the chats that the live views name, so a row says "Fix the build" rather than
`20261202_101500_ab12`.

```json
{"titles": {"20261202_101500_ab12": "Fix the build"}}
```

- `ids`: 1 to 100 session ids, separated by commas, each 1 to 128 letters, digits, `_`, `.`, `:` or `-`; repeats count
  once. The rules are `live.session_ids`, as for `/sessions/models`. Anything else answers HTTP 400 with
  `{"error": "ids: ..."}`, which never repeats the value.
- It reads `<HERMES_HOME>/state.db` of the profile the dashboard runs for, the table `sessions` (`id`, `title`), opened
  read-only (`mode=ro`) with a timeout of 0.5 s and closed again within the request, so it never changes the store and
  never opens another profile's. Hermes keeps the store in WAL mode; SQLite reads it so while Hermes holds it open,
  and when the `-wal` and `-shm` files are gone it makes them again, as for any reader.
- `Cache-Control: no-store` (chat titles).
- A chat without a title, an id that is not in the store, a missing, locked or broken store, or a store of another
  shape: the id is left out. The answer is never an error for these, so the page shows the ids.
- A title has its runs of white space made one space and is cut to 120 characters, the last one `…`.

## The live feed (`58-live-ui-feed.js`)

`LiveUseFeed()` returns `{ data: { turns, now }, error, loading, missing, reload }`. Every component that calls it
shares one poller per page (module state `LiveFeed`): it asks `/live` every second while the last answer held a running
turn, else every 10 seconds; only while the page is visible (`document.hidden`), and at once when it becomes visible
again. A component that mounts while others show the feed gets their last answer; the first one on a page asks at
once, unless the last answer is less than a second old. The poller stops when the last such component unmounts. A 404 sets `missing`, and the page does not ask again: the server side is
older, and the restart banner says what to do. A failure keeps the last answer and sets `error`.

`now` in the answer is the server's clock; `LiveNowS()` is the browser's clock moved by the difference, so the
seconds of a running turn count from the server's `started`.

| Function | What it gives |
|---|---|
| `LiveIsRunning(t)`, `LiveRunningTurns(feed)` | whether a turn object runs; the running ones, newest first as the server sends them |
| `LiveTurnKey(x)` | `turn:<session>:<turn>` for a turn object or a trace line; `line:<keyOf(line)>` for a line without a turn id: from a router before 0.4.0, or of a turn the router named itself (`r<hex>` for a request of no known turn, `m<ms>` for a Hermes that names none; [live.md](live.md)), whose lines carry `turn: null` |
| `LiveUseTitles(ids)` | a function from session id to its title, `""` while unknown. It asks `/sessions/titles` for the ids no component asked yet, up to 100 at a time, and an id without a title again after a minute, since Hermes titles a chat after its first answer. After a 404 it asks nothing more. |
| `LiveChatHref(id)`, `LiveChatLink`, `LiveChatOf` | Hermes's address of a chat, `<base>/chat?resume=<id>`, keeping `profile` from the URL; the link (title, else "Untitled chat" in the muted style, as Ponytail names it, with the id in its tooltip; a plain click moves within the dashboard and does not reach a row around it); the link with the platform, or "no chat id" |
| `LiveClock(t)`, `LiveMoment(t)` | a time to the second in the page's language (`<html lang>`), with the date when it is not today; the full moment, for a `title` |
| `LiveBeat()` | the dot that beats next to the word "running" |

## The route model (`22-route-map.js`)

One model for a running and a finished turn, so the same component draws both.

- `LiveModelOfTurn(turn)` builds it from a turn object of `/live` (its `steps`, in order).
- `LiveModelOfLines(lines)` builds it from the trace lines of one turn, oldest first, one request per line. A line is
  written when its request ends, so its request started `duration_ms` before its `time`. Passed-over and failed
  models come in the order of their `t` when every entry has one, else as the line lists them, passed over first.

```text
{ turn, session, platform, started, running, tier, reason, usage, duration_ms, current,
  decision: { state: "running" | "done" | "waiting" | "none", tier, reason, classifier_ms, why, model, slot, t },
  requests: [{ index, at, end, stops: [{ id, kind, slot, local, why, detail, t, until, ms, lit, more, seconds, from }] }] }
```

Times (`t`, `until`, `at`) are ms from the start of the turn. A stop's `id` is `<request>.<n>` and stays while the turn
grows, so React keeps the stops it drew. `current` is the id of the stop that runs now (`"route"` before the first),
`null` for a finished turn.

| Stop `kind` | From the live steps | From a trace line |
|---|---|---|
| `model` | `trying` | `slot` |
| `skip` | `skip`; a `trying` of the same slot right before it becomes the skip | `skipped[]` |
| `fail` | `failed` without `detail.end`: the newest try of that slot, and a `via` after it | `failed[]` |
| `hop`, with `more` for the rest | `routed`: `hops[]`, then `hops_total` minus those | `hops`, `hops_total` |
| `via` | `routed`: `via`, what answered behind FreeLLMAPI's `auto` | `served_by` |
| `wait` | `waiting`, with `seconds` | none |
| `thinking`, `answering` | the steps | from `ttft_ms` and `thinking_ms` |

One rule makes a `via` for both (`LiveHops`): FreeLLMAPI's `X-Routed-Via` when it is set, differs from the model asked
and that model is not on this machine (a local server names none). It is `platform/model`, a model without its
provider (`mistral-small`), a fusion label (`fusion(a+b -> c)`, one name, never split at its `/`), or one of two words
for an answer no model gave: `cache` ("FreeLLMAPI's cache") and `idempotency` ("FreeLLMAPI's replay of an earlier
answer"), with `local` null and "no model asked" under it, so no words claim the cloud for them (`LiveViaWord`).

`end` is `{ kind: "done" | "cut" | "stopped" | "failed", slot, local, why, t, duration_ms, usage, pressure }`, from a step
with `detail.end`, or from the line's `ended` (else `done` with a `slot`, `failed` without), `ended_why` or `error`,
`tokens_est`, `retried` and `shaped`. Step kinds of a newer router are left out.

The model that answers a request is `lit`: its last `via`, else its `model` of the end's slot, once the request thinks
or answers, or ends `done` or `cut`. A request that failed, or that Hermes stopped before a word, lights nothing.

Words, all English: `LivePhaseWords(m)` ("Thinking on cerebras/qwen-3-235b in the cloud", "Answered by qwen3:8b locally",
"No model took it: UpstreamDown"), `LiveRouteLine(m)` (the newest request in one line, for a strip), `LiveReasonText(dec)`
and `LiveStopText`.

### `RouteMap({ model, now, mini, label })`

- `now`: epoch seconds on the server's clock, for the seconds of the stop that runs now.
- The full form is a `role="group"` named `label` (default "Route of this turn") with one list item per stop: an
  `aria-current="step"` on the stop that runs now, and a hidden word before each title ("Passed over: ", "Failed: ",
  "Answered: ", "Now: "), so nothing rests on colour or shape alone. A turn of several requests (a tool loop) shows one
  request at a time, the newest by default, with Earlier request and Later request buttons. At the first and the last
  request a button gets `aria-disabled="true"` and does nothing, but stays focusable, so the keyboard does not fall
  back to the page.
- `mini`: the line alone, `aria-hidden`, for a strip that says the words itself.
- The drawing is one SVG: a line from stop to stop, a curve down to each stop that bends away (`skip`, `fail`, `hop`),
  a mark per stop (a ring, a dashed ring for passed over, a diamond for a failure, a filled dot with a halo for the
  model that answers, a bar at the end). Paths have `pathLength="1"` and draw themselves with `poly-trace`; marks come in
  with `poly-pop-in`, words with `poly-node-in`; the stop that runs now pulses (`poly-pulse`) and the line into it is
  dashed and flows. Stops that are there at the first drawing come one by one (110 ms apart, 45 ms for a running
  turn), as a replay; later ones appear as they happen. The CSS's resting state is the drawn state and the animations
  use the fill mode `both`, so the reduced-motion block in `99-motion.css` shows the final state at once. No new
  keyframes.
- Stops have a fixed width (150 px, 22 px in the mini form), so the SVG's coordinates match the list; a long route
  scrolls sideways.
- Classes: `poly-live-map`, `-map-scroll`, `-canvas`, `-svg`, `-stops`, `-stop` (`-stop-<kind>`, `-branch`, `-lit`,
  `-current`), `-rail`, `-flow`, `-spur` (`-spur-<kind>`), `-mark` (`-mark-<kind>`, `-mark-end-<end>`, `-mark-lit`),
  `-halo`, `-now`, `-local`, `-cloud`, `-mini`, `-reqs`, `-req`.

### Sharing with the Desktop

`22-route-map.js` uses only `h`, `useState`, `useRef` and, from `12-format.js`, `seconds`, `tokens`, `plural`,
`modelOf`, `upstreamOf` and `skipText`. It declares no registry and calls no API, so the Desktop can share it through
`SHARED` in `scripts/build_desktop.py` ([desktop.md](desktop.md), "Sharing a file with the web dashboard"): list
`12-format.js` and `22-route-map.js`, after taking `ago`, `modelOf`, `upstreamOf` and `pct` out of the Desktop's
`30-words.js`. The Desktop then needs the rules of `22-route-map.css`, the keyframes `poly-trace`, `poly-pop-in`,
`poly-node-in` and `poly-pulse`, the tokens it uses (`--poly-strong`, `--poly-card`, `--poly-muted`, `--poly-bad`,
`--poly-bad-text`, `--poly-warn`, `--poly-local`, `--poly-cloud`, `--poly-ok-text`, `--poly-line`, `--poly-text`,
`--poly-radius`, `--poly-ease`), `.poly-sr` and a reduced-motion rule. Its model comes from a turn object as the
Desktop receives it, with `LiveModelOfTurn`.

## The views and slots

- **Now card.** The running turns, newest first, each with its phase, its seconds, its chat and its route map. A
  `role="status"` element says a new phase, not every second. When nothing runs: the last turn of `/live` in one line,
  with "Show its route". When the router saves no traces: how to turn them on. Loading, failing (with Try again) and
  empty states of its own; nothing on a server without `/live`.
- **Routing log.** In the filter All, one row per turn: the trace lines grouped by `LiveTurnKey`, newest turn first.
  The other filters (Local, Cloud, Fell back, Errors) get only the lines that match, so they list one row per line
  (`line:<keyOf(line)>`), with that request's own time, tokens and duration. In All, the turns of `/live` that run are
  on top and fill in live; a finished one stays a row for 60 s until its lines are in, and the log reads `/traces` at
  once when a turn stops running. A turn the router named itself (`r…`, `m…`) never shares a key with its line: it
  leaves as soon as a line without a turn id, of the same session (or none), written within 2 s of its `updated`, is
  in. Paging (Show older requests) still counts trace lines, `skip=<lines shown>`. Columns: Time, Chat, Where, Route,
  Answered by, Tried, Tokens in / out, Took (with the number of requests). Enter or a click opens the turn's route map
  in a row under it; a key on the chat link is the link's.
- **Search** (`LiveLogText`). A `type="search"` box in the log's header narrows the rows loaded, on the client, to those
  whose text holds every word typed, in any case: the chat's title, session id and platform, the route, and every
  model, reason and error of the row's requests (each stop's `slot` and `why`, in its words too, and the end's). A
  hidden `role="status"` says how many match; with no match, "No turns match this search."; while the server has older
  lines, a line says the search looks only in those loaded.
- **Header dot.** While a turn runs, the pill gets `poly-live-header-running`, a ring that beats around the dot, and its
  name adds "; a turn runs: <phase>" or "; N turns run, the newest: <phase>".
- **`chat:top`.** The newest running turn of the chat, else its newest turn: the mini route map and the phase, or "Last
  route: " and the route line; the seconds or how long ago; the chat; a link to the routing log. Hermes gives a plugin
  in this slot no props. A resumed chat has `?resume=<session id>` in the address (Hermes keeps it there and changes it
  in place), read at every render: then only turns and lines of that session count. A new chat has none: then any
  turn or line with a session counts, and one without (a request of no chat) does not. With no such turn in `/live`
  it reads the trace lines (`/traces?limit=50&kind=all`, every 60 s) and takes the newest that counts. The `title`
  says whose turn it is: "this chat" for a resumed one, which a text for screen readers repeats (with: reload the page
  when Hermes goes on under a new session, as after it compressed the chat, since the address keeps the old id until
  then), else "this profile", since with several chats it can be another one. A new chat's strip names its chat
  "newest chat" and shows the note "With several chats this can be another one." to everyone, so the caveat needs no
  hover. Nothing while it loads, without `/live` or without
  a turn that counts; a line with Try again when `/live` fails.
- **`sessions:top`.** Today's turns from `/summary?days=7` (its requests when today's lines name no turn), the share a
  model on this machine answered, the failures and a link to the tab, because Hermes's own Sessions page names only
  the model `auto`. No list of models: `/summary`'s `served_by` holds only what FreeLLMAPI named, so it would leave out
  every local model. Nothing while it loads or without `/summary`; a line with Try again when it fails.

## Tests

`tests/test_p2_live_ui_titles.py` covers `titles` and the route: the asked ids only, white space, the cut, a missing,
broken or other store, a store in WAL mode with and without its writer, a read that leaves the store's bytes alone,
and the 400 answers. `tests/smoke/live-ui.js`
renders the Now card, the log (its search, its filters per request, turns the router named itself), the route map
(live and replayed, a request at a time with focusable end buttons, FreeLLMAPI's hops, its cache, replays, fusion
labels and models without a provider, thinking and answering, a stopped turn), the header dot and both strips (a new
and a resumed chat), with their loading, failing, empty and missing states, every view while turns run, with and
without the SDK's components, and checks that one poller serves the page and the titles come in one ask.
