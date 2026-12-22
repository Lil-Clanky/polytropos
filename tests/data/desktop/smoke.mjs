// The Desktop half in node: plugin.js with stand-ins for React and the SDK, activated with a fake ctx. Checks what it
// registers, what its parts say for a healthy API, a fault, a Hermes without the Polytropos API and no backend at all,
// what its palette commands do, and which answers it drops: late, out of order, or for another profile.
// tests/test_desktop_build.py runs it next to plugin.mjs, react.mjs and sdk.mjs.

import assert from "node:assert/strict";
import { createElement as h, effects } from "./react.mjs";
import { calls, host } from "./sdk.mjs";

globalThis.document = { hidden: false };
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

const now = Date.now() / 1000;
const STATUS = {
  router: { installed: true, default: true, version: "0.4.0", memory_mode: "strip" },
  freellmapi: { running: true, healthy: true, ready: 3, key: true },
  ollama: [{ upstream: "ollama", running: true, loaded: ["qwen3:8b"] }],
  guard: { allowed: true, reason: "ok" },
  memory: { provider: "holographic", facts: 12 },
  versions: { polytropos: "0.4.0", hermes: "0.23.3" },
  doctor: { time: now - 7200, results: [], counts: { ok: 9, warn: 1 } },
};
const DOWN = { ...STATUS, freellmapi: { running: false } };
const ANSWERS = {
  "/status": STATUS,
  "/summary": { requests: 5, local: 4, cloud: 1, failed: 0 },
  "/traces?limit=1": { rows: [{ time: now - 30, slot: "ollama/qwen3:8b", local: true }], more: false },
  "/doctor": { running: true },
};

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

const settle = () => new Promise((done) => setTimeout(done, 20));

/** Render, run the effects as React would, let the answers arrive, render again and unmount. */
async function show(element) {
  effects.length = 0;
  text(element);
  const cleanups = effects.splice(0).map((effect) => effect());
  await settle();
  const shown = text(element);
  effects.length = 0;
  cleanups.forEach((cleanup) => cleanup && cleanup());
  return shown;
}

function says(shown, ...parts) {
  for (const part of parts) assert.ok(shown.includes(part), JSON.stringify(part) + " is not in: " + shown);
}

function fakeCtx(answer, { settingsPages = true } = {}) {
  const ctx = { parts: [], pages: [], disposers: [], timers: [], listeners: [], asked: [] };
  ctx.register = (part) => { ctx.parts.push(part); return () => {}; };
  ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
  if (settingsPages) ctx.registerSettingsPage = (page) => { ctx.pages.push(page); return () => {}; };
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = (fn, ms) => { ctx.timers.push(ms); ctx.poll = fn; return () => {}; };
  ctx.setTimeout = (fn, ms) => {
    const id = setTimeout(fn, ms);
    ctx.disposers.push(() => clearTimeout(id));
    return () => clearTimeout(id);
  };
  ctx.addEventListener = (target, type) => { ctx.listeners.push(type); return () => {}; };
  ctx.rest = async (path, opts) => {
    ctx.asked.push(((opts && opts.method) || "GET") + " " + path);
    const reply = answer(path);
    if (reply instanceof Error) throw reply;
    return reply;
  };
  return ctx;
}
const part = (ctx, area) => ctx.parts.find((p) => p.area === area);
const command = (ctx, id) => ctx.parts.find((p) => p.area === "palette" && p.data.id === id).data;
const off = (ctx) => ctx.disposers.forEach((fn) => fn());

// It loads, and activating it registers every part.
assert.equal(plugin.id, "polytropos");
let ctx = fakeCtx((path) => ANSWERS[path]);
plugin.register(ctx);
assert.equal(part(ctx, "routes").data.path, "/polytropos");
assert.deepEqual(part(ctx, "sidebar.nav").data, { path: "/polytropos", label: "Polytropos", codicon: "pulse" });
const item = part(ctx, "statusBar.right").data;
assert.equal(item.variant, "menu");
assert.deepEqual(ctx.parts.filter((p) => p.area === "palette").map((p) => p.data.label),
                 ["Open Polytropos", "Run Polytropos doctor", "Open Polytropos routing log", "Open FreeLLMAPI in Polytropos"]);
assert.equal(ctx.pages.length, 1);
assert.deepEqual(ctx.timers, [30000]);
assert.deepEqual(ctx.listeners, ["visibilitychange"]);

// A healthy Polytropos: the bar, its menu, the page and the settings page.
await settle();
assert.equal(text(item.label), "Polytropos ok");
says(await show(item.menuContent(() => {})), "FreeLLMAPI: Healthy, 3 providers ready",
     "Today: 4 local, 1 cloud (80% local)", "Last route: qwen3:8b on ollama, local, just now", "Open Polytropos");
says(await show(h(part(ctx, "routes").render)), "Hermes sends its requests through it, v0.4.0", "qwen3:8b loaded",
     "Local models may run", "Stored memories stay on this machine, provider holographic with 12 facts",
     "1 warned, 9 passed, 2 h ago", "Polytropos 0.4.0, Hermes 0.23.3");
const settings = text(h(ctx.pages[0].render));
says(settings, "Hermes Desktop changes the memory guard, keep awake and the FreeLLMAPI key itself",
     "Settings, Providers, API keys");
assert.ok(!settings.includes("config set"), "the settings page puts no key on a command line");

// While no page or menu is open, a poll asks only for the health.
ctx.asked.length = 0;
ctx.poll();
await settle();
assert.deepEqual(ctx.asked, ["GET /status"]);

// The palette opens the page and starts the doctor.
command(ctx, "polytropos.open").run();
assert.deepEqual(calls.navigate, ["/polytropos"]);
await command(ctx, "polytropos.doctor").run();
assert.equal(ctx.asked.at(-1), "POST /doctor");
assert.equal(calls.notify.at(-1).kind, "info");
off(ctx);
assert.equal(text(item.label), "Polytropos: checking");

// A fault shows in the bar by name.
ctx = fakeCtx((path) => (path === "/status" ? DOWN : ANSWERS[path]));
plugin.register(ctx);
await settle();
assert.equal(text(item.label), "FreeLLMAPI down");
off(ctx);

// /summary or /traces failing leaves the bar to /status and says so in its own rows.
ctx = fakeCtx((path) => (path === "/status" ? STATUS : new Error('500: {"detail":"The routing log cannot be read"}')));
plugin.register(ctx);
says(await show(item.menuContent(() => {})), "Today: Could not be read", "Last route: Could not be read");
assert.equal(text(item.label), "Polytropos ok");
off(ctx);

// A Hermes without the Polytropos API answers 404; a doctor that runs already answers 409.
ctx = fakeCtx((path) => new Error(path === "/doctor" ? '409: {"detail":"The doctor is already running for this profile"}'
                                                      : '404: {"detail":"Not Found"}'));
plugin.register(ctx);
await settle();
assert.equal(text(item.label), "Polytropos not loaded");
says(await show(h(part(ctx, "routes").render)),
     "The Polytropos API is not loaded in profile default. Run hermes -p default plugins enable polytropos, then "
     + "restart Hermes.");
await command(ctx, "polytropos.doctor").run();
assert.deepEqual([calls.notify.at(-1).kind, calls.notify.at(-1).message],
                 ["info", "The doctor is already running for this profile"]);
off(ctx);

// In another profile the 404 names that profile and keeps what the plugin host said.
host.state.profile.set("work");
ctx = fakeCtx(() => new Error(`404: {"detail":"plugin 'polytropos' is not enabled in this profile"}`));
plugin.register(ctx);
says(await show(h(part(ctx, "routes").render)),
     "The Polytropos API is not loaded in profile work (plugin 'polytropos' is not enabled in this profile). "
     + "Run hermes -p work plugins enable polytropos, then restart Hermes.");
off(ctx);
host.state.profile.set("default");

// No backend at all, on a Desktop without settings pages.
ctx = fakeCtx(() => new Error("Hermes desktop bridge unavailable"), { settingsPages: false });
plugin.register(ctx);
await settle();
assert.equal(text(item.label), "Polytropos unreachable");
assert.equal(ctx.pages.length, 0);
off(ctx);

// An error inside the bridge's own wrapper still shows the API's message.
ctx = fakeCtx(() => new Error("Error invoking remote method 'hermes:api': Error: 500: {\"detail\":\"boom\"}"));
plugin.register(ctx);
await settle();
assert.equal(text(item.label), "Polytropos error");
says(text(item.menuContent(() => {})), "boom");
off(ctx);

// An answer that arrives after the plugin was turned off changes nothing.
let answerLate;
ctx = fakeCtx(() => new Promise((done) => { answerLate = done; }));
plugin.register(ctx);
off(ctx);
answerLate(STATUS);
await settle();
assert.equal(text(item.label), "Polytropos: checking");

// Of two refreshes, the older one's answer arriving last changes nothing.
const waiting = [];
ctx = fakeCtx(() => new Promise((ok, fail) => waiting.push({ ok, fail })));
plugin.register(ctx);
ctx.poll();
assert.equal(waiting.length, 2);
waiting[1].ok(STATUS);
await settle();
assert.equal(text(item.label), "Polytropos ok");
waiting[0].fail(new Error("Hermes desktop bridge unavailable"));
await settle();
assert.equal(text(item.label), "Polytropos ok");
off(ctx);

// Switching profile empties the view at once, asks the new profile, and drops what the old one answers late.
const statusOf = {};  // profile -> answers its pending /status
ctx = fakeCtx((path) => (path === "/status"
  ? new Promise((done) => { statusOf[host.state.profile.get()] = done; }) : ANSWERS[path]));
plugin.register(ctx);
host.state.profile.set("work");
assert.equal(text(item.label), "Polytropos: checking");
await settle();
assert.ok(statusOf.work, "the new profile is asked");
statusOf.default(STATUS);
await settle();
assert.equal(text(item.label), "Polytropos: checking");
statusOf.work(DOWN);
await settle();
assert.equal(text(item.label), "FreeLLMAPI down");
off(ctx);
host.state.profile.set("default");  // the plugin is off: nothing listens any more
await settle();
assert.equal(text(item.label), "Polytropos: checking");

console.log("desktop smoke ok");
