# rtk and graphify in the dashboard

Owner: the p2-rtk-graphify work package. Code: `plugins/polytropos/rtk_panel.py` and `graphify_panel.py` (read),
`actions_rtk_graphify.py` (change), the routes between `# --- p2-rtk-graphify` and `# --- end p2-rtk-graphify` at the
end of `dashboard/plugin_api.py`, the view `dashboard/src/58-view-rtk-graphify.js` (Token savers, `?view=savers`), the
tokens card in `dashboard/src/70-slot-analytics.js` and the menu line `desktop/src/45-menu-rtk-graphify.js`. It adds
section records to `filechanges.py` (below) and `check_rtk_live` and the PATH fix to `doctor.py`.
Tests: `tests/test_p2_rtk_graphify_*.py` and `tests/smoke/rtk-graphify.js`.

## What another package can use

- The view id `savers`: link to it with `h(ViewLink, { view: "savers" }, ...)`.
- `install.rtk` installs rtk and its Hermes plugin (an action of `actions.py`); `graphify.build` builds or refreshes a
  project's graph without a model. Call both by id through `POST /actions/<id>`. `graphify.build` takes
  `{"project": "<id from GET /graphify>"}`; without it, it builds the profile's working folder (`terminal.cwd` in
  `config.yaml`) and refuses when that is not set or is the home folder.
- `GET /rtk?days=7` for a number to show elsewhere: `period.saved`, with `scope` to say whose it is. It is rtk's
  estimate (about four characters of output a token), not tokens a provider counted.
- `filechanges.add_section`, `cut_section` and `fill` (below).
- `graphify_panel.known_folders(home)`: the folders Hermes knows for a profile, never the home folder.

## GET /api/plugins/polytropos/rtk?days=N

`days` is 1 to 400 (default 30), else 422. rtk counts its days in UTC, so the window is the last N UTC days.

```json
{"installed": true, "profile": "default", "scope": "machine", "error": null,
 "ledger": {"on": false, "path": "<HERMES_HOME>/plugin-data/polytropos/rtk-history.db", "started": false},
 "plugin": {"name": "rtk-rewrite", "installed": true, "enabled": true},
 "total": {"saved": 1834567, "commands": 1402, "input": 2401230, "time_ms": 654300, "avg_ms": 466.7, "pct": 76.4},
 "period": {"days": 30, "since": "2026-11-03", "until": "2026-12-02", "saved": 120400, "commands": 310, "input": 160000,
            "time_ms": 139500, "pct": 75.2, "series": [{"day": "2026-11-03", "saved": 0, "commands": 0}]},
 "live": {"state": "ok", "rewritable": 12, "recorded": 40, "text": "..."},
 "settings": {"tracking": true, "history_days": 90, "exclude": ["git log"], "telemetry": false, "consent": false,
              "path": "~/.config/rtk/config.toml", "problem": null, "repair": [],
              "history_choices": [7, 14, 30, 60, 90, 180, 365], "telemetry_env_off": false, "telemetry_sending": false}}
```

- The numbers come from `rtk gain --daily --format json`, run with `RTK_TELEMETRY_DISABLED=1` and cached for 60 s.
  `total` is all the history rtk keeps (`history_days`). `error` is set when rtk gave no answer; the numbers are zeros
  then. Tokens are rtk's estimate from the bytes it cut (four to a token). `time_ms` is how long the rewritten commands
  ran (rtk's `total_time_ms`), `avg_ms` per command over all the history.
- `profile`: the name `hermes -p` takes for this profile, `default` for the default one; the view's fallback command is
  `hermes -p <profile> plugins enable rtk-rewrite`.
- `scope`: `machine` when rtk counts every agent on the machine in one file (its default), `profile` when the ledger is
  on: `RTK_DB_PATH` in the profile's `.env` points at `ledger.path`. The gateway reads `.env` when it starts, so
  `ledger.started` stays false until it restarted and rtk wrote there. A gateway that serves several profiles from one
  process (multiplexed) loads only its own `.env`; there the ledger needs `terminal.env_passthrough` and is not set up
  by Polytropos.
- `live.state`: `ok` (rtk recorded commands on the UTC days on which the agent ran commands that rtk rewrites),
  `stopped` (at least 3 such commands in the last 24 hours and no record on their days: the plugin is not rewriting),
  `idle` (no command to rewrite), `unknown` (no rtk, tracking off, no `state.db`, or fewer than 3), `off` (the plugin
  is not installed or not enabled in this profile). The check reads the agent's terminal calls from the profile's
  `state.db` (read-only), asks `rtk rewrite <command>` for at most 20 distinct commands, and is cached for 5 minutes.
  A command that holds a key-like value (`freellmapi_service.mask` changes it) is not asked of rtk, so it never
  reaches a process's command line, and counts as one rtk does not rewrite.
  A `stopped` text ends with its likely cause: no rtk on the gateway's PATH, or the plugin's 5 s limit for `rtk
  rewrite` (`RTK_HERMES_TIMEOUT`). Without the ledger another agent's records count too, so a stop can hide behind
  them; a `stopped` is never wrong that way. With the ledger on, the machine's file counts as well until the gateway
  restarted.
- `settings` reads rtk's `config.toml` (`$XDG_CONFIG_HOME/rtk` or `~/.config/rtk` on Linux, `~/Library/Application
  Support/rtk` on macOS, `%APPDATA%\rtk` on Windows), one per user and machine. rtk 1.3 reads the file whole or not at
  all: a `[tracking]`, `[display]`, `[filters]`, `[telemetry]` or `[limits]` table without one of its keys, or set to
  something that is not a table, makes it use every default, the exclusions too, without a word. `problem` says so, and
  `repair` lists the keys that `rtk.repair` adds.
- Telemetry: rtk sends only with `telemetry.enabled`, `telemetry.consent_given` (`consent`, which rtk asks itself) and
  no `RTK_TELEMETRY_DISABLED=1` (`telemetry_env_off`: in the dashboard's environment or the profile's `.env`).
  `telemetry_sending` is all three.

## GET /api/plugins/polytropos/rtk/projects?days=N

`days` as above. What rtk saved per folder that Hermes knows (`known_folders`, at most 20, `more` counts the rest):
`{"days", "scope", "error", "more", "projects": [{"root", "name", "saved", "commands", "pct", "time_ms"}]}`, the most
saved first, folders without a command left out. Each folder is one `rtk gain --project --daily --format json` run in
it, cached for 5 minutes; past 30 s the folders left go into `more`. The view asks only when its "Per project" part is
opened. rtk counts a command for the
folder it ran in and every folder above it, so a folder holds the numbers of the folders in it. `error` when rtk is
missing or failed for every folder.

## GET /api/plugins/polytropos/graphify

```json
{"installed": true, "version": {"installed": "0.9.124", "pinned": "0.9.124"},
 "skill": {"present": true, "version": "0.9.120", "uses": 7, "last": 1796184924.0},
 "log": {"on": true, "path": "<HERMES_HOME>/plugin-data/polytropos/graphify-queries.jsonl", "days": 30},
 "projects": [{"id": "a1b2c3d4e5f6", "name": "polytropos", "root": "/home/me/src/polytropos", "listed": true,
   "git": true, "commits": true, "repo": "/home/me/src", "hook": true, "hint": false, "hint_file": "AGENTS.md",
   "usage": {"queries": 17, "last": 1796188524.0, "kinds": {"query": 12, "explain": 5},
             "per_kind": {"query": {"count": 12, "per_day": 0.4, "series": [0, 1], "nodes": 23.5, "ms": 840.0}}},
   "graph": {"readable": true, "nodes": 2170, "edges": 4833, "communities": 41, "commit": "8646b81...", "version": "0.9.124",
             "extracted": 4710, "inferred": 120, "ambiguous": 3, "size": 1574980, "built": 1796188524.0, "age": 7200.0,
             "behind": 0, "fresh": true, "cost": null, "report": true, "needs_update": false}}]}
```

- `version`: graphify on PATH (`graphify --version`, cached 5 minutes) against `versions.lock`. `skill`: the profile's
  `skills/graphify`, the graphify version that wrote it (`.graphify_version`), and Hermes's own count of its loads
  (`skills/.usage.json`). The view offers `install.graphify`, which installs the pinned version and writes the skill
  into this profile, when either differs.
- The projects are the folders Hermes knows for the profile: its projects (`projects.db`, not archived) and
  `terminal.cwd`, listed with or without a graph (`listed: true`), and the repositories it found and the folders its
  sessions ran in (`state.db`), listed only when they or a folder up to five levels above them hold
  `graphify-out/graph.json`. Never the home folder, and no folder through a graph in the home folder or above it. Both
  databases are opened read-only. Cached for 30 s.
- `id`: the first 12 hex digits of the SHA-256 of the resolved folder. Actions take it; the server resolves it again.
- `git`, `repo`, `commits`: git answers for the folder, which may lie deep in a repository (a monorepo), and a
  repository may have no commit yet. `hook`: graphify's post-commit hook (`# graphify-hook-start`) is where graphify
  writes it: `core.hooksPath` when it is inside the repository, Husky's `.husky/_` meaning `.husky`, else git's own
  hooks folder; null without git.
- `hint`: the project holds the Polytropos section; `hint_file` names the file that holds it, else the one it would go
  to (below).
- `graph` is null without `graphify-out/graph.json`. A graph.json over 64 MB counts by its size only (`readable:
  false`). `behind`: commits from `built_at_commit` to HEAD (`git rev-list --count`), null without git or a commit, or
  when `built_at_commit` is no commit id (only hex ids reach git, after `--end-of-options`); `fresh` is `behind == 0`.
  `extracted`, `inferred`, `ambiguous`: the links by graphify's confidence. `cost`: graphify's `cost.json` (the model
  tokens of builds that used a model), null when no build used one: `graphify update` reads the code only.
  `needs_update`: graphify's `graphify-out/needs_update` flag: documents, papers or images changed, and only the
  graphify skill's `--update` with a model rebuilds them; the view says so and does not run it.
- `usage` is null while the query log is off. On, it counts the log's lines per graph for the last 30 UTC days, per
  kind (`query`, `explain`, `path`, ...) with a count per day and the average `nodes_returned` and `duration_ms`. The
  questions stay in the file and never reach the browser.

## GET /api/plugins/polytropos/graphify/graph?project=ID

The project's graph for `PolyGraph`: `{id, name, total_nodes, total_edges, trimmed, nodes, edges}`. Nodes are the 1,500
best connected, `{id, label, kind, group, file, where}` (`kind` is graphify's `file_type`, `group` its community
name); edges are `{source, target, kind, weight}` between them, `kind` being `EXTRACTED`, `INFERRED` or `AMBIGUOUS`.

## GET /api/plugins/polytropos/graphify/report?project=ID

graphify's `GRAPH_REPORT.md` as plain text: `{id, name, title, built, truncated, sections: [{title, items, more?}]}`,
each item `{type: "h3" | "li" | "ol" | "p", text, n?, sub?}`. Markdown marks, links and wiki links are taken out;
fenced lines come as `p`. At most 1 MB, 40 sections, 200 items a section and 600 characters an item. The browser
shows it as text, never as HTML.

## GET /api/plugins/polytropos/graphify/explain?project=ID&node=NODE

What one node is and links to, read from `graph.json` itself, as `graphify explain` tells it: `{found, project, id,
label, kind, group, file, where, degree, more, connections: [{id, label, relation, confidence, way, file}]}`, the 40
best connected neighbours, `way` being `out` (the node points at it) or `in`. No process runs: `graphify explain` would
write the agent's query log and graphify's last-query stamp. `node` is 1 to 512 characters without control characters,
else 422.

Errors of these routes are `{"error": "..."}`, never a traceback: 422 for an id that is not 12 hex digits, 404 for a
project Hermes does not know (and, for explain, a node that is not in the graph: it changed since), 409 for a project
without a readable graph or report. The view asks again after a 409, never after a 404. The view adds the graph's
build time to the paths of graph, report and explain (`&built=`), so a rebuild asks anew; the server ignores it.

## Actions

| Id | Args | Kind | Changes |
|---|---|---|---|
| `rtk.ledger.on`, `rtk.ledger.off` | | instant, on asks first | `RTK_DB_PATH` in the profile's `.env` |
| `rtk.history` | `days`: 7, 14, 30, 60, 90, 180 or 365 | instant | `tracking.history_days` in rtk's `config.toml` |
| `rtk.exclude.add`, `rtk.exclude.remove` | `command`: up to four words of `[A-Za-z0-9_.+/-]` | instant | `hooks.exclude_commands` |
| `rtk.telemetry.off` | | instant | `telemetry.enabled = false`, only when it is true |
| `rtk.repair` | | instant, asks first | rtk's defaults for the missing keys of its five whole-read tables, unrecorded |
| `graphify.build` | `project` | job | runs `graphify update .` in the project, without keys in its environment |
| `graphify.hook.on`, `graphify.hook.off` | `project` | job, on asks first | `graphify hook install` or `uninstall`, in a git repository |
| `graphify.hint.on`, `graphify.hint.off` | `project` | instant, on asks first | a marked section in the project's instructions file |
| `graphify.log.on`, `graphify.log.off` | | instant, on asks first | `GRAPHIFY_QUERY_LOG` in the profile's `.env` |

The `.env` and `config.toml` changes go through `filechanges.change` under `state.lock()`, so uninstall puts them back.
The off actions undo their record instead of writing a new one; a value the user set stays and the action says so.
Every `config.toml` change reads the file under the lock, so two at once cannot lose one. Before it writes, Polytropos
completes a table that rtk would ignore with rtk's own defaults (`filechanges.fill`), unrecorded, because an undo of
those would leave the table broken again; an undo of a recorded change then puts back a complete table. A
`config.toml` that is not TOML, or that sets one of those tables to something else, is left alone.

The hint goes into the file Hermes reads: Hermes loads one kind of project instructions, the first it finds of
`.hermes.md` (or `HERMES.md`), `AGENTS.md` (`AGENTS.override.md`, `agents.md`), `CLAUDE.md` (`claude.md`) and
`.cursorrules` (or `.cursor/rules/*.mdc`), so a new `AGENTS.md` would hide a project's `CLAUDE.md`. The first of those
with text gets the hint; without one, a new `AGENTS.md`. Only the project folder is looked at, not the folders up to
the repository's top that Hermes also reads.

A section record (`filechanges.add_section`) holds `{"path", "key": null, "section": [start, end], "new": <the
section>, "gap": <the line ends put before it>, "created"?}`, both in the file's own line ends. Its undo (`cut_section`)
takes out that section alone, from its start mark through its end mark, whatever else the user changed in the file since; between other text one
blank line stays, at the end the gap goes too, so an untouched file comes back as it was. A file left blank is deleted,
never written empty. A section that lost its end mark is left alone and the user is told. `graphify.hint.off` undoes
its record, or takes out a section that has none. `filechanges.fill(path, values)` sets the keys a file lacks, without
a record. graphify's hooks are graphify's own: its uninstall keeps the user's hook lines and removes the merge driver it
registered. `graphify.hook.on` records `{"ran": ["graphify", "hook", "install"], "added": <the repository's top>}` in
the profile's `integrations` when the hook was not on before, and `graphify.hook.off` drops it. `hermes polytropos
uninstall` undoes that record with `graphify hook uninstall` in the repository, before it removes graphify; without
graphify it names the repository, and it never deletes the folder.

The view turns rtk's Hermes plugin on and off with the Parts actions `parts.enable` and `parts.disable`
(`{"part": "rtk"}`, actions_parts.py). They run Hermes's own switch on the server, for the request's profile. The view
does not call `SDK.api.enableAgentPlugin`: that route runs in `_config_profile_scope(None)` and writes the profile the
dashboard was started with, whichever profile the page shows. Without the action (a Hermes before 0.23.2, or no entry
in GET /actions), the view shows `hermes -p <profile> plugins enable rtk-rewrite`.

## Doctor

- `check_rtk` gives its "rtk is not on PATH" warning a fix: a command that adds `~/.local/bin` to the user's PATH once
  (run again it changes nothing). On Linux and macOS a line in `~/.profile` or `~/.zprofile`; a gateway that runs as a
  systemd service has `~/.local/bin` on its PATH and needs only `hermes gateway restart`, launchd keeps the PATH of the
  shell that ran `hermes gateway install --force`. On Windows it extends the user's `Path` in the registry as
  `REG_EXPAND_SZ`, without expanding its `%VARIABLES%`; the gateway's scheduled task reads it when it starts.
- `check_rtk_live` (part `rtk`, full run only, as it starts rtk): once `check_rtk` is fine, it tells what the view's
  `live` tells: a warning with `hermes gateway restart` when the plugin stopped rewriting, ok when it rewrote lately,
  info when it cannot tell, nothing when the agent ran nothing to rewrite.

## The tokens card

On Hermes's Analytics page, under the routing card, titled Polytropos tokens: rtk's estimate and the share of output it cut, the tokens of the
router's requests on this machine and to cloud models (`GET /tally`), and, with the query log on, how many queries
graphify answered from code graphs in 30 days. Tokens, never money, and none of them called saved but rtk's.

## Not built, and limits

- Rebuilding documents (`needs_update`): only graphify's skill does it, with the agent's model, which sends the
  documents' text to that model. The view says so and leaves it to the user.
- graphify's `.graphifyrc` settings (`query_depth`, `query_budget`), its Obsidian export and its global graph
  (`~/.graphify`, or `GRAPHIFY_OUT` set in a shell): only `graphify-out` in the project folder is read.
- graphify's version against the pin shows here; the Parts view (another package) keeps the install and its log.
- The ledger for a multiplexed gateway, which needs `terminal.env_passthrough`.
- The hint file is chosen from the project folder only, not the folders up to the repository's top.
- The liveness check and the numbers compare UTC days, not moments; a command at midnight can count on the next day.
- Not tried in a browser or in Hermes Desktop: the smoke test renders every state under a stand-in React, and the graph
  card while it loads and after a failure, since that harness has no canvas; so the panel of a chosen node (explain)
  is tested at its route only. The Desktop menu line keeps its answer in React state, which the Desktop stand-in does
  not keep, so it is untested there.
