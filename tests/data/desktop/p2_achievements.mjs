// P2-achievements in the Desktop half: plugin.js with the stand-ins for React and the SDK, activated with a fake ctx.
// After a status answer it asks GET /achievements at most once a minute, says new unlocks once in a notice, tells the
// server they were seen, and stays quiet when anything fails. tests/test_p2_achievements_ui.py runs it next to
// plugin.mjs, react.mjs and sdk.mjs.

import assert from "node:assert/strict";
import { calls, host } from "./sdk.mjs";

globalThis.document = { hidden: false };
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

const STATUS = { router: { installed: true, default: true, version: "0.4.0" }, freellmapi: { running: true, healthy: true, ready: 3 },
  guard: { allowed: true, reason: "ok" }, versions: { polytropos: "0.4.0" } };
const SILVER = { n: 4, kind: "badge", id: "quota_saver", name: "Quota Saver", icon: "cpu", tier: "Silver", at: "2026-12-02T09:12:40+01:00" };
const LEVEL = { n: 5, kind: "level", level: 3, rank: "Lookout", at: "2026-12-02T09:12:40+01:00" };
const GOLD = { n: 2, kind: "badge", id: "long_voyage", name: "Long Voyage", icon: "ship", tier: "Gold", at: "2026-12-01T20:00:00+01:00" };
const settle = () => new Promise((done) => setTimeout(done, 20));
const realNow = Date.now;
let later = 0;  // ms added to the clock
Date.now = () => realNow() + later;

function fakeCtx(answer) {
  const ctx = { disposers: [], asked: [], bodies: [] };
  ctx.register = () => () => {};
  ctx.registerMany = () => () => {};
  ctx.registerSettingsPage = () => () => {};
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = (fn) => { ctx.poll = fn; return () => {}; };
  ctx.setTimeout = (fn, ms) => { const id = setTimeout(fn, ms); return () => clearTimeout(id); };
  ctx.addEventListener = () => () => {};
  ctx.rest = async (path, opts) => {
    ctx.asked.push(((opts && opts.method) || "GET") + " " + path);
    if (opts && opts.body) ctx.bodies.push(opts.body);
    const reply = answer(path, opts);
    if (reply instanceof Error) throw reply;
    return reply;
  };
  return ctx;
}
const off = (ctx) => ctx.disposers.forEach((fn) => fn());
const achievementAsks = (ctx) => ctx.asked.filter((a) => a.includes("/achievements"));
// the health and the achievements: the other parts of the half ask their own routes too
const ours = (ctx) => ctx.asked.filter((a) => a.endsWith(" /status") || a.includes("/achievements"));

/** A server that keeps what was seen, as achievements.py does: news are the unlocks after it. */
function server(unlocks, { keepsSeen = true } = {}) {
  const s = { seen: 0 };
  s.answer = (path, opts) => {
    if (path === "/status") return STATUS;
    if (path === "/achievements") return { news: unlocks.filter((u) => u.n > s.seen) };
    if (path === "/achievements/seen") {
      if (keepsSeen) s.seen = Math.max(s.seen, opts.body.n);
      return { seen: s.seen };
    }
    return undefined;
  };
  return s;
}

// News: one notice for the newest, with how many came along, and the server is told up to the newest.
let s = server([GOLD, SILVER, LEVEL]);
s.seen = 3;
let ctx = fakeCtx(s.answer);
let notices = calls.notify.length;
plugin.register(ctx);
await settle();
assert.deepEqual(ours(ctx), ["GET /status", "GET /achievements", "POST /achievements/seen"]);
assert.deepEqual(ctx.bodies, [{ n: 5 }]);
assert.equal(calls.notify.length, notices + 1);
assert.deepEqual(calls.notify.at(-1), { kind: "success", id: "polytropos-achievement", title: "Polytropos: level up",
                                        message: "Level 3, Lookout, and 1 more unlock" });

// Within a minute the half's polls ask only for the health; a minute later it looks again, and the news are gone.
ctx.asked.length = 0;
ctx.poll();
await settle();
assert.deepEqual(ours(ctx), ["GET /status"]);
later = 61000;
ctx.poll();
await settle();
assert.deepEqual(achievementAsks(ctx), ["GET /achievements"]);
assert.equal(calls.notify.length, notices + 1, "seen news are not said again");
off(ctx);

// A server that could not keep what was seen lists the same news again: no second notice, and it is told again.
later = 0;
s = server([SILVER], { keepsSeen: false });
ctx = fakeCtx(s.answer);
notices = calls.notify.length;
plugin.register(ctx);
await settle();
assert.equal(calls.notify.at(-1).message, "Quota Saver, Silver");
assert.equal(calls.notify.at(-1).title, "Polytropos: achievement unlocked");
later = 61000;
ctx.poll();
await settle();
assert.equal(calls.notify.length, notices + 1, "one notice per unlock");
assert.deepEqual(achievementAsks(ctx), ["GET /achievements", "POST /achievements/seen", "GET /achievements", "POST /achievements/seen"]);
off(ctx);

// Quiet on every failure: an older server (404), a failing one, a Hermes without the API, and no answer at all.
for (const reply of [new Error('404: {"detail":"Not Found"}'), new Error('500: {"detail":"boom"}'),
  new Error("Hermes desktop bridge unavailable"), undefined, { news: "none" }]) {
  later = 0;
  ctx = fakeCtx((path) => (path === "/status" ? STATUS : reply));
  notices = calls.notify.length;
  plugin.register(ctx);
  await settle();
  assert.deepEqual(achievementAsks(ctx), ["GET /achievements"], "asks once, then stays quiet: " + String(reply));
  assert.equal(calls.notify.length, notices);
  off(ctx);
}

// A seen that fails is quiet too, and the notice still shows once.
s = server([SILVER]);
ctx = fakeCtx((path, opts) => (path === "/achievements/seen" ? new Error('409: {"detail":"busy"}') : s.answer(path, opts)));
notices = calls.notify.length;
plugin.register(ctx);
await settle();
assert.equal(calls.notify.length, notices + 1);
off(ctx);

// Another profile is asked at once, with its own numbers; an answer for the profile shown before says nothing.
let release;
s = server([SILVER]);
ctx = fakeCtx((path, opts) => (path === "/achievements" && host.state.profile.get() === "default"
  ? new Promise((done) => { release = done; }) : s.answer(path, opts)));
notices = calls.notify.length;
plugin.register(ctx);
await settle();
host.state.profile.set("work");
await settle();
assert.equal(calls.notify.length, notices + 1, "the new profile's news");
release({ news: [LEVEL] });
await settle();
assert.equal(calls.notify.length, notices + 1, "the old profile's late answer says nothing");
off(ctx);
host.state.profile.set("default");

// An answer that arrives after the plugin was turned off says nothing; a hidden window asks nothing.
ctx = fakeCtx((path) => (path === "/achievements" ? new Promise((done) => { release = done; }) : STATUS));
notices = calls.notify.length;
plugin.register(ctx);
await settle();
off(ctx);
release({ news: [SILVER] });
await settle();
assert.equal(calls.notify.length, notices);
globalThis.document.hidden = true;
ctx = fakeCtx((path) => (path === "/status" ? STATUS : { news: [SILVER] }));
plugin.register(ctx);
await settle();
assert.deepEqual(achievementAsks(ctx), []);
off(ctx);
globalThis.document.hidden = false;

Date.now = realNow;
console.log("desktop achievements ok");
process.exit(0);  // the Desktop half's live poll keeps a 10 s timer pending
