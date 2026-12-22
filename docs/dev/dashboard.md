# The dashboard tab: source, build and kit

The Polytropos tab in Hermes's web dashboard is plain React through Hermes's plugin SDK: no npm, no bundler, no CDN. Hermes loads two files, `plugins/polytropos/dashboard/dist/index.js` and `dist/style.css`. Both are built from `plugins/polytropos/dashboard/src/`. This page is the contract for anyone who adds to the tab.

## Source and build

`src/` holds `.js` and `.css` files. `scripts/build_dashboard.py` joins each kind in file-name order:

- `dist/index.js` is one function in strict mode. The `.js` files share its scope, so a file uses what an earlier file declares, without imports.
- `dist/style.css` is the `.css` files one after the other.

```sh
python scripts/build_dashboard.py           # write dist/
python scripts/build_dashboard.py --check   # exit 1 when dist/ is not what src/ builds (CI runs this)
```

The build uses the standard library only. Its output is the same bytes on every machine: LF line ends and one newline at the end, and a byte order mark at the start of a source file is dropped. Both files start with a comment saying they are generated. Never edit `dist/`; edit `src/` and build again, and commit both.

The build writes the plugin's version from `manifest.json` into the bundle as `POLY_VERSION`. It stops with an error when two files declare the same top-level name (`function`, `class`, `const`, `let` or `var` at the start of a line), since the later one would break the bundle. Nested code is indented, so only top-level names count. Pick names that say what they are, such as `RouteMap` or `LOG_CAP`.

File prefixes give the order:

| Prefix | What | Files |
|---|---|---|
| `00` | The head: `SDK`, `React`, `h` (createElement) and the hooks `useState`, `useEffect`, `useRef`, `useMemo`, `useCallback`, `useLayoutEffect`. It returns early when Hermes has no plugin SDK. | `00-head.js` |
| `10`–`19` | The core: registries, API client, formatting, polling hooks, URLs, the UI kit, error boundaries, the page shell | `10-registry.js`, `11-api.js`, `12-format.js`, `13-hooks.js`, `14-route.js`, `15-ui.js`, `16-ui-poly.js`, `17-boundary.js`, `19-shell.js` |
| `20`–`29` | Shared components | `20-graph.js`, `21-charts.js`, `22-route-map.js`, `23-attention.js`, `24-settings-kit.js` |
| `50`–`69` | Views, and the settings sections (`57-settings-*`) | `50-view-overview.js` … `56-view-settings.js`, the settings sections `57-settings-*`, and from `58` to `67` the views of the part-2 packages with their helpers, such as `58-view-parts.js` and `66-view-achievements.js` |
| `70`–`79` | Cards on Hermes's own pages (slots) | `70-slot-analytics.js` to `76-slot-achievements.js` |
| `99` | Registration with Hermes | `99-main.js` |

`ls dashboard/src` is the full list. A `.css` file takes the number of the `.js` file it styles. `10-base.css` holds the tokens and `99-motion.css` all keyframes.

Rules for every file:

- `h(...)` only, never `innerHTML` or `dangerouslySetInnerHTML` (a test checks `src/`). Text from the server is always text.
- Colours only from `--color-*`, `--component-*` or `--poly-*` variables. No colour literals in rules.
- Every control can be reached by keyboard, shows its focus and has a name: visible text, a `<label>` or `aria-label`. No information by colour or hover alone: a state also has a word, a shape or a pattern.
- Animation in CSS only, turned off in one place (see Motion).
- Keys never reach the browser: the server side reads them and sends results.

## Registries

`10-registry.js` defines `POLY`. Each view, slot, overview card, settings section and help entry adds itself from its own file, so a new one is one new file and no other file changes. Lists are drawn in `order`, then by `id`.

### `POLY.views`: a view of the tab

`{ id, label, order, Component, hidden }`. The nav shows `label`, the URL names `?view=<id>`, and `Component` gets `{ status, reload, openRow, focus }`: the last `/status`, a function that asks for it again, a function that opens a log row, and the row to open. `hidden: true` keeps it out of the nav but reachable by URL. The nav scrolls sideways with the open view's tab kept in sight; below 560 px a named list of the views (`View`) takes its place. Today's order: Overview 10, Routing log 20, Models 30, FreeLLMAPI 40, Memory 50, Polymetis 60, Token savers 70, Ponytail 75, Achievements 80, Parts 85, Doctor 87, Setup 92, Settings 95. A view of a route `/budget` (an example; there is none):

```js
function Budget(props) {
  const b = usePoll("/budget", 30000);
  if (b.error) return h(ErrorState, { error: b.error, title: "Could not read the budget", onRetry: b.reload });
  if (!b.data) return h(Card, { title: "Budget" }, h(Skeleton, { lines: 3 }));
  return h(Card, { title: "Budget" }, h(Stat, { value: b.data.left, unit: "tokens", label: "left today" }));
}
POLY.views.push({ id: "budget", label: "Budget", order: 45, Component: Budget });
```

The page puts each view inside an error boundary, so a view that breaks says so in place and the nav stays.

### `POLY.slots`: a card on Hermes's own pages

`{ slot, Component }`. `slot` is a slot Hermes offers, and `manifest.json` lists it under `slots` too. Several entries may share a slot: `99-main.js` registers them as one component that renders them in file order. The component gets no props. `99-main.js` wraps it in a quiet error boundary: a broken card renders nothing, so it never takes Hermes's page down. Put the card in an element with the class `poly`, so the tokens apply outside the tab. This is how `71-slot-skills.js` adds its card:

```js
function SkillsCard() {
  const s = usePoll("/skills", 60000);
  if (!s.data || !s.data.installed) return null;  // nothing on Hermes's page until there is something to say
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polymetis skill choices",
    extra: h(ViewLink, { view: "skills" }, "Details") }, h(Stat, { value: s.data.records || 0, label: "decisions, last 30 days" })));
}
POLY.slots.push({ slot: "skills:top", Component: SkillsCard });
```

### `POLY.overviewCards`: a card on the Overview

`{ id, order, Component }`. The component gets the view's props plus `{ summary, summaryError, reloadSummary }` from `/summary?days=7`, which the Overview asks once for all cards. Each card has its own error boundary. Orders now: setup 5 (until setup is finished), attention 10, live-now 15, health 20, Polymetis and the FreeLLMAPI service 25, today 30, week 40, parts 45, latest requests and the doctor 50.

```js
function FreeQuotaCard() {
  const q = usePoll("/quota", 30000);
  const low = ((q.data && q.data.pools) || []).filter(function (p) { return p.low_balance; });
  return low.length ? h(Card, { title: "Low quota" }, h(KeyValue, { items: low.map(function (p) { return [p.platform, num(p.remaining) + " left"]; }) })) : null;
}
POLY.overviewCards.push({ id: "low-quota", order: 35, Component: FreeQuotaCard });
```

### `POLY.settingsSections`: a card of the Settings view

`{ id, label, order, Component }`. The component gets `{ data, onSaved }`: `data` is `GET /settings`, and `onSaved` takes the view a save returns. Render nothing when the section does not apply to the profile. Use `SettingsCard`, which keeps unsaved edits as a draft across views and switches of profile (per profile, by the URL's `profile`), sends only the keys that changed to `PUT /settings/<section>`, and says saving and saved. Hermes runs the bundle again on every switch of profile, so the drafts live on `window.__polytroposDrafts`, with one leave guard for all runs:

```js
function GuardSettings(props) {
  const own = props.data.polytropos;
  if (!own || !own.values) return null;
  return h(SettingsCard, { id: "guard", section: "polytropos", title: "Memory guard", applies: "From the next turn",
    values: { guard_hook: own.values.guard_hook }, onSaved: props.onSaved,
    render: function (d, set, badField) {
      return h(Field, { id: "poly-guard-on", label: "Pause local turns under memory pressure", error: badField === "guard_hook" ? "Not saved" : null },
        h(Switch, { id: "poly-guard-on", on: d.guard_hook, onChange: function (v) { set("guard_hook", v); } }));
    } });
}
POLY.settingsSections.push({ id: "guard", label: "Memory guard", order: 45, Component: GuardSettings });
```

`id` names the draft, so it must be unique. Give each card only the keys it edits: a save sends those that changed, so two cards of one section never undo each other. Ids of fields start with `poly-` and are unique on the page (the smoke test checks).

### `POLY.help`: the words on a view

`{ term, text, view }`. The page folds the entries of the current view under it, as "What the words on this page mean". Without `view` an entry shows under every view.

```js
POLY.help.push({ view: "budget", term: "Left today", text: "Tokens the budget allows until midnight, local time." });
```

## The kit

Use these instead of plain elements, so the tab looks like the pages around it. The ones in `15-ui.js` are Hermes's own components from the SDK; each falls back to a plain element with a `poly-*` class when the SDK lacks it, as on an older Hermes.

| Component | Props |
|---|---|
| `Card` | `title`, `extra` (a control on the right of the header), `label` (makes it a named region), `className`, `style`, children |
| `Badge` (also `Pill`) | `tone`: `ok`, `local`, `warn`, `bad`, `cloud`, `plain` or `level-none` / `level-lean` / `level-full`; `title`, `className`, children |
| `Button` | `variant`: `outline` (default), `primary`, `ghost` or `danger`; `size`; every other prop goes to the button (`onClick`, `disabled`, `aria-*`) |
| `TabsList`, `TabsTrigger` | Hermes's underlined tabs; `TabsTrigger` takes `active` and `value` |
| `Select` | `id`, `value`, `options` (values or `[value, text]` pairs), `placeholder` (a first option with value `""`), `label` (its name), `onChange(value)`, `disabled`. A native select: Hermes's own takes no name. |
| `Checkbox` | `id`, `checked`, `onChange(boolean)`, `label`, `disabled` |
| `ConfirmDialog` | `open`, `title`, `description`, `confirmLabel`, `cancelLabel`, `destructive`, `onConfirm`, `onCancel` |
| `Input`, `Label`, `Separator` | as Hermes's |
| `notify(text, type)` | a toast, `type` `success` (default) or `error`; the `ToastHost` in the overlay slot shows it on every Hermes page (the tab's page has its own; the newest mounted one shows it) |

Polytropos's own pieces are in `16-ui-poly.js`:

| Component | Props |
|---|---|
| `StatusDot` (also `Dot`) | `state`: `ok` (a breathing circle), `warn` (a triangle), `bad` (a diamond) or `off` (a ring); `label` makes it an image with that name, else the text beside it must say the state |
| `Stat` | `value` (a number counts up; anything else shows as it is), `unit`, `label`, `trend` (numbers, oldest first) and `trendLabel` for a sparkline. Put the period in the label or the card. |
| `Count` | `value`: a whole number counting up in CSS, thousands grouped, the number as text for screen readers |
| `Bar` | `value` (percent), `tone` (`ok`, `warn`, `bad`), `label` when no text beside it gives the value, `title`, `className` |
| `Sparkline` | `values`, `label` |
| `EmptyState` | children (what is true), `action` (the one thing that changes it: a `ViewLink`, a `Button` or a `CopyCommand`) |
| `ErrorState` | `error` (the server's words; nothing renders without one), `title`, `onRetry` |
| `Skeleton` | `lines`, `label` (what loads, for screen readers) |
| `CopyCommand` | `command`, `note`. Copies with the clipboard, or selects the command where there is none (plain http). |
| `RestartGateway` | `command`, `onDone`, `variant`. Restart gateway through `SDK.api.restartGateway()` after Hermes's own question ("Restart gateway?"), then `getActionStatus("gateway-restart", 5)` every 1.5 s, at most 80 times; a toast at the end, an exit code other than 0 an error line with the last output line. Without that API, `command` (default `hermes gateway restart`) to copy. Parts, Setup and Polymetis use it wherever a change needs a restart. |
| `ActionButton` | `action` (an entry of `GET /actions`), `label`, `args`, `variant`, `why`, `onDone(result, error)`. Posts `/actions/<id>`, follows its job, shows the log and asks first when `confirm` is set. It runs only an entry whose `available` is `true`: without an entry, or with another value, it stays off and says why (the entry's `why`, else the `why` prop). Never make up an entry in the page. |
| `Switch` | `id`, `on`, `onChange(boolean)`, `label`, `disabled` |
| `Section` | `title`, `extra`, children: a titled part of a card |
| `KeyValue` | `items`: `[name, value]` pairs; empty values are left out |
| `Table` | `columns` (header texts), `caption` (for screen readers), children (the rows) |
| `Icon` | `name`, one of `ICONS`; hidden from screen readers |
| `Empty`, `Problem`, `Where` | the older forms: muted text, an error line, a local or cloud badge |

Shared components: `Split` and `Week` (`21-charts.js`), `RouteMap` (`22-route-map.js`), `AttentionPanel` and `useAttention()` (`23-attention.js`), and `Field`, `NumberInput`, `RouteList`, `Chips`, `Hints`, `SettingsCard` and `slotIsLocal(upstreams, slot)` (`24-settings-kit.js`).

The rest of the core:

- `usePoll(path, ms)` returns `{ data, error, loading, missing, reload }`. Components that show one path share one request, it asks only while the browser tab is visible, and a path the server lacks (404, `missing`) is not asked again. A `null` path asks nothing.
- `api(path, init)`, `post(path, body)` and `send(method, path, body)` go to `/api/plugins/polytropos/<path>` through the SDK's `fetchJSON`, which adds the session token. `problem(error)` gives the server's reason, and `isMissing(error)` tells a route the server does not have yet.
- `ViewLink({ view, children, className, label, title })` is a real link to a view (copy it, open it in a new tab); a plain click stays in the app. `navigate(href)` and `viewHref(view)` do the same from code. The view lives in the URL as `?view=<id>`, beside Hermes's own `profile`, under Hermes's base path when the dashboard has one. The page reads the view from the address on every render. Hermes's router does not render the tab again for its own pushes (its sidebar link to the tab) and sends no event, so the page also renders again on the Navigation API's `currententrychange` where the browser has it, and `navigate()` to the address already shown sends popstate, so a click on the tab's own nav catches up anywhere.
- `ErrorBoundary` with `inline` (a part says it broke), `quiet` (renders nothing) or neither (the whole page, with Reload).
- Formatting in `12-format.js`: `num`, `plural`, `tokens`, `bytes`, `seconds`, `clock`, `ago`, `until`, `pct`. A value the server did not send shows as `unknown`; write `none` for an empty list. Never a dash for no value: a screen reader says "em dash".

## What needs attention

The Overview's first card and the dot in Hermes's sidebar read three routes of the server side:

- `GET /attention` returns `{ "items": [{ "id", "part", "level": "fail" | "warn" | "info", "title", "detail", "fix" }], "checked_at" }`. `fix` is `{ "action", "label" }` for an action the server runs, `{ "command" }` for one to copy, or `null`.
- `GET /actions` returns `{ "actions": [{ "id", "label", "part", "confirm", "available", "why" }] }`.
- `POST /actions/<id>` with `{ "args": {} }` returns `{ "job" }` or `{ "result" }`, and `GET /jobs/<job>` returns `{ "id", "action", "state": "running" | "done" | "failed", "started", "ended", "lines", "result", "error" }`.

The list is asked for at most every 15 seconds, only while the tab is visible, and worst first. On a server without `/attention` (404) the Overview shows the router notes it showed before, and the dot follows `/status` as before. When `/attention` fails otherwise, the Overview says so with Try again, and the dot turns to a warning, "could not check what needs attention".

The confirmation is the page's job, so a fix's button runs only through the server's entry of its action: while `/actions` loads it stays off and says it is checking, and when `/actions` fails, is missing (404) or does not list the action, it stays off and says which. An entry with `confirm` asks first, in Hermes's `ConfirmDialog`.

## After an update

The browser loads a new page at once, but the dashboard keeps running the server side it imported at its start. `plugin_api.py` reads the plugin's version at import and returns it from `/status` as `api_version`; the bundle carries `POLY_VERSION` from `manifest.json`. When the two differ, the page shows "Restart hermes dashboard to finish the update". On a plugin SDK of another major version than 1 the tab shows a notice and registers no cards.

## Theme

Everything comes from Hermes's theme, so every theme carries over, light ones too. `10-base.css` defines the tokens on `.poly`:

| Token | From |
|---|---|
| `--poly-text`, `--poly-muted` | `--color-card-foreground`, `--color-muted-foreground` |
| `--poly-card`, `--poly-sunk`, `--poly-line`, `--poly-strong` | `--color-card`, `--color-secondary`, `--color-border`, and the text at 45% |
| `--poly-local`, `--poly-cloud`, `--poly-bad`, `--poly-warn` | `--color-success`, `--series-input-token` (else `--color-primary`), `--color-destructive`, `--color-warning` |
| `--poly-ok-text`, `--poly-warn-text`, `--poly-bad-text` | the hue mixed half with `--poly-ink`, black on a light card and white on a dark one: 4.5:1 or more on every bundled theme |
| `--poly-ring`, `--poly-radius` (0, Hermes is square), `--poly-mono`, `--poly-display`, `--poly-ease` | |

Text in a status colour uses a `--poly-*-text` token; fills (dots, bars, keys) use the pure hue. Hermes's utilities sit in CSS layers, so the tab's unlayered rules win over them.

## Motion

All animation is CSS. JS at most sets a class or a custom property: the count-up animates the registered `--poly-n` to `--poly-to`, and a route row that moves gets `--poly-flip` and `poly-flip-from` for one frame, then its transition takes it home. Keyframes live in `99-motion.css`, with the one `@media (prefers-reduced-motion: reduce)` block that turns every animation and transition under `.poly` off. A new animation adds its keyframes there; never add a second reduced-motion block.

## Tests

- `tests/test_dashboard_build.py`: dist is what src builds, the bytes are stable, the manifest matches `plugin.yaml` and the folder, no HTML strings in `src/`, one reduced-motion block, a byte order mark is dropped, and the build refuses a name declared twice.
- `tests/dashboard_smoke.js`, run by that test when `node` is on PATH: it loads the bundle with a small stand-in for React and the SDK and canned API answers, and renders every view and slot with the SDK's components and without them. It fails on a render error, hooks out of order, an object as a child, a list without keys, a control without a name, an id used twice or a page that keeps rendering, and it follows links, a settings draft (also across a switch of profile, which runs the bundle again), an action (also while `/actions` loads, fails or lacks it, and with a confirmation), the 404 and failure fallbacks, the restart banner, the empty states of the local model, and pushes of Hermes's own router. A route answer `"pending"` never answers and a number fails with that status. Run it alone with `node tests/dashboard_smoke.js`. It does not replace a look in a real browser.

## Smoke tests

`tests/dashboard_smoke.js` renders every view and slot under a stand-in React. Do not edit its lists. A package adds
`tests/smoke/<package>.js`, a CommonJS module, and the harness loads every file there in name order:

```js
module.exports = {
  views: ["freellmapi"],      // view ids this package adds to the nav
  drop: ["quota"],            // base view ids this package takes out of the nav (only the package that owns that change)
  slots: ["env:top"],         // slot names this package registers
  marks: { freellmapi: "Getting started" },  // text only that view shows: not its tab, nor its help terms
  fixtures: function (o, NOW) {              // answers for this package's routes, keyed "METHOD /path"
    return { "GET /freellmapi/quota": { pools: [] } };
  },
  checks: async function (H) {               // extra checks; see the H object at the end of the harness
    const env = H.load({});
    H.ok("freellmapi: renders");
  },
};
```

A value can be an object, a function `(rest, body) => answer`, `"pending"` (never answers) or a status number (fails).
Each view is rendered through `?view=<id>` and passes `clean()`: no thrown error, no React key warning, no control
without a name.
