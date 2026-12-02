# The Desktop half

Hermes Desktop (`apps/desktop` in Hermes) does not show the web dashboard's plugin tabs. A plugin reaches the Desktop
with a second, separate half: `plugins/<name>/desktop/plugin.js`. This page is the contract for Polytropos's half:
how the Desktop finds and loads it, what it may use, how ours is built and tested, and what differs between the
Hermes the owner runs (v0.23.3) and Hermes main.

Everything here was read from Hermes's source: v0.23.3 as installed, and main at the time of writing. Nothing ran
in a real Desktop. The last section lists what could not be confirmed.

## What the half does today

| Part | Where | What it shows or does |
|---|---|---|
| Page | `routes` at `/polytropos`, with a `sidebar.nav` row | Six views as tabs (`DkTab`): Now (the live turns with their routes), Overview (the health checks from `GET /status`, what needs attention from `GET /attention` with its fixes, today's split, the last route, the doctor's last run, the versions), Routing log, Models, FreeLLMAPI and Setup (the first-run checklist, with the welcome above the tabs while it is not answered; docs/dev/onboarding.md). Buttons: Refresh, Run doctor, Memory graph (`SDK.host.revealPane("polytropos:memory-graph")`, when the Desktop has it), Settings (`/settings?tab=plugins&plugin=polytropos`, when the Desktop has settings pages), and "Open in dashboard" where the web dashboard has more. |
| Status bar item | `statusBar.right` | A dot and a few words: while a turn runs `Polytropos: <its step>`, otherwise `Polytropos ok · 80% local today`, the worst fault by name (`FreeLLMAPI down`, `Ollama down`, `Router not installed`, ...), or `Polytropos unreachable` / `not loaded` / `error`. Its menu has the step now, the checks, today's split, the last route, the two lowest free quota pools, the `POLY.menuRows`, and Open Polytropos, Open the routing log and Run Polytropos doctor. Users can hide it with a right-click on the bar. |
| Settings page | `registerSettingsPage` | The router's switches `show_steps`, `save_traces`, `memory_to_cloud` and `ponytail_local` (`GET /settings`, `PUT /settings/router`), the routes read-only, Polymetis's switches and numbers when it is installed (`PUT /settings/polymetis`) with its lists read-only, which settings the Desktop changes itself (memory guard and keep awake in the Agent settings that Hermes adds under this page from plugin.yaml; the FreeLLMAPI key on Settings, Providers, API keys, the Polytropos router's card) and where the others live. |
| Palette | `palette` | Open Polytropos; Run Polytropos doctor (`POST /doctor`); Open Polytropos routing log; Open FreeLLMAPI in Polytropos. |
| Live route | `composer.top` | The turn of this composer's chat, step by step (a row wider than the composer scrolls to its newest step), then folded to one summary line. See [The live parts](#the-live-parts-phase-2). |
| Keep on this machine | `composer.top`, beside the live route | Switches the chat to the router's `local` model and back to `auto`, through the Desktop's confirm dialog when Hermes asks. |
| Model pill and menu | `composer.modelPill`, `modelMenu.row` | `Polytropos · <the model that answered last>` while that is certain for every composer on screen; the router's rows marked local, cloud, local + cloud or no model. |
| Chat list | `sessionRow.trailing` | Where each chat's requests ran: `local`, `cloud` or the local share. |
| Notifications | `ctx.os.notify`, `SDK.host.notify` | FreeLLMAPI down or moved, a free quota pool low, local turns paused by the memory guard; away from the app, one system notification for all of them. |

All data comes from the API in `plugins/polytropos/dashboard/plugin_api.py`, through `ctx.rest`: `GET /status` every
30 seconds, also while the window is hidden so that the notifications reach a minimized Desktop, and `GET /summary`
and `GET /traces?limit=1` too when the page or the status menu opens and at each poll while one is open and the window
is visible. The live parts ask their own routes; see [The live parts](#the-live-parts-phase-2). Which answer shows:

- Each refresh is numbered, and each part (the health; today's split with the last route) shows the newest answer it
  got. An older answer that arrives last is dropped.
- Only `/status` decides the bar's state. When `/summary` or `/traces` fails, its row keeps its last good answer, or
  says "Could not be read".
- The half belongs to the whole app, not to a profile, and `ctx.rest` asks the profile the Desktop shows at each call.
  So when `host.state.profile` or `host.state.connectionId` changes, the view empties at once and asks again a tick
  later, and an answer asked for under another profile or connection is dropped.

When the API cannot be reached, the bar, the menu and the page say why:

| ctx.rest fails with | Shown |
|---|---|
| `404: ...` | The Polytropos API is not loaded in profile `<name>` (the body's `detail` in brackets, unless it is just `Not Found`). Run `hermes -p <name> plugins enable polytropos`, then restart Hermes. `<name>` is `host.state.profile`, `default` when empty; the plugin host answers `plugin 'polytropos' is not enabled in this profile` for a profile without it. |
| another `4xx` or `5xx` | The `detail` (or `error`) of the answer's body. |
| no status at all (no bridge, no backend) | Hermes's backend is not answering; it tries again every 30 seconds. |

## How the Desktop finds, copies and turns on a half

1. A package plugin keeps its half at `<home>/plugins/<name>/desktop/plugin.js`. Ours is
   `plugins/polytropos/desktop/plugin.js`. The plugin's `id` must equal the folder name, `polytropos`, which is also
   the namespace of its API, `/api/plugins/polytropos`.
2. Electron reconciles on every scan of the plugin folder (`desktopPluginsRoot()` in `electron/fs-ipc.ts`, code in
   `electron/desktop-plugins-root.ts`). It copies the whole `desktop/` folder to the app-level
   `<HERMES_HOME>/desktop-plugins/<name>/` and writes a marker there, `.hermes-package.json`, with `package`,
   `source`, `sourceMtimeMs` and, where they apply, `linked`, `repo`, `sha` and `catalogName`. The browser-hosted
   Desktop does the same in Python: `hermes_cli/desktop_plugin_halves.py`.
   - Homes are searched default home first, then the profiles; the first home with the package wins.
   - The copy is refreshed when the source `plugin.js` is newer (a linked package: when its bytes differ), and pruned
     when the source is gone. So `hermes plugins remove` needs no code of its own for the half.
   - The tree may hold no links and must stay under 64 MB. `src/` is copied along; it is never loaded.
3. The marker makes the half opt-in: it stays off until the user turns it on in Capabilities, Plugins. A
   half without a marker follows its own `defaultEnabled` (default on).
4. Hot reload: each loaded `plugin.js` is watched and reloads in place, and the `desktop-plugins` folder is watched
   for new ones (shells without `watchDirectory` poll it every 5 seconds). A CLI install or update writes into
   `<home>/plugins/`, which nothing watches, so a new or updated half shows after a Desktop restart, Capabilities,
   Plugins, Rescan, or the palette's Reload desktop plugins.
5. The 512 KiB limit: a shell without the `readPluginSource` bridge reads plugin files through `readFileText`, which
   stops at 512 KiB. The loader then refuses the plugin with "plugin.js exceeds this shell's 512 KiB read limit". v0.23.3
   and main have `readPluginSource` (16 MiB cap). We stay under 512 KiB anyway; a test checks it.
6. The Python half's API is a separate matter: the Desktop's backend, `hermes serve` (the same server as
   `hermes dashboard`), mounts `/api/plugins/polytropos/` from the dashboard manifest only when `polytropos` is in
   `plugins.enabled`. Without it every call answers 404, which the half reports as "not loaded".

### Install, update and remove

- `hermes plugins install` and the pack install (`hermes_cli/plugin_packs.py`) both go through `_install_plugin_core`
  (`hermes_cli/plugins_cmd_install.py`), which publishes the whole plugin subdirectory to
  `<HERMES_HOME>/plugins/<manifest name>`. The `desktop/` folder goes along. Updates do the same.
- plugin.yaml needs no field for the half. `_LOADABLE_ENTRYPOINTS` in `plugin_validate_desktop.py` lists
  `desktop/plugin.js` beside `__init__.py`.
- The install's security scan (`plugins_install_scan.py`) scans `.js` files as code. A copy of main's scanner found
  nothing in `desktop/`.
- `hermes polytropos install`, `update` and `uninstall` never install the plugins themselves, so they need no change.
  The pack (`hermes-pack.yaml`) pins `plugins/polytropos` at a commit: the half reaches users when that pin moves past
  the commit that adds it.

## The module

`plugin.js` is one plain ES module. The loader (`src/contrib/runtime-loader.ts`):

1. reads the source and checks every import: only `@hermes/plugin-sdk`, `react`, `react/jsx-runtime` and
   `react/jsx-dev-runtime` are allowed, and URL imports are refused. The pattern is
   `(from\s*|import\s*\(\s*|import\s+)(['"])([^'"]+)\2`, matched in code only, not in strings or comments;
2. rewrites each specifier to a blob URL of a shim, `export default m.default ?? m; export const { ...names } = m`,
   built from `window.__HERMES_PLUGIN_SDK__` and `window.__HERMES_REACT__`;
3. imports the blob, with a 10 second deadline for evaluation;
4. checks the default export: an object with a string `id` and a `register` function (`HermesPlugin` in
   `src/contrib/plugin.ts`: `id`, `name`, `description`, `defaultEnabled`, `capabilities`, `register`);
5. calls `register(ctx)`, once.

A named import of something the SDK does not export fails the whole module. We import the SDK as a namespace,
`import * as HermesSDK`, so a missing export is just `undefined`, and feature-detect what may be missing
(`ctx.registerSettingsPage?.(...)`).

`hermes plugins validate` lints the root `plugin.js` and every `*.js` under `desktop/` (so `src/` too) with
`hermes_cli/plugin_validate_desktop.py`. It refuses `eval(`, `new Function(`, `import(` of anything but the SDK or
React, URL imports, creating `script` elements, `document.querySelector` and the like on `[data-slot|tour|sidebar|testid`
selectors, `.observe(document.body, { childList | subtree })` and reaching into a webview. It warns about
`window.hermesDesktop` and other `data-*` app markup selectors. Our files pass the v0.23.3 and main versions.

## How ours is built

`python scripts/build_desktop.py` joins `plugins/polytropos/desktop/src/*.js` in file-name order into
`plugins/polytropos/desktop/plugin.js`, in the style of `scripts/build_dashboard.py`. `--check` exits 1 when the
file is not what the sources make (CI and the tests run it); a src file the build refuses exits 2 with the reason.
The build writes the only two imports and the only export:

```js
// Generated by scripts/build_desktop.py from plugins/polytropos/desktop/src. Do not edit by hand.
import HermesReact from "react";
import * as HermesSDK from "@hermes/plugin-sdk";
// ... the src files ...
export default plugin;
```

So a src file never has an `import` or `export` line; the build refuses one that does. The files:

| File | Holds |
|---|---|
| `00-head.js` | `React`, `SDK`, `h = React.createElement`, the hooks (`useState`, `useEffect`, `useRef`, `useMemo`, `useCallback`, `useLayoutEffect`), `ID`, `PAGE`, `POLL_MS` |
| `12-format.js` | shared from the dashboard (below): `num`, `plural`, `tokens`, `bytes`, `seconds`, `clock`, `ago`, `until`, `modelOf`, `upstreamOf`, `pct`, `routeReason` and the skip words |
| `10-registry.js` | `POLY`, the registries, and how each becomes a contribution |
| `15-dk-style.js` | the half's CSS (`POLY.styles`) and the one `<style>` element it goes into |
| `20-api.js` | the shared `view` (an SDK `atom`), polling, `refresh` and which answers it keeps, the restart on a profile or connection switch, `runDoctor`, the error words |
| `25-dk-live.js` | the live turns, the glance and the model marks: their atoms, polls and events |
| `30-words.js` | the checks and the words for `/status`, `/summary`, `/traces` |
| `35-dk-words.js` | the words for a turn's steps, its summary and a trace line's route; `DkDashboardUrl` |
| `40-status.js` | the status bar item and `Guard`, an error boundary |
| `45-dk-strip.js` | the route above the input (`composer.top`) and the step list the page uses too |
| `45-menu-rtk-graphify.js` | rtk's line in the status bar item's menu: what it cut in 7 days, or that it stopped rewriting |
| `50-page.js` | the page, its tabs and its sidebar row |
| `55-dk-views.js` | the page's views beside the overview, a GET that follows the profile, fix buttons, Open in dashboard |
| `55-memory-pane.js` | the memory graph as a pane beside the chat, with the dashboard's graph and memory model |
| `60-settings.js` | the settings page and its switches |
| `62-dk-polymetis.js` | Polymetis's section of the settings page |
| `70-palette.js` | the palette rows |
| `75-dk-notify.js` | the notifications |
| `75-ponytail-band.js` | ponytail's band above the chat input: the level, today's tokens, the last test run, callers left open |
| `80-dk-composer.js` | the model pill, the model menu's marks and Keep on this machine |
| `80-achievements.js` | a notice when a badge tier or a level is unlocked |
| `82-dk-sessions.js` | the chat list's marks (`sessionRow.trailing`) |
| `85-onboarding.js` | the Desktop step of Setup, the page's Setup tab and welcome, and the line above the composer while setup is unfinished |
| `90-plugin.js` | `activate(ctx)` and the `plugin` object |

All files share one module scope. The build stops when two of them declare the same top-level name (a declaration
at the start of a line, read as `build_dashboard.py` reads it), since the module would then fail to load as a whole.

### Sharing a file with the web dashboard

`SHARED` in `scripts/build_desktop.py` lists dashboard src files (by name, from `plugins/polytropos/dashboard/src/`)
that the Desktop uses too. `12-format.js` comes first, so the dashboard and the Desktop say numbers, times, models and
skip reasons the same way. Each package adds its files in a marked line of its own below the `SHARED` line
(`SHARED = ("12-format.js",) + SHARED` in the p2-desktop block, `SHARED += (...)` in others), so packages that share
files merge without a conflict; then run the build. Listed files come right after
`00-head.js`, so they may use `React`, `h` and the hooks. They may define only functions and consts: no registries,
no `SDK.fetchJSON` or `window.__HERMES_PLUGIN_SDK__` (the dashboard's SDK is not the Desktop's), and no `document`
queries. The build refuses a listed file that does not exist, and one that declares a name a Desktop file declares
too. The dashboard's `13-hooks.js` declares `refresh`, as `20-api.js` does, so it cannot be shared as it is. A change
to `12-format.js` changes `plugin.js` too: run both builds, or `build_desktop.py --check` fails.

### The registries

Each file pushes its parts into `POLY` (`10-registry.js`); `activate(ctx)` runs `POLY.setup`, registers all the
rest with one `ctx.registerMany`, then the settings pages. ctx disposes all of it when the plugin is turned off or
reloaded, timers and listeners from `ctx.setInterval`, `ctx.setTimeout` and `ctx.addEventListener` included, and the
atom listeners that `20-api.js` hands to `ctx.onDispose`. `20-api.js` empties the shared view when the plugin stops
and when the profile or connection changes, and drops answers that arrive for an older ctx, profile or connection.

| Registry | Entry | Becomes |
|---|---|---|
| `pages` | `{ id, path, title, render, nav: { label, codicon, order } }` | `routes` with `data: { path }`, plus `sidebar.nav` |
| `statusItems` | `{ id, side: "left" \| "right", order, item }` | `statusBar.<side>` with the StatusbarItem as `data` |
| `settings` | `{ id, title, icon, order, render, children }` | `ctx.registerSettingsPage(page)` |
| `palette` | `{ id, label, keywords, run(ctx) }` | `palette`, data id `polytropos.<id>` |
| `keybinds` | `{ id, label, category, defaults, run(ctx) }` | `keybinds`, data id `polytropos.<id>` |
| `panes` | `{ id, title, render, data: { placement, dock, width, height } }` | `panes` |
| `composer` | `{ id, area, render }` or `{ id, area, data }` | the `composer.*` area named |
| `areas` | anything `ctx.register` takes | as given |
| `setup` | `(ctx) => void` | run first: polling, event subscriptions |
| `styles` | a CSS string | one `<style>` in `document.head` while the plugin is on (`15-dk-style.js`); skipped without a `document` |

## The ctx API

`ctx` (`createPluginContext` in `src/contrib/plugin.ts`) has: `source`, `register`, `registerMany`,
`registerSettingsPage`, `onDispose`, `onEvent`, `setTimeout`, `setInterval`, `addEventListener`, `rest`, `socket`,
`os`, `pet`, `runAction`, `listActions`, `preview`, `storage`, `files` and `i18n`. Contribution ids are namespaced to
`<pluginId>:<id>` and the source is `plugin:<id>`, so ids only need to be unique within the plugin.
`register(c)` takes `{ id, area, order, title, render, data }` and returns a disposer.

### Areas

| Area | Payload |
|---|---|
| `routes` | `data: { path }` and `render`. One absolute segment, no params; the Desktop's own paths are refused. Go there with `host.navigate(path)`. |
| `sidebar.nav` | `data: { path, label, codicon, tier }`; `tier: "advanced"` hides it in Simple mode. |
| `statusBar.left`, `statusBar.right` | `render`, or a StatusbarItem as `data` (below). |
| `titleBar.left`, `titleBar.center`, `titleBar.right` | `render`: permanent mount points. |
| `titleBar.tools.left`, `titleBar.tools.right` | `data`: a TitlebarTool. |
| `workspace.pageHeader`, `sidebar.profileGroup.header` | `render`; the second gets `render(route)` with `{ connectionId, profile }`. |
| `panes` | `title`, `render`, `data: { placement, dock, width, height }`. |
| `palette` | `data: { id, label, action, icon, keywords, run, detail: () => string, detailVariant, keepOpen }`. `icon` is a component, not a name. |
| `keybinds` | `data: { id, category, defaults, label, run }`. |
| `themes` | a theme. |
| `settings.plugins` | what `registerSettingsPage` registers: `title`, `order`, `render`, `data: { icon, children }`. |
| `composer.top`, `composer.bottom`, `composer.underside`, `composer.leading`, `composer.actions` | `render`. `useComposerSession()` gives `{ sessionId, storedSessionId }` only inside `composer.top` (`ComposerTopSlot` provides it, per composer); in the others it gives `null` for both. |
| `composer.modelPill` | `data: { label({ model, reasoningEffort, compact }) }`, asked without the composer's chat or provider. |
| `composer.middleware`, `composer.attachments`, `composer.microActions`, `composer.atCompletions`, `composer.contextMenu` | `data`. |
| `modelMenu.row` | `data: { decorate({ provider, model, label }) => { icon, badge } \| null }`. |
| `sessionRow.leading`, `sessionRow.trailing` | `data: { render({ sessionId }) }`. |
| `chat.empty`, `transcript.directives`, `transcript.toolMedia` | as their names say; not used yet. |
| `kanban.card.badges`, `appearance.extra`, `sidebarNav.prefs` | not used yet. |

A StatusbarItem: `{ id, render, label, detail, icon, className, disabled, hidden, href, menuAlign, menuClassName,
menuContent: (close) => node, menuItems, onSelect, actionId, title, to, variant: "action" | "link" | "menu" | "text",
toggleLabel, lockedVisible }`. With `variant: "menu"` and `menuContent` it renders as the Desktop's own dropdown: a
button, a menu that opens upwards, `w-56` wide with no padding, and `title` as its tooltip. `toggleLabel` lists it in
the bar's right-click menu so users can hide it. A `render` contribution sits in a `ContribBoundary`; a data item
does not, so our label and menu each sit in our own `Guard`.

### Settings pages

`ctx.registerSettingsPage({ id, title, icon, order, render, children: [{ id, title, render }] })` adds a page to
Settings, Plugins; `icon` is a codicon name. A plugin.yaml `config_schema` (ours: `guard_hook`, `awake`) shows under the
page with the same plugin id as its Agent settings sub-page. `pluginSettingsHref(id, sub)` links to
`/settings?tab=plugins&plugin=<id>&ppage=<sub>`.

### ctx.rest and ctx.socket

`ctx.rest(path, { method, body, upload, timeoutMs })` calls `/api/plugins/<id><path>` on the profile the Desktop
shows; `..` is refused, a query string is fine. It resolves to the parsed JSON. It fails with an Error whose message
is `"<status>: <body>"`; a 404 arrives as is, other errors may be wrapped in Electron's own text, and with no bridge
the message is "Hermes desktop bridge unavailable". These are the same routes the web dashboard calls, so the
Python half serves both.

`ctx.socket(path, onMessage)` opens a WebSocket on the same namespace, hands each JSON frame to `onMessage` and
returns a disposer. It reconnects with a backoff of 500 ms up to 30 s and stops after 5 refusals in a row. It does nothing on OAuth remotes and in the browser-hosted Desktop, and a
secondary profile under the plugin host gets 501. Always keep a polling fallback.

### Events

`ctx.onEvent(type, listener)` takes one exact event type, or `"*"` for all: there are no wildcards like
`plugin.polytropos.*`, so take `"*"` and filter on the prefix, or subscribe to each name. An event is
`{ type, session_id, payload, seq, profile, connectionId, replayed, ... }`. The 79 core types are the same in v0.23.3
and main; among them `message.start`, `message.delta`, `message.complete`, `reasoning.delta`, `reasoning.available`,
`thinking.delta`, `tool.start`, `tool.progress`, `tool.complete`, `session.info`, `session.usage` and `status.update`.

A Python plugin sends its own events with `hermes_cli/plugin_events.py`:

- `broadcast_plugin_event(plugin_id, event, payload)`: `plugin.<id>.<event>` to every client, `session_id` empty;
- `emit_plugin_session_event(plugin_id, session_id, event, payload)`: to that session's viewers only, replayed on
  reconnect.

Ids match `[a-z0-9_-]{1,64}`; event names are dotted segments of `[A-Za-z0-9_-]`, at most 128 characters. They are
delivered only inside `hermes serve`, the Desktop's backend.

### host, os, storage and i18n

- `SDK.host.state` holds nanostores atoms, read with `.get()` or `SDK.useValue(atom)` and watched with `.listen(fn)`,
  which returns its unbind (hand it to `ctx.onDispose`): `activeSessionId`, `awaitingResponse`,
  `busy`, `busyBySession`, `connectionId`, `cwd`, `focusedSessionId`, `focusedSessionOwner`, `focusedSessionProfile`,
  `focusedStoredSessionId`, `focusedUsage`, `gateway`, `model`, `profile`, `viewport`.
- `SDK.host.notify({ kind, title, message, detail, action: { label, onClick }, id, icon, durationMs, persistent })` shows
  a toast in the app and returns its id; `kind` is `error`, `warning`, `info` or `success`.
  `SDK.host.notifyError(error, fallbackMessage)` shows an error.
- `SDK.host.navigate(path)` sets the route.
- `ctx.os.notify({ title, body, silent, icon, activate, onActivate, actions })` shows a system notification and
  returns nothing (`PluginNativeNotificationInput` in `store/native-notifications.ts`, the same in v0.23.3 and main).
  Its fields differ from `host.notify`'s: the text goes in `body`, and there is no `message` and no `kind`, so an
  object written for `host.notify` shows only its title. `title` is required; `icon` is an absolute file path;
  `activate` is where a click on it goes: a `hermes://` link, a path such as `/polytropos`, or `{ path, params }`;
  `onActivate()` runs on that click as well; `actions` is a list of buttons, `{ id, label, activate, onAction }`. It
  shows only while the user is away from the app, behind the one Plugin notifications setting, throttled and
  deduplicated per plugin, and the app's sound mute silences it. Use `host.notify` while the user is in the app.
- `ctx.os.openExternal`, `writeClipboard`, `revealPath` and the pickers return false or null instead of throwing.
- `ctx.storage.get(key, fallback)`, `set`, `remove`: per user, in local storage, keys under `hermes.plugin.<id>.`.
  Never for secrets.
- `ctx.i18n`: `register`, `onLocaleChange`, `registerAppLocale`, `t`; with `usePluginI18n(id)`, `useI18n` and
  `translateNow`. Our text is English only for now.

### Look and feel

Use the SDK's own components, so the half looks like the Desktop: `Button` (variants default, destructive, outline,
secondary, chip, ghost, grip, floating, link, text, textStrong; sizes default, xs, sm, lg, touch, inline, micro),
`Badge`, `StatusDot({ tone: "good" | "muted" | "warn" | "bad" })`, `EmptyState({ title, description })`,
`ErrorState({ title, description, icon, children })`, `Loader`, `Popover`, `DropdownMenu*`, `CopyButton`,
`Codicon`, `Tip`, `SegmentedControl`, `ListRow({ title, description, hint, action, below, wide })` and
`ToggleRow({ checked, label, description, onChange })`.

- `StatusDot` is `aria-hidden`: always say the state in words beside it.
- Colours come from the theme variables: `--ui-text-primary`, `-secondary`, `-tertiary`, `-quaternary`,
  `--ui-stroke-*`, `--ui-bg-*`, `--ui-accent`, `--ui-red`, `--ui-green`, `--ui-yellow`, `--ui-blue` and so on.
- Tailwind classes work only when the Desktop's compiled CSS already has them, so we use the SDK's components,
  inline styles with `var(--ui-*)`, and our own classes from `POLY.styles`, all named `poly-dk-*`.
- No JSX, no `innerHTML`, no `dangerouslySetInnerHTML`. Animations stop under `prefers-reduced-motion: reduce`: ours
  (the route's steps slide in, the running step pulses, a local answer glows once, the summary fades in, a quota bar
  grows) all stop through one rule on `[class*="poly-dk-"]`. Every control is reachable by keyboard with a visible
  focus and a label; the SDK's buttons and menu items bring both, and our own buttons get a `:focus-visible` outline.
- Never say something by colour alone: a step's dot and border come with words for screen readers (`poly-dk-sr`), and
  the chat list's mark with its text and an `aria-label`.

## Tests

`tests/test_desktop_build.py`:

- `plugin.js` is what `build_desktop.py` makes, under 512 KiB, and imports nothing but `react` and
  `@hermes/plugin-sdk`;
- the build refuses an import line in a src file, a shared dashboard file that declares a name a Desktop file
  declares too, and a shared file that does not exist; `--check` exits 1 for a stale `plugin.js` and 2 for a refused
  src file;
- with node on PATH: `node --check` on a `.mjs` copy, and `tests/data/desktop/smoke.mjs`, which loads `plugin.js`
  with stand-ins for React and the SDK (`react.mjs`, `sdk.mjs`), activates it with a fake ctx, checks every
  registration, renders the status bar label, its menu, the page and the settings page for a healthy API, a fault,
  a failing `/summary` and `/traces`, a 404 in the default profile and in another one, a 409 from the doctor, no
  backend and a wrapped 500, and checks that an answer changes nothing when it arrives after the plugin was turned
  off, after a newer answer, or for the profile shown before a switch. Without node both skip.

`tests/test_p2_desktop_ui.py`, with node on PATH (it skips without):

- `tests/data/desktop/dk_smoke.mjs` loads `plugin.js` with stand-ins that keep state, `dk_react.mjs` (hooks kept per
  component, effects run after a render and cleaned up when a component leaves the tree, clicks and key presses on
  host elements) and `dk_sdk.mjs` (atoms, the SDK's components as real buttons, switches, inputs and menu items,
  `host` with `request`, `notify` and `navigate`, and `surfaceModelSwitchConfirm` as `lib/guarded-model-switch.ts`
  runs it, or missing as in an older Desktop). Its fake `ctx.os.notify` drops what Hermes drops: in the quiet after the
  gateway opens and within a second of the last one. It renders every live part: the route above the input step by
  step to its summary and its close button, two composers on two chats, the status bar label and menu during and after
  a turn, each tab of the page with the keyboard, the fixes while `GET /actions` loads and when it fails, the settings
  switches and their saves, Polymetis's switches and numbers (and no section without Polymetis), the palette, the
  notifications (FreeLLMAPI not installed says nothing, the 10-minute limit, in the app, and away from it one
  notification for all kinds after a reconnect with none dropped), the model pill with no, one and two composers on
  screen, a split tile, a draft and a chat of another provider, the menu marks as their registrations change, Keep on
  this machine in `composer.top` with each answer of `config.set` (the confirm dialog accepted and declined, an older
  Desktop, an error) until `session.info` or a newer turn says more, the chat list's batched request and its marks, a
  switch to another profile, the plugin turned off (its style goes), and a Desktop without session events, where
  `GET /live` carries the turns.
- `tests/data/desktop/dk_tui.mjs` loads the TUI widget, writes a profile's live turn files, trace file, tally and
  glance into a temporary state folder, and checks the card's lines, colours and gauge, and that another profile's
  and stale files are not read.

`tests/test_p2_desktop_routes.py`: the model marks, the lineages across compactions (branches, loops, missing ids, a
missing or foreign `state.db`, 60 compactions and the cap, Hermes's order among several continuations with and
without `last_activity_at` and `messages`, damaged times), the merge per chat, the lowest pools and the glance file,
the widget's install and its removal by uninstall, the glance after a turn (only with the widget, at most every five
minutes, a failed ask, the turn's context on a thread of its own, the `post_llm_call` hook), the `ponytail_local`
setting, the web dashboard's address from ledger entries, and the four routes through FastAPI's TestClient, 400s
included. No network: FreeLLMAPI's quota, the router's config and Hermes's spawn ledger are monkeypatched.

CI runs `python scripts/build_desktop.py --check` (`.github/workflows/test.yml`).

## Trying the half in a browser

Hermes v0.23.2, v0.23.3 and main serve the Desktop in a browser too: `hermes webapp`, from the gateway when
`webapp.enabled` is set in config.yaml. It loads plugin halves the same way (`desktop_plugin_halves.py`), so the
half can be tried without Electron:

- `scripts/dashboard_demo.py --hermes PATH --port N --webapp` sets `webapp: {enabled: true, host: 127.0.0.1, port:
  N + 12}` in the sandbox home, builds the bundle once with `hermes webapp --build-only`, starts `hermes gateway run`
  beside the dashboard, and keeps that gateway running between its turns. Without `--webapp` it removes the block
  again. The first build needs node and the network (pnpm) and writes `.build/webapp-workspace` and
  `apps/desktop/dist-webapp` into the Hermes checkout; `--webapp-dist DIR` serves a prebuilt bundle instead
  (`HERMES_WEBAPP_DIST`, which Hermes never builds).
- The demo never runs `hermes webapp` itself, so the one-use sign-in link stays out of its log. It prints the command
  that opens one: `env HERMES_HOME=<sandbox home> HOME=<sandbox HOME> <hermes> webapp`.
- Polytropos's half is an opt-in package half (`defaultEnabled: false` for a half with a Python marker), so turn it on
  in Capabilities, Plugins. The browser keeps that choice in its localStorage (`hermes.desktop.pluginDecisions.v2`),
  so the server cannot turn it on.
- After an edit in `desktop/src`, run `scripts/build_desktop.py`, then Rescan in Capabilities, Plugins or the
  palette's Reload desktop plugins.

Seen with Hermes v0.23.2 and a stub bundle (`--webapp-dist` with a bare `index.html`): the gateway served on the
port + 12 beside the dashboard, the demo's turns ran with that gateway left running, `GET /desktop/dashboard` on the
`--isolated` demo dashboard answered its own address from the spawn ledger, and Ctrl+C stopped both. The half itself
has not yet run in the real Webapp bundle, which needs the first build (see Not confirmed).

## v0.23.3 and main

We build for v0.23.3 and keep main working. What differs for a runtime plugin:

| | v0.23.3 | main |
|---|---|---|
| `host.setProfileBackend`, `clearProfileBackend`, `profileBackendFeatures` | no | yes |
| `openWorkspace({ approvalScope: "per-profile" })`, the `PluginWorkspaceOptions` type | no | yes |
| `PROFILE_ID_ARG_RE` export | no | yes |
| Reconcile and migrate skip the homes of launched (sandboxed) profiles | no | yes |
| `hermes_cli/plugins_settings.py` | yes | no |

The same in both: the loader and its import rules, `readPluginSource`, the plugin context, the areas above, settings
pages, `api/plugins.ts` (`ctx.rest`, `ctx.socket`), events and their names, `desktop_plugin_halves.py`,
`plugin_events.py` and the admission lint. We use none of the main-only parts.

## Not confirmed

Nothing here ran in a real Desktop, a real `hermes serve` or a browser; `dashboard_demo.py --webapp` can now show
the half in the browser-hosted Desktop, but its first run has yet to be done. In particular:

- that the page, the status bar item and its menu look right and fit (the menu is `w-56`), and that keyboard focus
  moves through the menu's three items as in the Desktop's own menus;
- that a live React element as a status bar item's `label` re-renders as the view changes (the source passes it
  through as a node, which should);
- the exact text Electron wraps around a non-404 error; the parser looks for `<status>: ` anywhere in the message;
- that `POST /doctor` with no body passes the bridge as the web dashboard's does;
- that the Agent settings sub-page folds under our settings page when the agent plugin and the half share the id
  `polytropos` (read from `contrib/settings-pages.ts`, not seen);
- that Settings, Providers, API keys shows the Polytropos router's card for `FREELLMAPI_API_KEY` (read from
  `provider_catalog.py` and `web_routers/config_env.py`, and audit finding [111]; not seen);
- that `host.state.profile` and `host.state.connectionId` move in the same tick as the request scope that `ctx.rest`
  uses (`$apiRequestScope` in `api/client.ts`, which the SDK does not export). The half asks again one tick after
  either changes; if Hermes moves the request scope later than that, the first answer may still come from the old
  profile, and the next poll, at most 30 seconds later, corrects it;
- the install-time scan of a real `hermes plugins install` (a copy of main's scanner found nothing in `desktop/`);
- Rescan or Reload picking up an updated half after `hermes plugins update`, as read from the reconcile code;
- the live parts of phase 2 below: how the route above the input and Keep on this machine fit over the Desktop's
  input in a narrow window or split tile, and whether the Desktop keeps a `composer.modelPill` label or `modelMenu.row`
  mark until its contribution is registered again (read from the source, so the half registers both again on each
  change);
- that `config.set` with `--session` answers `deferred` or `confirm_required` with `confirm_message` as the
  Desktop's own model menu expects, that `SDK.surfaceModelSwitchConfirm` shows its dialog for our call as for the
  menu's (the smoke test has a stand-in), and that the chat's next `session.info` names the new model;
- that `session.info` names the provider of a chat on the router `polytropos-router`, as the router's config names
  it (read from the config, not seen); the pill and Keep on this machine go by it;
- that the web dashboard opens the right view and profile from `?view=<id>&profile=<name>`;
- the chat lineage against a real `state.db`: its rule, cap and order are read from v0.23.3's `_CHAIN_STEP_SQL`,
  `_CHAIN_CAP` and `_sql_session_last_active`, and the columns it reads from v0.23.3's DDL; main was not compared.
  With another layout each chat counts its own session only;
- the throttle of `ctx.os.notify`: Hermes keys it per plugin, so a system notification that another part of
  Polytropos sends in the same second can still drop ours (read from `store/native-notifications.ts`);
- the TUI widget in a real `hermes` TUI (that `/polytropos-glance` closes it and the gauge fits the dialog, as read
  from the TUI's source), on Windows, where it finds the profile from `HERMES_HOME` as the router writes it into its
  files (the case of a drive letter must match), and the glance a turn leaves for it in a real gateway with FreeLLMAPI
  running.

## Added before phase 2

- `POLY.menuRows`: `{ id, order, Component }`. Each `Component({ view })` renders one line in the status bar item's
  menu, under the last route and the free quota pools, inside its own Guard. `view` is what `useFull()` returns.

<!-- p2-desktop -->
## The live parts (phase 2)

Added by the P2-desktop package. Every top-level name it adds starts with `Dk` and every CSS class with `poly-dk-`, so
other packages can add theirs to the same module scope and the same `<style>`. `POLY.composer`, `POLY.menuRows`,
`POLY.areas`, `POLY.panes` and `POLY.styles` stay open for them; `plugin.js` is about 93 KB of the 512 KiB.

### Where the data comes from

| Data | Source | When |
|---|---|---|
| Live turns (`DkLive`) | the session event `plugin.polytropos.route` ([live.md](live.md)) and `GET /live` | the event as it comes; `GET /live` every second while a turn runs and every 10 seconds otherwise, only while the window is visible, and at once when it becomes visible again |
| What each chat runs (`DkChats`) | the core event `session.info`: its `payload.model` and `payload.provider` | as it comes; without it, a chat's live turns stand in |
| Today's counts and the lowest pools (`DkGlance`) | `GET /desktop/glance` | with the live poll, at most once a minute |
| Where the router's models run (`DkMarks`) | `GET /desktop/models` | when the plugin starts, and on a switch of profile or connection |
| Where the web dashboard runs | `GET /desktop/dashboard` | at each click on Open in dashboard |
| The chat list's marks (`DkRows`) | `GET /desktop/sessions?ids=` | for the rows on screen, 150 ms after the first shows, at most 100 ids per request; again for every row on screen when a turn ends or the profile or connection changes |
| Notifications | `GET /status`, which `20-api.js` polls anyway | every 30 seconds, also while the window is hidden |
| The page's views | `GET /attention` and `GET /actions` (every 15 s), `GET /traces?limit=30&skip=` (every 10 s on the first page), `GET /models` (60 s), `GET /freellmapi/quota` (30 s), `GET /settings` | while the view shows and the window is visible (`DkUseRest`) |

The live turns merge per turn (`session` and `turn`): the newest `updated` wins, so a replayed event or a late poll
never takes a turn back. A turn keeps the session id its event came under as `desk`, since after a compaction the
router's id can differ from the one the composer has. A finished turn counts 10 minutes after its last step and a
running one 30 minutes, as `livefiles.py` keeps them, and at most 50 are kept. Ages use the server's `now` from
`GET /live`. Each poll numbers its requests and drops an answer older than one it took already, one that arrives after
the plugin stopped, and one asked for another profile or connection. Every store empties when the plugin stops and
when the profile or connection changes.

### The routes

All `GET` under `/api/plugins/polytropos/`, in the p2-desktop block at the end of `plugin_api.py`, with the logic in
`plugins/polytropos/desktop_view.py`. They serve the profile the server runs for and return no key.

`GET /desktop/models` says where each model the router offers Hermes can run: `auto` takes every route, `local` and
`cloud` their pinned models, and a route its own models and the routes it falls back to. `none` means no model at all.
Without the router in the profile, `marks` is `{}`.

`GET /desktop/dashboard` says where a `hermes dashboard` for this Hermes runs, from Hermes's spawn ledger
(`process_identity.ledger_entries()`): the first entry with the purpose `dashboard` and a port, skipping an
`--isolated` one of another profile home (`hermes_home_key`). A loopback or wildcard host becomes `127.0.0.1`. A
`hermes serve` has no web UI, so it never counts. Without a running dashboard, in an older Hermes or with an
unreadable ledger, `url` is `null`.

```json
{"url": "http://127.0.0.1:9119"}
```

```json
{"provider": "polytropos-router",
 "marks": {"auto": "mixed", "local": "local", "cloud": "cloud", "simple": "mixed", "complex": "cloud"}}
```

`GET /desktop/sessions?ids=<id>,<id>` is `/sessions/models` ([live.md](live.md)) for the chat list, with each chat's
compactions. `ids` follows the same rules: 1 to 100 ids, and 400 with `{"detail": "ids: ..."}` otherwise. For each id
it follows the sessions that compactions continued it in, oldest first, through Hermes's `state.db`, opened read-only:
the child of a session ended by compression that no `_branched_from`, `_delegate_from` or `_reset_from` marker in its
`model_config` makes another chat and whose `source` is not `tool`, as Hermes v0.23.3's `_CHAIN_STEP_SQL` finds it, for
at most 1000 steps (its `_CHAIN_CAP`). Of several such children it takes the one Hermes takes: one compacted again, else
an open one, else the rest; among those the one active last (the later of `last_activity_at` and its newest message,
a time outside 0 to 4.2e9 counting as none, else its start), then the later start, then the larger id. The columns
and the `messages` table count when the store has them. The trace lines of all of them count under the id asked for. `segments` is how many sessions of
the chain had an answered request, and `last` comes from the newest of them. An id without any answered request is
left out: unknown, not cloud. A `state.db` that is missing, locked or laid out otherwise leaves each id on its own.

```json
{"sessions": {"20261202_101500_ab12": {
  "models": [{"model": "ollama/qwen3:8b", "local": true, "requests": 8},
             {"model": "groq/llama-3.3-70b", "local": false, "requests": 2}],
  "last": "groq/llama-3.3-70b", "segments": 2, "local_share": 0.8}}}
```

`GET /desktop/glance` gives today's `totals` from the daily tally ([tally.md](tally.md)), `null` when the tally cannot
be read, and the three free quota pools with the least left from `GET /freellmapi/quota`, with only the fields below.
`low` counts every pool that is low or runs out soon, not only these three. When FreeLLMAPI cannot be asked, `pools` is
`{"available": false, "reason": "...", "pools": [], "low": 0}` and the totals still come. The tally and the quota are
cached on the server side, so once a minute is enough.

```json
{"today": {"requests": 5, "local": 4, "cloud": 1, "failed": 0, "...": "..."},
 "pools": {"available": true, "low": 1, "checked": 1796170004.2,
           "pools": [{"name": "Groq", "platform": "groq", "pool": "groq::account", "metric": "requests",
                      "remaining": 124, "limit": 1000, "remaining_pct": 12.4, "reset_at": 1796172000,
                      "minutes_left": 20, "low_balance": false, "runs_out_soon": true}]}}
```

An answer with `available: true` also replaces `<state dir>/glance/<prefix>.json` (a temp file, then `os.replace`),
with `prefix` as for the live turn files: `{"v": 1, "time": <checked>, "pools": [...]}`, names and numbers only. The
TUI widget reads it. A failed check leaves the last good file. `<state dir>` is `$XDG_STATE_HOME/polytropos`, else
`~/.local/state/polytropos`, on Windows `%LOCALAPPDATA%\polytropos`.

The router's turns refresh that file too, so the widget shows the pools without the Desktop: after each LLM call the
`post_llm_call` hook calls `desktop_view.refresh_glance(home)`. Only in a profile with the widget installed
(`$HERMES_HOME/tui-widgets/polytropos.mjs`), only when the file is older than 5 minutes (`GLANCE_EVERY`) and this
process did not ask for the profile in the last 5 minutes, it asks FreeLLMAPI's quota as `GET /freellmapi/quota` does,
on a thread of its own in a copy of the turn's context (its profile, its key), so the turn never waits. An error leaves
the last file and never reaches the turn.

### How the parts register

- The route above the input and Keep on this machine share one `composer.top` row and take their chat from
  `SDK.useComposerSession()`, which the Desktop gives only there, per composer: each composer, split tiles included,
  follows its own chat, and a fresh draft shows nothing. (`composer.actions` is not told its chat, so the toggle is not
  there.) A turn belongs to a composer when its `session` or `desk` is the composer's `sessionId` or `storedSessionId`.
- What a chat runs comes from Hermes's `session.info` events, kept per runtime session id (`DkChats`): the chat is on
  the router when `provider` is `polytropos-router`, and runs `model`. Without an event since the plugin started, a
  live turn of the chat stands in: the chat is on the router, with the model the turn asked for. A chat with neither
  shows the Desktop's own pill and no toggle.
- The Desktop keeps a `composer.modelPill` label and a `modelMenu.row` decoration until their contribution changes, so
  `80-dk-composer.js` registers both again with `ctx.register` each time what they say changes, and drops the old
  registration first. The pill's `label({ model, compact })` is asked with a model's name only, not with its
  composer's chat or provider, so the half labels a name only while that is certain for every composer on screen (each
  `composer.top` row says which chat it shows, `DkOnScreen`): every chat on screen runs a model the half knows, and
  every one that runs this name runs it on the router. One such chat gets the model that answered it last, several the
  name itself. For any other name, and while a chat on screen runs a model the half does not know, `label()` returns
  `null` and the Desktop shows its own label. `decorate({ provider, model })` marks only rows of the provider
  `polytropos-router`.
- Keep on this machine calls `SDK.host.request("config.set", { session_id, key: "model", value: "local --provider
  polytropos-router --session" })`, with `auto` to switch back, as the Desktop's own model menu changes one chat's
  model. On `confirm_required` it hands the switch to `SDK.surfaceModelSwitchConfirm` (in v0.23.3 and main), which
  asks with `confirm_message` and sends again with `confirm_expensive_model: true`; declined or failed, nothing changes,
  and a failure shows the Desktop's own message. A Desktop without it shows `confirm_message` with a pointer to the
  model menu. `deferred` says the switch applies from the next turn; an error shows as an error. The toggle shows in a
  chat on the router and is pressed while the chat runs `local`. What this Desktop set counts (`DkKeep`) until the
  chat's next `session.info`, or a turn that started after the switch, says what it runs. While `local` has no model
  (`none`) an unpressed toggle stays focusable with `aria-disabled` and a title that says why, and a press does nothing.
- The chat list's mark (`sessionRow.trailing`, through `POLY.areas`) counts its rows on screen and asks for them in one
  request. It shows `local` (share 1), `cloud` (share 0) or the share in percent, with a title and an `aria-label` in
  words, and nothing for an id the answer leaves out.
- The notifications (`75-dk-notify.js`) read each new `/status`: FreeLLMAPI not running or moved to another port (kind
  `freellmapi`, from its health's `state`: never while it is not installed, and without a state only when it has a key
  but does not run), `low_pools` in its health (`quota`) and the memory guard refusing (`guard`). A kind is said when it
  starts, at most once per 10 minutes, and then held until it ends. In the app each kind goes out through
  `SDK.host.notify` with `kind: "warning"` and `id: "polytropos-<kind>"`. While the window is hidden or has no focus
  they go out as one `ctx.os.notify({ title, body, onActivate })`: one kind in its own words, several as `Polytropos:
  <n> things need attention` with their titles as the body; a click opens the page at the view they share, else
  Overview. Hermes drops a plugin's system notifications in the 4 seconds after the gateway opens and within a second
  of its last one, so the half sends none in the 5 seconds after the gateway opens or the profile or connection
  changes, and a kind counts as said only once its notification went out.
- `15-dk-style.js` puts `POLY.styles` into one `<style>` element when the plugin starts and removes it when the plugin
  stops. Another package adds its CSS with `POLY.styles.push(...)` from its own src file.
- "Open in dashboard" asks `GET /desktop/dashboard` at the click, which reads Hermes's spawn ledger for a running
  `hermes dashboard` (never the headless `hermes serve`). It opens `<that address>/polytropos?view=<view>`, with
  `&profile=<name>` for a profile other than `default`, through `ctx.os.openExternal`. When no dashboard runs, or the
  Desktop shows another machine, it shows `hermes dashboard` to copy. When opening fails, it shows the address. A fix
  button runs an action of `GET /actions` with `POST /actions/<id>`, asking first when the action
  has a `confirm`; a job is polled every 1.5 s through `GET /jobs/<id>` until it ends, for at most 30 minutes, and no longer once
  the plugin stops or the Desktop shows another profile or connection (which has no such job): the fix then says it
  stopped watching and that the job runs on. The
  button shows only for an action the list holds (asked every 15 s while the view shows): while the list loads the fix
  says `Checking...`, when it fails it says why, and a fix without its action shows its command to copy or Fix in
  dashboard.

### Settings

The settings page saves with `PUT /settings/router`, one key at a time, and shows the values of the answer. The
p2-desktop block in `settings.py` adds `ponytail_local` to the keys that section takes (`strip` or `keep`, checked by
the router's `parse_config`), and `view()` returns it. `show_steps` and `save_traces` are booleans and
`memory_to_cloud` is `strip` or `allow`, as in the web dashboard.

With Polymetis installed in the profile (`polymetis.installed` in `GET /settings`) the page has a Polymetis section
(`62-dk-polymetis.js`, [91]): the words `tips` and `local_tools` of `apply` and `log` as switches, and `min_score` (0
to 1000) and `max_tips` (0 to 5) as numbers, saved when the field is left or Enter is pressed. Its first row says
whether Hermes loads Polymetis in this profile and the mode the saved switches give (GET /polymetis/state), with Turn
on or Turn off through the actions polymetis.enable and polymetis.disable, or their commands when the action list
lacks them. The help texts are the web dashboard's [86]. Each change is one
`PUT /settings/polymetis` with one key, which checks it as Polymetis does; the page then shows the values of the
answer, and a 400's `detail.message` under the section. The lists (`pin`, `block`, `local_tools` and
`platform_levels`) show read-only, with Edit in dashboard. Hermes's TUI shows a plugin's settings only from the
`config_schema` of its plugin.yaml, which for Polymetis lives in Polymetis's own repository, so the TUI has none of them.

### The TUI widget

`plugins/polytropos/tui/polytropos.mjs` is a widget for Hermes's TUI: plain ESM whose default `register(sdk)` calls
`sdk.defineWidgetApp({ id: "polytropos-glance", mode: "ambient", width: 44, init, reduce, render })`, so
`/polytropos-glance` opens and closes it. An ambient app gets no keys, so Esc does not close it and `reduce` returns
the state as it is. The share gauge is 26 cells, so it and ` 100% local` fit the dialog's 38 columns inside its border
and padding, and each line is cut at the end rather than wrapped. Its profile is the Hermes home in `HERMES_HOME`, or
the home it was installed in, whichever the router keeps a tally for. Of that profile it reads the live turn files,
the last line of `router-traces.jsonl` when no turn counts, today's tally and the glance file that a turn or the
Desktop left (until one did, its last line says `lowest pool: not known yet`). It asks no server and reads no key.
While the card is open it reads again every second while a turn runs and every 3 seconds otherwise. A full
`hermes polytropos install` writes it to `$HERMES_HOME/tui-widgets/polytropos.mjs` through `filechanges`, recorded in
the profile's state, so `uninstall` removes it, or keeps it when the user changed it; `install --only <part>` leaves it
alone.
<!-- end p2-desktop -->
