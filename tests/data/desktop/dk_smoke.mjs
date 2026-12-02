// The Desktop's live parts in node: plugin.js with dk_react.mjs and dk_sdk.mjs, activated with a fake ctx. Renders
// every part P2-desktop adds, with real answers and with empty, error and loading ones: the route above the input, the
// status bar item and its menu, each view of the page, the settings page with Polymetis's settings, the model pill and
// the model menu's marks, "Keep on this machine", the chat list's marks and the notifications. tests/test_p2_desktop_ui.py
// runs it.

import assert from "node:assert/strict";
import { createElement as h, mount } from "./dk_react.mjs";
import { calls, composer, dialog, host, withoutConfirmDialog } from "./dk_sdk.mjs";

const head = { children: [] };
head.appendChild = (el) => {
  head.children.push(el);
  el.remove = () => { head.children = head.children.filter((c) => c !== el); };
};
globalThis.document = { hidden: false, focused: true, head, hasFocus: () => globalThis.document.focused,
                        createElement: (tag) => ({ tag, textContent: "" }) };
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

const settle = (ms = 40) => new Promise((done) => setTimeout(done, ms));
const now = () => Date.now() / 1000;
const never = () => new Promise(() => {});
function says(shown, ...parts) {
  for (const p of parts) assert.ok(shown.includes(p), JSON.stringify(p) + " is not in: " + shown);
}
function lacks(shown, ...parts) {
  for (const p of parts) assert.ok(!shown.includes(p), JSON.stringify(p) + " should not be in: " + shown);
}

// As Hermes: for 4 seconds after a gateway connection opens it drops system notifications (store/notify-baseline.ts)
let hermesQuietUntil = 0;
host.state.gateway.listen((state) => { if (state === "open") hermesQuietUntil = Date.now() + 4000; });

// --- what the API answers

const HEALTHY = { state: "healthy", level: "ok", title: "FreeLLMAPI is healthy", detail: "3 providers ready.", fix: null,
                  links: { dashboard: "http://127.0.0.1:3001", keys: "http://127.0.0.1:3001/keys" }, low_pools: [] };
const STATUS = {
  router: { installed: true, default: true, version: "0.4.0", memory_mode: "strip" },
  freellmapi: { running: true, healthy: true, ready: 3, key: true, health: HEALTHY },
  ollama: [{ upstream: "ollama", running: true, loaded: ["qwen3:8b"] }],
  guard: { allowed: true, reason: "ok" },
  memory: { provider: "holographic", facts: 12 },
  versions: { polytropos: "0.4.0", hermes: "0.23.3" },
  doctor: { time: now() - 7200, counts: { ok: 9, warn: 1 } },
};
const LOW = { name: "Groq", platform: "groq", pool: "groq:requests", metric: "requests", remaining_pct: 8, minutes_left: 15,
              runs_out_soon: true };
const SICK = { ...STATUS, guard: { allowed: false, reason: "memory pressure 92%" },
  freellmapi: { running: false, key: true, health: { state: "not_running", level: "fail", title: "FreeLLMAPI is not running",
    detail: "Nothing answers on 127.0.0.1:3001.", fix: { action: "freellmapi.start", label: "Start FreeLLMAPI" },
    links: null, low_pools: [LOW] } } };
const NOT_INSTALLED = { ...STATUS, freellmapi: { running: false, key: false, health: { state: "not_installed",
  level: "fail", title: "FreeLLMAPI is not installed", detail: "Polytropos sends cloud turns through FreeLLMAPI.",
  fix: { command: "hermes polytropos install --only freellmapi" }, links: null, low_pools: [] } } };
const POOLS = [
  { name: "Groq", platform: "groq", pool: "groq:requests", metric: "requests", remaining_pct: 12, minutes_left: 20,
    runs_out_soon: true, reset_at: new Date(Date.now() + 7230e3).toISOString() },
  { name: "Gemini", platform: "gemini", pool: "gemini:requests", metric: "requests", remaining_pct: 55 },
];
const ROWS = [
  { time: now() - 30, session: "s1", tier: "simple", reason: "classifier", classifier_ms: 415, slot: "ollama/qwen3:8b",
    local: true, duration_ms: 2400, skipped: [{ slot: "ollama/llama3.2:3b", why: "window", need: 40000, window: 8192 }],
    failed: [] },
  { time: now() - 90, session: "s1", tier: "complex", reason: "hint:telegram", slot: "freellmapi/auto",
    served_by: "groq/llama-3.3-70b", local: false, duration_ms: 5100, skipped: [],
    failed: [{ slot: "ollama/qwen3:8b", why: "connection refused" }] },
  { time: now() - 200, session: "s2", tier: "complex", reason: "default", slot: null, error: "UpstreamDown", skipped: [],
    failed: [] },
];
const POLYMETIS = { installed: true, skills: ["git", "docker"], platforms: ["telegram", "cli"],
  levels: ["none", "lean", "full"], values: { apply: ["tips"], log: true, min_score: 5, max_tips: 2, pin: ["git"],
  block: [], platform_levels: { telegram: "lean" }, local_tools: ["clarify", "memory"], ablation: { share: 0, until: null } } };
const SETTINGS = { router: { problem: null, values: {
  routes: { simple: ["ollama/qwen3:8b", "freellmapi/auto"], complex: ["freellmapi/auto"] }, default_route: "complex",
  show_steps: true, save_traces: true, memory_to_cloud: "strip", ponytail_local: "strip" } }, polymetis: POLYMETIS };
let pmSaved = { ...POLYMETIS.values };  // what PUT /settings/polymetis saved so far
const SESSIONS = {
  a: { models: [{ model: "ollama/qwen3:8b", local: true, requests: 3 }], last: "ollama/qwen3:8b", segments: 1, local_share: 1 },
  b: { models: [{ model: "groq/llama-3.3-70b", local: false, requests: 2 }], last: "groq/llama-3.3-70b", segments: 1,
       local_share: 0 },
  c: { models: [], last: "groq/llama-3.3-70b", segments: 2, local_share: 0.4 },
};
const API = {
  "/status": STATUS,
  "/summary": { requests: 5, local: 4, cloud: 1, failed: 0 },
  "/traces?limit=1": { rows: [ROWS[0]], more: false },
  "/live": () => ({ turns: [], now: now() }),
  "/desktop/glance": { today: { requests: 5, local: 4, cloud: 1, failed: 0 }, pools: { available: true, pools: POOLS, low: 1 } },
  "/desktop/models": { provider: "polytropos-router",
                       marks: { auto: "mixed", local: "local", cloud: "cloud", simple: "mixed", complex: "cloud" } },
  "/attention": { items: [
    { id: "freellmapi.not_running", part: "freellmapi", level: "fail", title: "FreeLLMAPI is not running",
      detail: "Nothing answers on 127.0.0.1:3001.", fix: { action: "freellmapi.start", label: "Start FreeLLMAPI" } },
    { id: "router.not_default", part: "router", level: "warn", title: "Hermes does not use the router",
      detail: "Requests go to another provider.", fix: { action: "router.make_default", label: "Use the router" } },
    { id: "ollama.none", part: "ollama", level: "info", title: "No local model", detail: "Install Ollama to run models here.",
      fix: { command: "hermes polytropos install --only ollama" } },
    { id: "graph.none", part: "graphify", level: "warn", title: "Graph not built", detail: "No graph of this project yet.",
      fix: { action: "graphify.build", label: "Build" } },  // an action of a package that is not here
  ] },
  "/actions": { actions: [
    { id: "freellmapi.start", label: "Start FreeLLMAPI", confirm: null, available: true, why: null },
    { id: "router.make_default", label: "Make the router the default", available: true, why: null,
      confirm: "Hermes then sends every request through Polytropos." },
    { id: "polymetis.disable", label: "Turn off Polymetis", available: true, why: null,
      confirm: "Hermes unloads Polymetis from this profile's running gateway at once." },
  ] },
  "/actions/freellmapi.start": { job: "j1" },
  "/jobs/j1": { state: "done", result: { ok: true } },
  "/actions/router.make_default": { result: { ok: true } },
  "/traces?limit=30&skip=0": { rows: ROWS, more: true },
  "/traces?limit=30&skip=30": { rows: [{ time: now() - 172800, tier: "complex", reason: "default", slot: "freellmapi/auto",
                                         served_by: "mistral/mistral-small", local: false }], more: false },
  "/models": { local: [{ upstream: "ollama", name: "qwen3:8b", size: 5.2e9, params: "8.2B", quantization: "Q4_K_M",
                         loaded: true, fits: true, cloud: false, tools: "pass", routes: ["simple", "complex"] }],
               cloud: { available: true, models: [{ id: "groq/llama-3.3-70b", ready: true }, { id: "cerebras/qwen-3-32b" }] } },
  "/freellmapi/quota": { available: true, pools: POOLS },
  "/settings": SETTINGS,
  "/settings/router": (path, opts) => ({ saved: true,
    view: { router: { values: { ...SETTINGS.router.values, ...opts.body } } } }),
  "/settings/polymetis": (path, opts) => {
    pmSaved = { ...pmSaved, ...opts.body };
    return { saved: true, view: { polymetis: { ...POLYMETIS, values: pmSaved } } };
  },
  "/doctor": { running: true },
  "/desktop/dashboard": { url: "http://127.0.0.1:9119" },
  "/polymetis/state": { installed: true, enabled: true, mode: "tips", ablation: { configured: false, state: "off" },
                        install: { enable: "hermes plugins enable polymetis", disable: "hermes plugins disable polymetis" } },
  "/actions/polymetis.disable": { result: { enabled: false } },
};

function reply(path, opts) {
  if (path.startsWith("/desktop/sessions?ids=")) {
    const ids = path.split("=")[1].split(",").map(decodeURIComponent);
    return { sessions: Object.fromEntries(ids.filter((id) => SESSIONS[id]).map((id) => [id, SESSIONS[id]])) };
  }
  const a = API[path];
  return typeof a === "function" ? a(path, opts) : a;
}

function fakeCtx({ events = true } = {}) {
  const ctx = { parts: [], pages: [], disposers: [], asked: [], handlers: {}, notes: [], dropped: [], notedAt: -Infinity,
                opened: [], copied: [], openOk: true };
  ctx.register = (p) => {
    ctx.parts.push(p);
    return () => { const i = ctx.parts.indexOf(p); if (i >= 0) ctx.parts.splice(i, 1); };
  };
  ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
  ctx.registerSettingsPage = (page) => { ctx.pages.push(page); return () => {}; };
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = (fn) => { ctx.poll = fn; return () => {}; };
  ctx.setTimeout = (fn, ms) => {
    const id = setTimeout(fn, ms);
    ctx.disposers.push(() => clearTimeout(id));
    return () => clearTimeout(id);
  };
  ctx.addEventListener = (target, type, fn) => { ctx.handlers[type] = fn; return () => {}; };
  if (events) ctx.onEvent = (type, fn) => { ctx.handlers[type] = fn; return () => {}; };
  ctx.os = {
    // as Hermes: a plugin's system notifications at most once a second, and none in the quiet after a connection
    notify: async (note) => {
      const at = Date.now();
      if (at < hermesQuietUntil || at - ctx.notedAt < 1000) { ctx.dropped.push(note); return; }
      ctx.notedAt = at;
      ctx.notes.push(note);
    },
    openExternal: async (url) => { ctx.opened.push(url); return ctx.openOk; },
    writeClipboard: async (text) => { ctx.copied.push(text); },
  };
  ctx.rest = async (path, opts) => {
    ctx.asked.push(((opts && opts.method) || "GET") + " " + path + (opts && opts.body ? " " + JSON.stringify(opts.body) : ""));
    const answer = reply(path, opts);
    if (answer instanceof Error) throw answer;
    return answer;
  };
  return ctx;
}
const part = (ctx, area) => ctx.parts.find((p) => p.area === area);
const off = (ctx) => ctx.disposers.splice(0).forEach((fn) => fn());
const asked = (ctx, what) => ctx.asked.filter((a) => a.includes(what));
// the last request the test made: the live poll runs on real timers and can ask in between
const lastAsked = (ctx) => ctx.asked.filter((a) => !["GET /live", "GET /desktop/glance", "GET /desktop/models"]
  .includes(a)).at(-1);

// --- a live turn, as the router's event carries it (docs/dev/live.md), and what Hermes says a chat runs

const ROUTE = "plugin.polytropos.route", STORED = "20260101_120000_abc123", RUNTIME = "run-1";
let seq = 0;
const send = (ctx, sessionId, payload) => ctx.handlers[ROUTE]({ type: ROUTE, session_id: sessionId, payload, seq: ++seq,
                                                                replayed: false });
const info = (ctx, sessionId, model, provider = "polytropos-router") => ctx.handlers["session.info"]({
  type: "session.info", session_id: sessionId, payload: { model, provider, running: false } });
const STEPS = [
  { t_ms: 0, kind: "started", slot: null, local: null, why: null, detail: null },
  { t_ms: 5, kind: "classifying", slot: "freellmapi/auto:fast", local: false, why: null, detail: null },
  { t_ms: 420, kind: "decided", slot: null, local: null, why: null, detail: { tier: "simple", reason: "classifier" } },
  { t_ms: 421, kind: "skip", slot: "ollama/llama3.2:3b", local: true, why: "window", detail: { need: 40000, window: 8192 } },
  { t_ms: 422, kind: "trying", slot: "ollama/qwen3:8b", local: true, why: null, detail: null },
  { t_ms: 900, kind: "answering", slot: "ollama/qwen3:8b", local: true, why: null, detail: null },
];
const DONE = { t_ms: 2400, kind: "done", slot: "ollama/qwen3:8b", local: true, why: null,
               detail: { end: true, duration_ms: 2400, usage: { in: 1200, out: 300 } } };
function turn(over = {}) {
  const t = now();
  return { turn: "t1", session: STORED, platform: "desktop", profile: "/home/me/.hermes", started: t - 3, updated: t,
           phase: "answering", running: true, tier: "simple", reason: "classifier", model: "auto", slot: "ollama/qwen3:8b",
           local: true, via: null, usage: null, duration_ms: null, steps: STEPS, ...over };
}
const ended = (over = {}) => turn({ phase: "done", running: false, steps: [...STEPS, DONE], usage: { in: 1200, out: 300 },
                                    duration_ms: 2400, ...over });
/** A composer's row above the input, for a chat: mounted, rendered and its root returned. */
async function composerTop(ctx, sessionId, storedSessionId) {
  composer.session = { sessionId, storedSessionId };
  return mount(h(part(ctx, "composer.top").render)).flush();
}

// --- it loads, and activating it registers every part

let ctx = fakeCtx();
plugin.register(ctx);
for (const area of ["composer.top", "composer.modelPill", "modelMenu.row", "sessionRow.trailing", "statusBar.right", "routes",
                    "sidebar.nav"]) assert.ok(part(ctx, area), area + " is registered");
assert.equal(part(ctx, "composer.actions"), undefined);  // that area is not told its chat: the toggle sits in composer.top
assert.deepEqual(ctx.parts.filter((p) => p.area === "palette").map((p) => p.data.label),
                 ["Open Polytropos", "Run Polytropos doctor", "Open Polytropos routing log", "Open FreeLLMAPI in Polytropos"]);
assert.equal(ctx.pages.length, 1);
assert.equal(head.children.length, 1);
says(head.children[0].textContent, "@media (prefers-reduced-motion: reduce)", "animation: none !important");
await settle();
for (const what of ["GET /status", "GET /desktop/models", "GET /live", "GET /desktop/glance"]) {
  assert.equal(asked(ctx, what).length, 1, what + " once");
}

// --- the status bar item and the model pill, with no turn running and no composer on screen

const item = part(ctx, "statusBar.right").data;
const label = () => mount(item.label).render().text();
assert.equal(label(), "Polytropos ok · 80% local today");
const pill = (model) => part(ctx, "composer.modelPill").data.label({ model, reasoningEffort: "", compact: false });
const mark = (provider, model) => part(ctx, "modelMenu.row").data.decorate({ provider, model, label: model });
assert.equal(pill("auto"), null);  // no chat on screen is known to run the router's auto: the Desktop's own label
assert.equal(pill("gpt-4o"), null);
assert.deepEqual(mark("polytropos-router", "local"), { badge: "local" });
assert.deepEqual(mark("polytropos-router", "auto"), { badge: "local + cloud" });
assert.equal(mark("openrouter", "auto"), null);

// --- a turn runs: the route above the input, the bar and the pill follow it

send(ctx, RUNTIME, turn());
const strip = await composerTop(ctx, RUNTIME, STORED);
says(strip.text(), "Polytropos: Answering on qwen3:8b", "simple route", "classifier", "Passed over: llama3.2:3b",
     "too big for its window: needs 40k, window 8.2k", "Answer from: qwen3:8b", ", on this machine", "answering",
     "Keep on this machine");
lacks(strip.text(), "Classifying");  // the tier is known, so the classifier is the route's reason
assert.equal(strip.hosts().filter((e) => e.props.role === "listitem").length, 3);
// wider than the composer: each new step scrolls the row to its end, so the model at work stays in view (dk_react.mjs
// attaches no refs, so the row's element is set by hand)
const row = strip.hosts().find((e) => e.props.role === "list");
row.props.ref.current = { scrollLeft: 0, scrollWidth: 900 };
send(ctx, RUNTIME, turn({ phase: "thinking", steps: [...STEPS.slice(0, 5),
  { t_ms: 600, kind: "thinking", slot: "ollama/qwen3:8b", local: true, why: null, detail: null }] }));
await strip.flush();
says(strip.text(), "thinking");
assert.equal(row.props.ref.current.scrollLeft, 900);
send(ctx, RUNTIME, turn());
await strip.flush();
assert.equal(label(), "Polytropos: Answering on qwen3:8b");
assert.equal(pill("auto"), "Polytropos · qwen3:8b");
assert.equal(pill("local"), null);

// split tiles each follow their own chat and a fresh draft shows nothing; while one is on screen the pill keeps the
// Desktop's own label, since its label is not told which composer asks and that one could show another provider's auto
for (const [sessionId, storedSessionId] of [["run-2", "other"], [null, null]]) {
  const other = await composerTop(ctx, sessionId, storedSessionId);
  assert.equal(other.text(), "");
  assert.equal(pill("auto"), null);
  other.unmount();
  assert.equal(pill("auto"), "Polytropos · qwen3:8b");
}
info(ctx, "run-8", "auto", "freellmapi");  // a tile on FreeLLMAPI's own auto: the same name from another provider
const freeTile = await composerTop(ctx, "run-8", "s8");
assert.equal(freeTile.text(), "");
assert.equal(pill("auto"), null);
freeTile.unmount();
assert.equal(pill("auto"), "Polytropos · qwen3:8b");
composer.session = { sessionId: RUNTIME, storedSessionId: STORED };

// the turn ends: the route stays a moment, the bar goes back to the health
send(ctx, RUNTIME, ended());
await strip.flush();
says(strip.text(), "Answer from: qwen3:8b", "answered");
lacks(strip.text(), "Hide this route summary");
assert.equal(label(), "Polytropos ok · 80% local today");

// a turn that ended a while ago shows as one line, which can be closed; one that failed says so
send(ctx, "run-3", ended({ turn: "t3", session: "s3", started: now() - 70, updated: now() - 60 }));
const folded = await composerTop(ctx, "run-3", "s3");
says(folded.text(), "Polytropos: qwen3:8b · local · 2.4 s · 1.2k in · 300 out");
await folded.click("Hide this route summary");
lacks(folded.text(), "Polytropos:");
says(folded.text(), "Keep on this machine");  // the chat is still on the router
folded.unmount();
send(ctx, "run-4", turn({ turn: "t4", session: "s4", phase: "failed", running: false, slot: null, local: null,
                          updated: now() - 30, steps: [...STEPS.slice(0, 3), { t_ms: 500, kind: "failed", slot: null,
                          local: null, why: "UpstreamDown", detail: { end: true } }] }));
const failed = await composerTop(ctx, "run-4", "s4");
says(failed.text(), "Polytropos: No model answered (UpstreamDown)");
failed.unmount();
composer.session = { sessionId: RUNTIME, storedSessionId: STORED };

// --- the bar's menu while a turn runs

send(ctx, RUNTIME, turn({ turn: "t5", started: now(), updated: now(), phase: "trying", steps: STEPS.slice(0, 5) }));
const menu = mount(item.menuContent());
await menu.flush();
says(menu.text(), "Now: Trying qwen3:8b", "Today: 4 local, 1 cloud (80% local)", "Last route: qwen3:8b on ollama, local",
     "Lowest free quota: Groq: 12% of requests left, out in about 20 min; Gemini: 55% of requests left",
     "Open Polytropos", "Open the routing log", "Run Polytropos doctor");
await menu.click("Open the routing log", "menuitem");
assert.equal(calls.navigate.at(-1), "/polytropos");
menu.unmount();
send(ctx, RUNTIME, ended({ turn: "t5", started: now(), updated: now() }));

// --- the page: the routing log, which the menu opened

const page = mount(h(part(ctx, "routes").render));
await page.flush();
const tabs = () => page.hosts().filter((e) => e.props.role === "tab");
const selected = () => tabs().find((e) => e.props["aria-selected"] === "true").text;
const tab = async (name) => { await tabs().find((e) => e.text === name).props.onClick(); return page.flush(); };
const key = async (k) => {
  tabs()[0].props.onKeyDown({ key: k, preventDefault() {}, currentTarget: { parentNode: null } });
  return page.flush();
};
assert.equal(selected(), "Routing log");
// the Desktop's own settings page and the memory graph pane, named in the lead and a button away
says(page.text(), "Its settings, Polymetis's among them, are under Settings, Plugins, Polytropos, and the memory graph "
     + "opens as a pane.");
await page.click("Memory graph");
assert.deepEqual(calls.reveal, ["polytropos:memory-graph"]);
await page.click("Settings");
assert.equal(calls.navigate.at(-1), "/settings?tab=plugins&plugin=polytropos");
says(page.text(), "qwen3:8b, local", "simple · classifier · 0.4 s", "llama-3.3-70b, cloud", "complex · channel hint: telegram",
     "No model took it", "complex · default route", "Filters and details in dashboard", "Older");
assert.equal(page.find("qwen3:8b, local", "button").props["aria-expanded"], "false");
await page.click("qwen3:8b, local");
assert.equal(page.find("qwen3:8b, local", "button").props["aria-expanded"], "true");
says(page.text(), "Passed over: llama3.2:3b", "too big for its window: needs 40k, window 8.2k", "Answer from: qwen3:8b",
     "local · 2.4 s");
await page.click("Older");
says(page.text(), "mistral-small, cloud", "Newer");
lacks(page.text(), "Older");
await page.click("Newer");
says(page.text(), "qwen3:8b, local");

// the tabs follow the arrow keys, Home and End
await key("ArrowLeft");
assert.equal(selected(), "Overview");
await key("End");
assert.equal(selected(), "Setup");
await key("ArrowRight");
assert.equal(selected(), "Now");
await key("ArrowLeft");
assert.equal(selected(), "Setup");

// Overview: the health, what needs attention with its fixes, today, the doctor and the versions
await tab("Overview");
says(page.text(), "Hermes sends its requests through it, v0.4.0", "Needs attention", "FreeLLMAPI is not running",
     "Hermes does not use the router", "No local model", "Graph not built", "problem", "warning", "off",
     "Requests 4 local, 1 cloud (80% local)", "Last route qwen3:8b on ollama, local, just now", "1 warned, 9 passed",
     "Polytropos 0.4.0, Hermes 0.23.3");
await page.click("Start FreeLLMAPI");  // a job: polled until it ends
assert.ok(ctx.asked.includes('POST /actions/freellmapi.start {"args":{}}') && ctx.asked.includes("GET /jobs/j1"));
says(page.text(), "Start FreeLLMAPI: done");
await page.click("Use the router");  // asks first
says(page.text(), "Hermes then sends every request through Polytropos.", "Cancel");
await page.click("Cancel");
lacks(page.text(), "Hermes then sends every request through Polytropos.");
await page.click("Use the router");
await page.click("Use the router");
says(page.text(), "Use the router: done");
await page.click("Copy the command hermes polytropos install --only ollama");
assert.deepEqual(ctx.copied, ["hermes polytropos install --only ollama"]);
says(page.text(), "Copied");
ctx.openOk = false;  // the Desktop could not open the browser: the address by hand
await page.click("Fix in dashboard");
assert.equal(lastAsked(ctx), "GET /desktop/dashboard");  // asked at the click: where hermes dashboard runs now
assert.equal(ctx.opened.at(-1), "http://127.0.0.1:9119/polytropos?view=overview");
says(page.text(), "Open http://127.0.0.1:9119/polytropos?view=overview in your browser.");
ctx.openOk = true;
API["/desktop/dashboard"] = { url: null };  // no hermes dashboard runs: the command, and no browser on a dead port
const openedBefore = ctx.opened.length;
await page.click("Fix in dashboard");
assert.equal(ctx.opened.length, openedBefore);
says(page.text(), "Start the web dashboard with", "hermes dashboard", "then try again");
API["/desktop/dashboard"] = { url: "http://127.0.0.1:9200" };  // a dashboard on another port: that one opens
await page.click("Fix in dashboard");
assert.equal(ctx.opened.at(-1), "http://127.0.0.1:9200/polytropos?view=overview");
lacks(page.text(), "Start the web dashboard with", "in your browser.");
API["/desktop/dashboard"] = { url: "http://127.0.0.1:9119" };

// the fixes while GET /actions is still asked, and when it fails: no button without a reason, the way by hand instead
const ACTIONS = API["/actions"];
API["/actions"] = never;
const waitingFixes = mount(h(part(ctx, "routes").render));
await waitingFixes.flush();
says(waitingFixes.text(), "FreeLLMAPI is not running", "Checking...", "hermes polytropos install --only ollama");
assert.equal(waitingFixes.hosts().filter((e) => e.type === "button" && e.text === "Start FreeLLMAPI").length, 0);
waitingFixes.unmount();
API["/actions"] = new Error('500: {"detail":"the action list broke"}');
const brokenFixes = mount(h(part(ctx, "routes").render));
await brokenFixes.flush();
says(brokenFixes.text(), "Could not load the fixes: the action list broke", "Fix in dashboard",
     "hermes polytropos install --only ollama");
assert.equal(brokenFixes.hosts().filter((e) => e.type === "button" && e.text === "Start FreeLLMAPI").length, 0);
brokenFixes.unmount();
API["/actions"] = ACTIONS;

// Now: the turns of the last minutes, each with its route
await tab("Now");
says(page.text(), "desktop · chat abc123 · qwen3:8b · local · 2.4 s · 1.2k in · 300 out · started just now",
     "No model answered (UpstreamDown)", "Answer from: qwen3:8b");

// Models: where the router's models run, the local models and the cloud
await tab("Models");
says(page.text(), "auto Local or cloud, as the route decides", "local Runs on this machine",
     "ollama · 8.2B · Q4_K_M · 5.2 GB · loaded · tool check: pass · in simple, complex",
     "2 models through FreeLLMAPI, such as groq/llama-3.3-70b, cerebras/qwen-3-32b.");

// FreeLLMAPI: its health and the free quota pools, lowest first
await tab("FreeLLMAPI");
says(page.text(), "FreeLLMAPI is healthy", "3 providers ready.", "ok",
     "Groq: 12% of requests left, out in about 20 min, resets in 2 h 0 min", "Gemini: 55% of requests left");
const meters = page.hosts().filter((e) => e.props.role === "meter");
assert.deepEqual(meters.map((m) => [m.props["aria-label"], m.props["aria-valuenow"]]),
                 [["Groq quota left", 12], ["Gemini quota left", 55]]);
await page.click("Open FreeLLMAPI");
assert.equal(ctx.opened.at(-1), "http://127.0.0.1:3001");
await page.click("Open in dashboard");  // the view the dashboard's nav calls FreeLLMAPI, not its old name
assert.equal(ctx.opened.at(-1), "http://127.0.0.1:9119/polytropos?view=freellmapi");
for (const [quota, shown] of [
  [{ available: false, state: "no_key", reason: "This profile has no FreeLLMAPI key." }, "This profile has no FreeLLMAPI key."],
  [new Error('502: {"detail":"FreeLLMAPI did not answer"}'), "Could not be read: FreeLLMAPI did not answer"],
  [{ available: true, pools: [{ name: "x", remaining_pct: null }] }, "FreeLLMAPI reports no pools with a known balance."],
]) {
  API["/freellmapi/quota"] = quota;
  const again = mount(h(part(ctx, "routes").render));
  says((await again.flush()).text(), shown);
  again.unmount();
}
API["/freellmapi/quota"] = never;
const loading = mount(h(part(ctx, "routes").render));
says((await loading.flush()).text(), "Free quota", "Checking...");
loading.unmount();
API["/freellmapi/quota"] = { available: true, pools: POOLS };

// --- the notifications in the foreground: the Desktop's own toasts, one per kind

const said = () => calls.notify.filter((n) => String(n.id).startsWith("polytropos-"));
assert.equal(said().length, 0);
// a FreeLLMAPI that is not installed is no news, and the bar does not call it down
API["/status"] = NOT_INSTALLED;
ctx.poll();
await page.flush();
assert.equal(said().length, 0);
assert.equal(label(), "FreeLLMAPI not installed");
says(page.text(), "FreeLLMAPI is not installed", "hermes polytropos install --only freellmapi");
// without its health, one this profile has a key for and that does not answer is down
API["/status"] = { ...STATUS, freellmapi: { running: false, key: true, health: null } };
ctx.poll();
await page.flush();
assert.deepEqual(said().map((n) => n.title), ["FreeLLMAPI is down"]);
assert.equal(label(), "FreeLLMAPI down");
// down, a pool low and local turns paused: FreeLLMAPI was said and still holds, the other two are new
API["/status"] = SICK;
ctx.poll();
await page.flush();
says(page.text(), "FreeLLMAPI is not running", "Nothing answers on 127.0.0.1:3001.", "problem", "Start FreeLLMAPI");
assert.deepEqual(said().map((n) => [n.id, n.kind, n.title]), [["polytropos-freellmapi", "warning", "FreeLLMAPI is down"],
  ["polytropos-quota", "warning", "Groq runs low on free quota"], ["polytropos-guard", "warning", "Local turns paused"]]);
says(said()[1].message, "Groq: 8% of requests left, out in about 15 min.");
says(said()[2].message, "The memory guard paused local models (memory pressure 92%).");
API["/status"] = STATUS;
ctx.poll();
await page.flush();
page.unmount();

// --- the settings page: the router's switches and Polymetis's settings through the settings API, the rest to read

const set = mount(h(ctx.pages[0].render));
await set.flush();
const on = (name) => set.find(name, "switch").props["aria-checked"];
assert.deepEqual(["Show the router's steps", "Keep a routing log", "Send stored memories to cloud models",
                  "Ponytail's rules for local models"].map(on), ["true", "true", "false", "false"]);
says(set.text(), "simple qwen3:8b on ollama, then auto on freellmapi", "complex (default) auto on freellmapi",
     "Edit in dashboard", "Hermes Desktop changes the memory guard, keep awake and the FreeLLMAPI key itself");
assert.equal(asked(ctx, "GET /settings").length, 1);  // one request for the page's sections
await set.click("Show the router's steps", "switch");
assert.equal(lastAsked(ctx), 'PUT /settings/router {"show_steps":false}');
assert.equal(on("Show the router's steps"), "false");
await set.click("Ponytail's rules for local models", "switch");
assert.equal(lastAsked(ctx), 'PUT /settings/router {"ponytail_local":"keep"}');
assert.equal(on("Ponytail's rules for local models"), "true");
API["/settings/router"] = new Error('409: {"detail":"Another save holds the settings now. Try again in a moment."}');
await set.click("Send stored memories to cloud models", "switch");
says(set.text(), "Not saved: Another save holds the settings now. Try again in a moment.");
assert.equal(on("Send stored memories to cloud models"), "false");

// Polymetis: its switches and numbers change here, its lists show here
says(set.text(), "Polymetis", "On in this profile", "Mode: tips.", "Both switches off is watch mode",
     "Every model gets it, cloud and local", "nothing changes for cloud models: git.", "Hermes still lists them to cloud models",
     "besides skill_view: clarify, memory.", "telegram: lean.", "only while smaller local requests are on");
lacks(set.text(), "strong models", "shadow mode", "leave the index", "no skill at all", "Skills view");
assert.deepEqual(["Tips", "Smaller local requests", "Log the decisions"].map(on), ["true", "false", "true"]);
await set.click("Smaller local requests", "switch");
assert.equal(lastAsked(ctx), 'PUT /settings/polymetis {"apply":["tips","local_tools"]}');
assert.equal(on("Smaller local requests"), "true");
says(set.text(), "Mode: tips and smaller local requests.");
await set.click("Tips", "switch");
assert.equal(lastAsked(ctx), 'PUT /settings/polymetis {"apply":["local_tools"]}');
assert.equal(on("Tips"), "false");
says(set.text(), "Mode: smaller local requests.");
const field = (name) => set.find(name, "input");
assert.equal(field("Least match for a tip").props.value, "5");
field("Least match for a tip").props.onChange({ target: { value: "12.5" } });
await set.flush();
assert.equal(field("Least match for a tip").props.value, "12.5");
assert.equal(asked(ctx, "PUT /settings/polymetis {\"min_score\"").length, 0);  // not saved at each key
field("Least match for a tip").props.onBlur();
await set.flush();
assert.equal(lastAsked(ctx), 'PUT /settings/polymetis {"min_score":12.5}');
assert.equal(field("Least match for a tip").props.value, "12.5");
API["/settings/polymetis"] = new Error('400: {"detail":{"field":"max_tips","message":"expected a whole number from 0 to 5"}}');
field("Skills per tip").props.onChange({ target: { value: "9" } });
await set.flush();
field("Skills per tip").props.onKeyDown({ key: "Enter" });
await set.flush();
assert.equal(lastAsked(ctx), 'PUT /settings/polymetis {"max_tips":9}');
says(set.text(), "Not saved: expected a whole number from 0 to 5");
assert.equal(field("Skills per tip").props.value, "2");  // the saved value again
await set.click("Turn off Polymetis");  // asks first
says(set.text(), "Hermes unloads Polymetis from this profile's running gateway at once.");
const PM_STATE = API["/polymetis/state"];
API["/polymetis/state"] = { ...PM_STATE, enabled: false, mode: "off" };
await set.click("Turn off Polymetis");
assert.ok(ctx.asked.includes('POST /actions/polymetis.disable {"args":{}}'));
says(set.text(), "Off in this profile", "Hermes does not load Polymetis", "hermes plugins enable polymetis");
API["/polymetis/state"] = PM_STATE;
set.unmount();
for (const [answer, shown, hidden] of [
  [{ router: { values: null, problem: "The Polytropos router is not installed in this profile." } },
   "The Polytropos router is not installed in this profile.", "Least match for a tip"],
  [{ ...SETTINGS, polymetis: { installed: false } }, "Show the router's steps", "Least match for a tip"],
  [new Error('500: {"detail":"config.yaml cannot be read"}'), "Could not be read: config.yaml cannot be read",
   "Least match for a tip"],
  [never(), "Checking...", "Least match for a tip"],
]) {
  API["/settings"] = answer;
  const other = mount(h(ctx.pages[0].render));
  const text = (await other.flush()).text();
  says(text, shown);
  lacks(text, hidden);
  other.unmount();
}
API["/settings"] = SETTINGS;

// --- the palette opens the page at a view

ctx.parts.find((p) => p.data && p.data.id === "polytropos.freellmapi").data.run();
assert.equal(calls.navigate.at(-1), "/polytropos");
const atFree = mount(h(part(ctx, "routes").render));
await atFree.flush();
assert.equal(atFree.hosts().find((e) => e.props.role === "tab" && e.props["aria-selected"] === "true").text, "FreeLLMAPI");
atFree.unmount();

// --- "Keep on this machine": in the row above the input of a chat on the router, the chat's model through config.set,
//     as the Desktop's own model menu changes it

info(ctx, RUNTIME, "auto");
const keep = await composerTop(ctx, RUNTIME, STORED);
const pressed = () => keep.find("Keep on this machine", "button").props["aria-pressed"];
assert.equal(pressed(), "false");
host.answer = async () => ({ key: "model", value: "local" });
await keep.click("Keep on this machine");
assert.deepEqual(calls.request.at(-1), ["config.set", { session_id: RUNTIME, key: "model",
                                                        value: "local --provider polytropos-router --session" }]);
assert.equal(pressed(), "true");
info(ctx, RUNTIME, "local");  // Hermes says so too
await keep.flush();
assert.equal(pressed(), "true");
host.answer = async () => ({ deferred: true });
await keep.click("Keep on this machine");
assert.equal(calls.request.at(-1)[1].value, "auto --provider polytropos-router --session");
says(calls.notify.at(-1).message, "Polytropos picks the model for this chat again from its next turn.");
assert.equal(pressed(), "false");
// Hermes asks to confirm: the Desktop's own dialog asks, and only a yes resends and changes the chat
host.answer = async (method, params) => (params.confirm_expensive_model ? { key: "model" }
  : { confirm_required: true, confirm_message: "Changing the model now clears the prompt cache." });
dialog.accept = false;
await keep.click("Keep on this machine");
assert.equal(pressed(), "false");
assert.equal(dialog.asked.at(-1).confirmMessage, "Changing the model now clears the prompt cache.");
assert.equal(dialog.asked.at(-1).model, "local");
assert.equal(calls.request.at(-1)[1].confirm_expensive_model, undefined);
dialog.accept = true;
await keep.click("Keep on this machine");
assert.deepEqual(calls.request.at(-1), ["config.set", { session_id: RUNTIME, key: "model",
  value: "local --provider polytropos-router --session", confirm_expensive_model: true }]);
assert.equal(pressed(), "true");
withoutConfirmDialog(true);  // an older Desktop: its model menu asks instead
await keep.click("Keep on this machine");
says(calls.notify.at(-1).message, "Changing the model now clears the prompt cache.", "Choose the model in the model menu");
assert.equal(pressed(), "true");
withoutConfirmDialog(false);
host.answer = async () => { throw new Error("the gateway closed"); };
await keep.click("Keep on this machine");
assert.equal(calls.notify.at(-1).kind, "error");
says(calls.notify.at(-1).message, "The chat's model could not be changed: the gateway closed");
assert.equal(pressed(), "true");
info(ctx, RUNTIME, "auto");  // Hermes says what the chat runs: that wins over what this Desktop set
await keep.flush();
assert.equal(pressed(), "false");
keep.unmount();
info(ctx, "run-9", "gpt-4o", "openrouter");
for (const [sessionId, storedSessionId] of [["run-9", "s9"], [null, null]]) {  // another provider's chat, a fresh draft
  const none = await composerTop(ctx, sessionId, storedSessionId);
  assert.equal(none.text(), "");
  none.unmount();
}
composer.session = { sessionId: RUNTIME, storedSessionId: STORED };

// --- the chat list: one request for the rows on screen, again when a turn ends; unknown chats show nothing

const Row = part(ctx, "sessionRow.trailing").data.render;
const list = mount(h("div", null, ["a", "b", "c", "d"].map((id) => h(Row, { key: id, sessionId: id }))));
await list.flush();
await settle(250);
await list.flush();
assert.deepEqual(asked(ctx, "/desktop/sessions"), ["GET /desktop/sessions?ids=a,b,c,d"]);
assert.deepEqual(list.hosts().filter((e) => e.props.role === "img").map((e) => e.props["aria-label"]),
                 ["Polytropos: Ran on this machine", "Polytropos: Ran on cloud models", "Polytropos: 40% ran on this machine"]);
says(list.text(), "local", "cloud", "40%");
send(ctx, RUNTIME, ended({ turn: "t6", started: now(), updated: now() }));
await settle(250);
assert.equal(asked(ctx, "/desktop/sessions").length, 2);
list.unmount();

// --- notifications: once while it holds, at most once per kind in 10 minutes; in the background one system
//     notification per /status, never in Hermes's quiet seconds after a connection opens

API["/status"] = SICK;
ctx.poll();
await settle();
ctx.poll();
await settle();
assert.equal(said().length, 3);  // back within 10 minutes: nothing new
API["/status"] = STATUS;
ctx.poll();
await settle();
const realNow = Date.now;
let shift = 11 * 60 * 1000;
Date.now = () => realNow() + shift;
document.focused = false;
host.state.gateway.set("connecting");  // a reconnect: Hermes drops system notifications for 4 seconds
host.state.gateway.set("open");
API["/status"] = SICK;
ctx.poll();
await settle();
assert.deepEqual([ctx.notes.length, ctx.dropped.length], [0, 0]);  // held back, not sent to be dropped
shift += 6000;
ctx.poll();
await settle();
assert.equal(said().length, 3);  // no toast in the background
assert.deepEqual(ctx.notes.map((n) => [n.title, n.body]), [["Polytropos: 3 things need attention",
  "FreeLLMAPI is down. Groq runs low on free quota. Local turns paused."]]);
ctx.notes[0].onActivate();
assert.equal(calls.navigate.at(-1), "/polytropos");
const atOverview = mount(h(part(ctx, "routes").render));
await atOverview.flush();
assert.equal(atOverview.hosts().find((e) => e.props.role === "tab" && e.props["aria-selected"] === "true").text, "Overview");
atOverview.unmount();
ctx.poll();
await settle();
assert.equal(ctx.notes.length, 1);  // said once while it holds
API["/status"] = { ...SICK, guard: { allowed: true, reason: "ok" } };  // local turns may run again
ctx.poll();
await settle();
API["/status"] = SICK;  // and pause again within 10 minutes: not yet
ctx.poll();
await settle();
assert.equal(ctx.notes.length, 1);
shift += 11 * 60 * 1000;
ctx.poll();
await settle();
assert.deepEqual(ctx.notes.map((n) => n.title), ["Polytropos: 3 things need attention", "Local turns paused"]);
says(ctx.notes[1].body, "The memory guard paused local models (memory pressure 92%).");
assert.deepEqual(ctx.dropped, []);  // nothing went to Hermes only to be dropped
Date.now = realNow;
document.focused = true;
API["/status"] = STATUS;
ctx.poll();
await settle();

// --- another profile: everything is asked anew; without a model on this machine the toggle says why it cannot keep

const MODELS = API["/desktop/models"];
API["/desktop/models"] = { provider: "polytropos-router", marks: { auto: "cloud", local: "none", cloud: "cloud" } };
host.state.profile.set("work");
await settle();
assert.equal(label(), "Polytropos ok · 80% local today");  // no turn of this profile runs
info(ctx, RUNTIME, "auto");
const keep2 = await composerTop(ctx, RUNTIME, STORED);
const button = keep2.find("Keep on this machine", "button");
assert.equal(button.props["aria-disabled"], "true");  // still focusable, so its reason can be read
says(button.props.title, "The routes hold no model on this machine");
const requests = calls.request.length;
await keep2.click("Keep on this machine");
assert.equal(calls.request.length, requests);
keep2.unmount();
API["/desktop/models"] = MODELS;
host.state.profile.set("default");
await settle();

// --- a fix that runs as a job stops watching it once the Desktop shows another profile, which has no such job, or
//     once the plugin is off
API["/jobs/j1"] = { state: "running" };
for (const leave of [() => host.state.profile.set("work"), () => off(ctx)]) {
  const jobs = mount(h(part(ctx, "routes").render));
  await jobs.flush();
  const fixing = jobs.find("Start FreeLLMAPI", "button").props.onClick();
  await jobs.flush();
  says(jobs.text(), "Start FreeLLMAPI: running...");
  const polls = asked(ctx, "GET /jobs/j1").length;
  leave();
  await Promise.race([fixing, settle(2000)]);
  await settle(200);  // a poll that went on would be due 1.5 s after the last
  assert.equal(asked(ctx, "GET /jobs/j1").length, polls);
  jobs.unmount();
}
host.state.profile.set("default");
API["/jobs/j1"] = { state: "done", result: { ok: true } };

// --- turned off: its style goes, nothing it had stays

off(ctx);
assert.equal(head.children.length, 0);
assert.equal(label(), "Polytropos: checking");
strip.unmount();

// --- a Desktop without session events: GET /live carries the turns, at once when the window comes back

ctx = fakeCtx({ events: false });
plugin.register(ctx);
await settle();
const quiet = mount(h(part(ctx, "routes").render));
await quiet.flush();
const quietTab = async (name) => {
  await quiet.hosts().find((e) => e.props.role === "tab" && e.text === name).props.onClick();
  return quiet.flush();
};
await quietTab("Now");
says(quiet.text(), "No turn right now.");
API["/live"] = () => ({ now: now() + 2, turns: [turn({ turn: "t9", session: "s9", started: now(), updated: now() + 2,
  phase: "thinking", steps: [...STEPS.slice(0, 5), { t_ms: 600, kind: "thinking", slot: "ollama/qwen3:8b", local: true }] })] });
ctx.handlers.visibilitychange();
await settle();
assert.equal(label(), "Polytropos: Thinking on qwen3:8b");
await quiet.flush();
says(quiet.text(), "desktop · chat s9 · Thinking on qwen3:8b", "thinking");
// the chat's turns are its evidence: Keep shows, and a turn that starts after the switch says what the chat runs
const keep3 = await composerTop(ctx, "run-9", "s9");
const pressed3 = () => keep3.find("Keep on this machine", "button").props["aria-pressed"];
assert.equal(pressed3(), "false");
host.answer = async () => ({ key: "model" });
await keep3.click("Keep on this machine");
assert.equal(pressed3(), "true");
API["/live"] = () => ({ now: now() + 2, turns: [ended({ turn: "t10", session: "s9", model: "auto", started: now() + 5,
                                                        updated: now() + 6 })] });
ctx.handlers.visibilitychange();
await settle();
await keep3.flush();
assert.equal(pressed3(), "false");
keep3.unmount();
// the empty and failing views
API["/traces?limit=30&skip=0"] = { rows: [], more: false };
API["/models"] = new Error('500: {"detail":"Ollama did not answer"}');
API["/attention"] = { items: [] };
for (const [name, shown] of [["Routing log", "No requests in the routing log yet."],
                             ["Models", "Could not be read: Ollama did not answer"],
                             ["Overview", "Nothing needs attention."]]) {
  says((await quietTab(name)).text(), shown);
}
API["/attention"] = never;
const waiting = mount(h(part(ctx, "routes").render));
says((await waiting.flush()).text(), "Needs attention Checking...");
waiting.unmount();
quiet.unmount();
off(ctx);

// --- the ponytail band: what a level button does, said after the click, and the stack above the input
const ptCtx = fakeCtx();
plugin.register(ptCtx);
assert.deepEqual(ptCtx.parts.filter((p) => p.area === "composer.top").sort((a, b) => (a.order || 0) - (b.order || 0))
  .map((p) => p.id), ["onboarding", "ponytail-band", "route"]);
API["/ponytail/band?session=s1"] = { installed: true, enabled: true, session: "s1", level: "none", default: "full",
                                     tokens_today: { in: 1200, out: 300 }, tests: null, open: 0, found: true, problem: null };
host.composer = { submit: () => true };
composer.session = { sessionId: "rt-1", storedSessionId: "s1" };
const pt = await mount(h(ptCtx.parts.find((p) => p.id === "ponytail-band").render)).flush();
says(pt.text(), "ponytail", "(the default, all chats)");
lacks(pt.text(), "applies to every chat");  // no lasting note: the band stays one line
await pt.click("ultra");
says(pt.text(), "Sent /ponytail ultra. It applies to every chat of this Hermes process until it restarts.");
await pt.click("Review");
says(pt.text(), "Sent /ponytail-review.");
lacks(pt.text(), "applies to every chat");
pt.unmount();
off(ptCtx);

console.log("desktop dk smoke ok");
process.exit(0);  // a never-answering request of the loading states would keep node waiting
