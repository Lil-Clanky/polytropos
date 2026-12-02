"use strict";
/* Smoke checks of the FreeLLMAPI view, the env:top key card and the header-banner outage banner (freellmapi-ui).
   The fixtures have the shapes of plugins/polytropos/freellmapi_api.py's answers (docs/dev/freellmapi.md); the
   checks follow docs/dev/freellmapi-ui.md. */

const T = Date.now(), MIN = 60e3, HOUR = 3600e3;
function at(ms) { return new Date(T + ms).toISOString(); }
const SECRET = "gsk_live_0123456789abcdefSECRET";

const PRIVACY = {
  kilo: { logs: true, trains: true, human_review: false, note: "Kilo logs prompts and outputs and uses them for training." },
  ovh: { logs: true, trains: false, human_review: false, note: "Anonymous use without an account, so no agreement covers what happens to your prompts." },
  google: { logs: true, trains: true, human_review: true, note: "Outside the EEA, the UK and Switzerland, Google uses free-tier prompts to improve its products, and human reviewers can read them." },
};

function info(platform, name, extra) {
  return Object.assign({ platform: platform, name: name, free_tier: null, signup_url: "https://" + platform + ".example/keys", keyless: false,
    hidden: false, search: false, free: true, retired: false, privacy: PRIVACY[platform] || null,
    off_by_default: platform === "kilo" || platform === "ovh", key_help: "Sign in at " + platform + ".example, create an API key and paste it here.",
    kind: "chat" }, extra || {});
}
const NONE = { configured: false, key_count: 0, enabled_key_count: 0, enabled: false, keys: [] };

function providers(change) {
  const rows = [
    info("groq", "Groq", { signup_url: "https://console.groq.com/keys", configured: true, key_count: 1, enabled_key_count: 1, enabled: true,
      keys: [{ id: 1, label: "main", status: "healthy", enabled: true, keyless: false, last_checked_at: at(-HOUR), last_error: null }] }),
    info("kilo", "Kilo Gateway", { keyless: true, free_tier: "no key needed", signup_url: null, key_help: "No key needed.", configured: true,
      key_count: 1, enabled_key_count: 0, enabled: false,
      keys: [{ id: 2, label: "", status: "rate_limited", enabled: false, keyless: true, last_checked_at: null, last_error: "429 from upstream" }] }),
    info("google", "Google AI Studio", Object.assign({ signup_url: "https://aistudio.google.com/apikey" }, NONE)),
    info("cerebras", "Cerebras", Object.assign({ free: false, key_help: "Cerebras gives new accounts no free tier now." }, NONE)),
    info("tavily", "Tavily", Object.assign({ search: true, kind: "search", free_tier: "1,000 searches/month" }, NONE)),
  ];
  const out = { available: true, session: "ok", reason: null, summary: { total: 5, configured: 2, unconfigured: 3 }, providers: rows,
    keyless_available: [info("ovh", "OVH AI Endpoints", { keyless: true, free_tier: "no key needed", signup_url: null, key_help: "No key needed." })] };
  if (change) change(out);
  return out;
}

/** The answer without a dashboard session: Polytropos's own list, nothing configured known. */
function signedOut(session, reason) {
  return { available: false, session: session, reason: reason, summary: null, keyless_available: [],
    providers: providers().providers.map(function (p) {
      return Object.assign({}, p, { configured: null, key_count: null, enabled_key_count: null, enabled: null, keys: [] });
    }) };
}

function pool(platform, name, extra) {
  return Object.assign({ platform: platform, name: name, pool: platform + "::default", metric: "requests", source: "forecast", window: "fixed_calendar",
    used: null, remaining: null, limit: null, remaining_pct: null, balance: "unknown", reset_at: null, seconds_until_reset: null,
    low_balance: false, rate_per_min: null, estimated_exhaustion_at: null, minutes_left: null, runs_out_soon: false }, extra);
}

function quota(change) {
  const out = { available: true, generated_at: at(-MIN), threshold: { pct: 0.1, absolute: 20, absolute_min_limit: 200 },
    counts: { healthy: 1, rate_limited: 1, invalid: 0, unknown: 0 },
    providers: [{ platform: "groq", name: "Groq", status: "healthy", keys: 1, resume_at: null, last_error: null, requests_remaining_pct: 6 },
      { platform: "kilo", name: "Kilo Gateway", status: "rate_limited", keys: 1, resume_at: at(30 * MIN), last_error: "429 from upstream", requests_remaining_pct: null }],
    pools: [
      pool("groq", "Groq", { used: 13600, remaining: 800, limit: 14400, remaining_pct: 5.6, balance: "known", reset_at: at(5 * HOUR),
        seconds_until_reset: 18000, low_balance: true, rate_per_min: 2.5, estimated_exhaustion_at: at(320 * MIN), minutes_left: 320 }),
      pool("google", "Google AI Studio", { pool: "google::gemini-2.5-flash", window: "rolling_window", used: 100, remaining: 900, limit: 1000,
        remaining_pct: 90, balance: "known", reset_at: at(HOUR), seconds_until_reset: 3600 }),
      pool("kilo", "Kilo Gateway", { window: null, used: 42 }),
      pool("cloudflare", "Cloudflare Workers AI", { metric: "neurons", source: "health", remaining: 9000, limit: 10000, balance: "known",
        reset_at: at(8 * HOUR), seconds_until_reset: 28800, low_balance: null })],
    more_pools: "ok" };
  if (change) change(out);
  return out;
}

function usage(change) {
  const out = { available: true, month: "2026-12", resets_at: "2027-01-01T00:00:00.000Z", requests: 42, tokens: 9000,
    by_provider: [{ platform: "groq", name: "Groq", requests: 40, tokens: 8000 }, { platform: "removed", name: "Removed keys", requests: 2, tokens: 1000 }],
    by_key: [{ key_id: 1, platform: "groq", name: "Groq", label: "main", enabled: true, requests: 40, tokens: 8000, request_cap: null, token_cap: 100000 }] };
  if (change) change(out);
  return out;
}

const SERVICE = {
  managed: { kind: "managed", platform: "linux", installed: true, windows: null, desktop: null,
    managed: { tag: "v0.16.36", pinned: "v0.16.36", update: false, running: true, log: { kind: "journal", where: "journalctl --user -u freellmapi" },
      account: { email: "polytropos@freellmapi.local", password_file: "~/.local/share/polytropos/freellmapi/admin.json", reset_code: "journal" } } },
  desktop: { kind: "desktop", platform: "windows", installed: true, managed: null,
    windows: { app: "store", login_start: { kind: "store", enabled: false, fix: "freellmapi.login_start" },
      store_url: "https://apps.microsoft.com/detail/9PBN6G8K2B7F", winget: true, smart_app_control: "Smart App Control can block FreeLLMAPI.exe." },
    desktop: { port: 31415, lan_access: false, config: "C:\\Users\\x\\AppData\\Roaming\\FreeLLMAPI\\config.json" } },
  none: { kind: null, platform: "linux", installed: false, managed: null, windows: null, desktop: null },
};
const LOGS = { available: true, where: "journalctl --user -u freellmapi", lines: ["Server listening on http://127.0.0.1:3001", "3 providers ready", "Key gsk_...cdef checked: healthy"] };

const LINKS = { dashboard: "http://127.0.0.1:3001", keys: "http://127.0.0.1:3001/keys", loopback_only: true };
// state: [level, title, detail, fix], as freellmapi_api.health() words them
const STATES = {
  port_moved: ["fail", "FreeLLMAPI moved to port 31416", "The router still uses port 31415. Point it at port 31416; your routes stay as they are.", { action: "freellmapi.repoint", label: "Use port 31416" }],
  not_installed: ["fail", "FreeLLMAPI is not installed", "Polytropos sends cloud turns through FreeLLMAPI's desktop app. Install it from the Microsoft Store.", { action: "freellmapi.install_store", label: "Install from the Store" }],
  not_running: ["fail", "FreeLLMAPI is not running", "The service Polytropos runs has stopped. Start it, and look at its log if it stops again.", { action: "freellmapi.start", label: "Start FreeLLMAPI" }],
  unhealthy: ["fail", "FreeLLMAPI is not healthy", "Its own health check fails (database). Restart it, and look at its log if it stays like this.", { action: "freellmapi.restart", label: "Restart" }],
  no_key: ["fail", "Connect FreeLLMAPI to this profile", "This profile has no FREELLMAPI_API_KEY, so cloud turns and the classifier fail.", { action: "freellmapi.connect", label: "Connect" }],
  key_refused: ["fail", "FreeLLMAPI refused this profile's key", "The key was changed or made anew in FreeLLMAPI. Connect again to fetch the current one.", { action: "freellmapi.connect", label: "Connect again" }],
  no_providers: ["fail", "FreeLLMAPI has no provider keys yet", "Add a key for at least one provider on the FreeLLMAPI page, or accept the providers that need no key.", null],
  providers_failing: ["fail", "No FreeLLMAPI provider works right now", "Every provider key fails its health check. Test the keys on the FreeLLMAPI page.", null],
  providers_limited: ["warn", "Every FreeLLMAPI provider is rate limited", "Cloud turns fail until the first provider is back, in about 12 minutes.", null],
  client_profile_key: ["info", "Quota needs FreeLLMAPI's unified key", "This profile uses a client key: turns work, but quota and usage need the unified key.", { action: "freellmapi.connect", label: "Use the unified key" }],
  healthy: ["ok", "FreeLLMAPI is healthy", "3 providers ready.", null],
};
const DOWN = ["port_moved", "not_installed", "not_running"];

function health(state, extra) {
  const s = STATES[state];
  return Object.assign({ state: state, level: s[0], title: s[1], detail: s[2], fix: s[3], api_version: "0.4.1", ready_reason: null,
    ready_upstreams: 3, unified_key: state === "client_profile_key" ? false : true, mode: "managed", url: "http://127.0.0.1:3001", links: LINKS,
    port: { configured: 3001, expected: 3001, explicit: false }, lan_access: null, login_start: null, router_replaced: null, low_pools: [],
    logging_providers: [], update: null }, extra || {});
}

const ACTION_IDS = ["freellmapi.connect", "freellmapi.repoint", "freellmapi.start", "freellmapi.stop", "freellmapi.restart",
  "freellmapi.install_store", "freellmapi.login_start", "freellmapi.privacy_default", "router.make_default", "update.freellmapi"];
function actions() {
  return { actions: ACTION_IDS.map(function (id) {
    return { id: id, label: id, part: id.split(".")[0], available: true, why: null,
      confirm: id === "freellmapi.install_store" ? "winget installs FreeLLMAPI from the Microsoft Store and accepts the Store's terms." : null };
  }) };
}

/** Every string a rendered tree holds: its text and its string props (an input's value, a label). */
function strings(n, out) {
  out = out || [];
  if (typeof n === "string") out.push(n);
  else if (Array.isArray(n)) n.forEach(function (c) { strings(c, out); });
  else if (n && typeof n === "object" && n.props) {
    Object.keys(n.props).forEach(function (k) { if (typeof n.props[k] === "string") out.push(n.props[k]); });
    strings(n.children, out);
  }
  return out;
}

function storage() {
  const items = {};
  return { items: items, getItem: function (k) { return k in items ? items[k] : null }, setItem: function (k, v) { items[k] = String(v); },
    removeItem: function (k) { delete items[k]; } };
}

module.exports = {
  views: ["freellmapi"],
  drop: ["quota"],
  slots: ["env:top", "header-banner"],
  marks: { freellmapi: "Quota outlook" },
  fixtures: function () {
    return {
      "GET /freellmapi/providers": function () { return providers(); },
      "GET /freellmapi/quota": function () { return quota(); },
      "GET /freellmapi/usage": function () { return usage(); },
      "GET /freellmapi/service": SERVICE.managed,
      "GET /freellmapi/logs": LOGS,
    };
  },
  checks: async function (H) {
    const assert = H.assert, textOf = H.textOf, findAll = H.findAll, findOne = H.findOne, button = H.button, click = H.click;
    const role = function (r) { return function (n) { return n.props.role === r; }; };
    const named = function (name) { return function (n) { return n.props["aria-label"] === name; }; };
    const has = function (tree, text) { return textOf(tree).indexOf(text) >= 0; };
    const posted = function (env) { return env.calls.filter(function (c) { return c.method === "POST"; }).map(function (c) { return [c.url.slice(H.API.length), c.body]; }); };
    function status(change) {
      return function () { const s = H.fixtures()["GET /status"](); change(s); return s; };
    }
    async function page(routes, options) {
      const env = H.load(Object.assign({ url: "/polytropos?view=freellmapi", routes: routes || {} }, options || {}));
      const root = env.root(), roots = [env.h(env.registered.page)];
      const v = { env: env, root: root, roots: roots, tree: await root.settle(roots) };
      v.again = async function () { v.tree = await root.settle(roots); return v.tree; };
      return v;
    }
    async function slot(name, routes, before) {
      const env = H.load({ url: "/sessions", routes: routes || {} });
      if (before) before(env);
      const root = env.root(), roots = [env.h(env.registered.slots[name])];
      const v = { env: env, root: root, roots: roots, tree: await root.settle(roots) };
      v.again = async function () { v.tree = await root.settle(roots); return v.tree; };
      return v;
    }
    function type(tree, id, value) {
      findOne(tree, function (n) { return n.props.id === id; }, "the field " + id).props.onChange({ target: { value: value } });
    }

    // ?view=quota, the old address: the FreeLLMAPI view, by replacing the entry, so Back does not land on it again
    let v = await page({}, { url: "/polytropos?view=quota" });
    H.clean(v.root, v.tree, "freellmapi: ?view=quota");
    assert.strictEqual(H.current(v.tree), "freellmapi", "?view=quota opens the FreeLLMAPI view");
    assert.strictEqual(v.env.location.search, "?view=freellmapi");
    {
      const env = H.load({ url: "/polytropos?view=quota" }), replaced = [];
      env.history.replaceState = function (state, title, href) {
        replaced.push(href);
        const u = new URL(href, "http://localhost");
        env.location.pathname = u.pathname;
        env.location.search = u.search;
      };
      const root = env.root(), tree = await root.settle([env.h(env.registered.page)]);
      assert.deepStrictEqual(replaced, ["/polytropos?view=freellmapi"], "the old address is replaced");
      assert.strictEqual(env.history.state, null, "and no entry is pushed");
      assert.strictEqual(H.current(tree), "freellmapi");
    }
    H.ok("freellmapi: ?view=quota opens the FreeLLMAPI view, replacing the address");

    // every health state: its title, one button per action, the manual way when the server lacks the action
    for (const state of Object.keys(STATES)) {
      const service = state === "not_installed" ? SERVICE.none : SERVICE.managed;
      v = await page({ "GET /actions": actions(), "GET /freellmapi/service": service,
        "GET /status": status(function (s) { s.freellmapi.health = health(state); if (DOWN.indexOf(state) >= 0) s.freellmapi.running = false; }) });
      H.clean(v.root, v.tree, "freellmapi " + state);
      assert(has(v.tree, STATES[state][1]), state + ": shows its title");
      const fix = STATES[state][3];
      if (fix) assert.strictEqual(findAll(v.tree, button(fix.label)).length, 1, state + ": one " + fix.label + " button");
      if (state === "no_providers") findOne(v.tree, button("Add a provider key"), state + ": Add a provider key");
      if (state === "providers_failing") findOne(v.tree, button("Test the keys"), state + ": Test the keys");
      if (state === "healthy") findOne(v.tree, button("Restart FreeLLMAPI"), "healthy: Restart under Service");
    }
    v = await page({ "GET /status": status(function (s) { s.freellmapi.health = health("not_installed", { fix: { command: "hermes polytropos install --only freellmapi" } }); }) });
    findOne(v.tree, named("Copy the command hermes polytropos install --only freellmapi"), "a command fix");
    v = await page({ "GET /actions": 404, "GET /status": status(function (s) { s.freellmapi.health = health("no_key"); }) });
    H.clean(v.root, v.tree, "freellmapi: no actions");
    findOne(v.tree, named("Copy the command hermes config set FREELLMAPI_API_KEY <key>"), "Connect by hand without actions");
    H.ok("freellmapi: every health state with its one fix, a command fix, the manual way without actions");

    // the facts beside the state, each with its own fix
    v = await page({ "GET /actions": actions(), "GET /status": status(function (s) {
      s.freellmapi.health = health("healthy", { login_start: { kind: "store", enabled: false, fix: "freellmapi.login_start" }, lan_access: true,
        router_replaced: { provider: "custom:freellmapi" }, logging_providers: ["kilo"], update: { tag: "v0.16.30", pinned: "v0.16.36" } });
    }) });
    H.clean(v.root, v.tree, "freellmapi: health items");
    ["Start at login", "Put the router back", "Turn them off", "Update FreeLLMAPI"].forEach(function (label) { findOne(v.tree, button(label), label); });
    assert(has(v.tree, "FreeLLMAPI listens on your network") && has(v.tree, "Kilo Gateway log or may share your prompts"), "LAN access and privacy, by name");
    H.ok("freellmapi: start at login, LAN access, the router, privacy and an update, each with its fix");

    // loading, then failing: honest states, and Try again asks again
    v = await page({ "GET /freellmapi/providers": "pending", "GET /freellmapi/quota": "pending", "GET /freellmapi/usage": "pending",
      "GET /freellmapi/service": "pending", "GET /freellmapi/logs": "pending" });
    H.clean(v.root, v.tree, "freellmapi: loading");
    ["Reading the providers", "Reading the quota", "Reading the usage", "Reading the service"].forEach(function (label) {
      findOne(v.tree, function (n) { return n.props.role === "status" && n.props["aria-label"] === label; }, label);
    });
    assert(!has(v.tree, "Getting started"), "the steps wait for real answers");
    v = await page({ "GET /freellmapi/providers": 500, "GET /freellmapi/quota": 500, "GET /freellmapi/usage": 500,
      "GET /freellmapi/service": 500, "GET /freellmapi/logs": 500 });
    H.clean(v.root, v.tree, "freellmapi: failing");
    ["providers", "quota", "usage", "service"].forEach(function (what) {
      assert(has(v.tree, "Could not read the " + what + ": The server failed (500)"), "says it could not read the " + what);
    });
    const quotaRetry = findAll(v.tree, function (n) { return H.hasClass("poly-fl-quota")(n); })[0];
    click(findOne(quotaRetry, button("Try again"), "Try again"));
    await v.again();
    assert.strictEqual(v.env.asked("/freellmapi/quota"), 2, "Try again asks again");
    v = await page({ "GET /status": 500 });
    H.clean(v.root, v.tree, "freellmapi: no status");
    assert(has(v.tree, "Could not read FreeLLMAPI's health: The server failed (500)"));
    H.ok("freellmapi: loading and failing states, Try again");

    // quota and usage in FreeLLMAPI's words; unknown stays unknown
    v = await page({});
    let text = textOf(v.tree);
    ["Quota pools needing attention: 1", "Low balance", "Within quota", "800 of 14,400 requests left", "Forecasts available for 1 of 3 pools.",
      "Unavailable quota pools (1)", "requests: remaining unknown, 42 used", "neurons", "Rate-limited now", "Not enough data", "2.5 req/min",
      "December 2026", "Removed keys", "8,000 of 100,000 tokens"].forEach(function (s) { assert(text.indexOf(s) >= 0, "quota and usage say " + s); });
    v = await page({ "GET /freellmapi/quota": quota(function (q) { q.pools = []; q.more_pools = "sign_in_needed"; }),
      "GET /freellmapi/usage": usage(function (u) { u.requests = 0; u.tokens = 0; u.by_provider = []; u.by_key = []; }) });
    H.clean(v.root, v.tree, "freellmapi: empty quota and usage");
    text = textOf(v.tree);
    assert(text.indexOf("This fills in after providers return rate-limit headers, quota errors, or validation signals.") >= 0, "no pools yet");
    assert(text.indexOf("sign in under Providers to see them too") >= 0, "why token pools are missing");
    assert(text.indexOf("No requests through FreeLLMAPI this month yet.") >= 0, "no usage yet");
    const refused = { available: false, state: "client_profile_key", reason: "This profile uses a client key; quota and usage need FreeLLMAPI's unified key." };
    v = await page({ "GET /freellmapi/quota": refused, "GET /freellmapi/usage": refused });
    H.clean(v.root, v.tree, "freellmapi: quota unavailable");
    assert.strictEqual(findAll(v.tree, function (n) { return textOf(n) === refused.reason; }).length >= 2, true, "quota and usage say why");
    H.ok("freellmapi: quota outlook and usage, empty and unavailable");

    // providers: rows, the checklist of the others, signup links
    v = await page({ "GET /freellmapi/providers": providers() });
    const summary = findOne(v.tree, function (n) { return n.props["aria-controls"] === "poly-fl-chips"; }, "the checklist");
    assert.strictEqual(textOf(summary).indexOf("2 of 5 providers configured"), 0);
    assert.strictEqual(summary.props["aria-expanded"], false);
    click(summary);
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: chips");
    const chips = findAll(v.tree, H.hasClass("poly-fl-chip")).map(textOf);
    assert.deepStrictEqual(chips, ["+ Google AI Studiono key", "+ Tavilyno key", "+ Cerebrasno free use"], "picks first, not free last");
    findOne(v.tree, named("Open Google AI Studio to create an account and get a key (opens in a new tab)"), "a signup link");
    H.ok("freellmapi: providers, N of M configured, chips with signup links");

    // the key helper: the key goes to the server only, the field clears as it is sent, nothing shows it back
    v = await page({ "POST /freellmapi/keys": { ok: true, id: 3, platform: "google", status: "unknown", enabled: true, models_available: 4, notice: null },
      "POST /freellmapi/keys/3/test": { ok: true, id: 3, status: "healthy" } });
    click(findOne(v.tree, function (n) { return n.props["aria-controls"] === "poly-fl-chips"; }, "the checklist"));
    await v.again();
    click(findOne(v.tree, function (n) { return H.hasClass("poly-fl-chip")(n) && textOf(n).indexOf("Google AI Studio") >= 0; }, "the Google chip"));
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: key helper");
    let dialog = findOne(v.tree, role("dialog"), "the key helper");
    assert(has(dialog, "human review") && has(dialog, "human reviewers can read them"), "privacy labels and words");
    findOne(dialog, named("Open Google AI Studio to create an account and get a key (opens in a new tab)"), "the signup link");
    type(v.tree, "poly-fl-key-google", SECRET);
    type(v.tree, "poly-fl-label-google", "work");
    await v.again();
    findOne(v.tree, function (n) { return n.tag === "form" && n.props["aria-label"] === "Add a key for Google AI Studio"; }, "the form").props.onSubmit({ preventDefault: function () {} });
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: key added");
    assert.deepStrictEqual(posted(v.env).filter(function (p) { return p[0] === "/freellmapi/keys"; }), [["/freellmapi/keys", { platform: "google", key: SECRET, label: "work" }]], "the key goes to the server");
    assert.strictEqual(findOne(v.tree, function (n) { return n.props.id === "poly-fl-key-google"; }, "the key field").props.value, "", "the field is clear");
    assert(strings(v.tree).every(function (s) { return s.indexOf(SECRET) < 0; }), "the page never shows the key back");
    assert.strictEqual(v.env.calls.filter(function (c) { return JSON.stringify(c).indexOf(SECRET) >= 0; }).length, 1, "the key went out once, in the body");
    assert.deepStrictEqual(posted(v.env).filter(function (p) { return p[0].indexOf("/freellmapi/keys") === 0; }).map(function (p) { return p[0]; }),
      ["/freellmapi/keys", "/freellmapi/keys/3/test"], "the new key is tested at once, by its id");
    assert(has(v.tree, "Key added: healthy"), "a toast says so, with the test's verdict");
    findOne(v.tree, role("dialog"), "the key helper").props.onKeyDown({ key: "Escape", stopPropagation: function () {} });
    await v.again();
    assert.strictEqual(findAll(v.tree, role("dialog")).length, 0, "Escape closes it");
    // a refused key: the error in the server's words, and the field still clear
    v = await page({ "POST /freellmapi/keys": 400 });
    click(findOne(v.tree, named("Keys of Groq"), "the Groq row"));
    await v.again();
    type(v.tree, "poly-fl-key-groq", SECRET);
    await v.again();
    findOne(v.tree, function (n) { return n.tag === "form" && n.props["aria-label"] === "Add a key for Groq"; }, "the form").props.onSubmit({ preventDefault: function () {} });
    await v.again();
    assert(textOf(findOne(v.tree, role("dialog"), "the key helper")).indexOf("The server failed (400)") >= 0, "a refused key says why");
    assert(strings(v.tree).every(function (s) { return s.indexOf(SECRET) < 0; }), "a refused key is not kept in the field");
    H.ok("freellmapi: the key helper sends a key once, clears the field, never shows it back");

    // test a stored key; a provider that needs no key; the switches, with a question for one that logs prompts
    v = await page({ "POST /freellmapi/keys/1/test": { ok: true, id: 1, status: "rate_limited" }, "POST /freellmapi/keys": { ok: true, id: 9, platform: "kilo", status: "unknown", enabled: true, models_available: 2, notice: "Kilo answers slowly at night." },
      "POST /freellmapi/providers/groq": { ok: true, enabled: false }, "POST /freellmapi/providers/kilo": { ok: true, enabled: true } });
    click(findOne(v.tree, named("Keys of Groq"), "the Groq row"));
    await v.again();
    click(findOne(v.tree, named("Test main"), "Test"));
    await v.again();
    assert(has(v.tree, "main: rate-limited"), "the test's verdict in FreeLLMAPI's words");
    click(findOne(v.tree, button("Close"), "Close"));
    await v.again();
    click(findOne(v.tree, named("Keys of Kilo Gateway"), "the Kilo row"));
    await v.again();
    assert(has(v.tree, "Optional: leave blank for the anonymous free tier (rate-limited per IP), or paste your own key to use your account."), "the no-key hint");
    const keyless = findOne(v.tree, function (n) { return n.tag === "form" && n.props["aria-label"] === "Add a key for Kilo Gateway"; }, "the Kilo form");
    assert.strictEqual(findOne(keyless, button("Use without a key"), "Use without a key").props.type, "submit", "an empty key submits as no key");
    keyless.props.onSubmit({ preventDefault: function () {} });
    await v.again();
    assert(has(v.tree, "Kilo answers slowly at night."), "FreeLLMAPI's notice");
    click(findOne(v.tree, button("Close"), "Close"));
    await v.again();
    click(findOne(v.tree, named("Use Groq"), "the Groq switch"));
    await v.again();
    click(findOne(v.tree, named("Use Kilo Gateway"), "the Kilo switch"));
    await v.again();
    const ask = findOne(v.tree, role("alertdialog"), "the privacy question");
    assert(has(ask, "Kilo logs prompts and outputs and uses them for training."), "it asks in the provider's words");
    assert.deepStrictEqual(posted(v.env).filter(function (p) { return p[0].indexOf("/freellmapi/providers/") === 0; }), [["/freellmapi/providers/groq", { enabled: false }]], "nothing turned on before the answer");
    click(findOne(ask, button("Turn on"), "Turn on"));
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: switches");
    assert.deepStrictEqual(posted(v.env).filter(function (p) { return p[0].indexOf("/freellmapi/") === 0; }), [
      ["/freellmapi/keys/1/test", {}], ["/freellmapi/keys", { platform: "kilo" }], ["/freellmapi/providers/groq", { enabled: false }],
      ["/freellmapi/providers/kilo", { enabled: true }]], "test, a key-less provider, off, and on after the question");
    H.ok("freellmapi: test a key, a provider without a key, switches with a privacy question");

    // the no-key offer: Enable all asks first (OVH logs prompts), Dismiss does not
    v = await page({ "POST /freellmapi/keyless/enable": { ok: true, enabled: ["ovh"] }, "POST /freellmapi/keyless/dismiss": { ok: true } });
    assert(has(v.tree, "No-key providers available (1)"));
    click(findOne(v.tree, button("Enable all"), "Enable all"));
    await v.again();
    click(findOne(findOne(v.tree, role("alertdialog"), "the question"), button("Enable all"), "confirm"));
    await v.again();
    click(findOne(v.tree, button("Dismiss"), "Dismiss"));
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: no-key offer");
    assert.deepStrictEqual(posted(v.env).map(function (p) { return p[0]; }).filter(function (u) { return u.indexOf("/freellmapi/keyless/") === 0; }),
      ["/freellmapi/keyless/enable", "/freellmapi/keyless/dismiss"]);
    H.ok("freellmapi: the no-key offer, accepted after a question, or dismissed");

    // without a dashboard session: the sign-in, whose password leaves the field as it is sent
    v = await page({ "GET /freellmapi/providers": signedOut("sign_in_needed", "Sign in to FreeLLMAPI once with its dashboard email and password, so Polytropos can manage its keys."),
      "POST /freellmapi/sign-in": 401 });
    H.clean(v.root, v.tree, "freellmapi: signed out");
    type(v.tree, "poly-fl-email", "me@example.com");
    type(v.tree, "poly-fl-password", "correct horse");
    await v.again();
    findOne(v.tree, function (n) { return n.tag === "form" && n.props["aria-label"] === "Sign in to FreeLLMAPI's dashboard"; }, "the sign-in").props.onSubmit({ preventDefault: function () {} });
    await v.again();
    assert.deepStrictEqual(posted(v.env).filter(function (p) { return p[0] === "/freellmapi/sign-in"; }), [["/freellmapi/sign-in", { email: "me@example.com", password: "correct horse" }]]);
    assert.strictEqual(findOne(v.tree, function (n) { return n.props.id === "poly-fl-password"; }, "the password").props.value, "", "the password field is clear");
    assert(textOf(findOne(v.tree, role("alert"), "the error")).indexOf("The server failed (401)") >= 0, "a wrong password says so");
    click(findOne(v.tree, function (n) { return n.props["aria-controls"] === "poly-fl-chips"; }, "the checklist"));
    await v.again();
    const unknown = findAll(v.tree, H.hasClass("poly-fl-chip")).map(textOf);
    assert(unknown.indexOf("Google AI Studio") >= 0 && unknown.every(function (c) { return c.indexOf("+ ") !== 0 && c.indexOf("no key") < 0 || c.indexOf("no key needed") >= 0; }), "without FreeLLMAPI's answer no chip claims a missing key");
    click(findOne(v.tree, function (n) { return H.hasClass("poly-fl-chip")(n) && textOf(n) === "Google AI Studio"; }, "the Google chip"));
    await v.again();
    dialog = findOne(v.tree, role("dialog"), "the key helper");
    assert(has(dialog, "sign in to FreeLLMAPI under Providers first") && findAll(dialog, function (n) { return n.tag === "form"; }).length === 0, "no key field without a session");
    v = await page({ "GET /freellmapi/providers": signedOut("setup_needed", "FreeLLMAPI has no account yet. Open its dashboard on the machine that runs it, create the account, then sign in here."),
      "GET /status": status(function (s) { s.freellmapi.health = health("no_providers"); }) });
    H.clean(v.root, v.tree, "freellmapi: setup needed");
    findOne(v.tree, named("Create the account in FreeLLMAPI's dashboard (opens in a new tab)"), "the way to set up");
    H.ok("freellmapi: sign-in without a session, the password cleared, chips without claims");

    // Hermes's own dialog, when this Hermes hands it to plugins
    v = await page({});
    const C = v.env.window.__HERMES_PLUGIN_SDK__.components, h = v.env.h;
    C.Dialog = function (p) { return p.open ? h("div", { "data-sdk": "Dialog", "data-close": p.onOpenChange }, p.children) : null; };
    C.DialogContent = function (p) { return h("div", { "data-sdk": "DialogContent", role: "dialog", className: p.className }, p.children); };
    C.DialogHeader = function (p) { return h("div", { className: p.className }, p.children); };
    C.DialogFooter = function (p) { return h("div", { className: p.className }, p.children); };
    C.DialogTitle = function (p) { return h("h2", null, p.children); };
    C.DialogDescription = function (p) { return h("p", null, p.children); };
    click(findOne(v.tree, named("Keys of Groq"), "the Groq row"));
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: Hermes's dialog");
    const content = findOne(v.tree, function (n) { return n.props["data-sdk"] === "DialogContent"; }, "Hermes's dialog");
    assert(findAll(content, H.hasClass("poly")).length >= 1 && textOf(content).indexOf("Groq") === 0, "its content keeps the tab's styles, the title first");
    findOne(v.tree, function (n) { return n.props["data-sdk"] === "Dialog"; }, "the dialog").props["data-close"](false);
    await v.again();
    assert.strictEqual(findAll(v.tree, function (n) { return n.props["data-sdk"] === "Dialog"; }).length, 0, "closing it in Hermes's way closes it");
    H.ok("freellmapi: the key helper in Hermes's dialog");

    // links into FreeLLMAPI's dashboard: on this computer only
    v = await page({ "GET /status": status(function (s) { s.freellmapi.health = health("healthy"); }) });
    findOne(v.tree, function (n) { return n.tag === "a" && n.props.href === "http://127.0.0.1:3001"; }, "the dashboard link");
    v.env.location.hostname = "192.168.1.20";
    await v.again();
    H.clean(v.root, v.tree, "freellmapi: another device");
    assert(has(v.tree, "FreeLLMAPI's dashboard opens on the computer that runs it, not on this device."), "says where it opens");
    assert.strictEqual(findAll(v.tree, function (n) { return n.tag === "a" && /^http:\/\/127\.0\.0\.1/.test(n.props.href || ""); }).length, 0, "no dead loopback links");
    H.ok("freellmapi: dashboard links only where they open");

    // getting started: gone once all three steps are done; its first step opens the providers
    v = await page({ "GET /status": status(function (s) { s.freellmapi.health = health("healthy"); }) });
    assert(!has(v.tree, "Getting started"), "a set-up FreeLLMAPI shows no steps");
    v = await page({ "GET /freellmapi/providers": providers(function (p) { p.providers.forEach(function (x) { Object.assign(x, NONE); }); p.summary.configured = 0; }),
      "GET /freellmapi/usage": usage(function (u) { u.requests = 0; u.by_provider = []; }),
      "GET /status": status(function (s) { s.freellmapi.health = health("no_providers"); }) });
    H.clean(v.root, v.tree, "freellmapi: getting started");
    assert(has(v.tree, "Three steps to route your first request.") && has(v.tree, "1 of 3"), "the steps and the progress");
    assert(has(v.tree, "To do: Add a provider key") && has(v.tree, "Done: Connect your app"), "each step says done or to do");
    click(findOne(v.tree, button("Add keys"), "Add keys"));
    await v.again();
    assert.strictEqual(findOne(v.tree, function (n) { return n.props["aria-controls"] === "poly-fl-chips"; }, "the checklist").props["aria-expanded"], true, "Add keys opens the checklist");
    H.ok("freellmapi: getting started, its progress, its first step");

    // the service: the desktop app on Windows, the log of a service on macOS
    v = await page({ "GET /freellmapi/service": SERVICE.desktop, "GET /freellmapi/logs": { available: false, reason: "Only a FreeLLMAPI that Polytropos runs as a service has a log here.", lines: [] } });
    H.clean(v.root, v.tree, "freellmapi: desktop service");
    ["The Microsoft Store app", "Only a FreeLLMAPI that Polytropos runs as a service has a log here."].forEach(function (s) { assert(has(v.tree, s), "the service says " + s); });
    v = await page({ "GET /freellmapi/logs": { available: true, where: "/Users/x/Library/Application Support/polytropos/freellmapi.log", lines: ["ready"] } });
    findOne(v.tree, named("Copy the command tail -n 200 '/Users/x/Library/Application Support/polytropos/freellmapi.log'"), "the log file as a command");
    findOne(v.tree, named("FreeLLMAPI's last 1 log line"), "the log lines");
    H.ok("freellmapi: the service, its log and the command for more");

    // the card on Hermes's Keys page
    v = await slot("env:top", { "GET /actions": actions(), "GET /status": status(function (s) { s.freellmapi.key = false; s.freellmapi.health = health("no_key"); }),
      "POST /actions/freellmapi.connect": { job: "c1" }, "GET /jobs/c1": { id: "c1", state: "done", lines: ["Saved FREELLMAPI_API_KEY"], result: { ok: true }, error: null } });
    H.clean(v.root, v.tree, "env:top, no key");
    assert(has(v.tree, "FREELLMAPI_API_KEY is FreeLLMAPI's unified key.") && has(v.tree, "Not set"), "what the key is, and that it is missing");
    click(findOne(v.tree, button("Connect"), "Connect"));
    await v.again();
    assert.deepStrictEqual(posted(v.env), [["/actions/freellmapi.connect", { args: {} }]], "Connect runs the server's action");
    assert.strictEqual(findOne(v.tree, (n) => n.tag === "a" && textOf(n).indexOf("Open FreeLLMAPI in Polytropos") === 0, "the view link").props.href, "/polytropos?view=freellmapi");
    v = await slot("env:top", { "GET /actions": actions(), "GET /status": status(function (s) { s.freellmapi.health = health("key_refused"); }) });
    assert(has(v.tree, "Refused") && findAll(v.tree, button("Connect again")).length === 1, "a refused key: Connect again");
    v = await slot("env:top", { "GET /status": status(function (s) { s.freellmapi.health = health("healthy"); }) });
    H.clean(v.root, v.tree, "env:top, accepted");
    assert(has(v.tree, "Accepted") && findAll(v.tree, button("Connect")).length === 0, "an accepted key needs no Connect");
    assert.strictEqual(v.env.asked("/actions"), 0, "and the card asks for no actions");
    click(findOne(v.tree, button("Check again"), "Check again"));
    await v.again();
    assert.strictEqual(v.env.asked("/status"), 2, "Check again checks the key again");
    v = await slot("env:top", { "GET /status": 500 });
    H.clean(v.root, v.tree, "env:top, failing");
    assert(has(v.tree, "Could not read the key's state: The server failed (500)"));
    H.ok("env:top: the key card, its states, Connect and Check again");

    // the outage banner: never when all is well, red when nothing can answer, dismissed for one outage only
    const outage = function (state) { const s = STATES[state]; return { checked_at: H.NOW, items: [{ id: "freellmapi." + state, part: "freellmapi", level: s[0], title: s[1], detail: s[2], fix: s[3] }] }; };
    v = await slot("header-banner", { "GET /attention": { checked_at: H.NOW, items: [] } });
    assert.deepStrictEqual(v.tree, [], "no banner when all is well");
    assert.strictEqual(v.env.asked("/status"), 0, "and no /status for it");
    v = await slot("header-banner", { "GET /attention": outage("not_running") });
    H.clean(v.root, v.tree, "header-banner, outage");
    let banner = findOne(v.tree, role("alert"), "the banner");
    assert(H.hasClass("poly-fl-banner-bad")(banner) && textOf(banner).indexOf("FreeLLMAPI is not running. Cloud turns fail for now.") === 0, "an outage, in red");
    assert.strictEqual(findOne(banner, (n) => n.tag === "a", "the link").props.href, "/polytropos?view=freellmapi");
    v = await slot("header-banner", { "GET /attention": outage("providers_limited") });
    assert(H.hasClass("poly-fl-banner-warn")(findOne(v.tree, role("alert"), "the banner")), "a rate limit, in amber");
    v = await slot("header-banner", { "GET /attention": outage("providers_limited"), "GET /status": status(function (s) { s.guard = { allowed: false, reason: "memory pressure is high" }; }) });
    banner = findOne(v.tree, role("alert"), "the banner");
    assert(H.hasClass("poly-fl-banner-bad")(banner) && has(banner, "Local turns are paused too (memory pressure is high), so nothing can answer now."), "paused local turns too, in red");
    const store = storage();
    let answer = outage("not_running");
    const routes = { "GET /attention": function () { return answer; } }, keep = function (env) { env.window.sessionStorage = store; };
    v = await slot("header-banner", routes, keep);
    click(findOne(v.tree, named("Dismiss for this session"), "Dismiss"));
    await v.again();
    assert.deepStrictEqual(v.tree, [], "Dismiss hides it");
    v = await slot("header-banner", routes, keep);
    assert.deepStrictEqual(v.tree, [], "and it stays hidden after a reload, for this outage");
    answer = { checked_at: H.NOW, items: [] };
    v = await slot("header-banner", routes, keep);
    assert.deepStrictEqual(store.items, {}, "the outage is over: the dismissal goes");
    answer = outage("not_running");
    v = await slot("header-banner", routes, keep);
    findOne(v.tree, role("alert"), "the next outage's banner");
    v = await slot("header-banner", { "GET /attention": 404, "GET /status": status(function (s) { s.freellmapi.health = health("no_key"); }) });
    assert(has(findOne(v.tree, role("alert"), "the banner"), "Connect FreeLLMAPI to this profile."), "without /attention it follows /status");
    H.ok("header-banner: only during an outage, red with paused local turns, dismissed per outage");
  },
};
