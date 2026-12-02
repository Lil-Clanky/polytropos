# rtk and graphify in the dashboard

Owner: the p2-rtk-graphify work package. Code: `plugins/polytropos/rtk_panel.py` and `graphify_panel.py` (read),
`actions_rtk_graphify.py` (change), the routes between `# --- p2-rtk-graphify` and `# --- end p2-rtk-graphify` at the
end of `dashboard/plugin_api.py`, the view `dashboard/src/58-view-rtk-graphify.js` (Token savers, `?view=savers`), the
savings card in `dashboard/src/70-slot-analytics.js` and the menu line `desktop/src/45-menu-rtk-graphify.js`.
Tests: `tests/test_p2_rtk_graphify_*.py` and `tests/smoke/rtk-graphify.js`.

## What another package can use

- The view id `savers`: link to it with `h(ViewLink, { view: "savers" }, ...)`.
- `install.rtk` installs rtk and its Hermes plugin (an action of `actions.py`); `graphify.build` builds or refreshes a
  project's graph without a model. Call both by id through `POST /actions/<id>`. `graphify.build` takes
  `{"project": "<id from GET /graphify>"}`; without it, it builds the profile's working folder (`terminal.cwd` in
  `config.yaml`) and refuses when that is not set or is the home folder.
- `GET /rtk?days=7` for a number to show elsewhere: `period.saved`, with `scope` to say whose it is.

## GET /api/plugins/polytropos/rtk?days=N

`days` is 1 to 400 (default 30), else 422. rtk counts its days in UTC, so the window is the last N UTC days.

```json
{"installed": true, "scope": "machine", "error": null,
 "ledger": {"on": false, "path": "<HERMES_HOME>/plugin-data/polytropos/rtk-history.db", "started": false},
 "plugin": {"name": "rtk-rewrite", "installed": true, "enabled": true},
 "total": {"saved": 1834567, "commands": 1402, "input": 2401230, "pct": 76.4},
 "period": {"days": 30, "since": "2026-11-03", "until": "2026-12-02", "saved": 120400, "commands": 310, "input": 160000,
            "pct": 75.2, "series": [{"day": "2026-11-03", "saved": 0, "commands": 0}]},
 "live": {"state": "ok", "rewritable": 12, "recorded": 40, "text": "..."},
 "settings": {"tracking": true, "history_days": 90, "exclude": ["git log"], "telemetry": false,
              "path": "~/.config/rtk/config.toml", "problem": null, "repair": [],
              "history_choices": [7, 14, 30, 60, 90, 180, 365], "telemetry_env_off": false}}
```

- The numbers come from `rtk gain --daily --format json`, run with `RTK_TELEMETRY_DISABLED=1` and cached for 60 s.
  `total` is all the history rtk keeps (`history_days`). `error` is set when rtk gave no answer; the numbers are zeros then.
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
  Without the ledger another agent's records count too, so a stop can hide behind them; a `stopped` is never wrong
  that way. With the ledger on, the machine's file counts as well until the gateway restarted.
- `settings` reads rtk's `config.toml` (`$XDG_CONFIG_HOME/rtk` or `~/.config/rtk` on Linux, `~/Library/Application
  Support/rtk` on macOS, `%APPDATA%\rtk` on Windows), one per user and machine. `problem` says why rtk ignores the whole
  file: rtk reads `[tracking]` only with both `enabled` and `history_days`, and `[telemetry]` only with `enabled`; with
  one missing it silently uses every default, the exclusions too. `repair` lists the keys that `rtk.repair` adds.

## GET /api/plugins/polytropos/graphify

```json
{"installed": true, "skill": true, "log": {"on": true, "path": "<HERMES_HOME>/plugin-data/polytropos/graphify-queries.jsonl"},
 "projects": [{"id": "a1b2c3d4e5f6", "name": "polytropos", "root": "/home/me/src/polytropos", "listed": true, "git": true,
   "hook": true, "hint": false, "usage": {"queries": 17, "last": 1796188524.0, "kinds": {"query": 12, "explain": 5}},
   "graph": {"readable": true, "nodes": 2170, "edges": 4833, "communities": 41, "commit": "8646b81...", "version": "0.9.124",
             "inferred": 120, "ambiguous": 3, "size": 1574980, "built": 1796188524.0, "age": 7200.0, "behind": 0,
             "fresh": true, "cost": null, "report": true}}]}
```

- The projects are the folders Hermes knows for the profile: its projects (`projects.db`, not archived) and
  `terminal.cwd`, listed with or without a graph (`listed: true`), and the repositories it found and the folders its
  sessions ran in (`state.db`), listed only when they or a folder up to five levels above them hold
  `graphify-out/graph.json`. Never the home folder. Both databases are opened read-only. Cached for 30 s.
- `id`: the first 12 hex digits of the SHA-256 of the resolved folder. Actions take it; the server resolves it again.
- `graph` is null without `graphify-out/graph.json`. A graph.json over 64 MB counts by its size only (`readable:
  false`). `behind`: commits from `built_at_commit` to HEAD (`git rev-list --count`), null without git or a commit;
  `fresh` is `behind == 0`. `cost`: graphify's `cost.json` (the model tokens of builds that used a model), null when no
  build used one: `graphify update` reads the code only.
- `hook`: graphify's post-commit hook (`# graphify-hook-start`) is in the repository's hooks folder (core.hooksPath
  followed); null without git. `hint`: the project's `AGENTS.md` holds the Polytropos section.
- `usage` is null while the query log is off. On, it counts the log's lines per graph for 30 days; the questions stay
  in the file and never reach the browser.

## GET /api/plugins/polytropos/graphify/graph?project=ID

The project's graph for `PolyGraph`: `{id, name, total_nodes, total_edges, trimmed, nodes, edges}`. Nodes are the 1,500
best connected, `{id, label, kind, group, file, where}` (`kind` is graphify's `file_type`, `group` its community
name); edges are `{source, target, kind, weight}` between them, `kind` being `EXTRACTED`, `INFERRED` or `AMBIGUOUS`.
422 for an id that is not 12 hex digits, 404 for a project Hermes does not know or a graph that cannot be read.

Errors of the three routes are `{"error": "..."}`, never a traceback.

## Actions

| Id | Args | Kind | Changes |
|---|---|---|---|
| `rtk.ledger.on`, `rtk.ledger.off` | | instant, on asks first | `RTK_DB_PATH` in the profile's `.env` |
| `rtk.history` | `days`: 7, 14, 30, 60, 90, 180 or 365 | instant | `tracking.history_days` in rtk's `config.toml` |
| `rtk.exclude.add`, `rtk.exclude.remove` | `command`: up to four words of `[A-Za-z0-9_.+/-]` | instant | `hooks.exclude_commands` |
| `rtk.telemetry.off` | | instant | `telemetry.enabled = false`, only when it is true |
| `rtk.repair` | | instant, asks first | rtk's defaults for missing keys of `[tracking]` and `[telemetry]`, unrecorded |
| `graphify.build` | `project` | job | runs `graphify update .` in the project, without keys in its environment |
| `graphify.hook.on`, `graphify.hook.off` | `project` | job, on asks first | `graphify hook install` or `uninstall` in a git repository |
| `graphify.hint.on`, `graphify.hint.off` | `project` | instant, on asks first | a marked section in the project's `AGENTS.md` |
| `graphify.log.on`, `graphify.log.off` | | instant, on asks first | `GRAPHIFY_QUERY_LOG` in the profile's `.env` |

The `.env`, `config.toml` and `AGENTS.md` changes go through `filechanges.change` under `state.lock()`, so uninstall
puts them back. The off actions undo their record instead of writing a new one; a value the user set stays and the
action says so. Before it writes `config.toml`, Polytropos completes a table that rtk would ignore with rtk's own
defaults (`enabled = true`, `history_days = 90`; telemetry `enabled = false`), unrecorded, because an undo of those
would leave the table broken again; an undo of a recorded change then puts back a complete table. A `config.toml` that
is not TOML is left alone. The hint's off takes out only its section and deletes `AGENTS.md` only when Polytropos
created it and nothing else is in it. graphify's hooks are graphify's own: its uninstall keeps the user's hook lines
and removes the merge driver it registered.

Hermes's own switch turns rtk's Hermes plugin on and off: the view calls `SDK.api.enableAgentPlugin("rtk-rewrite")` or
`disableAgentPlugin`, and shows the command `hermes plugins enable rtk-rewrite` on a Hermes whose SDK lacks them.

## Doctor

`check_rtk` gives its "rtk is not on PATH" warning a fix: a command that adds `~/.local/bin` to the user's PATH
(PowerShell on Windows, `~/.profile` elsewhere); the gateway sees it after a restart. The other rtk and graphify
findings already had one (`install --only rtk`, `hermes plugins enable rtk-rewrite`, `install --only graphify`).

## Not built, and limits

- The ledger for a multiplexed gateway, which needs `terminal.env_passthrough`.
- graphify's global graph (`~/.graphify`) and `GRAPHIFY_OUT` set in a shell are not read: only `graphify-out` in the
  project folder.
- The liveness check compares UTC days, not moments; a command at midnight can count on the next day.
- Not tried in a browser or in Hermes Desktop: the smoke test renders every state under a stand-in React, and the graph
  card while it loads and after a failure, since that harness has no canvas.
