# The Ponytail view and band (p2-ponytail)

The contract of the dashboard's Ponytail view, its routes, the `ponytail.set_level` action, the ledger hook and the
Desktop band. Audit findings 14, 26, 44, 45, 49, 50, 53, 54, 55, 56, 59, 118 and 132. The user's side is in
[reference.md, The Ponytail view](../reference.md#the-ponytail-view).

## Files

| File | What |
|---|---|
| `plugins/polytropos/ponytail_board.py` | The board from Hermes's session store, the Claude Code lane, the projects, the platforms, the last review and audit, the band |
| `plugins/polytropos/ponytail_ledger.py` | The `post_tool_call` hook and its ledger: tests after the last change, reuse % |
| `plugins/polytropos/ponytail_card.py` | The card: install against the pin, the level and where it comes from, the injected size, commands, benchmark, `ponytail_local`, the doctor's findings |
| `plugins/polytropos/ponytail_debt.py` | The shortcut-debt scan per project, its trend and the marker word |
| `plugins/polytropos/actions_ponytail.py` | The action `ponytail.set_level` |
| `plugins/polytropos/dashboard/src/58-view-ponytail*.js`, `58-view-ponytail.css` | The view: the board, the card, the projects, and the view's registration with its help terms |
| `plugins/polytropos/desktop/src/75-ponytail-band.js` | The Desktop band in `composer.top` |
| `tests/test_p2_ponytail_*.py`, `tests/smoke/ponytail.js` | The tests; the smoke renders the view with and without the SDK's components and in every state |

Marked blocks in shared files: the hook in `__init__.py` and `plugin.yaml` (`provides_hooks: post_tool_call`),
`ROUTER_KEYS += ("ponytail_local",)` in `settings.py`, and the routes at the end of `dashboard/plugin_api.py`. Edits
the brief needed, marked `[50]` or `[44]`: `doctor.py` (every ponytail finding has a fix, the info line reads the
level as the card does), `filechanges.py` (a JSON file keeps its byte-order mark, as Windows PowerShell writes
ponytail's `config.json`). `tests/test_cli.py` expects the new hook.

## Sources

- **Hermes's session store**, `<profile>/state.db`, opened for each request with `file:...?mode=ro`, as Hermes's own
  dashboard routers open it; a missing file is "no store yet" (`found: false`), an SQLite error a `problem`, never a
  500. Tables: `sessions` (whatever columns this Hermes has, missing ones read as empty), `messages` (role, timestamp,
  `api_content`) and `session_model_usage` when it exists.
- **The ledger**, `<profile>/plugin-data/polytropos/ponytail-ledger.jsonl`, moved to `.1` past 1 MB, so at most about
  2 MB. A line is `{"t", "s", "k": "test", "ok", "passed", "failed"}` or `{"t", "s", "k": "edit", "new", "used"}`;
  `new` and `used` are 12-hex blake2s digests of function names. No command output, no file content, no path.
- **ponytail's band files** in Claude Code, `$XDG_CONFIG_HOME/ponytail/band/*.csv` or `~/.config/ponytail/band/*.csv`,
  also on Windows, where ponytail's hooks write them. Read only, at most 200 files and 2,000 rows.
- **ponytail's `config.json`**, the path the doctor names (`$XDG_CONFIG_HOME/ponytail/`, `%APPDATA%\ponytail\` on
  Windows, `~/.config/ponytail/`), read with a byte-order mark allowed, as ponytail reads it.
- **`PONYTAIL_DEFAULT_MODE`** in the profile's `.env` (which Hermes loads for the gateway) or in the environment of the
  dashboard's process. A valid value wins; an invalid one counts for nothing, as in ponytail.
- **The daily tally**'s `ponytail_stripped` ([tally.md](tally.md)) for the turns left without ponytail's rules today.
  The router counts them only with `save_traces` on, so with it off the count is `null` and the card says unknown.
- **The scan's own files**: `ponytail.json` (the marker word) and `ponytail-debt.json` (a count per project per day,
  90 days) in `<profile>/plugin-data/polytropos/`.

## Definitions

- **Chat**: a session with the sessions that carry it on: a child of a session that ended with a compression, and
  sessions of source `subagent` or `tool`. A branch is a chat of its own. A chat counts on
  the day its first session started; tokens and cost on the day each session started. Days are local dates.
- **Busy time**: per turn, from a user message to the last assistant or tool message before the next user message, at
  most two hours, on the day of the user message. Subagent sessions add their tokens, not their time.
- **Level**: the last `PONYTAIL MODE ACTIVE — level: <level>` or `PONYTAIL MODE OFF` in a user message's
  `api_content` of the chat; `none` when there is none. The search is `instr()` on the column cast to BLOB, because
  `LIKE` stops at a NUL in some rows.
- **Cost**: `free` ($0) when the usage row's billing base URL is FreeLLMAPI's, a local upstream's, or Ollama's port,
  or its provider is `ollama`; the router itself (`polytropos-router`) is free only when every upstream is local or
  FreeLLMAPI. Then Hermes's `cost_status`: `included` ($0), `actual`, `estimated` (shown as about), else `unknown`:
  no price, never an invented one. `cost_kind` of a chat says which of these it holds.
- **Tests**: per chat, the last test run after the last code change: `none`, `pass`, `fail`, or `stale` when a change
  came after it. Test commands and counts by ponytail's band rules (`metrics.ts`, ported in `TEST_CMD`, `PASSED`,
  `FAILED`).
- **Reuse**: of the distinct function names a chat's changes defined (`created`) or called that the project already
  had (`reused`), `reused / (reused + created)`, `null` below three names. Known names come from one `git grep` per
  project and chat, on a worker thread; the hook itself never waits for git.

## Routes

Under `/api/plugins/polytropos/`, in the marked block at the end of `plugin_api.py`. Errors are `{"detail": "..."}`
with 400 for a bad input and 500 with the part that failed and the exception's class name, never a traceback.

| Route | Answer |
|---|---|
| `GET /ponytail/board?days=7\|30\|90\|365` | `{days, today, since, period_since, found, problem, projects, daily, sessions, more, facts, levels, cost, claude_code}`. `daily` has a row per day and project with `chats, busy_s, turns, tokens_in, tokens_out, cost, unpriced`, from `since`: twice the period (for the change against the days before) or the 84 days of the honeycomb, whichever is longer; `unpriced` counts the sessions that used a model without a price. `sessions` the newest 100 chats with `level`, `tests`, `reuse`, `cost_kind`. `claude_code` is `null` without band files. Kept 30 s; `Cache-Control: no-store` (chat titles). |
| `GET /ponytail/card` | `{install, level, levels, commands, benchmark, local, platforms, findings}`. `level` and `local` are read for each request, the rest kept 10 s. `findings` are the doctor's ponytail results with their fix as an action or a command, as `/attention` gives them. |
| `GET /ponytail/projects?fresh=1` | `{marker, default_marker, pattern, projects, keep_days, problem}`; per project `{root, label, chats, debt, trend, review, audit}`. A scan is kept 5 minutes; `fresh=1` scans again. |
| `PUT /ponytail/marker` | Body `{"marker": "<word>"}` or `{"marker": null}` for ponytail's own (`shortcut`, with the older `ponytail`). A word is 1 to 32 letters, digits, `_` or `-`, starting with a letter. |
| `GET /ponytail/band?session=<id>` | `{installed, session, level, default, tokens_today: {in, out}, tests, reuse, reused, created, found, problem}`. `session` is a session id (`[A-Za-z0-9_.:-]{1,128}`); the answer names its chat. Tokens are the profile's, today. |

## The action

`ponytail.set_level`, args `{"level": "off" | "lite" | "full" | "ultra"}`, not slow, no confirmation. It writes
`defaultMode` into ponytail's `config.json` with `filechanges.change(..., key="defaultMode")`, under the lock on
`state.json`, so the other keys stay and `uninstall` puts the old value back (or removes a file it created). It is not
available while ponytail is not installed in the profile, or while `PONYTAIL_DEFAULT_MODE` is set (the answer names
where). P2-onboarding calls it by this id. ponytail reads the file for each new turn, so no restart is needed; a
Hermes process where someone typed `/ponytail <level>` keeps that level for all its chats until it restarts (ponytail
keeps it in a global of the process). The file is per OS user:
the change reaches Claude Code, Codex and every Hermes profile, and the card says so.

The view posts `/actions/ponytail.set_level` only when `GET /actions` lists it as available. Without the entry the
level buttons only pick the level for a command to copy, `/ponytail <level>`, with the `defaultMode` key to set by hand.

## The hook

`post_tool_call` (`ponytail_ledger.on_post_tool_call`), registered in `__init__.py`. It never raises.

- `terminal` with a command that `TEST_CMD` matches and an integer `exit_code`: a test line with the pass and fail
  counts from the last 64 KB of the output. A background run without an exit code is not counted.
- `write_file` and `patch` (replace mode and V4A patches) of a code file that succeeded: on the worker thread, per git
  project, the names the change defined and the known names its added lines call. A file outside a git project is not
  counted; test, generated and vendored files count as a change without names, as in ponytail.

## The dashboard view

View id `ponytail`, order 58, label "Ponytail". Three parts, each in its own error boundary: the board (a period, a
project filter, four numbers with their line per day, a chart per day with a choice of measure, the chats, the
honeycomb of the last 12 weeks with active days and the streak, the level per chat, and the Claude Code lane when its
files exist), the card, and the shortcut-debt ledger with the last review and audit per project. Polls: the board every
minute, the card every 30 s, the projects every 2 minutes. `ponytail_local` saves through `PUT /settings/router`.

## The Desktop band

`POLY.composer` entry `ponytail-band` in `composer.top`. It reads its session with `SDK.useComposerSession()` (each
composer, a tile's too, answers for its own chat), else the focused session, else none, and asks
`/ponytail/band?session=<storedSessionId>` when shown and every 30 s while shown and the window is visible; nothing at
register. The level buttons, Review and Audit send `/ponytail <level>`, `/ponytail-review` and `/ponytail-audit` with
`SDK.host.composer.submit(<the composer's session or "new">, text)`; when no composer on screen takes it, a
notification says what to type. It shows nothing while ponytail is not installed, before the first answer, and on a
404 or with no backend, which the status bar item reports.

## Decisions

- No price is invented: an unpriced turn counts as unpriced, and a cost mixed of priced and unpriced turns says so.
- Tokens and cost count on the day a session started, not per message: Hermes keeps them per session.
- The benchmark is ponytail's published one (Claude Code + Opus 5.5) and is labelled so; there is no per-repo saving.
- `ponytail_local: strip` stays the default (the owner's choice); the card shows the setting and today's count.
- Projects are the git roots of the working directories of this profile's chats over 90 days (the eight with the most
  chats), so a project counts only after a chat worked in it.
