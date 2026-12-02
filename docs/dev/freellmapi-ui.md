# The FreeLLMAPI view: the dashboard contract

This is the browser side of FreeLLMAPI in the Polytropos tab. It adds no server routes and no actions: it uses the routes and actions of [freellmapi.md](freellmapi.md), and the kit and registries of [dashboard.md](dashboard.md).

| File | What it holds |
|---|---|
| `dashboard/src/58-freellmapi-ui-view.js` | The view `freellmapi`: health with one fix per state, the getting-started checklist, the service card, the page itself and its help terms |
| `dashboard/src/59-freellmapi-ui-keys.js` | Providers: the configured count, the chips, the key helper dialog, the provider switch with its privacy confirm, the no-key offer and the sign-in form |
| `dashboard/src/60-freellmapi-ui-quota.js` | Quota outlook (pools with unit, window, balance and forecast) and this month's usage |
| `dashboard/src/73-freellmapi-ui-env.js` | The `env:top` card on Hermes's Keys page |
| `dashboard/src/74-freellmapi-ui-banner.js` | The `header-banner` outage line |
| `dashboard/src/53-view-quota.js` | The old Quota view, now a hidden view that sends `?view=quota` to `?view=freellmapi` |
| `dashboard/src/58-freellmapi-ui.css`, `73-…`, `74-…` | Styles; classes start with `poly-fl-` |
| `tests/smoke/freellmapi-ui.js` | Smoke fixtures and checks: every health state, empty, error and loading states, the key helper, the slots |
| `tests/test_p2_freellmapi_ui_demo.py` | The demo's FreeLLMAPI stand-in against the backend functions the routes call |

Every top-level name starts with `Fl`. `53-view-quota.css` is gone: its classes had no other user.

## The view

`{ id: "freellmapi", label: "FreeLLMAPI", order: 40 }`, where Quota was. `{ id: "quota", hidden: true }` stays registered, so a bookmark or a link from another package still lands: it replaces the history entry with `?view=freellmapi` (keeping React Router's state) and fires `popstate`, so Back never returns to the redirect. Without `history.replaceState` it calls the kit's `navigate`.

The view's parts, top to bottom:

1. **Health.** The state from `/status` → `freellmapi.health` (see freellmapi.md), its title and detail, and one button for its `fix`: `freellmapi.repoint` ("Use port N"), `freellmapi.install_store` (Windows, through the Store's own consent), `freellmapi.start`, `freellmapi.restart`, or `freellmapi.connect` ("Connect", "Connect again", "Use the unified key"). A fix with a `command` is a command to copy. `no_providers` and `providers_failing` add a button that opens the providers. Under it, the facts that ask for something, each with its own action: FreeLLMAPI does not start at sign-in (`freellmapi.login_start`, or the way to do it by hand for the `.exe`), LAN access is on, FreeLLMAPI's Connect Hermes replaced the router (`router.make_default`), providers that log prompts are on (`freellmapi.privacy_default`), an update waits (`update.freellmapi`). When `/actions` has no entry for an id, the manual command shows instead (`FlManual`). A server whose card has no `health` gets the state `FlHealthOf` makes from `running`, `key` and `healthy`.
2. **Getting started.** FreeLLMAPI's own three steps to a first request: add a provider key, send a test request, connect your app. It waits for the provider list and usage to answer, so a set-up install never flashes it, and it goes away once all three are done. A done step folds to its title.
3. **Providers.** "N of M providers configured", the configured providers with their keys, status and switch, and chips for the rest (a few common free ones first, then the others, then the ones Polytropos marks as not free). A chip opens the key helper.
4. **Quota outlook** and **This month**, from `/freellmapi/quota` and `/freellmapi/usage`.
5. **Service.** How it runs, the release with its pin and whether an update waits, the address, the Windows app and whether it starts at sign-in, LAN access, the managed dashboard account, the last log lines and a command that shows more of the log. Start is offered for `not_running` only when Polytropos runs the service (`managed`) or the desktop app (`desktop`), restart only for `managed`, and neither when the Health card already shows that button.

### The key helper

A dialog per provider: its signup link, free tier and key help, privacy labels (logs, trains, human review) with Polytropos's note, the stored keys with a Test button each, the provider switch and a form to add a key. The key field is `type=password` with autocomplete off; the form clears it before the request leaves, and nothing sends it back (the answer is FreeLLMAPI's id, status and notice). A pasted key is then tested at once by its id, as its Test button does, and one toast gives the verdict ("Key added: healthy"). A provider that needs no key gets "Use without a key" instead. It uses Hermes's `Dialog` when the SDK has one and a focus-trapping panel otherwise; Escape closes both and focus returns to the opener.

Turning on a provider that logs or trains asks first and names what it does. The privacy-default action keeps Kilo, AI Horde and OVH off on a new install; this view never turns them on by itself.

Without a dashboard session (`session: "sign_in_needed"`) the provider list still shows every provider with its signup link, and a sign-in form takes FreeLLMAPI's dashboard email and password. The password field is cleared before the request; the session stays on the server. `setup_needed` links to FreeLLMAPI's own dashboard, which only answers on the machine that runs it, so from another device the view says so instead.

## Slots

| Slot | Component | Shows |
|---|---|---|
| `env:top` | `FlEnvCard` | The state of `FREELLMAPI_API_KEY` (not set, refused, a client key, not checked while FreeLLMAPI is down, accepted, set), the Connect fix when there is one, Check again, and a link to the view. Nothing while `/status` loads. |
| `header-banner` | `FlBanner` | One line while FreeLLMAPI is down or refuses the key (every state except `healthy` and `client_profile_key`), and when the memory guard also pauses local turns, that nothing can answer now. Never while all is well. |

The banner reads the shared `/attention` list (`freellmapi.<state>` items) and asks `/status` only when an outage shows (for the guard) or the server has no attention list. "Dismiss for this session" stores the outage's id in `sessionStorage` under `polytropos.fl-banner` (`<id>` or `<id>:paused`), so a new or worse outage shows again, and recovery clears it. A browser without `sessionStorage` dismisses until the page reloads. Red for a `fail` state or paused local turns, amber otherwise.

## Requests

| Request | When |
|---|---|
| `GET /status` | Every 15 s on the view, 30 s for the Keys card, 60 s for the banner during an outage; polls are shared per path |
| `GET /actions` | Every 60 s, only while a fix button needs an entry |
| `GET /freellmapi/providers` | Every 30 s on the view |
| `GET /freellmapi/quota` | Every 30 s on the view |
| `GET /freellmapi/usage` | Every 60 s on the view |
| `GET /freellmapi/service`, `GET /freellmapi/logs` | Every 30 s on the view |
| `POST /freellmapi/keys`, `/keys/{id}/test`, `/providers/{platform}`, `/keyless/{enable|dismiss}`, `/sign-in` | On a click |
| `POST /actions/{id}` | A fix button, through the kit's `ActionButton` |

After any change the view asks every FreeLLMAPI poll again at once (`FlReload`); the server forgot its caches. `FlSend` passes `allowUnauthorized`, so a 401 from FreeLLMAPI's session never reloads Hermes's page.

## FreeLLMAPI's words

The quota and getting-started texts follow FreeLLMAPI's own dashboard (MIT, credited in `THIRD_PARTY_NOTICES`): the window names (fixed schedule, rolling window, refills steadily, reset time from the provider), its low-balance rule (under 10 % left, or at most 20 left of a limit of 200 or more), "Running low soon", "Already exhausted", "Not enough data", the unknown balance shown as unknown and never as 0, and its three setup steps. Only words and logic are reused, not its markup.

## The demo

`scripts/dashboard_demo.py`'s FreeLLMAPI stand-in, in the block marked `p2-freellmapi-ui`, answers every route above needs: `/api/auth/status`, `/api/auth/desktop-session`, `/api/auth/login` (refuses: the desktop session is the way in), `/api/settings/api-key`, `/api/settings/version`, `/api/keys/providers`, `GET`/`POST /api/keys`, `PATCH /api/keys/platform/{p}`, `/api/keys/keyless-available` with `enable` and `dismiss`, `POST /api/health/check/{id}`, `GET /api/health` (request pools with windows, token pools, one unknown balance), `/v1/usage` and the root page. `/api/*` wants the session as a bearer token. Its dashboard requests never enter `/_seen`, so a key pasted in the demo is not kept anywhere.
