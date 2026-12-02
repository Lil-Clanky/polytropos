# Onboarding: the Setup view and the welcome dialog

Work package p2-onboarding. The first-run checklist in the tab's **Setup** view, the welcome dialog in Hermes's `overlay`
slot, and the Overview's Setup card.

| Part | Where |
|---|---|
| State and checklist | `plugins/polytropos/onboarding.py` |
| Routes | `plugins/polytropos/dashboard/plugin_api.py`, between `# --- p2-onboarding` and `# --- end p2-onboarding` |
| Setup view, Overview card | `plugins/polytropos/dashboard/src/58-view-onboarding.js` and `.css` |
| Welcome dialog | `plugins/polytropos/dashboard/src/73-slot-onboarding.js` and `.css`; `overlay` in `manifest.json` |
| Tests | `tests/test_p2_onboarding_state.py`, `tests/test_p2_onboarding_checklist.py`, `tests/smoke/onboarding.js` |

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
  for a step the user checks by hand (`desktop`: Hermes Desktop keeps its plugin switches to itself). `null` in a PUT
  takes a mark away.
- A file that cannot be read loads as `seen` without marks, so a broken file never brings the welcome back on every page.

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
- `command`, `command_note`: the same by hand, shown when this server lists none of `actions` as available.
- `link`: `{"view", "label", "href"?, "loopback_only"?}`. The view shows the tab's view when it has one, else `href`
  (FreeLLMAPI's own page, `http` or `https` only) in a new tab.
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

`level_action` is `{"id": "ponytail.set_level", "label", "arg", "restart": true}` when this install registers
`ponytail.set_level` with an argument whose allowed values include the levels; `arg` is that argument's name. Without
it, `null`, and the view offers `level_command`.

## The steps and their actions

| Step | Done when | Action ids | Command |
|---|---|---|---|
| `freellmapi` | FreeLLMAPI answers | the health's fix: `freellmapi.start`, `freellmapi.restart`, `freellmapi.repoint`, `freellmapi.install_store`; `install.freellmapi` off Windows | `hermes polytropos service start` or `restart` (managed), `hermes polytropos install --only freellmapi` |
| `key` | the profile has the key and providers answer | `freellmapi.connect` (the health's fix) | `hermes config set FREELLMAPI_API_KEY <key>` |
| `router` | `model.provider` is `polytropos-router` | `router.make_default` | `hermes polytropos default` |
| `local` | a route holds a model of a local upstream | `ollama.add_local`, `llamacpp.add_local` | `hermes config edit`, or `ollama serve` when its Ollama is down |
| `memory` | `memory.provider` is set | `install.memory` (restart) | `hermes polytropos install --only memory` |
| `savers` | ponytail, rtk and graphify are in place | `ponytail.install` (restart), `ponytail.set_level` (restart), `install.rtk` (restart), `install.graphify`, `graphify.build` | their `install --only` commands, `hermes plugins enable rtk-rewrite`, `graphify update` |
| `privacy` | none of `OFF_BY_DEFAULT` is on | `freellmapi.privacy_default`; `freellmapi.connect` for `client_profile_key` | |
| `desktop` | marked done | | |
| `login` (Windows) | FreeLLMAPI starts at sign-in | `freellmapi.login_start` | the tray icon's switch (`LOGIN_START_HOW`) for the `.exe` |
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
- Slot `overlay`, `OnbWelcome`: polls `GET /onboarding` (every 10 minutes) and shows the welcome while `state` is
  `new`. Set up saves `seen` and opens `?view=setup`; Later, Escape and the close button save `skipped`. After a save
  that failed, Close hides it until the page loads again. Show the welcome again shows it without saving anything.
  With the SDK's `Dialog`, `DialogContent`, `DialogTitle` and `DialogDescription` it is Hermes's own modal dialog
  (content class `poly poly-onb-dialog`); without them a non-modal panel in the corner (`role="dialog"`,
  `aria-modal="false"`) that takes focus once.
- Top-level names start with `Onb`, classes with `poly-onb-`. `OnbReplay.subs` is how the summary reaches the dialog.

## Known limits

- Under reduced motion every animation of the tab is off, but Hermes's own dialog backdrop still fades in for about
  150 ms: it is Hermes's element, outside `.poly`.
- ponytail's level is what the dashboard's process reads (its environment, then ponytail's config.json). A gateway
  started with another `PONYTAIL_DEFAULT_MODE` may use another level until it restarts.
- No link to Hermes's `/chat`: that page exists only when the embedded chat is on. The done step points to the routing
  log instead.
