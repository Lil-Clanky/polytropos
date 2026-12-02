// p2-onboarding in the Desktop half, in node: plugin.js with the stand-ins for React and the SDK, activated with a fake
// ctx and a fake Polytropos API per profile. Checks that the half marks the checklist's Desktop step done and opens the
// Polytropos page once as it starts, what the line above the composer says in each setup state, its buttons, and which
// answers it drops. The page's welcome and Setup tab are in p2-onboarding-setup.mjs, whose hooks keep state.
// tests/test_p2_onboarding_desktop.py runs it next to plugin.mjs, react.mjs and sdk.mjs.

import assert from "node:assert/strict";
import { createElement as h, effects } from "./react.mjs";
import { calls, host } from "./sdk.mjs";

globalThis.document = { hidden: false };
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

const STEPS = [
  ["freellmapi", "FreeLLMAPI runs", "ok"], ["key", "Connect FreeLLMAPI", "todo"],
  ["router", "The router is the default model", "todo"], ["local", "A local model", "skipped"],
  ["memory", "Memory", "ok"], ["savers", "Token savers", "todo"], ["privacy", "Which providers may see prompts", "ok"],
  ["desktop", "Hermes Desktop", "todo"]];
const READY = ["ok", "skipped", "na"];

/** One profile's Polytropos API: the checklist as onboarding.py makes it from the saved answer, and PUT /onboarding.
    `fail` maps "METHOD path" to the error that call fails with; `pending` holds the calls that do not answer yet. */
function api({ state = "skipped", desktop = null, allReady = false } = {}) {
  const me = { state, desktop, fail: {}, pending: null };
  me.checklist = () => {
    const steps = STEPS.map(([id, title, s]) => {
      const mark = id === "desktop" ? me.desktop : null;
      return { id, title, detail: "", mark, state: allReady ? "ok" : mark ? (mark === "done" ? "ok" : "skipped") : s };
    });
    const ready = steps.filter((s) => READY.includes(s.state)).length;
    steps.push({ id: "done", title: "Done", state: me.state === "done" ? "ok" : "todo", detail: "" });
    return { state: me.state, marks: me.desktop ? { desktop: me.desktop } : {}, updated: 1764633600, platform: "linux",
             steps, counts: { ready, total: STEPS.length } };
  };
  me.answer = (method, path, body) => {
    const key = method + " " + path;
    if (me.fail[key]) return me.fail[key];
    if (me.pending && path.startsWith("/onboarding")) return new Promise((done) => me.pending.push(done));
    if (key === "GET /onboarding/checklist") return me.checklist();
    if (key === "PUT /onboarding") {
      if (body.state) me.state = body.state;
      if (body.marks && "desktop" in body.marks) me.desktop = body.marks.desktop;
      return { state: me.state, marks: me.desktop ? { desktop: me.desktop } : {}, updated: 1764633601 };
    }
    return path === "/status" ? { router: { installed: true, default: true } } : undefined;
  };
  return me;
}

let apis = { default: api() };

function fakeCtx() {
  const ctx = { parts: [], disposers: [], timers: [], listeners: [], asked: [] };
  ctx.register = (part) => { ctx.parts.push(part); return () => {}; };
  ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
  ctx.registerSettingsPage = () => () => {};
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = (fn, ms) => { ctx.timers.push(ms); return () => {}; };
  ctx.setTimeout = (fn, ms) => {
    const id = setTimeout(fn, ms);
    ctx.disposers.push(() => clearTimeout(id));
    return () => clearTimeout(id);
  };
  ctx.addEventListener = (target, type) => { ctx.listeners.push(type); return () => {}; };
  ctx.rest = async (path, opts) => {
    const method = (opts && opts.method) || "GET", body = opts && opts.body;
    if (path.startsWith("/onboarding")) ctx.asked.push(method + " " + path + (body ? " " + JSON.stringify(body) : ""));
    const reply = await apis[host.state.profile.get()].answer(method, path, body);
    if (reply instanceof Error) throw reply;
    return reply;
  };
  return ctx;
}

/** The text a tree of elements shows, rendering function and class components on the way. */
function text(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node !== "object") return String(node);
  if (Array.isArray(node)) return node.map(text).filter(Boolean).join(" ");
  const { type, props } = node;
  assert.ok(type, "an element without a type: does sdk.mjs lack an export that plugin.js uses?");
  if (typeof type === "string") return text(props.children);
  if (type.prototype && type.prototype.render) return text(new type(props).render());
  return text(type(props));
}

/** The first element in the tree with this text as its only child and an onClick: a button. */
function button(node, label) {
  if (node == null || typeof node !== "object") return null;
  if (Array.isArray(node)) {
    for (const child of node) { const found = button(child, label); if (found) return found; }
    return null;
  }
  const { type, props } = node;
  if (props.children === label && typeof props.onClick === "function") return node;
  if (typeof type === "string") return button(props.children, label);
  return button(type(props), label);
}

const settle = () => new Promise((done) => setTimeout(done, 20));

/** Render, run the effects as React would, let the answers arrive, and render again. */
async function show(element) {
  effects.length = 0;
  text(element);
  effects.splice(0).forEach((effect) => effect());
  await settle();
  effects.length = 0;
  return text(element);
}

function says(shown, ...parts) {
  shown = shown.replace(/\s+/g, " ");  // text() puts a space between children
  for (const part of parts) assert.ok(shown.includes(part), JSON.stringify(part) + " is not in: " + shown);
}

async function start() {
  const ctx = fakeCtx();
  plugin.register(ctx);
  await settle();
  return ctx;
}
const off = (ctx) => ctx.disposers.forEach((fn) => fn());

// Activating it registers the line above the composer, with no timer or listener of its own.
let ctx = fakeCtx();
plugin.register(ctx);
const part = ctx.parts.find((p) => p.area === "composer.top" && p.id === "onboarding");
assert.ok(part, "a composer.top part");
const line = h(part.render);
assert.deepEqual(ctx.timers, [30000]);
assert.deepEqual(ctx.listeners, ["visibilitychange"]);
assert.equal(text(line), "", "nothing before the checklist answers");

// As it starts in a profile without the mark, it marks the Desktop step done and opens the Polytropos page, once.
await settle();
assert.deepEqual(ctx.asked, ["GET /onboarding/checklist", 'PUT /onboarding {"marks":{"desktop":"done"}}',
                             "GET /onboarding/checklist"]);
assert.deepEqual(calls.navigate, ["/polytropos"]);
assert.equal(apis.default.desktop, "done");

// After Later, with steps left: how far setup is, the next step, and the way to the page's Setup.
let shown = await show(line);
says(shown, "Polytropos setup: 5 of 8 steps done. Next: Connect FreeLLMAPI.", "Open Setup", "Don't remind me");
assert.ok(!shown.includes("web dashboard"), "the checklist is on the Desktop's own page now");
assert.equal(ctx.asked.length, 3, "a fresh answer is not asked again");
button(line, "Open Setup").props.onClick();
assert.deepEqual(calls.navigate, ["/polytropos", "/polytropos"]);
off(ctx);
assert.equal(text(line), "", "nothing once the half is off");

// Started again with the mark there: no mark, no page.
calls.navigate.length = 0;
ctx = await start();
assert.deepEqual(ctx.asked, ["GET /onboarding/checklist"]);
assert.deepEqual(calls.navigate, []);
off(ctx);

// A skipped Desktop step counts as a choice that this half running overrides; the welcome not answered yet shows too.
apis.default = api({ state: "new", desktop: "skipped" });
ctx = await start();
assert.deepEqual(ctx.asked.slice(1, 2), ['PUT /onboarding {"marks":{"desktop":"done"}}']);
says(await show(line), "Polytropos setup: 5 of 8 steps done. Next: Connect FreeLLMAPI.");
off(ctx);

// Set up chosen in the web dashboard, setup finished, or every step ready: no line.
for (const settings of [{ state: "seen" }, { state: "done" }, { state: "skipped", allReady: true }]) {
  apis.default = api({ ...settings, desktop: "done" });
  ctx = await start();
  assert.equal(await show(line), "", JSON.stringify(settings) + " shows no line");
  off(ctx);
}

// Don't remind me saves the web dashboard's Finish setup answer, then reads the checklist, and the line goes.
apis.default = api({ desktop: "done" });
ctx = await start();
button(line, "Don't remind me").props.onClick();
await settle();
assert.deepEqual(ctx.asked.slice(-2), ['PUT /onboarding {"state":"done"}', "GET /onboarding/checklist"]);
assert.equal(apis.default.state, "done");
assert.equal(text(line), "");
off(ctx);

// A save that fails says why in a notification, and the line stays.
apis.default = api({ desktop: "done" });
apis.default.fail["PUT /onboarding"] = new Error('500: {"detail":"Polytropos could not save the setup state: PermissionError"}');
ctx = await start();
button(line, "Don't remind me").props.onClick();
await settle();
assert.deepEqual([calls.notify.at(-1).kind, calls.notify.at(-1).message],
                 ["error", "Could not save: Polytropos could not save the setup state: PermissionError"]);
says(text(line), "Polytropos setup: 5 of 8 steps done.");
off(ctx);

// A checklist that cannot be read, or an API without it, shows no line and opens nothing.
for (const problem of [new Error("Hermes desktop bridge unavailable"), new Error('404: {"detail":"Not Found"}')]) {
  apis.default = api();
  apis.default.fail["GET /onboarding/checklist"] = problem;
  calls.navigate.length = 0;
  ctx = await start();
  assert.equal(await show(line), "");
  assert.deepEqual(calls.navigate, []);
  assert.equal(apis.default.desktop, null, "no mark without a checklist");
  off(ctx);
}

// In another profile the line drops the old answer at once and asks that profile; marking it there opens no page,
// because only the first check after the half starts may.
apis = { default: api({ desktop: "done" }), work: api({ state: "new" }) };
ctx = await start();
calls.navigate.length = 0;
host.state.profile.set("work");
assert.equal(text(line), "", "no answer of the default profile in the work profile");
says(await show(line), "Polytropos setup: 5 of 8 steps done.");
assert.equal(apis.work.desktop, "done");
assert.deepEqual(calls.navigate, []);
off(ctx);
host.state.profile.set("default");

// An answer that arrives after the half was turned off, or for the profile shown before, changes nothing.
apis = { default: api(), work: api() };
apis.default.pending = [];
ctx = fakeCtx();
plugin.register(ctx);
await settle();
assert.equal(apis.default.pending.length, 1);
host.state.profile.set("work");
apis.default.pending[0](apis.default.checklist());
await settle();
assert.equal(text(line), "", "the default profile's late answer is not shown in the work profile");
assert.equal(apis.default.desktop, null, "and marks nothing");
assert.deepEqual(calls.navigate, []);
off(ctx);
host.state.profile.set("default");
apis.default.pending = [];
ctx = fakeCtx();
plugin.register(ctx);
await settle();
off(ctx);
apis.default.pending[0](apis.default.checklist());
await settle();
assert.equal(text(line), "");
assert.equal(apis.default.desktop, null);

console.log("p2-onboarding desktop smoke ok");
