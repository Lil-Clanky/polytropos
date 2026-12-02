// p2-onboarding on Hermes Desktop's Polytropos page, in node: plugin.js with dk_react.mjs and dk_sdk.mjs (hooks that
// keep state, effects, clicks), activated with a fake ctx and a fake Polytropos API. Checks the welcome above the tabs
// (its lines, Set up, Later, a save that fails) and the Setup tab: each step's state word, an action that runs, an
// action this server lacks, a link, Skip and Undo skip, a restart note, Finish setup and a failed save.
// tests/test_p2_onboarding_desktop.py runs it next to plugin.mjs, dk_react.mjs and dk_sdk.mjs.

import assert from "node:assert/strict";
import { createElement as h, mount } from "./dk_react.mjs";
import { calls } from "./dk_sdk.mjs";

const head = { children: [] };
head.appendChild = (el) => {
  head.children.push(el);
  el.remove = () => { head.children = head.children.filter((c) => c !== el); };
};
globalThis.document = { hidden: false, focused: true, head, hasFocus: () => true,
                        createElement: (tag) => ({ tag, textContent: "" }) };
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

const settle = (ms = 40) => new Promise((done) => setTimeout(done, ms));
function says(shown, ...parts) {
  for (const p of parts) assert.ok(shown.includes(p), JSON.stringify(p) + " is not in: " + shown);
}
function lacks(shown, ...parts) {
  for (const p of parts) assert.ok(!shown.includes(p), JSON.stringify(p) + " should not be in: " + shown);
}

// --- one profile's Polytropos API: the checklist as onboarding.py makes it from the saved answer and the live state

const OPTIONAL = ["local", "memory", "savers", "privacy", "desktop", "login"];
const server = { state: "new", marks: {}, router: false, rtk: false, fail: {} };
function step(id, title, state, detail, extra = {}) {
  return { id, title, state, detail, optional: OPTIONAL.includes(id), by_hand: id === "desktop", actions: [], command: null,
           command_note: null, link: null, warning: null, mark: null, ...extra };
}
function checklist() {
  const steps = [
    step("freellmapi", "FreeLLMAPI runs", "ok", "It answers at http://127.0.0.1:3001."),
    step("key", "Connect FreeLLMAPI", "todo", "FreeLLMAPI has no key for this profile.",
         { actions: [{ id: "freellmapi.connect", label: "Connect", restart: false }],
           command: "hermes config set FREELLMAPI_API_KEY <key>",
           link: { view: "freellmapi", href: "http://127.0.0.1:3001", label: "Open FreeLLMAPI", loopback_only: true } }),
    server.router ? step("router", "The router is the default model", "ok", "Every turn goes through the router.")
      : step("router", "The router is the default model", "todo", "Hermes sends each turn straight to one model.",
             { actions: [{ id: "router.make_default", label: "Make it the default", restart: false }],
               command: "hermes polytropos default" }),
    step("local", "A local model", "todo", "Every turn goes to the cloud.",
         { actions: [{ id: "ollama.add_local", label: "Add Ollama", restart: false }], command: "hermes config edit" }),
    step("memory", "Memory", "todo", "Hermes keeps only MEMORY.md and USER.md.",
         { actions: [{ id: "install.memory", label: "Set up memory", restart: true }],
           command: "hermes polytropos install --only memory" }),
    step("savers", "Token savers", "todo", "Three helpers that cut what each turn costs.", { items: [
      step("ponytail", "ponytail", "ok", "Level full.", { level: "full", levels: ["off", "lite", "full", "ultra"] }),
      server.rtk ? step("rtk", "rtk", "ok", "Shrinks command output.")
        : step("rtk", "rtk", "todo", "Shrinks command output.", { actions: [{ id: "install.rtk", label: "Install rtk", restart: true }],
                                                                  command: "hermes polytropos install --only rtk" }),
      step("graphify", "graphify", "ok", "Maps a codebase.", { link: { view: "savers", label: "Build a graph for a project" } })] }),
    step("privacy", "Which providers may see prompts", "wait", "Polytropos can tell once FreeLLMAPI runs."),
    step("desktop", "Hermes Desktop", "todo", "Hermes Desktop has a Polytropos half.", { skip_label: "I don't use Desktop" }),
  ];
  for (const s of steps) {
    s.mark = server.marks[s.id] || null;
    if (s.mark && s.state !== "ok") s.state = s.mark === "done" ? "ok" : "skipped";
  }
  const ready = steps.filter((s) => ["ok", "skipped", "na"].includes(s.state)).length;
  steps.push(step("done", "Done", server.state === "done" ? "ok" : "todo", "Send Hermes a message."));
  return { state: server.state, marks: { ...server.marks }, updated: 1764633600, platform: "linux", steps,
           counts: { ready, total: steps.length - 1 } };
}

const API = {
  "/status": { router: { installed: true, default: true, version: "0.4.0" }, versions: { polytropos: "0.4.0" } },
  "/summary": { requests: 0, local: 0, cloud: 0, failed: 0 },
  "/traces?limit=1": { rows: [], more: false },
  "/live": () => ({ turns: [], now: Date.now() / 1000 }),
  "/desktop/glance": { today: { requests: 0 }, pools: { available: false, pools: [] } },
  "/desktop/models": { provider: "polytropos-router", marks: {} },
  "/onboarding/checklist": checklist,
  "/onboarding": (opts) => {
    const body = opts.body;
    if (body.state) server.state = body.state;
    for (const [id, mark] of Object.entries(body.marks || {})) {
      if (mark === null) delete server.marks[id];
      else server.marks[id] = mark;
    }
    return { state: server.state, marks: { ...server.marks }, updated: 1764633601 };
  },
  "/actions": { actions: [
    { id: "freellmapi.connect", label: "Connect", confirm: null, available: false, why: "FreeLLMAPI wants a sign-in first." },
    { id: "router.make_default", label: "Make the router the default", confirm: null, available: true, why: null },
    { id: "ollama.add_local", label: "Add Ollama", confirm: null, available: true, why: null },
    { id: "install.rtk", label: "Install rtk", confirm: null, available: true, why: null },
  ] },  // install.memory is not here: a package this server lacks
  "/actions/router.make_default": () => { server.router = true; return { result: { ok: true } }; },
  "/actions/install.rtk": () => { server.rtk = true; return { result: { ok: true } }; },
};

function fakeCtx() {
  const ctx = { parts: [], disposers: [], asked: [], handlers: {}, opened: [], copied: [] };
  ctx.register = (p) => { ctx.parts.push(p); return () => {}; };
  ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
  ctx.registerSettingsPage = () => () => {};
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = () => () => {};
  ctx.setTimeout = (fn, ms) => {
    const id = setTimeout(fn, ms);
    ctx.disposers.push(() => clearTimeout(id));
    return () => clearTimeout(id);
  };
  ctx.addEventListener = (target, type, fn) => { ctx.handlers[type] = fn; return () => {}; };
  ctx.onEvent = (type, fn) => { ctx.handlers[type] = fn; return () => {}; };
  ctx.os = { notify: async () => {}, openExternal: async (url) => { ctx.opened.push(url); return true; },
             writeClipboard: async (text) => { ctx.copied.push(text); } };
  ctx.rest = async (path, opts) => {
    const method = (opts && opts.method) || "GET";
    ctx.asked.push(method + " " + path + (opts && opts.body ? " " + JSON.stringify(opts.body) : ""));
    if (server.fail[method + " " + path]) throw server.fail[method + " " + path];
    const a = API[path];
    return typeof a === "function" ? a(opts || {}) : a;
  };
  return ctx;
}
const off = (ctx) => ctx.disposers.splice(0).forEach((fn) => fn());
const asked = (ctx, what) => ctx.asked.filter((a) => a === what).length;

async function start() {
  const ctx = fakeCtx();
  plugin.register(ctx);
  await settle();
  const page = mount(h(ctx.parts.find((p) => p.area === "routes").render));
  await page.flush();
  return { ctx, page };
}
const selected = (page) => page.hosts().find((e) => e.props.role === "tab" && e.props["aria-selected"] === "true").text;
const tab = async (page, name) => {
  await page.hosts().find((e) => e.props.role === "tab" && e.text === name).props.onClick();
  return page.flush();
};

// --- the welcome: a new profile's first start opens the page at Setup, and the welcome stands above the tabs

let { ctx, page } = await start();
assert.deepEqual(calls.navigate, ["/polytropos"]);
assert.equal(selected(page), "Setup");
says(page.text(), "Welcome to Polytropos",
     "Polytropos picks a model for every turn: a local one on this machine, or a free cloud model through FreeLLMAPI.",
     "When a model fails or runs out of free quota, the next one in its route takes over.",
     "Recalled memories stay on this machine, and the Polytropos tab shows where each turn went.");
await page.click("Later");
assert.equal(asked(ctx, 'PUT /onboarding {"state":"skipped"}'), 1);
assert.equal(server.state, "skipped");
lacks(page.text(), "Welcome to Polytropos");
page.unmount();
off(ctx);

// started again with the welcome not answered: Set up saves "seen" and selects Setup, and the welcome goes
server.state = "new";
({ ctx, page } = await start());
await tab(page, "Overview");
says(page.text(), "Welcome to Polytropos");
server.fail["PUT /onboarding"] = new Error('500: {"detail":"Polytropos could not save the setup state: PermissionError"}');
await page.click("Set up");
says(page.text(), "Could not save: Polytropos could not save the setup state: PermissionError", "Welcome to Polytropos");
assert.equal(selected(page), "Overview");
delete server.fail["PUT /onboarding"];
await page.click("Set up");
assert.equal(asked(ctx, 'PUT /onboarding {"state":"seen"}'), 2);
assert.equal(selected(page), "Setup");
lacks(page.text(), "Welcome to Polytropos", "Could not save");

// --- the Setup tab: every step with its state in words, and what completes it

says(page.text(), "Setup", "2 of 8 steps done", "Each step checks this profile as it is now",
     "FreeLLMAPI runs", "Done", "Connect FreeLLMAPI", "To do", "Which providers may see prompts", "Waits",
     "A local model (optional)", "Hermes Desktop (optional)", "Level: full.");
// an action this server may not run says why; the step's link opens FreeLLMAPI's own page
says(page.text(), "FreeLLMAPI wants a sign-in first.", "It opens only in a browser on the machine that runs FreeLLMAPI.");
await page.click("Open FreeLLMAPI");
assert.deepEqual(ctx.opened, ["http://127.0.0.1:3001"]);
// an action that runs, then the checklist is asked again
let before = asked(ctx, "GET /onboarding/checklist");
await page.click("Make it the default");
assert.equal(asked(ctx, 'POST /actions/router.make_default {"args":{}}'), 1);
assert.ok(asked(ctx, "GET /onboarding/checklist") > before, "the checklist checks again");
says(page.text(), "3 of 8 steps done");
lacks(page.text(), "Make it the default");
// an action this server lacks: the command to copy
await page.click("Copy the command hermes polytropos install --only memory");
assert.deepEqual(ctx.copied, ["hermes polytropos install --only memory"]);
// a saver's action whose change the gateway loads when it starts
await page.click("Install rtk");
says(page.text(), "Takes effect when the gateway starts again:", "hermes gateway restart");
// a link to a view only the web dashboard has
says(page.text(), "Build a graph for a project");
// Skip and Undo skip
await page.click("Skip: A local model");
assert.equal(asked(ctx, 'PUT /onboarding {"marks":{"local":"skipped"}}'), 1);
says(page.text(), "Skipped", "Undo skip");
await page.click("Undo skip: A local model");
assert.equal(asked(ctx, 'PUT /onboarding {"marks":{"local":null}}'), 1);
page.find("Skip: A local model");
// the Desktop step, which this half marked done itself: Undo
page.find("Undo: Hermes Desktop");
// a save that fails says why
server.fail["PUT /onboarding"] = new Error('500: {"detail":"Polytropos could not save the setup state: PermissionError"}');
await page.click("Skip: Memory");
says(page.text(), "Could not save: Polytropos could not save the setup state: PermissionError");
delete server.fail["PUT /onboarding"];
// Finish setup
await page.click("Finish setup");
assert.equal(asked(ctx, 'PUT /onboarding {"state":"done"}'), 1);
says(page.text(), "Setup is finished. Steps that need a look show their fix.");
lacks(page.text(), "Finish setup", "Could not save");
page.unmount();
off(ctx);

console.log("p2-onboarding setup smoke ok");
process.exit(0);  // the page's polls would keep node waiting
