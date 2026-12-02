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
| Page | `routes` at `/polytropos`, with a `sidebar.nav` row | The health checks from `GET /status` (router, FreeLLMAPI, Ollama, memory guard, memory), today's split, the last route, the doctor's last run, the versions. Buttons: Refresh, Run doctor. |
| Status bar item | `statusBar.right` | A dot and a few words: `Polytropos ok`, the worst fault by name (`FreeLLMAPI down`, `Ollama down`, `Router not installed`, ...), or `Polytropos unreachable` / `not loaded` / `error`. Its menu has the checks, today's split, the last route, and Open Polytropos and Run Polytropos doctor. Users can hide it with a right-click on the bar. |
| Settings page | `registerSettingsPage` | Which settings the Desktop changes itself (memory guard and keep awake in the Agent settings that Hermes adds under this page from plugin.yaml; the FreeLLMAPI key on Settings, Providers, API keys, the Polytropos router's card) and where the others live. |
| Palette | `palette` | Open Polytropos; Run Polytropos doctor (`POST /doctor`). |

All data comes from the existing API in `plugins/polytropos/dashboard/plugin_api.py`, through `ctx.rest`:
`GET /status` every 30 seconds while the window is visible, and `GET /summary` and `GET /traces?limit=1` too when
the page or the status menu opens and at each poll while one is open. Which answer shows:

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
| `10-registry.js` | `POLY`, the registries, and how each becomes a contribution |
| `20-api.js` | the shared `view` (an SDK `atom`), polling, `refresh` and which answers it keeps, the restart on a profile or connection switch, `runDoctor`, the error words |
| `30-words.js` | the checks and the words for `/status`, `/summary`, `/traces` |
| `40-status.js` | the status bar item and `Guard`, an error boundary |
| `50-page.js` | the page and its sidebar row |
| `60-settings.js` | the settings page |
| `70-palette.js` | the palette rows |
| `90-plugin.js` | `activate(ctx)` and the `plugin` object |

All files share one module scope. The build stops when two of them declare the same top-level name (a declaration
at the start of a line, read as `build_dashboard.py` reads it), since the module would then fail to load as a whole.

### Sharing a file with the web dashboard

`SHARED` in `scripts/build_desktop.py` lists dashboard src files (by name, from `plugins/polytropos/dashboard/src/`)
that the Desktop uses too; it is empty for now. To share one, add its name there, e.g. `("12-format.js",)`, and run
the build. Listed files come right after `00-head.js`, so they may use `React`, `h` and the hooks. They may define
only functions and consts: no registries, no `SDK.fetchJSON` or `window.__HERMES_PLUGIN_SDK__` (the dashboard's SDK is
not the Desktop's), and no `document` queries. The build refuses a listed file that does not exist, and one that
declares a name a Desktop file declares too. Today two would clash: the dashboard's `12-format.js` declares `ago`,
`modelOf`, `upstreamOf` and `pct`, as `30-words.js` does, and its `13-hooks.js` declares `refresh`, as `20-api.js`
does. To share `12-format.js`, delete those four from `30-words.js` first.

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
| `composer.top`, `composer.bottom`, `composer.underside`, `composer.leading`, `composer.actions` | `render`. `useComposerSession()` gives `{ sessionId, storedSessionId }` inside them. |
| `composer.modelPill` | `data: { label({ model, reasoningEffort, compact }) }`. |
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
- Tailwind classes work only when the Desktop's compiled CSS already has them, so we use the SDK's components and
  inline styles with `var(--ui-*)`.
- No JSX, no `innerHTML`, no `dangerouslySetInnerHTML`. Animations stop under `prefers-reduced-motion: reduce` (ours
  has none). Every control is reachable by keyboard with a visible focus and a label; the SDK's buttons and menu items
  bring both.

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

CI runs `python scripts/build_desktop.py --check` (`.github/workflows/test.yml`).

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

Nothing here ran in a real Desktop, a real `hermes serve` or a browser. In particular:

- that the page, the status bar item and its menu look right and fit (the menu is `w-56`), and that keyboard focus
  moves through the menu's two items as in the Desktop's own menus;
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
- Rescan or Reload picking up an updated half after `hermes plugins update`, as read from the reconcile code.

## Added before phase 2

- `POLY.menuRows`: `{ id, order, Component }`. Each `Component({ view })` renders one line in the status bar item's
  menu, under the last route, inside its own Guard. `view` is what `useFull()` returns.
