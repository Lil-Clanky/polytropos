# Onboarding: the Setup view and the welcome dialog

Work package p2-onboarding. The first-run checklist in the tab's **Setup** view, the welcome dialog in Hermes's `overlay`
slot, a reminder above Hermes's pages after Later (`pre-main` slot), the Overview's Setup card, and in Hermes Desktop a
line above the composer, a Setup tab and a welcome on the Polytropos page.

| Part | Where |
|---|---|
| State and checklist | `plugins/polytropos/onboarding.py` |
| Routes | `plugins/polytropos/dashboard/plugin_api.py`, between `# --- p2-onboarding` and `# --- end p2-onboarding` |
| Setup view, Overview card | `plugins/polytropos/dashboard/src/58-view-onboarding.js` and `.css` |
| Welcome dialog, reminder | `plugins/polytropos/dashboard/src/73-slot-onboarding.js` and `.css`; `overlay` and `pre-main` in `manifest.json` |
| Hermes Desktop | `plugins/polytropos/desktop/src/85-onboarding.js` |
| Tests | `tests/test_p2_onboarding_state.py`, `tests/test_p2_onboarding_checklist.py`, `tests/smoke/onboarding.js`, `tests/test_p2_onboarding_desktop.py` with `tests/data/desktop/p2-onboarding.mjs` and `p2-onboarding-setup.mjs` |

No action of its own: Skip, Mark as done and Finish setup are writes of the state file, and every step that changes
something runs another package's action by its id.

## Routes

All three serve the profile of the request, like every route of the tab.

| Route | Answer |
|---|---|
| `GET /onboarding` | `{"state", "marks", "updated"}` |
| `PUT /onboarding` | Body `{"state": ...}`, `{"marks": {...}}` or both, nothing else. Answers like the GET. Any other body is a 400 and a file that cannot be written a 500, both `{"error": msg, "detail": msg}`; the message never repeats what was sent |
| `GET /onboarding/checklist` | The GET's answer plus `platform`, `steps` and `counts` (`{"ready", "total"}`) |

The checklist is made on each request from `/status` (cached 10 s, and forgotten after each action) and `parts.view()`
(program versions cached 5 minutes). When `/status` fails the steps that need it are `unknown`; when the parts list
fails only the savers step is.

## The state file

`<HERMES_HOME>/plugin-data/polytropos/onboarding.json`, written to a temporary file in the same folder and renamed over
the old one.

```json
{"state": "seen", "marks": {"local": "skipped", "desktop": "done"}, "updated": 1764660000.0}
```

- `state`: `new` (no file yet: the welcome shows), `seen` (its Set up), `skipped` (its Later), `done` (Finish setup).
- `marks`: an optional step (`local`, `memory`, `savers`, `privacy`, `desktop`, `login`) to `"skipped"`; `"done"` only
  for a step the user checks by hand (`desktop`: Hermes Desktop keeps its plugin switches to itself, so its half marks
  it while it runs, see Hermes Desktop below). `null` in a PUT takes a mark away.
- A file that cannot be read loads as `seen` without marks, so a broken file never brings the welcome back on every page.
- Reads take the same lock as writes: on Windows `os.replace` fails while another thread has the file open.

## A step

```json
{"id": "router", "title": "The router is the default model", "state": "todo", "detail": "...",
 "optional": false, "by_hand": false, "mark": null, "warning": null,
 "actions": [{"id": "router.make_default", "label": "Make it the default", "restart": false}],
 "command": "hermes polytropos default", "command_note": null, "link": null}
```

- `state`: `ok`, `todo`, `wait` (an earlier step comes first), `skipped` (by its mark), `unknown` (the check failed;
  the step's command is then `hermes polytropos doctor`) or `na` (not for this machine). A mark changes the state only
  while the live state is not `ok`; the step keeps `mark` either way.
- `actions`: what completes the step, in the order to offer. `restart` is true for an action whose change the gateway
  loads on its next start.
- `command`, `command_note`: the same by hand, shown when this server lists none of `actions` as available, and after
  one of them failed, as "or by hand". A step without actions whose `link` names a view of this tab is done in that view,
  so its command shows only while the tab lacks the view.
- `link`: `{"view", "label", "href"?, "loopback_only"?}`. The view shows the tab's view when it has one, else `href`
  (FreeLLMAPI's own page, `http` or `https` only) in a new tab, else nothing. The key step links to the `freellmapi` view
  (p2-freellmapi-ui) with FreeLLMAPI's dashboard as `href` while the key is missing or refused, because Connect can need
  a sign-in to FreeLLMAPI first; and with its keys page while no provider answers.
- `warning`: a sentence the view shows in a warning box ([75]: FreeLLMAPI's Connect Hermes replaced the router).
- `counts.ready` counts the steps, without `done`, whose state is `ok`, `skipped` or `na`; `counts.total` the steps
  without `done`.

Extra fields per step:

| Step | Fields |
|---|---|
| `savers` | `items`: three steps of their own shape, `ponytail`, `rtk` and `graphify`. An installed ponytail adds `level`, `levels`, `level_source` (`PONYTAIL_DEFAULT_MODE`, the config.json path, or `ponytail's default`), `level_command` (with `{level}`) and `level_action` |
| `privacy` | `providers`: `{id, name, logs, trains, human_review, note, off_by_default, on}` for each provider of `freellmapi_providers.PRIVACY`; `on` is known only for `OFF_BY_DEFAULT` and only with the unified key. `skip_label` |
| `desktop` | `skip_label` |
| `done` | `open` (steps not ready) and `last_turn` (`router.last_trace`) |

`level_action` is `{"id": "ponytail.set_level", "label", "arg", "restart": false}` when this install registers
`ponytail.set_level` with an argument whose allowed values include the levels; `arg` is that argument's name. Without
it, `null`, and the view offers `level_command`. The level applies from the next turn without a restart: ponytail reads
its config.json on every turn, as docs/dev/ponytail.md says under The action.

The level is the one this profile's gateway reads when it starts. `ponytail_env(home, environ)` gives
`doctor.ponytail_mode` its environment: `PONYTAIL_DEFAULT_MODE` from `<home>/.env` (the value's first word, without
quotes or a comment after it), where `hermes config set` writes it, and `XDG_CONFIG_HOME` and
`APPDATA` from this process, which find ponytail's config.json, where `ponytail.set_level` writes `defaultMode`. This process's own `PONYTAIL_DEFAULT_MODE` never counts:
one dashboard serves every profile, and that value came from the profile it started in. A ponytail that is installed but
turned off (`enabled: false` in the parts list) is `todo` with `hermes plugins enable ponytail`.

## The steps and their actions

| Step | Done when | Action ids | Command |
|---|---|---|---|
| `freellmapi` | FreeLLMAPI answers | the health's fix: `freellmapi.start`, `freellmapi.restart`, `freellmapi.repoint`, `freellmapi.install_store`; `install.freellmapi` off Windows | `hermes polytropos service start` or `restart` (managed), `hermes polytropos install --only freellmapi` |
| `key` | the profile has the key and providers answer | `freellmapi.connect` (the health's fix) | `hermes config set FREELLMAPI_API_KEY <key>` |
| `router` | `model.provider` is `polytropos-router` | `router.make_default` | `hermes polytropos default` |
| `local` | a route holds a model of a local upstream | `ollama.add_local`, `llamacpp.add_local` | `hermes config edit`, or `ollama serve` when its Ollama is down |
| `memory` | `memory.provider` is set | `install.memory` (restart) | `hermes polytropos install --only memory` |
| `savers` | ponytail, rtk and graphify are in place | `ponytail.install` (restart), `ponytail.set_level`, `install.rtk` (restart), `install.graphify` | their `install --only` commands, `hermes plugins enable ponytail`, `hermes plugins enable rtk-rewrite`, `graphify update` |
| `privacy` | none of `OFF_BY_DEFAULT` is on | `freellmapi.privacy_default`; `freellmapi.connect` for `client_profile_key` | |
| `desktop` | marked done, by the user or by the Desktop half | | |
| `login` (Windows) | FreeLLMAPI starts at sign-in | `freellmapi.login_start` | the tray icon's switch (`LOGIN_START_HOW`) for the `.exe`; `hermes polytropos doctor` when the start at login could not be read |

An installed graphify has no action here: `graphify.build` needs `{"project": id}`, and the projects are listed in the
Token savers view (`savers`, p2-rtk-graphify), so its link leads there. `graphify update` in a project's folder is the
command while the tab lacks that view.
| `done` | Finish setup | | |

The view posts `{"args": {}}` to each, except `ponytail.set_level`, which gets `{"args": {<arg>: <level>}}`. It runs an
action only through its entry of `GET /actions` with `available: true`, like every action button of the tab: while
`/actions` loads the buttons stay off; an entry that may not run shows its `why` and the command; an id the server does
not list, or a server without `/actions`, shows the command. After an action's job ends the view asks for the checklist,
`/actions` and `/status` again.

## Dashboard

- View `setup`, label Setup, order 85, in the nav. With `state` `done` it shows the All set summary: each step in a line,
  the steps that need a look now with their fix, Open the routing log, Show the checklist and Show the welcome again.
- Overview card `setup`, order 5: how many steps are ready, the next one, and Open Setup. It is left out while the
  checklist does not answer, once `state` is `done`, and when every step is ready.
- Restart gateway: after an action with `restart: true` ended well, the step offers Restart gateway. It asks first
  (`ConfirmDialog`: running chats stop), then calls Hermes's own `SDK.api.restartGateway()` and follows
  `SDK.api.getActionStatus("gateway-restart", 5)` every 1.5 s, at most 80 times, as Hermes's pages do; the end is a
  notification, an exit code other than 0 an error line, and the checklist is asked again. A Hermes whose SDK lacks
  `api.restartGateway` gets the command `hermes gateway restart` instead.
- rtk set up: "Saved so far" from `GET /rtk?days=7`, with whose turns that counts (`scope`: the machine, or this profile
  with the per-profile ledger on). graphify set up: how many of the projects Hermes knows for this profile have a graph,
  from `GET /graphify`. Both routes are p2-rtk-graphify's: on a 404 nothing shows, another failure is a line.
- Slot `overlay`, `OnbWelcome`: polls `GET /onboarding` (every 10 minutes) and shows the welcome while `state` is
  `new`. Set up saves `seen` and opens `?view=setup`; Later, Escape and the close button save `skipped`. After a save
  that failed, Close hides it until the page loads again. Show the welcome again shows it without saving anything.
  With the SDK's `Dialog`, `DialogContent`, `DialogTitle` and `DialogDescription` it is Hermes's own modal dialog
  (content class `poly poly-onb-dialog`); without them a non-modal panel in the corner (`role="dialog"`,
  `aria-modal="false"`) that takes focus once.
- Slot `pre-main`, `OnbReminder`: after Later, a line above every page of the dashboard but this tab, which has its
  Setup card. It polls `GET /onboarding` (every 10 minutes) and, only while `state` is `skipped`, the checklist (every
  5 minutes); it shows while `counts.ready < counts.total`: the steps done, the next one, Open Setup, and Don't remind
  me, which saves `done` like Finish setup (the Setup view then shows All set with what still needs a look). A save
  that failed is an error line. Hermes keeps one component per plugin and slot, and `sessions:top`, `header-banner` and
  `header-right` hold other packages' cards (p2-live-ui, p2-freellmapi-ui, the foundation), so it sits in `pre-main`.
- Top-level names start with `Onb`, classes with `poly-onb-`. `OnbReplay.subs` is how the summary reaches the dialog.
- `manifest.json` lists `"slots": ["analytics:top", "skills:top", "header-right", "overlay", "pre-main"]` on this branch.
  Other phase 2 branches add `env:top`, `header-banner`, `chat:top`, `sessions:top` and `plugins:top` to the same line:
  at the merge it is the union.

## Hermes Desktop

`desktop/src/85-onboarding.js`: a `composer.top` contribution with id `onboarding`, beside other `composer.top` parts,
and the Polytropos page's Setup tab and welcome (`DkSetupView`, `DkOnbWelcome`, which `50-page.js` renders).

- The half running is the `desktop` step. A tick after it starts, and when a composer shows (at most every 5 minutes per
  profile and connection), it asks `GET /onboarding/checklist` for the profile the Desktop shows. While that step lacks
  a `done` mark it saves `{"marks": {"desktop": "done"}}`; when the first check after the half starts does so, it opens
  the Polytropos page (`/polytropos`) once, at Setup, or at Overview when `state` is `done`. Later marks, after a
  switch of profile for instance, open nothing.
- The line shows while `state` is `new` or `skipped` and `counts.ready < counts.total`: "Polytropos setup: R of N steps
  done. Next: <title>.", Open Setup (the page at its Setup tab) and Don't remind me (saves `done`; a failure is a
  notification).
- The welcome stands above the page's tabs while `state` is `new`: the web dashboard's three lines (`ONB_LINES`, kept
  equal to `OnbLines` by the test), Set up (saves `seen`, then selects Setup) and Later (saves `skipped`); a failed save
  says why in an alert. These are the web dialog's answers, so whichever place answers first, the other stops asking.
  It has no fan animation: the Desktop's SDK has no dialog.
- The Setup tab polls `GET /onboarding/checklist` and `GET /actions` every 15 s while shown: "R of N steps done", each
  step as a row with its state in words (`ONB_WORD`) beside a dot, its detail and warning, and the first of its actions
  that `GET /actions` lets run here, through the page's `DkFix` (the command to copy when this server lacks the action,
  the reason when it may not run). An action with `restart` adds "Takes effect when the gateway starts again:" with
  `hermes gateway restart` to copy: the Desktop's SDK cannot restart the gateway. A link opens FreeLLMAPI's page
  (`href`), a tab of the page, or the web dashboard's view. Optional steps have Skip (or `skip_label`), Mark as done
  for `by_hand`, and Undo; the savers' items show as nested rows; the done step has Finish setup. Every write goes
  through `onbSave`: PUT /onboarding, then the checklist again. ponytail's level picker and the providers table stay in
  the web dashboard.
- An answer for another profile or connection, or for a plugin turned off since, is dropped. A checklist that cannot be
  read shows no line: the status bar item says when Polytropos cannot be reached.
- No interval or listener of its own, only the one `ctx.setTimeout` as it starts; names start with `onb`/`Onb`/`ONB_`,
  and the page's with `DkOnb`/`DkSetup`.

## Known limits

- Under reduced motion every animation of the tab is off, but Hermes's own dialog backdrop still fades in for about
  150 ms: it is Hermes's element, outside `.poly`.
- ponytail's level comes from the profile's `.env` and ponytail's config.json. A gateway that has
  `PONYTAIL_DEFAULT_MODE` in its environment from elsewhere (a shell export, a service file) uses that, and a gateway
  that has not restarted since a change uses the old level; neither shows here. `parts.py` (`_ponytail`, the parts
  list's note) still reads the level from the dashboard's own environment; `doctor.ponytail_mode(sys.platform,
  onboarding.ponytail_env(home))` would make it the profile's, but `onboarding` imports `parts`, so the helper would move
  to `doctor.py` first. Left to that file's owner.
- The Desktop's line can be up to 5 minutes behind what was done in the web dashboard.
- Taking the `desktop` mark away in the web dashboard while the Desktop half runs is undone at its next check, and if
  that check is the first after a start, the Polytropos page opens once more.
- No link to Hermes's `/chat`: that page exists only when the embedded chat is on. The done step points to the routing
  log instead.
