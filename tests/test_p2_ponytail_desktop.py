"""p2-ponytail: the ponytail band above the Desktop's chat input (desktop/src/75-ponytail-band.js), in node with the
stand-ins for React and the SDK of test_desktop_build.py. Three Desktops: one with the composer's own session and its
submit, one with only the focused session, and an older one with neither. Also ponytail turned off in the profile and
the calls a chat left open. Skips without node on PATH."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
STAND_INS = Path(__file__).resolve().parent / "data" / "desktop"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not on PATH")

# What each Desktop adds to the SDK stand-in.
SUBMIT = """
calls.submit = [];
host.composer = { submit: (id, text) => { calls.submit.push([id, text]); return globalThis.ptTaken !== false; } };
"""
EXTRA = {
    "composer": SUBMIT + """
export const useComposerSession = () => globalThis.ptComposer;
host.state.focusedStoredSessionId = atom("s-focused");
""",
    "focused": SUBMIT + 'host.state.focusedStoredSessionId = atom("s-focused");\n',
    "old": "calls.submit = [];\n",
}

SCRIPT = r"""
import assert from "node:assert/strict";
import { effects } from "./react.mjs";
import { calls } from "./sdk.mjs";

globalThis.document = { hidden: false };
globalThis.ptComposer = { sessionId: "rt-1", storedSessionId: "s1" };
const plugin = (await import("./plugin.mjs")).default;
const variant = process.env.PT_VARIANT;
const session = { composer: "s1", focused: "s-focused", old: "" }[variant];
const BAND = { installed: true, session: "s1", level: "none", default: "full", tokens_today: { in: 12345, out: 2345 },
               tests: { state: "pass", passed: 12, failed: 0, time: 1 }, reuse: 40, reused: 2, created: 3,
               found: true, problem: null };

function fakeCtx(answer) {
  const ctx = { parts: [], timers: [], stopped: 0, listeners: [], disposers: [], asked: [] };
  ctx.register = (part) => { ctx.parts.push(part); return () => {}; };
  ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
  ctx.registerSettingsPage = () => () => {};
  ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
  ctx.setInterval = (fn, ms) => { ctx.timers.push(ms); return () => { ctx.stopped += 1; }; };
  ctx.setTimeout = () => () => {};
  ctx.addEventListener = (target, type) => { ctx.listeners.push(type); return () => {}; };
  ctx.rest = async (path) => {
    ctx.asked.push(path);
    const reply = answer(path);
    if (reply instanceof Error) throw reply;
    return reply;
  };
  return ctx;
}

/** The text a tree shows, rendering components on the way, and every element with an onClick in `clicks`. */
function walk(node, clicks) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node !== "object") return String(node);
  if (Array.isArray(node)) return node.map((n) => walk(n, clicks)).filter(Boolean).join(" ");
  const { type, props } = node;
  assert.ok(type, "an element without a type: does sdk.mjs lack an export that plugin.js uses?");
  if (typeof props.onClick === "function") clicks.push({ label: walk(props.children, []), props });
  if (typeof type === "string") return walk(props.children, clicks);
  if (type.prototype && type.prototype.render) return walk(new type(props).render(), clicks);
  return walk(type(props), clicks);
}
const settle = () => new Promise((done) => setTimeout(done, 20));

/** Mount the band as React would: render, run its effects, let the answer arrive and render again. */
async function mount(part) {
  effects.length = 0;
  walk(part.render(), []);
  const cleanups = effects.splice(0).map((effect) => effect());
  await settle();
  const clicks = [];
  const shown = walk(part.render(), clicks);
  effects.length = 0;
  const click = (label) => {
    const found = clicks.find((c) => c.label === label);
    assert.ok(found, label + " is not a button in: " + shown);
    found.props.onClick();
  };
  return { shown, clicks, click, unmount: () => cleanups.forEach((c) => c && c()) };
}
function says(shown, ...parts) {
  for (const part of parts) assert.ok(shown.includes(part), JSON.stringify(part) + " is not in: " + shown);
}
const off = (ctx) => ctx.disposers.forEach((fn) => fn());
const band = (ctx) => ctx.parts.find((p) => p.area === "composer.top" && p.id === "ponytail-band");
const path = "/ponytail/band" + (session ? "?session=" + session : "");

// Registering adds the band and starts nothing of its own: no timer, no listener, no request for it.
let ctx = fakeCtx((p) => (p === path ? BAND : { router: {} }));
plugin.register(ctx);
assert.ok(band(ctx), "the band is registered in composer.top");
assert.deepEqual(ctx.timers, [30000]);
assert.deepEqual(ctx.listeners, ["visibilitychange"]);
assert.ok(!ctx.asked.some((p) => p.startsWith("/ponytail")), "the band asks nothing until it is shown");

// Shown: this chat's session, the default level pressed, today's tokens, the tests and the warning.
let view = await mount(band(ctx));
assert.ok(ctx.asked.includes(path), "asked " + JSON.stringify(ctx.asked));
assert.deepEqual(ctx.timers, [30000, 30000]);
says(view.shown, "ponytail", "(the default, all chats)", "tokens in", "Tests: 12 passed", "Review", "Audit");
assert.ok(!view.shown.includes("applies to every chat"), "no lasting note: the band stays one line");
assert.deepEqual(view.clicks.filter((c) => c.props["aria-pressed"] === true).map((c) => c.label), ["full"]);
assert.deepEqual(view.clicks.map((c) => c.label), ["off", "lite", "full", "ultra", "Review", "Audit"]);

// A button sends its command to this chat, or says what to type.
const notes = calls.notify.length;
view.click("ultra");
view.click("Review");
view.click("Audit");
if (variant === "old") {
  assert.deepEqual(calls.submit, []);
  assert.equal(calls.notify.length, notes + 3);
  says(calls.notify.at(-3).message, "Type /ponytail ultra in the chat");
} else {
  const address = variant === "composer" ? "rt-1" : null;
  assert.deepEqual(calls.submit, [[address, "/ponytail ultra"], [address, "/ponytail-review"], [address, "/ponytail-audit"]]);
  assert.equal(calls.notify.length, notes);
  globalThis.ptTaken = false;  // no chat input on screen takes it
  view.click("lite");
  says(calls.notify.at(-1).message, "Type /ponytail lite in the chat");
  globalThis.ptTaken = true;
}
view.unmount();
assert.equal(ctx.stopped, 1, "unmounting stops the band's poll");
off(ctx);

/** Mount the band of a fresh plugin whose /ponytail/band answers `reply`. */
async function shows(reply) {
  const c = fakeCtx((p) => (p === path ? reply : {}));
  plugin.register(c);
  const v = await mount(band(c));
  v.unmount();
  off(c);
  return v;
}

// A chat with ponytail's marker shows its own level, pressed, and no default.
let v = await shows({ ...BAND, level: "ultra", tests: { state: "stale", passed: 3, failed: 0, time: 1 } });
assert.deepEqual(v.clicks.filter((c) => c.props["aria-pressed"] === true).map((c) => c.label), ["ultra"]);
assert.ok(!v.shown.includes("(the default"), v.shown);
says(v.shown, "(all chats)");
says(v.shown, "Tests: stale, code changed after the last run");

// A chat not in the store yet: the level buttons, today's tokens, no tests.
v = await shows({ ...BAND, session: null, level: null, tests: null });
says(v.shown, "(the default, all chats)", "tokens in");
assert.ok(!v.shown.includes("Tests:"), v.shown);

// No session store, a broken one, ponytail not installed.
says((await shows({ ...BAND, found: false, session: null })).shown, "No session store yet");
says((await shows({ ...BAND, problem: "database is locked" })).shown, "Could not read the session store: database is locked");
assert.equal((await shows({ ...BAND, installed: false })).shown, "");

// Installed but turned off in the profile: one line that says how to turn it on, and no buttons that would do nothing.
v = await shows({ ...BAND, enabled: false });
says(v.shown, "Turned off in this profile, so its chats get no rules.", "hermes plugins enable ponytail");
assert.deepEqual(v.clicks, []);
// Calls left open to a definition the chat removed, beside its tests; today's tokens are of the chats active today.
says((await shows({ ...BAND, enabled: true, open: 2 })).shown, "2 callers open", "Chats active today:", "Tests: 12 passed");
says((await shows({ ...BAND, open: 1 })).shown, "1 caller open");
assert.ok(!(await shows({ ...BAND, open: 0 })).shown.includes("caller"));

// No Polytropos API (404) and no backend: the status bar says so, the band shows nothing. Another error shows.
assert.equal((await shows(new Error('404: {"detail":"Not Found"}'))).shown, "");
assert.equal((await shows(new Error("Hermes desktop bridge unavailable"))).shown, "");
v = await shows(new Error('500: {"detail":"The session store could not be read (OperationalError)"}'));
says(v.shown, "Could not read this chat's numbers: The session store could not be read (OperationalError)");
assert.deepEqual(v.clicks, []);

console.log("ponytail band ok");
"""


@pytest.mark.parametrize("variant", ["composer", "focused", "old"])
def test_the_band_above_the_chat_input(tmp_path, variant):
    source = PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", "./react.mjs"), ("@hermes/plugin-sdk", "./sdk.mjs")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    shutil.copyfile(STAND_INS / "react.mjs", tmp_path / "react.mjs")
    sdk = (STAND_INS / "sdk.mjs").read_text(encoding="utf-8")
    (tmp_path / "sdk.mjs").write_text(sdk + EXTRA[variant], encoding="utf-8")
    (tmp_path / "band.mjs").write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run([NODE, "band.mjs"], cwd=tmp_path, env={**os.environ, "PT_VARIANT": variant},
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "ponytail band ok" in done.stdout
