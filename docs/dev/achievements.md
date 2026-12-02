# Achievements: badges, levels and unlocks

Contract between the server side that counts them and every page that shows them: the tab's Achievements view with
its share cards, the Polytropos section on Hermes's own Achievements page, the unlock moment in the dashboard and the
unlock notice in Hermes Desktop. Owner: the P2-achievements work package. The user's side is in
[Achievements](../reference.md#achievements).

| File | What |
|---|---|
| `plugins/polytropos/achievements.py` | The catalog, the counting, the file, `view()` and `mark_seen()` |
| `plugins/polytropos/dashboard/plugin_api.py` | The two routes, in the block marked `p2-achievements` |
| `plugins/polytropos/dashboard/src/66-view-achievements.{js,css}` | The view `achievements`, the badge card, the tier tokens |
| `plugins/polytropos/dashboard/src/67-ach-share.{js,css}` | A badge's share card, 1200 by 630 pixels |
| `plugins/polytropos/dashboard/src/76-slot-achievements.{js,css}` | The `pre-main` slot (the section on Hermes's page) and the `overlay` slot (the unlock moment) |
| `plugins/polytropos/desktop/src/80-achievements.js` | The unlock notice in Hermes Desktop |

Everything is computed from what was recorded for the profile: the router's daily tally ([tally.md](tally.md)), the
profile's trace lines, rtk's ledger and the graphify graphs of the profile's projects. Nothing runs in the background:
a request to `GET /achievements` counts what is new and keeps the unlocks it finds.

## What counts

Never what the data cannot prove:

- Tokens count only when a model counted them itself; the tally's `est_in` and a line without `usage` count nothing.
- `auto` (and `auto:<x>`) is a choice, not a model, so it counts for no model badge. A FreeLLMAPI request whose provider
  FreeLLMAPI did not name counts for no provider.
- A trace line counts only when it names this profile, so lines from a router before 0.4.0 count nothing. A line that
  ended `failed`, or names no `slot`, had no model that answered.
- Open Weights Pilgrim, Free Lunch and Fallback Survivor count from the tally's `local_chats`, `free_tokens` and
  `rescued`, so a request counts also when its trace line rotated out of the shared routing log before any look. The
  trace lines still count, for days from before those fields: Free Lunch and Fallback Survivor take the higher of the
  two counts, and a chat counts once whether the tally or a trace line named it first (`trace.sessions`).
- A tally day whose key is not a real date, and a trace line whose `time` is not a finite number from 0 to a day ahead
  of now, count nothing, so a hand-edited file cannot fail the page.
- The router counts only in a profile that has it: `router` is true when the profile's own `plugins/` folder holds
  `polytropos-router` (`board._plugin_folder`), whatever router module the process has loaded (another profile's, or
  the stand-in the dashboard loads without one). `recording` reads that profile's `save_traces` as the router reads it:
  on unless it is `false`. With `save_traces: false` the router writes no trace and no tally, so nothing new counts;
  the answer says so in `recording` and each badge's `note`, and what was unlocked stays.

| id | Name | Category | Source | Counts | Tiers |
|---|---|---|---|---|---|
| `open_weights_pilgrim` | Open Weights Pilgrim | Model Lore | tally | chats (distinct keys of `local_chats`, and distinct `session` of trace lines with `local: true`) in which a model on this machine answered | 1, 3, 10, 30, 100 |
| `five_model_flight` | Five-Model Flight | Model Lore | tally | distinct models in `served_by` (the part after the first `/`, lower case) | 5, 10, 20, 40, 80 |
| `multi_model_mage` | Multi-Model Mage | Model Lore | tally | the same | 10, 20, 40, 80, 160 |
| `provider_polyglot` | Provider Polyglot | Model Lore | tally | distinct keys of `providers`, without `freellmapi` | 2, 3, 5, 8, 12 |
| `quota_saver` | Quota Saver | On This Machine | tally | `local` | 1, 100, 1k, 10k, 100k |
| `home_grown` | Home-Grown Tokens | On This Machine | tally | `tokens.local.in + out` | 10k, 100k, 1M, 10M, 100M |
| `unbroken_hearth` | Unbroken Hearth | On This Machine | tally | the largest `local_streak` | 10, 50, 250, 1k, 5k |
| `home_majority` | Home Majority | On This Machine | tally | the longest run of days in a row with `0 < local + cloud <= 2 * local` | 2, 7, 30, 90, 365 |
| `free_lunch` | Free Lunch | Routing | tally | `free_tokens`: `usage.in + out` of requests whose `slot` starts with `freellmapi/` and that are not local | 10k, 100k, 1M, 10M, 100M |
| `many_ways` | Many Ways | Routing | tally | `models` other than `auto` | 1, 25, 250, 2.5k, 25k |
| `fallback_survivor` | Fallback Survivor | Routing | tally | `rescued`: answered requests, not `cut`, where the router went on (`fell_back_from` is set and the answering `slot` is not in it) or FreeLLMAPI did (a `hops` entry names a `model` other than `served_by`) | 1, 25, 250, 2.5k, 25k |
| `long_voyage` | Long Voyage | Routing | tally | days with `local + cloud > 0` | 1, 7, 30, 100, 365 |
| `steady_course` | Steady Course | Routing | tally | the longest run of days in a row with `local + cloud > 0` | 3, 7, 30, 90, 365 |
| `privacy_keeper` | Privacy Keeper | Privacy and Thrift | tally | `memory.stripped` | 1, 50, 500, 5k, 50k |
| `lean_ponytail` | Lean Ponytail | Privacy and Thrift | tally | `ponytail_stripped` | 1, 100, 1k, 10k, 100k |
| `output_trimmer` | Output Trimmer | Privacy and Thrift | rtk | `summary.total_saved` of `rtk gain --format json` | 10k, 100k, 1M, 10M, 100M |
| `mapmaker` | Mapmaker | Privacy and Thrift | graphify | projects ever seen with their graphify graph built at their latest commit | 1, 2, 4, 8, 16 |

Fallback Survivor leaves out what proves no rescue: a non-streamed answer with a broken tool call that the router kept
because no other model answered (its own slot is then in `fell_back_from`), a failed key of the same model (a hop that
names the model that answered), and a bare `hops_total`.

The tiers are Hermes's, in its order and with its names: Copper, Silver, Gold, Diamond, Olympian. The four Model Lore
badges are Hermes's own (`plugins/hermes-achievements`), with its ids, names, icons and thresholds: Hermes's page reads
its session metadata, where every turn the router answers runs on `auto`, so it keeps them locked [114]. Poly counts
them from what really answered and shows them in its section on that page. Credit and license in `THIRD_PARTY_NOTICES`.

rtk's ledger is the profile's own when the profile's `.env` names `RTK_DB_PATH`, which Count this profile apart in the
Token savers view writes (the action `rtk.ledger.on`, [rtk-graphify.md](rtk-graphify.md)); else it is the ledger rtk
keeps for the whole machine: its default file, or the file `RTK_DB_PATH` names in the machine's environment, which is
passed on because `programs.child_env()` leaves it out. The badge's `note` says which. `rtk gain` runs at most every 10
minutes per profile (`RTK_TTL_S`), with `child_env()` so rtk gets no provider key, `RTK_TELEMETRY_DISABLED=1` so the
look sends nothing, no stdin and, on Windows, no console window. Without rtk, or with a ledger that cannot be read, the
badge is `available: false` with the reason in `note`, and its tiers so far stay.

Mapmaker reads the project scan of the Token savers view, `graphify_panel.panel(home)` (P2-rtk-graphify), at most every
10 minutes per profile (`GRAPHS_TTL_S`): a project counts once its `graph.fresh` is `true`, and stays counted when its
graph falls behind later. A project is kept as the panel's 12-hex-digit id, never its path. Without the panel module, or
when its scan fails, the badge is `available: false` with the reason in `note`.

### Levels

XP comes from the tally alone: 3 for each request a model on this machine answered (`local`), 1 for each a cloud model
answered (`cloud`) and 1 for each request to a cloud model that left stored memories out (`memory.stripped`). Level `L`
starts at `round(50 * (L - 1) ** 2.5)` XP: 50 for level 2, 283, 779, 1,600, then 12,150 for level 10 and 78,678 for
level 20. Each level has a rank, from Deckhand (1) to Polytropos (20); a level past 20 keeps that rank. A level reached
is an unlock like a badge's tier, and the level shown is never below the highest level unlocked.

### Days with requests

`activity` counts like ponytail's board: `active` is the days with `local + cloud > 0` among the last 84 (`ACTIVE_DAYS`),
`streak` the days in a row up to today, or up to yesterday while today has no request yet, and `longest` the best run
Steady Course has seen. They come from the tally, so a lost tally restarts the streak; Steady Course keeps its best.

### Never going back

A badge, a level and the counts behind them never go back, also when the tally or the traces lose days (a new machine
after `hermes backup`, a deleted state folder):

1. Each look first records the tiers and levels its counts crossed, with their times.
2. Then the tally days that are final, two days old or more (`FINAL_AFTER_DAYS`), go into `carry`, each once. A lost
   tally loses at most the last two days; the tally's 400 days serve only the runs of days (Home Majority, Steady
   Course), whose best is kept in `best`.
3. Every count keeps the highest value it showed in `high` (rtk's per ledger, `output_trimmer:<scope>`), and the XP
   too, so a count that the records can no longer prove still shows what they proved before. New requests count on top
   of the carry, never on top of `high`, so nothing counts twice.
4. A badge's value never shows below the threshold of a tier it unlocked, as after rtk's ledger moved to the profile.

## The file

`$HERMES_HOME/plugin-data/polytropos/achievements.json`, so every profile has its own, and `hermes backup` takes it
along. Beside it:

- `achievements.lock`: the lock file. The web dashboard and the Desktop's `hermes serve` can count at once, so `view()`
  and `mark_seen()` hold it (`state._hold`, plus a thread lock), waiting at most 2 seconds. It stays.
- `achievements.json.broken-<epoch seconds>`: a file that could not be read, moved aside. Counting starts over from what
  the tally and the traces still hold, and that first look announces nothing.

The file is compact JSON, replaced whole (a temp file, on disk through `fsync`, then `os.replace`), mode 0600. It holds
no message text, no key, no path of a project and no URL; a chat is remembered only as the first 16 hex digits of the
SHA-256 of its session id, the newest 5,000, so that Open Weights Pilgrim counts each chat once. Uninstall leaves the
file and `hermes polytropos purge` deletes it with the rest of `plugin-data/polytropos/`.

```json
{"v": 1, "profile": "/home/me/.hermes", "started": "2026-12-02T18:00:00+01:00", "n": 13, "seen": 11,
 "unlocks": [{"n": 1, "kind": "badge", "id": "provider_polyglot", "tier": "Copper", "at": "2026-11-30T17:00:00+01:00"},
             {"n": 11, "kind": "level", "level": 3, "at": "2026-12-01T17:00:00+01:00"}],
 "carry": {"until": "2026-11-30", "days": 1, "day": {"requests": 4, "local": 2, "...": "a tally day"}},
 "best": {"home_majority": 1, "steady_course": 3},
 "high": {"quota_saver": 104, "xp": 373, "output_trimmer:machine": 25000},
 "graphs": {"fresh": ["0123456789ab"]},
 "trace": {"through": 1764691200.0, "sessions": ["3f1c0e1b2a9d8c7e"], "chats": 1, "free_tokens": 0, "survived": 0}}
```

- `unlocks`: every unlock, numbered by `n` (1, 2, ...) in the order they happened: by `at`, then in catalog order, badges
  before levels. An unlock is never taken back, also when the tally drops its days or the traces rotate. A changed
  threshold leaves the unlocks recorded so far.
- `at`: when the count crossed the tier, as an ISO time with offset. From the tally it is the `last` request of the day
  that crossed it, from a trace line its `time`, and for rtk and the graphs the time of the look. `null` for a count
  that was already in `carry` when the file was started over.
- `n`: the newest number. `seen`: the newest number a page or the Desktop has shown, never more than `n`. The first look
  at a profile, without a file, sets `seen` to `n`, so the past arrives without a toast.
- `carry`: the final tally days, added once each after the look that recorded their crossings (`until` is the last day
  added), without their `local_chats`, whose chats are in `trace.sessions`. `days` counts those with a request, for
  Long Voyage.
- `best`: the longest runs of days seen so far, also from days the tally no longer holds.
- `high`: the highest value each count showed (see Never going back).
- `graphs.fresh`: the ids of the projects Mapmaker counted.
- `trace.through`: the `time` of the newest trace line counted. Each look counts only the profile's lines after it; a
  mark more than a day ahead of now is taken as now plus a day. `trace.sessions`: the last 5000 chats counted, from
  trace lines and from the `local_chats` of the tally's days after `carry.until`, so each counts once.

A file that does not hold `v: 1` is treated as broken. Every field is checked when it is read, and an unlock that is
not whole is dropped.

## Routes

Under `/api/plugins/polytropos/`, behind the dashboard's login, for the profile of the request. Errors are
`{"detail": "<a sentence to show>"}`, as in the other routes.

### GET /achievements

Counts what is new, keeps the unlocks it finds, and answers where everything stands. Kept 20 seconds per profile
(`board.cached`); `POST /achievements/seen` drops that copy in its own process.

```json
{"v": 1, "profile": "/home/me/.hermes", "router": true, "recording": true,
 "since": "2026-11-30T09:00:00+01:00", "checked_at": "2026-12-02T18:00:00+01:00",
 "level": {"level": 3, "rank": "Lookout", "xp": 373, "floor": 283, "next": 779, "to_next": 406, "next_rank": "Rigger",
           "pct": 18, "rules": [{"xp": 3, "what": "each request a model on this machine answered"}]},
 "activity": {"days": 84, "active": 3, "streak": 3, "longest": 3},
 "tiers": ["Copper", "Silver", "Gold", "Diamond", "Olympian"],
 "categories": ["Model Lore", "On This Machine", "Routing", "Privacy and Thrift"],
 "achievements": [{"id": "open_weights_pilgrim", "name": "Open Weights Pilgrim", "category": "Model Lore",
   "icon": "terminal", "description": "Chat with a model that runs on this machine.",
   "counts": "chats in which a model on this machine answered", "one": "chat", "unit": "chats", "source": "tally",
   "available": true, "note": null, "value": 1, "tier": "Copper", "next_tier": "Silver", "next_threshold": 3, "pct": 0,
   "tiers": [{"name": "Copper", "threshold": 1, "unlocked": true, "at": "2026-12-02T17:00:00+01:00"},
             {"name": "Silver", "threshold": 3, "unlocked": false, "at": null}]}],
 "unlocked": 11, "total": 85,
 "recent": [{"n": 13, "kind": "badge", "id": "output_trimmer", "name": "Output Trimmer", "icon": "zap",
             "tier": "Copper", "at": "2026-12-02T18:00:00+01:00"},
            {"n": 11, "kind": "level", "level": 3, "rank": "Lookout", "at": "2026-12-01T17:00:00+01:00"}],
 "news": [{"n": 12, "kind": "badge", "id": "open_weights_pilgrim", "name": "Open Weights Pilgrim", "icon": "terminal",
           "tier": "Copper", "at": "2026-12-02T17:00:00+01:00"}],
 "seen": 11, "newest": 13}
```

- `router`: the router is installed in this profile. `recording`: it is, with `save_traces` on, so new requests count.
- `since`: the first request in what the tally still holds or the carry, or `null`.
- `level.pct`: the way from `floor` to `next`, 0 to 99. `rules`: the XP rules, in words to show.
- `activity`: the days with requests (see Days with requests).
- `achievements`: every badge in catalog order, all five tiers in `tiers`. `tier` is the highest tier unlocked or
  `null`; `next_tier` and `next_threshold` are `null` at Olympian. `pct` is the way from the tier's threshold to the next
  one, 0 to 99, and 100 at Olympian. `value` is `null` when the source has no number (rtk), and never below the
  threshold of `tier`. `available: false` means nothing new can count now, and `note` says why; `note` is also set for
  rtk's scope while it counts.
- `unlocked`: tiers unlocked, of `total` (17 badges times five tiers). Levels are not in it.
- `recent`: the 10 newest unlocks, newest first. `news`: the unlocks after `seen`, oldest first, at most 10: the ones no
  page has shown. `news` is empty when the file could not be written or locked, so nothing is announced that is not kept.

### POST /achievements/seen

`{"n": 12}`: the unlocks up to number `n` were shown, so they are no news any more, in the dashboard or the Desktop.
Answers `{"seen": 12}`, the new `seen`, which never goes back and never past `newest`. A missing or wrong `n` is a 400,
a lock another process holds for over 2 seconds a 409 (`The achievements are being counted; try again.`), and a file
that cannot be written a 500. Without a file it answers `{"seen": 0}` and writes nothing.

## The pages

### The view

`66-view-achievements.js` registers the view `achievements` (label Achievements, order 80) and its help terms. It reads
`GET /achievements` through `usePoll` every 60 seconds (`AchPollMs`), the same poll as the slots, so the dashboard asks
once a minute for all of them, and never while its browser tab is hidden. It never posts. It shows the level with its
XP bar and rank, the tiers unlocked, the streak and the active days, the recent unlocks, and every badge by category
with its tier ladder, its progress to the next tier and the counts behind it. Numbers and dates use the dashboard's
language, which Hermes mirrors onto `<html lang>`; the text is English. States: loading (a skeleton), an error with Try
again, a server without the route (404: restart `hermes dashboard`), and the notices for traces off and no router.

### The share card

Each unlocked badge in the view has a Share button. `67-ach-share.js` draws its card on a canvas of 1200 by 630 pixels,
the size of Hermes's own share cards and the one social sites show whole, laid out like Hermes's: the icon in a ring of
the tier's colour on the left; the category, the name, the tier with its count, the description, the level and
`POLYTROPOS FOR HERMES AGENT` on the right. The colours and fonts are the page's: small probe elements each take one
token (`--poly-card`, `--poly-text`, `--poly-muted`, `--poly-line`, the tier's `--poly-ach-tier` and `--poly-ach-text`,
`--poly-display`, `--poly-mono`), and the script draws in what the browser worked out. The card opens in Hermes's
`Dialog` (a panel at the top of the view without it, which Escape and Close close, the focus going back to the Share
button) with the card as an image with its text in `alt`, Download PNG (a link with `download`,
`polytropos-<id>-<tier>.png`) and, on a secure page with `ClipboardItem`, Copy image. The card stays in the browser:
nothing is uploaded and there is no share link. A browser that cannot draw or export the canvas says so.

### On Hermes's pages: the pre-main and overlay slots

`76-slot-achievements.js` registers two components:

- **The section, in `pre-main`** (above the page). Only when the path ends in `/achievements` (under a base path too;
  it follows `popstate` and the Navigation API), a Polytropos section above Hermes's own list, styled like Hermes's
  badges: the four Model Lore badges, the level, the tiers unlocked and a link to the view. Hermes's list cannot be
  extended, so poly draws its own. It renders nothing in a profile without the router and without unlocks, and on other
  pages it renders and asks nothing.
- **The unlock moment, in `overlay`** (a layer over every page). When an answer has `news` the page has not announced:
  a toast through `notify()` (the overlay slot's `ToastHost`: the SDK's `Toast`, the tab's own `poly-toast` without it) with the newest unlock and
  how many more came with it, and that badge rising at the top right for 2.4 seconds. Under reduced motion there is no
  badge, only the toast: the JS leaves it out, and the CSS keeps it invisible without its animation. Then it posts
  `POST /achievements/seen` with the newest `n` of `news`, again for every answer that still lists them, without a
  second toast (`AchShown`). It asks `GET /achievements` on every page at the view's pace, the one request the view and
  the section share.

Hermes keeps one component per plugin and slot (`registerSlot` replaces), and `99-main.js` registers every entry of
`POLY.slots` on its own. P2-onboarding also takes `pre-main` (its reminder) and `overlay` (its welcome dialog), so after
both packages are merged the later registration wins and the other disappears. The merge must change two shared files,
which this package does not touch:

- `99-main.js`: one component per slot that renders every entry of that slot, each in its own error boundary:

  ```js
  const bySlot = {};
  POLY.slots.forEach(function (s) { (bySlot[s.slot] = bySlot[s.slot] || []).push(guarded(s.Component, true)); });
  Object.keys(bySlot).forEach(function (slot) {
    const parts = bySlot[slot];
    PLUGINS.registerSlot("polytropos", slot, parts.length === 1 ? parts[0] : function () {
      return h(React.Fragment, null, parts.map(function (Part, i) { return h(Part, { key: i }); }));
    });
  });
  ```

  and in [dashboard.md](dashboard.md), `POLY.slots`: "one component per slot" becomes "several entries may share a
  slot; the shell renders them in file order".
- `tests/dashboard_smoke.js`: `registerSlot` already keeps the last component per slot, which after that patch is the
  one that renders them all; its check that every slot is registered compares slot names, so it needs no change. Until
  the patch, the smoke checks of the package registered first fail, which is the signal.

The moment's keyframes, `poly-ach-moment` and `poly-ach-medal`, are in `76-slot-achievements.css`, not in
`99-motion.css` as [dashboard.md](dashboard.md#motion) asks, so that this package changes no shared file. The one
reduced-motion block in `99-motion.css` turns them off like every other animation under `.poly`. Moving them there later
is a cut and paste.

### Hermes Desktop

`80-achievements.js` rides on the half's own poll and sets no timer: after a status answer, while the window is visible,
it asks `GET /achievements` at most once a minute (`AchEveryMs`), and at once after a switch of profile or connection.
New unlocks show as one `SDK.host.notify` (`kind: "success"`, `id: "polytropos-achievement"`, so a newer one replaces
it), titled `Polytropos: achievement unlocked` or `Polytropos: level up`; then it posts `POST /achievements/seen` like
the dashboard. Every failure is quiet: the status bar already says what is wrong. An answer for a profile no longer
shown, or after the plugin was turned off, says nothing.

Both sides post `seen`, so an unlock shows once in each app at most. The web dashboard and `hermes serve` are separate
processes, each with its own 20-second copy of the answer, so an unlock can show in both when both look within those
20 seconds.

## Names and styles

Every top-level name in these JS files starts with `Ach`, and every class with `poly-ach-`. The tier colours are tokens
on `.poly`: `--poly-ach-copper` (#b87333), `--poly-ach-silver` (#c0c7d2), `--poly-ach-gold` (#f2c94c),
`--poly-ach-diamond` (#67e8f9) and `--poly-ach-olympian` (#c084fc), Hermes's own. A class `poly-ach-tier-<tier>` (or
`-none`, or `-level` in the theme's primary colour) sets `--poly-ach-tier`; text in a tier colour is mixed half with
`--poly-ink`, so it reads on light and dark themes. The icons in `AchIcons` are Lucide's, by the names the server sends;
an unknown name draws the trophy.

## Adding a badge

1. A `Badge` row in `CATALOG`: a new `id` (unlocks are keyed by it, so never rename one), the category, an icon name,
   five rising thresholds and the source.
2. Its count: a function in `_SUMS` for a tally sum, in `_walk` for a distinct count, `_runs` for days in a row, or
   `_scan` for the traces, which a tally field should back so that rotation loses nothing. A count of another source
   gets its own reader, cached like `_gain`, and its `note`.
3. The icon in `AchIcons`, when it is new.
4. The row in `CATALOG` and `COUNTS` of `tests/smoke/achievements.js`, and a test in `tests/test_p2_achievements_count.py`.

The next look finds the tiers the new badge already reached, with their times, and announces them as news.

Not built: a badge for paying down shortcut debt, from ponytail's ledger (P2-ponytail, `ponytail-debt.json`). That
ledger keeps one count of shortcut markers per project root and day, without the marker word or the branch, so a drop
cannot be told apart from a branch switch, deleted files or a changed marker word, and counting it would count what the
data cannot prove. Once the ledger keeps the word and the branch with each day, the badge is one `CATALOG` row and a
reader like `graph_scan`.

## Tests

- `tests/test_p2_achievements_count.py`: the counting from a tally, the traces, rtk's ledger and the graphs, what does
  not count (a kept broken answer, a key retry, broken keys and times), the carry of final days, counts and levels that
  never go back, the router per profile, the runs of days and the streak, rtk's environment, the file (broken, locked,
  unwritable), news and seen, and the routes.
- `tests/test_p2_achievements_ui.py`: the smoke fixtures have the server's shape, the manifest lists `pre-main` and
  `overlay`, and the Desktop half (`tests/data/desktop/p2_achievements.mjs`) says new unlocks once and stays quiet on
  errors.
- `tests/smoke/achievements.js`: the view, the share card and both slots in every state, in the dashboard smoke test
  (`node tests/dashboard_smoke.js`): full, empty, traces off, no router, loading, error and 404; the share card drawn,
  not drawable, copied, in Hermes's dialog and in the panel; the section on Hermes's page and off it; the moment with
  and without the SDK's toast and under reduced motion.

Not seen in a real Hermes yet: the toast's and the moment's place and stacking over Hermes's pages from the `overlay`
slot, the share card's dialog, canvas, download and clipboard in real browsers, the tier colours on every theme, and
the notice in Hermes Desktop.
