# Parts, updates and the doctor in the dashboard

The dashboard's Parts and Doctor views, the Companions card on the Overview and the card on Hermes's Plugins page. They build on [actions.md](actions.md) (`GET /parts`, `GET /actions`, jobs, `GET /doctor`) and [dashboard.md](dashboard.md) (the kit and the registries). Everything works on the profile of the request.

| File | What it holds |
|---|---|
| `plugins/polytropos/parts_details.py` | The data of `GET /parts/details` and `GET /parts/doctor`, and whatsapp-human-pace's settings |
| `plugins/polytropos/actions_parts.py` | The actions `parts.enable`, `parts.disable`, `doctor.part` and `canary.refresh`, and `TOGGLES` |
| `plugins/polytropos/doctor.py` | In `stale_router`, the block marked `p2-parts`: a gateway that started after the last old trace line runs the new router |
| `plugins/polytropos/actions.py` | The block marked `p2-parts`: `doctor.run` is not available while `doctor.part` runs for the profile |
| `plugins/polytropos/dashboard/plugin_api.py` | The routes, in the block marked `p2-parts` at the end |
| `plugins/polytropos/dashboard/src/58-view-parts.*` | The Parts view and the Companions card on the Overview |
| `plugins/polytropos/dashboard/src/59-view-parts-doctor.*` | The Doctor view |
| `plugins/polytropos/dashboard/src/73-slot-parts-plugins.js` | The card on Hermes's Plugins page, slot `plugins:top` |
| `tests/test_p2_parts_details.py`, `tests/smoke/parts.js` | The tests |

## Routes

All routes are under `/api/plugins/polytropos/`, behind the dashboard's login. Errors are `{"detail": "<a sentence to show>"}`, never a traceback or a secret.

### GET /parts/details

What the Parts view shows beyond `GET /parts`. It reads files only; the program versions come from the cache that `GET /parts` fills.

```json
{"gateway": {"stale": {"running": "0.3.9", "installed": "0.4.0"}, "command": "hermes gateway restart"},
 "updates": {"checked": 1764680000.0, "errors": ["qmd: URLError"],
             "parts": [{"name": "rtk", "pinned": "0.22.1", "latest": "v0.23.0", "newer": true,
                        "notes_url": "https://github.com/rtk-ai/rtk/releases/tag/v0.23.0"}],
             "polytropos": {"latest": "v0.4.1", "current": "0.4.0", "newer": true,
                            "notes_url": "https://github.com/Lil-Clanky/polytropos/releases/tag/v0.4.1"}},
 "canary": {"installed": true, "commit": "a1b2c3d", "ollama": "0.9.0", "tested": 1764670000.0,
            "cloud": [{"model": "freellmapi/gemini-2.5-flash", "verdict": "pass"}],
            "local": [{"model": "ollama/qwen3:8b", "verdict": "fail", "passing": ["0.6.8"],
                       "checks": [{"check": "A1", "status": "pass"}, {"check": "A2", "status": "fail"}]}],
            "elsewhere": [{"model": "freellmapi/mistral-small", "verdict": "fail"}],
            "matrix": {"fetched": 1764600000.0, "cells": 412, "failed": null},
            "checks": ["A1", "A2", "A3", "A4", "A5", "A6"]},
 "pace": {"pacing": true, "pacing_from": "settings", "min_seconds": 300.0, "max_seconds": 600.0,
          "delay_from": "default", "humanize": true, "disclosure": true,
          "disclosure_text": "Replies in this chat come from an assistant.",
          "waiting": {"chats": 2, "messages": 3, "next_due": 1764680240.0}},
 "programs": {"qmd": {"note": "...", "added": ["skills/qmd"], "models_dir": "/home/x/.cache/qmd/models",
                      "models_bytes": 2300000000},
              "context7": {"note": "...", "added": ["config.yaml: mcp_servers.context7"], "mcp_entry": true, "key": false},
              "opencode": {"note": "...", "added": [], "auth_file": "/home/x/.local/share/opencode/auth.json",
                           "setup_command": "FREELLMAPI_URL=http://127.0.0.1:3001 npx -y freellmapi@0.9.0 setup-opencode",
                           "setup_note": null}},
 "toggles": {"ponytail": "ponytail", "rtk": "rtk-rewrite"},
 "hermes": "0.23.3", "time": 1764680000.0}
```

- `gateway.stale` is `null` unless the router's trace lines show that the gateway still runs an older router than the installed one ([30]). `command` restarts it in a terminal.
- `updates` is `null` until `updates.check` answered within the last day. `parts` has every component it checked, newer or not; `notes_url` is the release's page on GitHub, else the package's page on npm or PyPI.
- `canary.cloud` holds stack-canary's own runs on this machine (`verdict` `pass`, `fail` or `null` when not tested), `local` the published matrix at the installed Ollama version, check by check, with up to three Ollama versions where a failing model passes. `elsewhere` lists models tested earlier that no route has now. Times are Unix times or `null`.
- `pace` is `null` without the plugin in this profile. `*_from` says where a value comes from: `settings` (`settings.json`, which `/pace` and `PUT /parts/pace` write), `.env` or `default`. `waiting` counts the held chats and messages; their texts never leave the server.
- `programs` says, per optional program, what install added to the profile and what the program needs. `context7.key` is whether its MCP entry sets an API key (`null` without an entry), never the key. Polytropos never reads OpenCode's `auth_file`.
- `opencode.setup_command` sets `FREELLMAPI_URL` to the router's FreeLLMAPI address, quoted for PowerShell on Windows and for a POSIX shell elsewhere (`parts_details.env_command`). When that address has a user, a password, a query or a fragment, which can hold a key, `setup_command` is `null` and `setup_note` says how to run it: the address never reaches the browser.
- `hermes` is the release of the Hermes that runs the dashboard, `x.y.z` as the doctor reads `hermes --version` (a git install past its tag, `0.23.3+5.gabc1234`, is `0.23.3`), or `null`.
- `toggles` maps a part to the Hermes plugin that switches it, for the plugins this profile has. rtk counts as installed with its program alone, so its plugin `rtk-rewrite` may be missing; then it has no switch.
- A section that fails is `{"error": "Polytropos could not read this: <error type>"}`, and the others still answer.

### PUT /parts/pace

The body holds one or more of `pacing` and `humanize` (booleans) and `min_seconds` with `max_seconds` (numbers from 0 to 86400, sent together, the first not above the second). It writes them into `plugins/whatsapp-human-pace/settings.json` as `/pace` does (`pacing` as `enabled`) and keeps the file's other keys; the gateway reads the file at each message. The answer is the `pace` section.

| Status | When |
|---|---|
| 400 | A key it does not take, a wrong type, a delay out of range, one delay without the other, or the shortest above the longest |
| 404 | `whatsapp-human-pace is not installed in this profile` |
| 500 | `The settings were not saved: <error type>` |

### GET /parts/doctor

`GET /doctor` without `last`, plus `report`: the last saved run with each fix structured, or `null` before the first run.

```json
{"running": false, "exit_code": 1, "job": "5f0c...", "error": null, "lines": ["..."],
 "report": {"time": 1764679400.0, "counts": {"fail": 1, "warn": 2},
            "results": [{"id": "gateway_code", "part": "polytropos-router", "status": "warn", "label": "...",
                         "detail": "...", "fix": {"command": "hermes gateway restart"}}],
            "rechecked": {"rtk": 1764679880.0}, "rerun": ["freellmapi", "polytropos-router", "rtk"]}}
```

A `fix` is `null`, `{"action": "<id>", "label": "..."}` or `{"command": "..."}`, as in `doctor --json`. `rechecked` says when `doctor.part` last ran for a part, and `rerun` lists the parts it can check again.

## Actions

| id | Label | Arguments | Confirms | Not available when |
|---|---|---|---|---|
| `parts.enable` | Turn on | `part`: a key of `TOGGLES` | no | Hermes has no `dashboard_set_agent_plugin_enabled` (before 0.23.2) |
| `parts.disable` | Turn off | the same | yes | the same |
| `doctor.part` | Check again | `part`: an id of `parts.PARTS` | no | the doctor runs for this profile, or it never ran |
| `canary.refresh` | Download the newest verdicts | none | no | never |

- `parts.enable` and `parts.disable` call Hermes's own dashboard switch for the profile of the request, as Hermes's Plugins page does, and drop the page's cache. Polytropos itself, its router, Holographic and context7 have no switch here: Hermes switches them where it manages them. The result is `{"part", "plugin", "on", "unchanged", "restart_required", "gateway_reloaded", "message"}`; `message` is the job's last line, which the card keeps under its switch. A running gateway keeps a plugin it loaded until it restarts.
- `doctor.part` runs, in the dashboard's process, the checks that report on the part: those whose results in the last run name it, and those that name it by default. It puts their results in place of theirs in `doctor-last.json`, read again just before the write, keeps the run's time and sets `rechecked`. Its result is a report of the fresh results. A check that reads an environment variable reads the dashboard's, not the served profile's as the full run does: ponytail's `PONYTAIL_DEFAULT_MODE`.
- `doctor.run` is not available while `doctor.part` runs for the profile ("A part is being checked again for this profile. Run the doctor when it ends"), and `POST /doctor` answers 409 with that sentence, so a full run that saves is never overwritten by the merge.
- `canary.refresh` downloads stack-canary's published matrix now, also within the hour after a failed download, and answers `{"cells", "fetched"}`.

## Rules

- `doctor.stale_router` no longer reports older router code when `gateway.pid` is newer than the newest trace line: a gateway that started after that line loaded the files as they are. It compares the line's `build` with `paths.build_id` of the installed router folder, and the version only for a line without one; for two builds of one version it returns `("0.4.0 (build <old>)", "0.4.0 (build <new>)")`, so its callers show them as they are.
- `actions.py` imports every `actions_*.py` at its end, and `parts.py` imports `actions`, so `actions_parts.py` can load while `parts.py` is half loaded. It reads `parts.PARTS` only when it checks an argument, and `TOGGLES` lives in `actions_parts.py`, not in `parts_details.py`. A test imports each of these modules first in a process of its own.
- "Answer the waiting chats now" is not in the dashboard: only the gateway process holds the chats and their adapters. The pace card says to send `/pace now` from a chat the gateway serves on another platform than WhatsApp. When `waiting.next_due` is more than a minute past, a gateway that stopped held those texts: the plugin sends each chat's texts along with its next message, `/pace now` does not release them, and the card says so instead.
- A plugin's switch on its card is keyed by its action id, so after the swap the other action is a new button without the first one's Done and log.

## The page

| Registered | Order | Component |
|---|---|---|
| View `parts` | 70 | `PartsView` |
| View `doctor` | 80 | `PartsDoctorView` |
| Overview card `parts` | 45 | `PartsOverviewCard` (the companions) |
| Slot `plugins:top` | | `PartsPluginsCard`; `manifest.json` lists the slot |

Pieces another package can use:

- `PartsAction({id, byId, actions, label, args, variant, onDone})`: a server action by id. Without its entry in `GET /actions` the button stays off and says why, so an id from another package works before that package is merged.
- `PartsById(actionsPoll)`: the entries of `GET /actions` by id.
- `PartsHermesLink({path})`: a link to a page of Hermes's own dashboard (`/plugins`, `/mcp`), with the base path and the profile of the URL, followed in-app.
- `PartsOutLink({href, children})`: an http(s) page in a new tab, which it says to screen readers.
- `PartsRestartButton({command, onDone})`: Restart gateway through `SDK.api.restartGateway()` after Hermes's own question, then `getActionStatus("gateway-restart")` until it ends. Without that API it shows `command` to copy.

A part's card shows the action ids in its `actions` from `GET /parts`, so a new action for a part belongs in `parts.py`'s entry for it. The links from a card to this tab's views are in `PartsViewLinks`, and a view that is not registered is left out, so the `freellmapi` view shows up once it exists.
