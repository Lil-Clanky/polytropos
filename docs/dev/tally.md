# The daily tally: what the router did, per day

Contract between the router (writer) and every reader: the dashboard, and the achievements and savings that are
computed from it. Owner: the router work package. Code: `plugins/polytropos_router/tally.py` (writer),
`plugins/polytropos/tally.py` (reader), `shared/polytropos_shared/tallyfile.py` (file name, day shape, adding up).

The traces rotate within days (two files of at most 5 MB). The tally keeps a small sum per local day for 400 days, so
lasting numbers outlive them. It holds no message text, no keys and no URLs, like the traces.

## The file

`<state dir>/tally/<prefix>.json`, next to `router-traces.jsonl`: the state dir is `$XDG_STATE_HOME/polytropos`, else
`~/.local/state/polytropos`, and `%LOCALAPPDATA%\polytropos` on Windows. `prefix` is the first 12 hex digits of the
SHA-256 of the profile (the profile's Hermes home as a string, as the traces' `profile`), as for the live turn files,
so every profile has its own file in a shared folder. Beside it:

- `<prefix>.lock`: the lock file (below). It stays.
- `<prefix>.json.broken-<epoch seconds>`: a file the router could not count on, moved aside (below).

`hermes polytropos purge` deletes the profile's file and its `.broken-*` copies, and leaves the lock file. The router
then starts a new tally with the next request. A write that read the file before purge deleted it puts its days back;
a second purge deletes them.

The router writes the file only with `save_traces: true`, the default: it counts each trace line right after writing
it. With traces off, the user wants no record of requests on disk, so nothing is counted. The file is compact JSON,
replaced whole (a temp file, on disk through `fsync` before `os.replace`, so that a crash leaves the old file or the new
one whole), mode 0600, about 1 KB per day with requests.

## Schema, version 1

```json
{"v": 1, "profile": "/home/me/.hermes", "streak": 3, "days": {"2026-12-02": {
  "requests": 14, "local": 9, "cloud": 4, "failed": 1, "cut": 0, "stopped": 1,
  "tokens": {"local": {"in": 18230, "out": 2210, "est_in": 0, "unknown": 0},
             "cloud": {"in": 9120, "out": 1404, "est_in": 3100, "unknown": 1}},
  "served_by": {"ollama/qwen3:8b": 9, "groq/llama-3.3-70b": 3, "freellmapi/auto": 1},
  "providers": {"ollama": 9, "groq": 3, "freellmapi": 1},
  "models": {"auto": 12, "local": 2},
  "classifier": {"calls": 5, "skipped": 0, "failed": 1},
  "memory": {"stripped": 4, "dropped": 1}, "ponytail_stripped": 9, "free_tokens": 10524, "rescued": 1,
  "local_chats": {"3f1c0e1b2a9d8c7e": 7, "9a0b1c2d3e4f5a6b": 2}, "local_streak": 6,
  "first": "2026-12-02T08:14:03+01:00", "last": "2026-12-02T17:52:40+01:00"}}}
```

| Field | Type | Meaning |
|---|---|---|
| `v` | int | 1. A reader treats any other value as no tally: a change of meaning gets a new number, a new field does not |
| `profile` | string | the profile's Hermes home. A reader treats a file of another profile as no tally |
| `streak` | int | the run of requests, up to now, that a model on this machine answered. A request that a cloud model answered sets it to 0; a request that no model took leaves it as it is |
| `days` | object | local date (`YYYY-MM-DD`) to day, only for days with requests: at most today and the 399 days before it |

A request belongs to the local date, in the machine's time zone, of the moment it ended (the `time` of its trace
line). Every request of the router counts once, a request of a tool loop too; the classifier's own call is no request.

| Day field | Type | Each request of the day adds |
|---|---|---|
| `requests` | int | 1 |
| `local` | int | 1 when a model on this machine answered it: its trace line has a `slot` and `local: true` |
| `cloud` | int | 1 when a cloud model answered it, Ollama's `-cloud` models included: a `slot`, and `local` not true |
| `failed` | int | 1 when no model took it (`ended: failed`) |
| `cut` | int | 1 when its stream broke off after text reached Hermes, or ended without a finish reason (`ended: cut`). Also in `local` or `cloud` |
| `stopped` | int | 1 when Hermes stopped it (`ended: stopped`): the user pressed stop, or the client closed. Also in `local` or `cloud` when a model had taken it |
| `tokens.local`, `tokens.cloud` | object | for a request a model answered, under where that model ran: the upstream's own counts to `in` and `out` when it sent them (`usage`); else 1 to `unknown`, and the router's estimate of the input tokens to `est_in` (`tokens_est`: the request as sent, in characters divided by 3). A request that no model took adds nothing |
| `served_by` | object | 1 to the model that answered it: FreeLLMAPI's `served_by` (`platform/model`, the model behind `auto`, from `X-Routed-Via`) when the trace line has one, else the router's `slot` (`upstream/model`) |
| `providers` | object | 1 to the part of that `served_by` key before its first `/`: FreeLLMAPI's platform (`groq`), or the router's upstream (`ollama`; `freellmapi` when FreeLLMAPI named no model) |
| `models` | object | 1 to the model Hermes asked for: `auto`, `local`, `cloud` or a route name. A request that no model took counts too |
| `classifier.calls` | int | 1 when the classifier was called for its decision: its trace line has `classifier_ms`, and `classifier_why` is not `guard` or `fit` (a local classifier that those checks left out, so no call went out). A decision holds for the turn, so the later requests of a turn add nothing |
| `classifier.failed` | int | 1 when such a call gave no tier (`reason: classifier_error`), so the default route took the turn |
| `classifier.skipped` | int | 1 when the router did not ask the classifier, because every route starts with the same model and none has a model on this machine (`classifier_why: routes identical`) |
| `memory.stripped` | int | 1 when stored memories stayed out of its request to a cloud model (`memory_to_cloud: strip`) |
| `memory.dropped` | int | 1 when recalled memory was left out of its request so that it fit a local model's window |
| `ponytail_stripped` | int | 1 when ponytail's rules were left out of its request to a local model (`ponytail_local: strip`) |
| `free_tokens` | int | `usage.in + usage.out` when FreeLLMAPI answered it (a `slot` that starts with `freellmapi/`, `local` not true) and sent both counts, a cut answer too. For Free Lunch |
| `rescued` | int | 1 when another model answered after one failed and the answer was not `cut`: the router went on (`fell_back_from` is not empty and does not hold the answering `slot`), or FreeLLMAPI did (a `hops` entry names a `model` other than `served_by`). `tallyfile.rescued`, which the achievements' trace scan uses too. For Fallback Survivor |
| `local_chats` | object | 1 to `tallyfile.chat_key(session)`, the first 16 hex digits of the SHA-256 of the chat's session id, when a model on this machine answered it and its line names a session. Never the id itself. For Open Weights Pilgrim, which counts each chat once across days |
| `local_streak` | int | the highest `streak` that a request of the day reached. A run that began on an earlier day counts in full |
| `first`, `last` | string or null | the moment the day's first and last request ended, ISO 8601 local time with its offset, to the second |

What always holds, for readers that check:

- `local + cloud <= requests`. The rest is `failed`, plus requests that Hermes stopped before a model took them.
- The values of `served_by` add up to `local + cloud`, and so do those of `providers`.
- The values of `models` add up to `requests`.
- `tokens.local.unknown <= local` and `tokens.cloud.unknown <= cloud`.
- `classifier.failed <= classifier.calls`.

A reader must take a missing key in a day as 0 (`first` and `last` as null), a count that is not a whole number of at
least 0 as 0, and a day that is not an object as no day; and must ignore keys it does not know. `tallyfile.merge` onto
`tallyfile.new_day()` does all of that.

## Writing

At the end of each request the router appends its trace line, then counts that line in memory: no request waits for
the disk. A thread of the router's process writes the counts about 2 s after a request, in one write for a burst such
as the requests of a tool loop. Under an exclusive lock on `<prefix>.lock` that holds across processes (`fcntl.flock`
on Linux and macOS, `msvcrt.locking` on Windows), it reads the file, or its own copy when the file has not changed since
this process wrote it, adds the counts, drops the days before the last 400 (today and the 399 days before it), and
replaces the file, through `fsync` as above. One process writes from one thread at a time.

A write waits at most 50 ms for the lock. When another process holds it longer, the counts keep waiting in memory and
the thread tries again 2 s later. When the process exits, the counts that still wait go out (it then waits up to 2 s).
A process that is killed loses the counts that still wait: those of at most its last few seconds.

A file the router cannot count on (not JSON, `v` not 1, another profile, `days` not an object) is moved aside to
`<prefix>.json.broken-<epoch seconds>` and counting starts over. The router never counts on top of it.

A reader opens the file, reads it and closes it at once, and never writes it: on Windows an open file holds up the
replace for a moment (the writer retries).

## GET /api/plugins/polytropos/tally?days=N

```json
{"days": [{"day": "2026-12-01", "requests": 12, "...": "..."}, {"day": "2026-12-02", "requests": 14, "...": "..."}],
 "totals": {"requests": 26, "...": "..."}, "profile": "/home/me/.hermes", "streak": 3,
 "since": "2026-11-03", "until": "2026-12-02"}
```

- `days` (query): 1 to 400, default 30: the last N local days up to today, on the dashboard's clock. Anything else
  answers 422.
- `days` (answer): the days in that window that have requests, oldest first. Each has its date as `day` and every field
  of the schema, with zeros where the file has none.
- `totals`: those days added up: counts add, `local_streak` is the highest, `first` the earliest and `last` the
  latest.
- `profile`: the dashboard's profile, the only one it reads. `streak`: the run up to now, also when today has no
  requests.
- `since`, `until`: the first and the last date of the window, both included.
- No tally yet, traces off, or a file of another profile: `days` is empty and `totals` holds zeros.

The numbers change with every request; ask when the page opens, and at most once a minute after that. In Python,
`plugins/polytropos/tally.py`'s `tally(profile, days)` gives the same object.
