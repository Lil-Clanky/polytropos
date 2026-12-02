# The Polymetis view

The tab's view of Polymetis (id `skills`, labelled Polymetis), its Overview card, its settings section and its two
cards on Hermes's Skills page. This page is the contract between the server half and the page. Polymetis's own
contract for panels is `docs/poly-panel.md` in its repository; this one builds on it.

## Files

| File | What it holds |
|---|---|
| `plugins/polytropos/polymetis_panel.py` | Everything the routes, the doctor and `hermes polytropos status` read. No FastAPI, so tests need no server. Everything reads, except `clear_decisions()`. |
| `plugins/polytropos/dashboard/plugin_api.py`, block `p2-polymetis-ui` | The routes below. |
| `plugins/polytropos/actions_polymetis_ui.py` | The actions below. |
| `plugins/polytropos/doctor.py`, `slash.py`, `settings.py` | Marked blocks: the doctor's checks, the status line, and the refusal of an empty `local_tools`. |
| `dashboard/src/54-view-skills.js` | Shared helpers (`Pm*`), the view, its top (on/off, modes, facts, problems), not installed, the help terms. |
| `58-polymetis-ui-experiment.js` | The experiment: its form, Start now, the groups and the report's comparison. |
| `59-polymetis-ui-decisions.js` | The decisions: filters, paging, a decision in words, its requests and their route. |
| `60-polymetis-ui-skills.js` | The skill table, and `PmUnused`, the skills no turn loaded. |
| `61-polymetis-ui-try.js` | Try a message. |
| `62-polymetis-ui-report.js` | The report and Polymetis's files. |
| `63-overview-polymetis-ui.js` | The Overview card (order 25). |
| `57-settings-polymetis.js` | Settings, Polymetis (order 50). |
| `71-slot-skills.js`, `73-slot-skills-bottom-polymetis-ui.js` | The cards on Hermes's Skills page: `skills:top` and `skills:bottom`. |
| `54-view-skills.css` | All `poly-pm-*` styles. |

## Where the numbers come from

Polymetis's code is imported from the profile's `plugins/polymetis` as its panel contract says: under a package name
of the folder's own, again when a file there changes, never registering a hook. What a Polymetis offers is read by
presence (`state.features`): `explain` (decide.explain), `summary` (report.summary), `parse_mapping`, `scale`,
`turn_id` and `rank`. Without `summary` the report's counts are made here by the same rules (`source: "polytropos"`),
without the comparison and the proposal. Without `explain` and `rank`, Try a message answers 409.

Its files are in the profile's newest `plugin-data/agent-plugin-polymetis-*`: `status.json` (one entry per process
that loaded Polymetis), `live.json` (turns that run now, and open sessions), `decisions.jsonl` and `.1` (the log) and
`index-<platform>.json` (the skills Hermes listed). They hold names, scores, counts and hashes, never message text.

## Routes

All under `/api/plugins/polytropos`, all with `Cache-Control: no-store`. A failure answers a sentence in `detail`:
400 for a value the route refuses, 409 when Polymetis cannot answer for this profile (not installed, code that cannot
be read or rank, a file another process holds), 500 when Polymetis's own code failed. Never a traceback, never a value
from a file.

| Route | Answer |
|---|---|
| `GET /polymetis/state` | `installed`, `install {command, enable, disable}`, `platforms [{name, label}]`, `levels`, `defaults`, `enabled`, `mode` (`off`, `watch`, `tips`, `local`, `both`); when installed also `version`, `importable`, `features`, `settings` (config.yaml's, over the defaults), `effective` (as Polymetis reads them), `problems [{key, message, source, fix}]`, `ablation`, `gateway {running, loaded, version, loaded_at, serving, log, stale}`, `log {on, folder, last, bytes}`, `open_sessions {total, busy, arms, levels}`, `router {installed, default}`, `index {platforms, skills}`, `errors` (Polymetis's lines in Hermes's errors.log, last 3 days). |
| `GET /polymetis/decisions?days=7&skip=0&limit=50` | `{rows, more, total, running, days, facets {platforms, outcomes, arms}}`, newest first: running turns, then the log. Filters: `platform`, `level` (`none`, `lean`, `full`, `undecided`), `tip` (`sent`, `not_sent`, `none`), `loaded` (`yes`, `no`), `outcome` (an outcome, or `running`), `arm` (`normal`, `ablation`, `none`), `skill`. A row has the log's fields that it holds, `live`, `key`, `requests` (up to 10 trace lines with `local`; `null` without a turn id) and, when live, `route {phase, running, tier, slot, local, via, updated}`. |
| `GET /polymetis/report?days=30` | `{days, source, summary, extras, log_lines}`. `summary` is report.summary's (Polymetis's panel contract); `extras` adds `level_reasons`, `tokens_by_level`, `tokens_by_variant`, `per_day [{day, turns, tips, loaded}]` and `best_scores {width, bins [{from, to, turns}]}`. |
| `GET /polymetis/skills?days=30` | `{days, skills, index_files, installed, features}`; a skill has `name`, `category`, `description`, `platforms`, `in_index`, `pinned`, `blocked`, `pin_without_effect`, `disabled_in_hermes`, `candidate`, `tipped`, `would_tip`, `loaded`, `last_loaded`, `scores` (the last 20). |
| `GET /polymetis/files` | `{folder, files [{name, bytes, modified, kind}]}`, kind `log`, `index`, `status` or `other`. |
| `POST /polymetis/explain` | Body `{message (1 to 4,000 characters), platform?, min_score? (0 to 1000), max_tips? (0 to 5)}`. explain()'s answer plus `index` (`all` or the platform), `index_skills`, `problems` and `can_explain`. The message is not logged, stored or repeated in an error. |

Settings are written through the existing `PUT /settings/polymetis`, which saves only the keys sent, as Polymetis
checks them. The experiment is the key `ablation {share 0 to 1, until "YYYY-MM-DD" or null}`; Stop sends share 0.

### A decision and its requests

Polymetis logs `turn_id`, the first 16 hex digits of the SHA-256 of Hermes's turn id; the router's trace lines carry
the turn id itself. `requests` joins them. A running turn gets `route` from the router's turn files by the same hash
(`docs/dev/live.md`). The other way, from a routing log row to its decision, is not built: it needs the log view.

### The experiment's state

`ablation.state` comes from config.yaml first, then the gateway's entry: `off` (no share), `ended` (its last day has
passed), `running` (the gateway runs it), `waiting` (set, and a gateway runs that loaded Polymetis before), `set` (no
gateway runs). `ready` is the gateway's `ablation_ready`: true after an end or a stop means the gateway still copies
each request until it loads Polymetis again, so the view offers `hermes gateway restart`.

### A problem's fix

`fix` is one of `{quote_until: day}` (the view saves the date as a string), `{action, label, command}` (a server
action, else its command), `{command, note}`, or `{view: "settings"}`.

## Actions

| Id | Does | Off when |
|---|---|---|
| `polymetis.install` | `hermes plugins install Lil-Clanky/polymetis --enable` (asks first) | installed, or git is missing |
| `polymetis.enable` | `hermes plugins enable polymetis` | not installed, or on |
| `polymetis.disable` | `hermes plugins disable polymetis` (asks first) | not installed, or off |
| `polymetis.reload` | Hermes's `reload_running_gateway()`, labelled Start now (asks first) | off, or a Hermes without it |
| `polymetis.clear_decisions` | deletes `decisions.jsonl`, `.1` and `live.json` (asks first) | no log |

The fix "Make the router the default model" calls `router.make_default`, the router's own action.

## The page

- The view polls the state every 15 s, the first page of decisions every 5 s, the report and the skills every 60 s.
  Show older decisions asks the next page; a new first page keeps the older rows shown, unless none of it is left.
- Every save goes out at once (`PmSave`): only the keys it changes, a toast, and the state read again. The settings
  section is the one place with a draft; it never holds the experiment.
- Turn off in Hermes uses `SDK.api.toggleSkill`, then `getSkills` to see whether Hermes kept an essential skill on.
  Without `SDK.api` the card shows `hermes config edit` instead.
- Numbers and dates use `document.documentElement.lang`, which Hermes sets to the dashboard's language.

## Tests

`tests/test_p2_polymetis_ui_panel.py` and `_api.py` run against a small stand-in for Polymetis's code;
`tests/smoke/polymetis-ui.js` renders every part with its empty, error and loading states.
