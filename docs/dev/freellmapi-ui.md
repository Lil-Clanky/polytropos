# The FreeLLMAPI view: the dashboard contract

This is the browser side of FreeLLMAPI in the Polytropos tab. It uses the routes and actions of [freellmapi.md](freellmapi.md) and the kit and registries of [dashboard.md](dashboard.md), and adds two routes of its own (see [Its routes](#its-routes)) and no actions.

| File | What it holds |
|---|---|
| `dashboard/src/58-freellmapi-ui-view.js` | The view `freellmapi`: health with one fix per state and Test the keys, the getting-started checklist, the service card, the page itself and its help terms |
| `dashboard/src/59-freellmapi-ui-keys.js` | Providers: the configured count, the chips, the key helper dialog, the provider switch and "Use without a key" with their privacy question, the no-key offer and the sign-in form |
| `dashboard/src/60-freellmapi-ui-quota.js` | Quota outlook (pools with unit, window, balance and forecast, the provider counts) and this month's usage |
| `dashboard/src/73-freellmapi-ui-env.js` | The `env:top` card on Hermes's Keys page |
| `dashboard/src/74-freellmapi-ui-banner.js` | The `header-banner` slot: the outage line and the quota notice |
| `dashboard/src/75-freellmapi-ui-logs.js` | The service card on Hermes's Logs page (`logs:top`) and on the Overview while FreeLLMAPI is down |
| `dashboard/src/53-view-quota.js` | The old Quota view, now a hidden view that sends `?view=quota` to `?view=freellmapi` |
| `dashboard/src/58-freellmapi-ui.css`, `73-…`, `74-…` | Styles; classes start with `poly-fl-` |
| `freellmapi_ui.py`, the `p2-freellmapi-ui` block at the end of `dashboard/plugin_api.py` | Its two routes |
| `tests/smoke/freellmapi-ui.js` | Smoke fixtures and checks: every health state, empty, error and loading states, the key helper, the quota rules, the steps, the Overview, the slots |
| `tests/test_p2_freellmapi_ui_routes.py` | The two routes, against a stand-in of FreeLLMAPI |
| `tests/test_p2_freellmapi_ui_demo.py` | The demo's FreeLLMAPI stand-in against the backend functions the routes call |

Every top-level name starts with `Fl`. `53-view-quota.css` is gone: its classes had no other user. The Overview's FreeLLMAPI tile (`Health` in `50-view-overview.js`) follows `health` as the attention list does: its level sets the colour, and any state but `healthy` is its line, so a profile without a key is never "Healthy".

## The view

`{ id: "freellmapi", label: "FreeLLMAPI", order: 40 }`, where Quota was. `{ id: "quota", hidden: true }` stays registered, so a bookmark or a link from another package still lands: it replaces the history entry with `?view=freellmapi` (keeping React Router's state) and fires `popstate`, so Back never returns to the redirect. Without `history.replaceState` it calls the kit's `navigate`.

The view's parts, top to bottom:

1. **Health.** The state from `/status` → `freellmapi.health` (see freellmapi.md), its title and detail, and one button for its `fix`: `freellmapi.repoint` ("Use port N"), `freellmapi.install_store` (Windows, through the Store's own consent), `freellmapi.start`, `freellmapi.restart`, or `freellmapi.connect` ("Connect", "Connect again", "Use the unified key"). A fix with a `command` is a command to copy. `no_providers` adds "Add a provider key", which opens the providers. `providers_failing` adds **Test the keys**: it tests every failing key (an enabled key of an enabled provider whose status is not healthy or rate-limited) through `POST /freellmapi/keys/{id}/test`, as each key's Test button does, then says the verdicts in one toast ("Tested 2 keys: 1 healthy, 1 could not be tested") and reads the page again. Without a key list (no dashboard session) that button is "Show the providers", where the sign-in is. Under it, the facts that ask for something, each with its own action: FreeLLMAPI does not start at sign-in (`freellmapi.login_start`, or the way to do it by hand for the `.exe`), LAN access is on, FreeLLMAPI's Connect Hermes replaced the router (`router.make_default`), providers that log prompts are on (`freellmapi.privacy_default`), an update waits (`update.freellmapi`). When `/actions` has no entry for an id, the manual command shows instead (`FlManual`). A server whose card has no `health` gets the state `FlHealthOf` makes from `running`, `key` and `healthy`.
2. **Getting started.** FreeLLMAPI's own three steps to a first request: add a provider key, send a test request, connect your app. As FreeLLMAPI's checklist, it is gone for good once there are keys and FreeLLMAPI has served a request: the count is FreeLLMAPI's own 30-day total from `GET /freellmapi/setup`, and this month's usage when that total is not available. A profile with a client key, which gets no usage, still has that total. Once complete, or once dismissed with its × button, it is remembered per profile in `localStorage` (`polytropos.fl-steps:<profile>` = `done`), so a quiet month never brings it back and its count is not asked for again. It waits for the providers, the usage and the count, so a set-up install never flashes it, and while the count is unknown it shows nothing. A done step folds to its title.
3. **Providers.** "N of M providers configured", the configured providers with their keys, status and switch, and chips for the rest (a few common free ones first, then the others, then the ones Polytropos marks as not free). A chip opens the key helper.
4. **Quota outlook** and **This month**, from `/freellmapi/quota` and `/freellmapi/usage`. See [Quota](#quota).
5. **Service.** How it runs, the release with its pin and whether an update waits, the address, the Windows app and whether it starts at sign-in, LAN access, the managed dashboard account, the last log lines and a command that shows more of the log. Start is offered for `not_running` only when Polytropos runs the service (`managed`) or the desktop app (`desktop`), restart only for `managed`, and neither when the Health card already shows that button.

### The key helper

A dialog per provider: its signup link, free tier and key help, privacy labels (logs, trains, human review) with Polytropos's note, the stored keys with a Test button each, the provider switch and a form to add a key. The key field is `type=password` with autocomplete off; the form clears it before the request leaves, and nothing sends it back (the answer is FreeLLMAPI's id, status and notice). A pasted key is then tested at once by its id, as its Test button does, and one toast gives the verdict ("Key added: healthy"). A provider that needs no key gets "Use without a key" instead. It uses Hermes's `Dialog` when the SDK has one and a panel otherwise. The panel takes the focus, keeps Tab inside, and gives the focus back to its opener, or to the providers (`#poly-fl-providers`) when the opener is gone. Escape closes both, except an Escape from a question inside the panel, which that question's Cancel answers.

Turning on a provider that logs, trains on or lets people read prompts asks first and names what it does: the switch, "Use without a key" (nothing is sent before the answer) and the no-key offer's Enable all. The privacy-default action keeps Kilo, AI Horde and OVH off on a new install; this view never turns them on by itself.

Without a dashboard session (`session: "sign_in_needed"`) the provider list still shows every provider with its signup link, and a sign-in form takes FreeLLMAPI's dashboard email and password. The password field is cleared before the request; the session stays on the server. `setup_needed` links to FreeLLMAPI's own dashboard, which only answers on the machine that runs it, so from another device the view says so instead.

### Quota

Pools with a known balance are rated worst first, with FreeLLMAPI's rule for which balances to rate (`quota-balance.ts`):

| State | When | Needs attention |
|---|---|---|
| Refills within the hour | A token bucket, or a reset less than an hour away (or passed) | No |
| Already exhausted | Nothing left, and a reset time | Yes |
| Needs fresh data | Nothing left and no reset time: the server drops a reset that passed, so the balance is old. It shows as "0 of N last reported", with FreeLLMAPI's sentence on why | No |
| Low balance | FreeLLMAPI's verdict for a pool of its forecast, else its threshold (`threshold`: under 10 % left, or 20 or fewer left of a limit of 200 or more) | Yes |
| Running low soon | The forecast says it runs out before its reset | Yes |
| Within quota | Otherwise | No |

"Quota pools needing attention: N" counts the three that need it. Under it, the forecast's coverage, the providers by key state from `counts` ("Providers: 1 healthy, 1 rate-limited.") and each provider's tightest request pool from `providers[].requests_remaining_pct` ("Requests left per provider: Groq 6%."). Pools with an unknown balance are listed apart, with what was used; the providers rate-limited now come with when they resume.

## Outside the view

| Slot or card | Component | Shows |
|---|---|---|
| `env:top` | `FlEnvCard` | The state of `FREELLMAPI_API_KEY` (not set, refused, a client key, not checked while FreeLLMAPI is down, accepted, set), the Connect fix when there is one, Check again, and a link to the view. Nothing while `/status` loads. Check again posts `/freellmapi/check`, so the next `/status` checks FreeLLMAPI anew, then reads `/status`. |
| `header-banner` | `FlHeaderBanner` | The outage line (`FlBanner`) and the quota notice (`FlQuotaNotice`). |
| `logs:top` | `FlLogsCard` | The service card ("FreeLLMAPI service") with the state, the last log lines, Start or Restart, and a link to the view. Nothing until `/status` answers. |
| Overview card `freellmapi-service`, order 25 | `FlOverviewService` | The same card under the tiles while FreeLLMAPI is `not_running` or `unhealthy`, so its log says why. The attention list above it holds the fix, so the card offers Start only on a server without that list. |

**The outage line.** One line while FreeLLMAPI is down or refuses the key (every state except `healthy` and `client_profile_key`), and when the memory guard also pauses local turns, that nothing can answer now. Never while all is well. It reads the shared `/attention` list (`freellmapi.<state>` items) and asks `/status` only when an outage shows (for the guard) or the server has no attention list. "Dismiss for this session" stores the outage's id in `sessionStorage` under `polytropos.fl-banner:<profile>` (`<id>` or `<id>:paused`), so a new or worse outage shows again, another profile keeps its own line, and recovery clears it. Red for a `fail` state or paused local turns, amber otherwise.

**The quota notice.** One toast, on whatever page is open, when a pool runs low: the pools of `health.low_pools` (FreeLLMAPI's low-balance verdict, or a forecast that runs out within the hour), except a pool that refills within the hour and an empty one without a reset time, as the outlook rates them. Several at once make one sentence ("Free quota runs low: Groq (800 requests left), …"). It asks `/status` only while the attention list has a `freellmapi.quota.*` item, or on a server without that list. Each pool is told once: `localStorage` keeps `{ pool: when }` under `polytropos.fl-quota-notice:<profile>`, and a pool stays quiet for 6 hours after it was told, also when it recovers in between; after that, its next low spell is told again. The toast goes through `notify()`, the overlay slot's `ToastHost`, so it shows outside the tab too.

`<profile>` is Hermes's `?profile=` (empty for the default profile). Without `localStorage` or `sessionStorage` (a locked-down browser) nothing is kept, and a dismissal lasts until the page reloads.

## Its routes

Both are in the block marked `p2-freellmapi-ui` at the end of `dashboard/plugin_api.py`; `freellmapi_ui.py` holds the logic.

| Route | Answer |
|---|---|
| `GET /freellmapi/setup` | `{ available, requests, session, reason }`: FreeLLMAPI's own count of requests in the last 30 days (`totalRequests` of `/api/analytics/summary?range=30d`, as its getting-started checklist reads it), through the dashboard session. `available: false` with `requests: null` and a `reason` when there is no session (`session` as in freellmapi.md), FreeLLMAPI does not answer, or the answer holds no count. Kept 60 s per profile. |
| `POST /freellmapi/check` | `{ ok: true }`: forgets the cached `/status` check and FreeLLMAPI's cached answers for this profile (`freellmapi_api.forget`) and the 30-day count, so the next requests ask anew. |

## Requests

| Request | When |
|---|---|
| `GET /status` | Every 15 s on the view, 30 s for the Keys card and the Logs card, 60 s for the banner during an outage and for the quota notice while a quota item is listed; polls are shared per path |
| `GET /attention` | Every 15 s, shared with the header dot, for the banner and the quota notice |
| `GET /actions` | Every 60 s, only while a fix button needs an entry |
| `GET /freellmapi/providers` | Every 30 s on the view |
| `GET /freellmapi/quota` | Every 30 s on the view |
| `GET /freellmapi/usage` | Every 60 s on the view |
| `GET /freellmapi/setup` | Every 60 s on the view, until the steps are done or dismissed in this profile |
| `GET /freellmapi/service`, `GET /freellmapi/logs` | Every 30 s on the view, on the Logs page, and on the Overview while FreeLLMAPI is down |
| `POST /freellmapi/keys`, `/keys/{id}/test`, `/providers/{platform}`, `/keyless/{enable|dismiss}`, `/sign-in`, `/check` | On a click |
| `POST /actions/{id}` | A fix button, through the kit's `ActionButton` |

After any change the view asks every FreeLLMAPI poll again at once (`FlReload`); the server forgot its caches. `FlSend` passes `allowUnauthorized`, so a 401 from FreeLLMAPI's session never reloads Hermes's page.

## FreeLLMAPI's words

The quota and getting-started texts follow FreeLLMAPI's own code (MIT, credited in `THIRD_PARTY_NOTICES`): the window names (fixed schedule, rolling window, refills steadily, reset time from the provider), the low-balance threshold of `server/src/services/quota-forecast.ts` (under 10 % left, or 20 or fewer left of a limit of 200 or more), the rule of `client/src/components/keys/quota-balance.ts` that a balance which refills within the hour, or whose window has passed, is not rated, "Running low soon", "Already exhausted", "Needs fresh data", "last reported", "Not enough data", the unknown balance shown as unknown and never as 0, and the three setup steps of `getting-started.tsx` with its rule for when they are done. "Refills within the hour" is Polytropos's own wording for what FreeLLMAPI leaves out. Only words and logic are reused, not its markup.

## The demo

`scripts/dashboard_demo.py`'s FreeLLMAPI stand-in, in the block marked `p2-freellmapi-ui`, answers every route above needs: `/api/auth/status`, `/api/auth/desktop-session`, `/api/auth/login` (refuses: the desktop session is the way in), `/api/settings/api-key`, `/api/settings/version`, `/api/keys/providers`, `GET`/`POST /api/keys`, `PATCH /api/keys/platform/{p}`, `/api/keys/keyless-available` with `enable` and `dismiss`, `POST /api/health/check/{id}`, `GET /api/health` (request pools with windows, token pools, one unknown balance), `/api/analytics/summary` (this month's requests and today's), `/v1/usage` and the root page. `/api/*` wants the session as a bearer token. Its dashboard requests never enter `/_seen`, so a key pasted in the demo is not kept anywhere.

## Asked of freellmapi_api.py

Two things this view works around, for the owner of the FreeLLMAPI backend:

- `health.low_pools`, and so the attention items `freellmapi.quota.<pool>`, include pools that refill within the hour (a per-minute window). The outlook and the notice leave them out by the rule above, but the attention list still shows them. Filtering them there, with the pool's window, would make the three agree.
- `_forecast_pool` and `_health_pools` drop a `reset_at` that has passed but keep `remaining`, so an empty pool without a reset time can be an old reading or one that never had a reset. Sending the passed reset (or a `stale: true`) would let the view say which.
