// P2-memory-ui: the Desktop's memory graph pane in node, with the Desktop smoke's stand-ins for React and the SDK
// (tests/data/desktop). plugin.js registers the pane docked beside the chat; the pane asks for the graph only while it
// shows and the window does, and keeps its one style element only while a pane is mounted. Then the pane's parts on
// their own, from its src file and the shared model: which facts count as new, and what the list and the detail say.
// tests/test_p2_memory_ui_desktop.py runs it next to plugin.mjs, react.mjs, sdk.mjs and those two src files.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { createElement as h, effects } from "./react.mjs";
import { atom, host } from "./sdk.mjs";

const heard = [];  // the document events a mounted pane listens to
const head = { children: [], appendChild: (el) => { head.children.push(el); return el; } };
globalThis.document = {
  hidden: false,
  head,
  addEventListener: (type) => { heard.push(type); },
  removeEventListener: (type) => { heard.splice(heard.indexOf(type), 1); },
  createElement: (tag) => {
    const el = { tag, attrs: {}, textContent: "", setAttribute: (k, v) => { el.attrs[k] = v; },
                 remove: () => { head.children.splice(head.children.indexOf(el), 1); } };
    return el;
  },
};
const plugin = (await import("./plugin.mjs")).default;  // imported after the stand-in document exists

/** The text a tree of elements shows, rendering function and class components on the way (as smoke.mjs). */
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

function says(shown, ...parts) {
  for (const part of parts) assert.ok(shown.includes(part), JSON.stringify(part) + " is not in: " + shown);
}

const settle = () => new Promise((done) => setTimeout(done, 20));
const plain = (x) => JSON.parse(JSON.stringify(x));  // values made inside the vm below, comparable with ours

const fact = (n, words, more) => Object.assign({ id: "f:" + n, kind: "fact", fact: n, text: words, status: "current",
  trust_level: "normal", recalls: 2, first: "2026-11-20", rec: "2026-11-20", weak: [], merged: 0 }, more);
const GRAPH = {
  made: "2026-12-02T08:00:00Z",
  nodes: [fact(1, "Ana lives in Porto"), fact(2, "Ana works at the lab", { trust_level: "weak" }),
    { id: "e:1", kind: "entity", entity: 1, name: "Ana", type: "person", aliases: ["Ana P."], facts: 3, hub: false },
    fact(4, "Ana lived in Braga", { status: "ended" })],
  edges: [{ source: "f:1", target: "e:1", kind: "about" }, { source: "f:2", target: "e:1", kind: "about" }],
  limits: { facts: { shown: 3, total: 3 }, entities: { shown: 1, total: 1 } },
};
const MORE = Object.assign({}, GRAPH, { nodes: GRAPH.nodes.concat([fact(5, "Ana moved to Lisbon", { recalls: 1 })]) });

// --- plugin.js: the pane registers, docked beside the chat, folded until opened.
const ctx = { parts: [], disposers: [], asked: [] };
ctx.register = (part) => { ctx.parts.push(part); return () => {}; };
ctx.registerMany = (parts) => { ctx.parts.push(...parts); return () => {}; };
ctx.registerSettingsPage = () => () => {};
ctx.onDispose = (fn) => { ctx.disposers.push(fn); };
ctx.setInterval = () => () => {};
ctx.setTimeout = (fn, ms) => { const id = setTimeout(fn, ms); return () => clearTimeout(id); };
ctx.addEventListener = () => () => {};
ctx.rest = async (path, opts) => {
  ctx.asked.push(((opts && opts.method) || "GET") + " " + path);
  if (path.startsWith("/memory/graph")) return GRAPH;
  throw new Error('404: {"detail":"Not Found"}');
};
plugin.register(ctx);
const panes = ctx.parts.filter((p) => p.area === "panes");
assert.equal(panes.length, 1);
const pane = panes[0];
assert.equal(pane.id, "memory-graph");
assert.equal(pane.title, "Memory graph");
assert.deepEqual(pane.data, { placement: "main", dock: { pane: "workspace", pos: "right" }, defaultCollapsed: true,
                              width: "420px", hideOnly: true });
const graphAsks = () => ctx.asked.filter((line) => line.includes("/memory/"));

/** Render the pane and run its effects as React would after a render; unmount() runs their cleanups. */
function mount() {
  effects.length = 0;
  const shown = text(h(pane.render));
  const cleanups = effects.splice(0).map((effect) => effect());
  return { shown, unmount: () => cleanups.forEach((cleanup) => cleanup && cleanup()) };
}

// A pane that shows asks at once, then every 10 s, and holds one style element with the graph's CSS and its own. Other
// parts of the plugin may keep style elements and document listeners of their own: only the pane's count here.
const mine = () => head.children.filter((el) => el.attrs && el.attrs["data-polytropos"] === "memory-pane");
const listening = () => heard.filter((type) => type === "visibilitychange").length;
const before = listening();
let view = mount();
says(view.shown, "Loading the memory graph…");
assert.equal(mine().length, 1);
const style = mine()[0];
assert.equal(style.tag, "style");
says(style.textContent, ".poly-graph-canvas", ".poly-mem-pane-row", "prefers-reduced-motion");
assert.equal(listening(), before + 1);
await settle();
assert.deepEqual(graphAsks(), ["GET /memory/graph?limit=300"]);
const second = mount();  // a second pane shares the style element
assert.equal(mine().length, 1);
second.unmount();
assert.equal(mine().length, 1);
view.unmount();
assert.equal(mine().length, 0);
assert.equal(listening(), before);

// A pane that is folded or behind another tab asks nothing, and says why it shows no graph.
ctx.asked.length = 0;
let watched = null;
host.paneVisibility = (id) => { watched = id; return atom(false); };
view = mount();
assert.equal(watched, "polytropos:memory-graph");
says(view.shown, "The graph loads while this pane shows.");
await settle();
assert.deepEqual(graphAsks(), []);
view.unmount();
delete host.paneVisibility;

// Nor does a pane in a hidden window.
document.hidden = true;
view = mount();
says(view.shown, "The graph loads while this pane shows.");
await settle();
assert.deepEqual(graphAsks(), []);
view.unmount();
document.hidden = false;
ctx.disposers.forEach((fn) => fn());

// --- The pane's parts on their own: the src files in a vm, with our createElement as h.
const context = vm.createContext({ POLY: { panes: [] }, h });
vm.runInContext(readFileSync("./58-memory-ui-model.js", "utf8") + "\n" + readFileSync("./55-memory-pane.js", "utf8"),
                context);
const take = context.MemPaneTake;
const start = { scope: null, data: null, problem: null, at: 0, fresh: {}, newest: 0, arrived: [] };

// The first answer marks nothing: every fact in it was there before the pane looked.
let g = take(start, "default", GRAPH, null);
assert.equal(g.data, GRAPH);
assert.deepEqual(plain(g.fresh), {});
assert.equal(g.arrived.length, 0);
assert.equal(g.newest, 4);  // the ended fact counts: it was there too
// A fact stored since then is new, and announced once.
g = take(g, "default", MORE, null);
assert.deepEqual(plain(g.arrived.map((n) => n.id)), ["f:5"]);
assert.deepEqual(plain(g.fresh), { "f:5": true });
assert.equal(g.newest, 5);
const marks = g.fresh;
// A failed poll keeps the last graph and its marks beside the problem, and announces nothing again.
g = take(g, "default", null, "The memory store is busy. Try again in a moment.");
assert.equal(g.data, MORE);
assert.equal(g.problem, "The memory store is busy. Try again in a moment.");
assert.equal(g.fresh, marks);
assert.equal(g.arrived.length, 0);
// The same answer again: the same marks, so the graph's layout stays at rest; the problem goes.
g = take(g, "default", MORE, null);
assert.equal(g.arrived.length, 0);
assert.equal(g.fresh, marks);
assert.equal(g.problem, null);
// Another profile starts over: no graph of the old one, nothing new there yet.
const other = take(g, "work", null, "The Polytropos API is not loaded in profile work.");
assert.equal(other.data, null);
assert.deepEqual(plain(other.fresh), {});
g = take(g, "work", MORE, null);
assert.deepEqual(plain(g.fresh), {});
assert.equal(g.arrived.length, 0);

// The model marks the new fact; ended facts wait for their filter.
const marked = { "f:5": true };
const model = context.MemGraphModel(MORE, context.MemFilterStart(), null, (n) => !!marked[n.id]);
assert.deepEqual(plain(model.nodes.map((n) => [n.id, n.badge || ""])),
                 [["f:1", ""], ["f:2", "weak trust"], ["e:1", ""], ["f:5", "new"]]);

// The list names each item's kind in words, and says when a search finds nothing.
const pick = () => {};
says(text(context.MemPaneList({ model, typed: "", selected: "f:5", empty: "none", onPick: pick })),
     "Ana moved to Lisbon", "· Fact, new", "Ana works at the lab", "· Fact, weak trust", "· Person");
says(text(context.MemPaneList({ model, typed: " Berlin ", selected: null, empty: "none", onPick: pick })),
     "Nothing shown matches “Berlin”.");
says(text(context.MemPaneList({ model: { nodes: [] }, typed: "", selected: null, empty: "Holographic holds no facts yet.",
                                 onPick: pick })), "Holographic holds no facts yet.");
const node = (id) => model.nodes.find((n) => n.id === id);
says(text(context.MemPaneDetail({ node: node("f:2") })), "Ana works at the lab", "Fact, weak trust",
     "Current, weak trust, recalled 2 times", "Stored ", "Correct, confirm or forget it in the Memory view");
const newest = text(context.MemPaneDetail({ node: node("f:5") }));
says(newest, "Fact, new", "Current, normal trust, recalled 1 time");
assert.ok(!newest.includes("1 times"), newest);
says(text(context.MemPaneDetail({ node: node("e:1") })), "Person", "3 facts in the store", "Also called Ana P.");

// Merged copies show only with their filter and without a fact filter, faded beside the fact they became part of; a
// copy of a fact that is not loaded stays out. The totals count copies only while they are loaded.
const copies = [{ from: 9, into: 1, d: "2026-11-30", text: "Ana lives in Oporto", cut: false },
  { from: 8, into: 77, d: null, text: null, cut: false }];
const only = (m, kind) => m.nodes.filter((n) => n.kind === kind);
const kinds = context.MemFilterStart();
assert.equal(only(context.MemGraphModel(MORE, kinds, null, null, copies), "copy").length, 0);
kinds.kinds.copy = true;
const merged = context.MemGraphModel(MORE, kinds, null, null, copies);
assert.deepEqual(plain(only(merged, "copy").map((n) => [n.id, n.label, n.badge, n.dim])), [["m:9", "Ana lives in Oporto", "merged", true]]);
assert.deepEqual(plain(merged.edges.filter((e) => e.kind === "merged").map((e) => [e.source, e.target])), [["m:9", "f:1"]]);
assert.equal(merged.counts.copy, 1);
kinds.weak = true;
assert.equal(only(context.MemGraphModel(MORE, kinds, null, null, copies), "copy").length, 0);
assert.deepEqual(plain(context.MemTotals(MORE, copies).map((t) => [t.kind, t.total])), [["fact", 3], ["copy", 2], ["entity", 1]]);
assert.deepEqual(plain(context.MemTotals(MORE, null).map((t) => t.kind)), ["fact", "entity"]);

// MemUseSteady: an equal answer gives the object already held, so a poll leaves the layout at rest; while the next
// answer for the same key loads, the last one stays; another key starts with nothing.
const box = {};
context.useRef = (initial) => { if (!("current" in box)) box.current = initial; return box; };
const steady = context.MemUseSteady;
assert.equal(steady(GRAPH, "default"), GRAPH);
assert.equal(steady(plain(GRAPH), "default"), GRAPH);
assert.equal(steady(null, "default"), GRAPH);
assert.equal(steady(MORE, "default"), MORE);
assert.equal(steady(null, "work"), null);
assert.equal(steady(GRAPH, "work"), GRAPH);

console.log("memory pane smoke ok");
process.exit(0);  // the Desktop half's live poll keeps a 10 s timer pending
