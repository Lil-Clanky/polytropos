// The TUI widget [180] in node: what it reads from a profile's router files, and the card it draws with a stand-in for
// the TUI's sdk. tests/test_p2_desktop_ui.py runs it with the widget's path and an empty folder for the files.

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const [widgetPath, root] = process.argv.slice(2);
const widget = await import(pathToFileURL(widgetPath).href);
const home = join(root, "hermes"), state = join(root, "state"), folder = join(state, "polytropos");
const env = { HERMES_HOME: home, XDG_STATE_HOME: state };
const here = join(home, "tui-widgets", "polytropos.mjs");  // where install puts it
const pre = createHash("sha256").update(home, "utf8").digest("hex").slice(0, 12);  // as livefiles.prefix
const now = Date.now() / 1000;
const read = () => widget.read({ env, here, now });
const texts = (d) => widget.lines(d).map(([text]) => text);

assert.equal(widget.prefix(home), pre);
assert.equal(widget.stateDir(env), folder);
assert.deepEqual(widget.homes(env, here), [home]);
assert.deepEqual(widget.homes({}, here), [home]);  // without HERMES_HOME: the folder it was installed in

// nothing written yet: it says so
assert.deepEqual(widget.lines(read()), [["no route yet", "muted"], ["today: no requests yet", "muted"],
                                        ["lowest pool: not known yet", "muted"]]);

// the trace file's last line of this profile, today's tally and the pools a turn or the Desktop last saved
for (const sub of ["live", "tally", "glance"]) mkdirSync(join(folder, sub), { recursive: true });
const d = new Date(now * 1000);
const today = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
writeFileSync(join(folder, "tally", pre + ".json"), JSON.stringify({ v: 1, profile: home, streak: 1,
  days: { [today]: { requests: 7, local: 4, cloud: 2, failed: 1 }, "2020-01-01": { requests: 99, local: 99 } } }));
writeFileSync(join(folder, "router-traces.jsonl"), "{cut line\n" + [
  { time: now - 120, profile: home, slot: "freellmapi/auto", served_by: "groq/llama-3.3-70b", local: false },
  { time: now - 60, profile: "/someone/else", slot: "ollama/qwen3:8b", local: true },
].map((r) => JSON.stringify(r)).join("\n") + "\n");
writeFileSync(join(folder, "glance", pre + ".json"), JSON.stringify({ v: 1, time: now - 1000, pools: [
  { name: "Groq", platform: "groq", remaining_pct: 12.4, metric: "requests", runs_out_soon: true }] }));
assert.deepEqual(widget.lines(read()), [["last: llama-3.3-70b · cloud · 2 min ago", "label"],
                                        ["today: 4 local · 2 cloud · 1 failed", "text"],
                                        ["lowest pool: Groq 12% requests left (17 min ago)", "warn"]]);

// a live turn of this profile wins over the trace; another profile's and a stale one are not read
const live = (name, turn) => writeFileSync(join(folder, "live", name + ".json"), JSON.stringify(turn));
live(pre + "-done", { turn: "t1", profile: home, running: false, phase: "done", slot: "freellmapi/auto",
                      via: "cerebras/qwen-3-32b", local: false, started: now - 40, updated: now - 30 });
live("0123456789ab-other", { turn: "t2", profile: "/someone/else", running: true, phase: "trying", slot: "ollama/x",
                             updated: now - 1 });
live(pre + "-stale", { turn: "t3", profile: home, running: true, phase: "trying", slot: "ollama/x", updated: now - 4000 });
assert.equal(texts(read())[0], "last: qwen-3-32b · cloud · just now");
live(pre + "-run", { turn: "t4", profile: home, running: true, phase: "trying", slot: "ollama/qwen3:8b", local: true,
                     started: now - 3, updated: now - 2 });
assert.deepEqual(widget.lines(read())[0], ["● trying qwen3:8b", "warn"]);
live(pre + "-run", { turn: "t4", profile: home, running: true, phase: "classifying", slot: null, updated: now - 1 });
assert.equal(texts(read())[0], "● classifying");

// the card: the lines in the theme's colours and today's share as a gauge, which fits inside the dialog. An ambient
// card gets no keys, so its slash command closes it, not Esc
let app = null;
const h = (type, props, ...children) => ({ type, props: { ...props, children } });
const sdk = { React: { useState: (init) => [typeof init === "function" ? init() : init, () => {}], useEffect: () => {} },
              h, Box: "Box", Text: "Text", Dialog: "Dialog",
              gauge: (ratio, width) => "#".repeat(Math.round(ratio * width)).padEnd(width, "-"),  // width cells, as the TUI's
              defineWidgetApp: (a) => { app = a; } };
widget.default(sdk);
assert.equal(app.id, "polytropos-glance");  // its slash command: /polytropos stays Polytropos's own
assert.equal(app.mode, "ambient");
assert.deepEqual(app.reduce({ open: 1 }), { open: 1 });
process.env.HERMES_HOME = home;
process.env.XDG_STATE_HOME = state;
const t = { color: { ok: "green", error: "red", warn: "yellow", muted: "gray", label: "blue", text: "white" } };
const dialog = app.render({ cols: 80, rows: 24, state: {}, t });
assert.equal(dialog.type, "Dialog");
assert.equal(dialog.props.title, "Polytropos");
const card = dialog.props.children[0];
const drawn = card.type(card.props);
const [rows, gauge] = drawn.props.children;
assert.deepEqual(rows.map((r) => [r.props.children[0], r.props.color]), [["● classifying", "yellow"],
  ["today: 4 local · 2 cloud · 1 failed", "white"], ["lowest pool: Groq 12% requests left (17 min ago)", "yellow"]]);
assert.equal(gauge.props.children[0], "#".repeat(17) + "-".repeat(9) + " 67% local");
assert.equal(gauge.props.wrap, "truncate-end");
assert.ok(26 + " 100% local".length <= app.width - 6);  // the dialog's border and padding take 6 columns

console.log("tui widget ok");
