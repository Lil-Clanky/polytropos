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
| `tests/test_p2_ponytail_*.py`, `tests/smoke/ponytail.js` | The tests; the smoke renders the view with and without the SDK's components and in every state, and drives the on and off switch, the tables, the ledger's prompts and chat link, and the share card |

Marked blocks in shared files: the hook in `__init__.py` and `plugin.yaml` (`provides_hooks: post_tool_call`),
`ROUTER_KEYS += ("ponytail_local",)` in `settings.py`, the routes at the end of `dashboard/plugin_api.py`, and
ponytail's license in `THIRD_PARTY_NOTICES` between `[p2-ponytail]` and `[end p2-ponytail]`. Edits the brief needed,
marked `[50]` or `[44]`: `doctor.py` (every ponytail finding has a fix; `ponytail_mode` hands the level to
`ponytail_card.level`, so the doctor's info line and `parts.py` read it as the card does), `filechanges.py` (a JSON
file keeps its byte-order mark, as Windows PowerShell writes ponytail's `config.json`; each of its four hunks has a
`# p2-ponytail [44]` line). `tests/test_cli.py` expects the new hook.

## Sources

- **Hermes's session store**, `<profile>/state.db`, opened for each request with `file:...?mode=ro`, as Hermes's own
  dashboard routers open it; a missing file is "no store yet" (`found: false`), an SQLite error a `problem`, never a
  500. Tables: `sessions` (whatever columns this Hermes has, missing ones read as empty), `messages` (role, timestamp,
  `api_content`, and `active` and `compacted` where this Hermes has them) and `session_model_usage` when it exists.
- **Hermes's projects**, `<profile>/projects.db` (`hermes_cli/projects_db.py`), opened read-only for each request:
  the folders of the projects that are not archived, with the project's name, as Hermes Desktop's sidebar and its
  chat's workspace picker list them. A missing or broken file adds no project.
- **The profile's `config.yaml`**: `plugins.enabled` and `plugins.disabled`, for whether Hermes loads ponytail.
- **The ledger**, `<profile>/plugin-data/polytropos/ponytail-ledger.jsonl`, moved to `.1` past 1 MB, so at most about
  2 MB. A line is `{"t", "s", "k": "test", "ok", "passed", "failed"}` or `{"t", "s", "k": "edit", "new", "used"}`,
  with `"open"` on an edit line once the chat removed a definition in a project; `new` and `used` are 12-hex blake2s
  digests of function names. No command output, no file content, no path, no name in clear.
- **ponytail's band files** in Claude Code, `$XDG_CONFIG_HOME/ponytail/band/*.csv` or `~/.config/ponytail/band/*.csv`,
  also on Windows, where ponytail's hooks write them. Read only, at most 200 files and 2,000 rows, `callers_open`
  included. A file the `csv` module cannot parse (a field over its limit) adds no row and counts as skipped.
- **ponytail's `config.json`**, the path the doctor names (`$XDG_CONFIG_HOME/ponytail/`, `%APPDATA%\ponytail\` on
  Windows, `~/.config/ponytail/`), read with a byte-order mark allowed, as ponytail reads it.
- **`PONYTAIL_DEFAULT_MODE`** in the profile's `.env` (which Hermes loads for the gateway) or in the environment of the
  dashboard's process, for the profile that process started in only: one dashboard serves every profile, and its
  environment is the launch profile's. A valid value wins; an invalid one counts for nothing, as in ponytail.
- **The daily tally**'s `ponytail_stripped` ([tally.md](tally.md)) for the requests left without ponytail's rules today.
  The router counts them only with `save_traces` on, so with it off the count is `null` and the card says unknown.
- **The scan's own files**: `ponytail.json` (the marker word) and `ponytail-debt.json` (a count per project per day,
  90 days) in `<profile>/plugin-data/polytropos/`.

## Definitions

- **Chat**: a session with the sessions that carry it on: a child of a session that ended with a compression, and
  sessions of source `subagent` or `tool`. A branch is a chat of its own. A chat counts on
  the day its first session started; tokens and cost on the day each session started. Days are local dates.
- **Messages that count**: those Hermes counts, `active = 1 OR compacted = 1` where the columns exist. A rewind, an
  edit or a regenerate archives the messages it replaces (`active` 0): they make no turn, no level and no verdict. A
  compression keeps the ones it summed up (`compacted` 1).
- **Busy time**: per turn, from a user message to the last assistant or tool message before the next user message, at
  most two hours, on the day of the user message. Subagent sessions add their tokens, not their time.
- **Level**: the last `PONYTAIL MODE ACTIVE — level: <level>` or `PONYTAIL MODE OFF` in a user message's
  `api_content` of the chat; `none` when there is none. The search is `instr()` on the column cast to BLOB, because
  `LIKE` stops at a NUL in some rows.
- **Cost**: `free` ($0) when the usage row's billing base URL is FreeLLMAPI's, a local upstream's, or Ollama's port,
  or its provider is `ollama`; the router itself (`polytropos-router`) is free only when every upstream is local or
  FreeLLMAPI. Then Hermes's `cost_status`: `included` ($0), `actual`, `estimated` (shown as about), else `unknown`:
  no price, never an invented one. `cost_kind` of a chat says which of these it holds; a day's `estimated` counts its
  sessions priced by an estimate, and a total with one in it is shown as about.
- **Tests**: per chat, the last test run after the last code change: `none`, `pass`, `fail`, or `stale` when a change
  came after it. Test commands and counts by ponytail's band rules (`metrics.ts`, ported in `TEST_CMD`, `PASSED`,
  `FAILED`).
- **Reuse**: of the distinct function names a chat's changes defined (`created`) or called that the project already
  had (`reused`), `reused / (reused + created)`, `null` below three names. Known names come from one `git grep` per
  project and chat, on a worker thread; the hook itself never waits for git.
- **Callers open**: ponytail's `callersOpen` (`register.tsx`), ported. Of the names a chat's changes removed from a
  file (defined before, not after), those that nothing defines again but some line still calls (`name(`), counted per
  line with a call. One `git grep --untracked -nIw` per name, at most 20 per chat and project, on the worker thread
  after each change of the chat, so fixing the last caller brings it to 0. Like ponytail, a same-named call in another
  module counts too. The removed names stay in memory only (the last 32 chats and projects); the count is in the
  ledger, and a restart of Hermes forgets the names, not the count.
- **Turned on**: Hermes loads a user plugin only when `plugins.enabled` lists it and `plugins.disabled` does not.

## Routes

Under `/api/plugins/polytropos/`, in the marked block at the end of `plugin_api.py`. Errors are `{"detail": "..."}`
with 400 for a bad input and 500 with the part that failed and the exception's class name, never a traceback.

| Route | Answer |
|---|---|
| `GET /ponytail/board?days=7\|30\|90\|365` | `{days, today, since, period_since, found, problem, projects, daily, sessions, more, facts, levels, cost, claude_code}`. `daily` has a row per day and project with `chats, busy_s, turns, tokens_in, tokens_out, cost, unpriced, estimated`, from `since`: twice the period (for the change against the days before) or the 84 days of the honeycomb, whichever is longer; `unpriced` counts the sessions that used a model without a price, `estimated` those priced by Hermes's estimate. `sessions` the newest 100 chats with `level`, `tests`, `reuse`, `open` (callers open, `null` before a count), `cost_kind`. `claude_code` is `null` without band files, else `{folder, files, skipped, rows}` with `open` per row. Kept 3 minutes, as the view polls it every minute; `Cache-Control: no-store` (chat titles). |
| `GET /ponytail/card` | `{install, level, levels, commands, benchmark, local, platforms, findings}`. `install`, `level` and `local` are read for each request, the rest kept 90 s, as the view polls it every 30 s. `install` is `{installed, version, commit, how, enabled, switch, command, pin, at_pin}`: `enabled` whether Hermes loads ponytail here; `switch` true when this profile is the dashboard process's own (`hermes_constants.get_process_hermes_home()`, else the process's `HERMES_HOME`), the one Hermes's plugin switch writes; `command` `hermes -p <profile> plugins enable\|disable ponytail`. All three are `null` while ponytail is not installed. `findings` are the doctor's ponytail results with their fix as an action or a command, as `/attention` gives them. |
| `GET /ponytail/projects?fresh=1` | `{marker, default_marker, pattern, projects, keep_days, problem}`; per project `{root, label, chats, hermes, debt, trend, review, audit}`, where `hermes` says it is a project in Hermes and `label` is then its name. A scan is kept 5 minutes, and so are the projects' roots and their last review and audit, read from a year of messages; `fresh=1` reads and scans again. |
| `PUT /ponytail/marker` | Body `{"marker": "<word>"}` or `{"marker": null}` for ponytail's own (`shortcut`, with the older `ponytail`). A word is 1 to 32 letters, digits, `_` or `-`, starting with a letter. |
| `GET /ponytail/band?session=<id>` | `{installed, enabled, session, level, default, tokens_today: {in, out}, tests, reuse, reused, created, open, found, problem}`. `session` is a session id (`[A-Za-z0-9_.:-]{1,128}`); the answer names its chat. `enabled` is `null` while ponytail is not installed. `tokens_today` are those of the profile's sessions active today (started or last active since local midnight), each session whole, since Hermes keeps tokens per session. |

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
  counts from the last 64 KB of the output. A background run without an exit code is not counted, and neither is a
  command that did not run: a hook call with status `blocked`, or an answer with a `status` other than `ok`
  (`blocked`, `pending_approval`, `disabled`, `error`, `degraded`, `yielded_to_background`) or `approval_pending`.
  Those answers carry exit code -1, which would read as a failed run.
- `write_file` and `patch` (replace mode and V4A patches) of a code file that succeeded: on the worker thread, per git
  project, the names the change defined, the known names its added lines call, and the names it removed; once the
  chat removed any, the line carries `open`, the callers open over every project the chat removed names in. A file
  outside a git project is not counted; test, generated and vendored files count as a change without names, as in
  ponytail.

## The dashboard view

View id `ponytail`, order 58, label "Ponytail". Three parts, each in its own error boundary: the board (a period, a
project filter, four numbers with their line per day, a chart per day with a choice of measure, the chats, the
honeycomb of the last 12 weeks with active days and the streak, the level per chat, and the Claude Code lane when its
files exist), the card, and the shortcut-debt ledger with the last review and audit per project. Polls: the board every
minute, the card every 30 s, the projects every 2 minutes. `ponytail_local` saves through `PUT /settings/router`.

- **On and off** [44]: the card shows On or Off from `install.enabled`. With `install.switch` true and Hermes's
  `SDK.api.enableAgentPlugin` / `disableAgentPlugin` (`POST /api/dashboard/agent-plugins/ponytail/enable|disable`),
  a Turn on or Turn off button; the toast asks for a restart when the answer has `restart_required`, an answer with
  `ok: false` shows its error, and the card is read again. Without them (a Hermes without the switch, or a profile
  other than the dashboard's own, which that route would not write) the card gives `install.command` to copy.
- **Tables**: the chart per day and the honeycomb each have Show as a table (`aria-pressed`), the active days newest
  first, for anyone who cannot read the chart.
- **Cost**: a total with an estimated session in it reads "about"; the cost number's note counts the estimated and
  the unpriced sessions, or says what $0 means.
- **Share card** [45]: Share card (`aria-expanded`) opens an image of 1200 by 630 of the scope and period on screen,
  as ponytail's board makes one: busy time, cost, tokens, chats and a bar of busy time per day. Its colours are the
  theme's, resolved through a hidden probe as the graph reads them (a see-through card takes the first solid
  background behind it; CSS system colours without a theme), read again when Hermes rewrites its theme on `<html>`.
  Every text is XML-escaped. Save SVG downloads the SVG through a `Blob`; Save PNG draws it on a canvas, and where the
  browser cannot it saves the SVG and says so. The buttons show only where the page can save a file. It names the
  project and no chat, and nothing in it moves.
- **Ledger** [55] [56]: each shortcut row is a prompt to copy into a chat, `Fix the shortcut at <file>:<line>`. A
  project in Hermes shows its name and "Project in Hermes". Each review and audit has the command to run it again
  (copied: the dashboard's chat is a terminal) and a link to its chat, `<base>/chat?resume=<id>` (with the page's
  `profile`), followed in-app as Hermes's Sessions page opens a chat.
- **Callers open** show as a warning badge beside a chat's tests, in the chats list and the Claude Code lane.

## The Desktop band

`POLY.composer` entry `ponytail-band` in `composer.top`, `order: 5`: under the setup banner (`order: 0`) and above the
route (`order: 10`). It reads its session with `SDK.useComposerSession()` (each
composer, a tile's too, answers for its own chat), else the focused session, else none, and asks
`/ponytail/band?session=<storedSessionId>` when shown and every 30 s while shown and the window is visible; nothing at
register. The level buttons, Review and Audit send `/ponytail <level>`, `/ponytail-review` and `/ponytail-audit` with
`SDK.host.composer.submit(<the composer's session or "new">, text)`; when no composer on screen takes it, a
notification says what to type. It shows nothing while ponytail is not installed, before the first answer, and on a
404 or with no backend, which the status bar item reports. While ponytail is installed but turned off in the profile
(`enabled: false`) it shows one line that says so and how to turn it on, without buttons that would do nothing.
Callers open show as `N callers open` with a warning dot. The band stays one line: the level group says "all chats",
and after a level button sent its command, the status beside it adds that the level applies to every chat of this
Hermes process until it restarts.

## Decisions

- No price is invented: an unpriced turn counts as unpriced, and a cost mixed of priced and unpriced turns says so.
- Tokens and cost count on the day a session started, not per message: Hermes keeps them per session.
- The benchmark is ponytail's published one (Claude Code + Opus 5.5) and is labelled so; there is no per-repo saving.
- `ponytail_local: strip` stays the default (the owner's choice); the card shows the setting and today's count.
- Projects are the folders of the profile's projects in Hermes (`projects.db`, not archived) and the git roots of the
  working directories of its chats over 90 days, each a git repository; the eight with the most chats, Hermes's
  projects first at a tie. A chat's spelling of a folder wins, since its review and audit are filed under it. A
  repository Hermes only discovered counts once a chat works in it: whether Hermes lists those depends on its own
  discovery settings.
- On and off go through Hermes's own plugin switch, and only for the profile the dashboard was started with, because
  that route writes the process's profile whichever one the page shows. For any other profile the card gives the
  command.
- Not built: a second level switch per profile in `.env` ([14], [132]). The level lives in one place, ponytail's
  `config.json`; a `PONYTAIL_DEFAULT_MODE` in a profile's `.env` is shown as an override, not written from here.
- Not built: a Desktop settings page ([118]). The Desktop's settings pages belong to P2-desktop; this package's Desktop
  part is the band. The debt scan takes no folder picked in a browser either: its projects come from the server's own
  sources.
- The dashboard cannot open a new chat in a given workspace: Hermes keeps the workspace in its chat page's own picker,
  with no address for it. The ledger says to pick the folder and copies the command.
