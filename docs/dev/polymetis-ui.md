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
| `60-polymetis-ui-skills.js` | The skill table, joined with Hermes's own list of skills, and `PmUnused`, the skills no turn loaded. |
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
| `GET /polymetis/state` | `installed`, `install {command, enable, disable}`, `platforms [{name, label}]`, `levels`, `defaults`, `enabled`, `mode` (`off`, `watch`, `tips`, `local`, `both`); when installed also `version`, `importable`, `update` (the command that moves Polymetis: `hermes plugins update polymetis`, or the pack install when Hermes's record pins it), `features`, `settings` (config.yaml's, over the defaults), `effective` (as Polymetis reads them), `problems [{key, message, source, fix}]`, `ablation`, `gateway {running, loaded, version, loaded_at, serving, log, stale}`, `log {on, folder, last, bytes}`, `open_sessions {total, busy, arms, levels}`, `router {installed, default}`, `index {platforms, skills}`, `errors` (Polymetis's lines in Hermes's errors.log, last 3 days). |
| `GET /polymetis/decisions?days=7&skip=0&limit=50` | `{rows, more, total, running, days, facets {platforms, outcomes, arms}}`, newest first: running turns, then the log. Filters: `platform`, `level` (`none`, `lean`, `full`, `undecided`), `tip` (`sent`, `not_sent`, `none`), `loaded` (`yes`, `no`), `outcome` (an outcome, or `running`), `arm` (`normal`, `ablation`, `none`), `skill`. A row has the log's fields that it holds, `live`, `key`, `requests` (up to 10 trace lines with `local` and `on_first_page`; `null` without a turn id) and, when live, `route {phase, running, tier, slot, local, via, updated}`. `answered_by` is a list of up to 3 names, `[]` while a turn runs: for a finished turn with requests in the routing log, the models that answered them in order (`served_by` when it names a model, else `slot`); else Polymetis's own, the response's model (`auto` behind the router). The requests are kept until the routing log or the profile's `config.yaml` changes, so each `local` follows the router's upstreams. |
| `GET /polymetis/report?days=30` | `{days, source, summary, extras, log_lines}`. `summary` is report.summary's (Polymetis's panel contract); `extras` adds `level_reasons`, `tokens_by_level`, `tokens_by_variant`, `per_day [{day, turns, tips, loaded}]` and `best_scores {width, bins [{from, to, turns}]}`. |
| `GET /polymetis/skills?days=30` | `{days, skills, index_files, installed, features}`; a skill has `name`, `category`, `description`, `platforms`, `in_index`, `pinned`, `blocked`, `pin_without_effect`, `disabled_in_hermes`, `candidate`, `tipped`, `would_tip`, `loaded`, `last_loaded`, `scores` (the last 20). |
| `GET /polymetis/files` | `{folder, files [{name, bytes, modified, kind}]}`, kind `log`, `index`, `status` or `other`. |
| `POST /polymetis/explain` | Body `{message (1 to 4,000 characters), platform?, min_score? (0 to 1000), max_tips? (0 to 5)}`. explain()'s answer plus `index` (`all` or the platform), `index_skills`, `problems` and `can_explain`. The message is not logged, stored or repeated in an error. |

Settings are written through the existing `PUT /settings/polymetis`, which saves only the keys sent, as Polymetis
checks them. The experiment is the key `ablation {share 0 to 1, until "YYYY-MM-DD" or null}`; Stop sends share 0.

### A decision and its requests

Polymetis logs `turn_id`, the first 16 hex digits of the SHA-256 of Hermes's turn id; the router's trace lines carry
the turn id itself. `requests` joins them. A running turn gets `route` from the router's turn files by the same hash
(`docs/dev/live.md`). `on_first_page` is true for a trace line among the routing log's newest 50, the page that
`51-view-log.js` loads (`LOG_PAGE`): only those open there through the shell's `openRow`, so Open in the routing log
shows for them alone, and an older request says to page back in the log. The other way, from a routing log row to its
decision, is not built: it needs the log view, as does opening an older request there.

### The experiment's state

`ablation.state` comes from config.yaml first, then Polymetis's own reading of it, then the gateway's entry: `off`
(config.yaml sets no share), `refused` (it sets one, but Polymetis reads no share above 0: a settings problem on an
`ablation` key other than the quotes drops the share, and Polymetis runs no ablation), `ended` (its last day has
passed), `running` (the gateway runs it), `waiting` (set, and a gateway runs that loaded Polymetis before), `set` (no
gateway runs). `configured` is true whenever config.yaml sets a share, also one Polymetis refuses; `share` and `until`
are config.yaml's, so the form shows what is there. `problem` is the refusing problems, joined, for `refused` only.
`ready` is the gateway's `ablation_ready`: true after an end or a stop means the gateway still copies each request
until it loads Polymetis again, so the view offers Restart gateway (`RestartGateway`; `hermes gateway restart` without
Hermes's API), as its note on a gateway that runs older Polymetis code does. A refused experiment saves as it is: the
save writes `share` and `until` alone.

### A problem's fix

`fix` is one of `{quote_until: day}` (the view saves the date as a string), `{action, label, command}` (a server
action, else its command), `{command, note}`, `{place: "experiment"}` (a problem on an `ablation` key: the view's
Experiment card, since Settings never holds the experiment), or `{view: "settings"}`.

## Actions

| Id | Does | Off when |
|---|---|---|
| `polymetis.install` | `hermes plugins install Lil-Clanky/polymetis --enable` (asks first) | installed, or git is missing |
| `polymetis.enable` | `hermes plugins enable polymetis` | not installed, or on |
| `polymetis.disable` | `hermes plugins disable polymetis` (asks first) | not installed, or off |
| `polymetis.reload` | Hermes's `reload_running_gateway()`, labelled Start now (asks first) | off, or a Hermes without it |
| `polymetis.clear_decisions` | deletes `decisions.jsonl`, `.1` and `live.json` (asks first) | no log |

The fix "Make the router the default model" calls `router.make_default`, the router's own action.

`polymetis.install` still installs without `--ref`, on purpose: Hermes marks a `--ref` install as pinned, and
`hermes plugins update polymetis` refuses a pinned plugin. A pack install pins Polymetis, though, so the view and the
doctor take the update command from Hermes's install record (`state().install.update`, `{command, note}` from
`update_command`, the rule of `parts._followed`): `hermes plugins pack install --force polytropos/hermes-pack.yaml` with a note for
a pinned record outside the catalog, else `hermes plugins update polymetis`. Code that cannot be read gets
`install.reinstall`, `hermes plugins install Lil-Clanky/polymetis --force`, which keeps a pack pin and re-clones an
unpinned install. The pin in `hermes-pack.yaml` is not readable at run time: a pack install copies only the plugin
folders. And `doctor.check_plugins` weighs only Polytropos's own plugins and those `versions.lock` names (ponytail,
superpowers), not Polymetis, so no warning follows from an unpinned install.

## The page

- The view polls the state every 15 s, the first page of decisions every 5 s, the report and the skills every 60 s.
  Show older decisions asks the next page; a new first page keeps the older rows shown, unless none of it is left.
- Every save goes out at once (`PmSave`): only the keys it changes, a toast, and the state read again. The settings
  section is the one place with a draft; it never holds the experiment.
- The skill table joins Hermes's own list, `SDK.api.getSkills()` (`name`, `category`, `description`, `enabled`; Hermes's
  client adds the profile), to the server's rows by name, so every skill Hermes has gets a row, with zero counts when
  no turn ranked it. A row's `hermes` is `on` or `off` from Hermes's `enabled`; the per-platform `disabled_in_hermes`
  stays the server's. Once Hermes's list is known it decides: a pin works only for a skill Hermes has on (the index it
  sends holds those), and a pinned or blocked name it lacks says "no such skill in Hermes". Before that, the saved
  index decides, and such a name says "not in the skill index". A failed `getSkills` shows its error over the server's
  rows; without `SDK.api` the table is the server's alone, with its empty state.
- Turn off in Hermes (and Turn on) uses `SDK.api.toggleSkill`, then `getSkills` to see whether Hermes kept an essential
  skill on (`PmToggleSkill`); a failed recheck counts as off, since the toggle itself worked. The table offers it per
  row of a skill Hermes lists, and `PmUnused` per skill no turn loaded. Without `SDK.api` the card shows
  `hermes config edit` instead.
- Show SKILL.md opens a row under the skill with `SDK.api.getSkillContent(name)`: its path and its text, in a focusable
  block that scrolls, with its loading and error states. Only for a skill Hermes lists.
- Settings' Pin and Block suggest the skills Hermes has on (`PmKnownSkills`; the saved index's names until Hermes's
  list is known), and say when a pinned or blocked name is off in Hermes.
- Numbers and dates use `document.documentElement.lang`, which Hermes sets to the dashboard's language.

## After the merge

README.md keeps the base's Skills bullet next to the new Polymetis bullet, so that a union merge of README.md adds
the new one cleanly. Delete the old `- **Skills.** What Polymetis chose: ...` bullet once the branches are merged.

## Tests

`tests/test_p2_polymetis_ui_panel.py` and `_api.py` run against a small stand-in for Polymetis's code;
`tests/smoke/polymetis-ui.js` renders every part with its empty, error and loading states.
