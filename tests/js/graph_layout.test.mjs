// Node tests for the graph component (plugins/polytropos/dashboard/src/20-graph.js), run by tests/test_graph_js.py.
// No browser: the file is loaded inside one function, as the build's IIFE scopes it, with a stub 00-head.js and stub
// DOM globals. It runs in this vm context, not a new one: in a new context every global lookup (Math, typed arrays)
// goes through an interceptor and a tick runs about ten times slower, which would make the time budget meaningless.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const SRC = fileURLToPath(new URL("../../plugins/polytropos/dashboard/src/20-graph.js", import.meta.url));
const HEAD = `"use strict";
const React = { createElement: function (type, props) { return { type: type, props: props || {}, children: [].slice.call(arguments, 2) }; } };
const h = React.createElement;
const useState = function (v) { return [typeof v === "function" ? v() : v, function () {}]; };
const useRef = function (v) { return { current: v === undefined ? null : v }; };
const useMemo = function (f) { return f(); };
const useCallback = function (f) { return f; };
const useEffect = function () {}, useLayoutEffect = function () {};
`;
const queue = new Map();
let frameId = 0, reduced = false;
const DOM = {
  requestAnimationFrame: function (f) { queue.set(++frameId, f); return frameId; },
  cancelAnimationFrame: function (id) { queue.delete(id); },
  getComputedStyle: function (el) {  // the theme: every token cream, the background dark teal
    return { get color() { return el.style.color === "var(--pg-bg)" ? "rgb(4, 28, 28)" : "color(srgb 1 0.9 0.8)"; }, fontFamily: "sans-serif" };
  },
  matchMedia: function () { return { matches: reduced }; },
  devicePixelRatio: 2,
};
const G = vm.runInThisContext("(function (" + Object.keys(DOM).join(", ") + ") {" + HEAD + readFileSync(SRC, "utf8") +
  "\nreturn { PolyGraphLayout, PolyGraph, polyGraphView, polyGraphLook, polyGraphColor, polyGraphMatch }; })", { filename: SRC })(...Object.values(DOM));
const L = G.PolyGraphLayout;

function rng(seed) {  // mulberry32: the same graphs on every run
  return function () {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** n nodes and m edges, half of them by preferential attachment, like a real knowledge graph's long tail. */
function random(n, m, seed) {
  const r = rng(seed), nodes = [], edges = [], ends = [];
  for (let i = 0; i < n; i++) nodes.push({ id: "n" + i, label: "Node " + i, kind: i % 9 ? "fact" : "person" });
  for (let i = 1; i < n && edges.length < m; i++) {
    const j = ends.length && r() < 0.6 ? ends[Math.floor(r() * ends.length)] : Math.floor(r() * i);
    edges.push({ source: "n" + i, target: "n" + j, kind: "mentions" });
    ends.push(i, j);
  }
  while (edges.length < m) {
    const a = Math.floor(r() * n), b = Math.floor(r() * n);
    if (a !== b) edges.push({ source: "n" + a, target: "n" + b, kind: "co_occurs", weight: 1 + Math.floor(r() * 3) });
  }
  return { nodes, edges };
}

/** k rings of `size` nodes with chords, chained by one link, plus `hubs` nodes linked to every ring node. */
function clusters(k, size, hubs, seed) {
  const r = rng(seed), nodes = [], edges = [];
  for (let c = 0; c < k; c++) {
    for (let i = 0; i < size; i++) {
      nodes.push({ id: c + ":" + i, group: c });
      edges.push({ source: c + ":" + i, target: c + ":" + ((i + 1) % size) });
      if (r() < 0.5) edges.push({ source: c + ":" + i, target: c + ":" + Math.floor(r() * size) });
    }
    if (c) edges.push({ source: (c - 1) + ":0", target: c + ":0" });
  }
  for (let x = 0; x < hubs; x++) {
    nodes.push({ id: "hub" + x });
    for (const d of nodes.slice(0, k * size)) edges.push({ source: "hub" + x, target: d.id });
  }
  return { nodes, edges };
}

function settle(t, max) {
  let ticks = 0;
  while (!t.done && ticks < (max || 2000)) { L.tick(t, 1); ticks++; }
  return ticks;
}

function finite(t) { for (let i = 0; i < t.n; i++) if (!Number.isFinite(t.x[i]) || !Number.isFinite(t.y[i])) return false; return true; }

/** Mean distance of the nodes `keep` accepts from their own centre: how far the layout spreads. */
function spread(t, keep) {
  let sx = 0, sy = 0, c = 0, d = 0;
  for (let i = 0; i < t.n; i++) if (keep(i)) { sx += t.x[i]; sy += t.y[i]; c++; }
  for (let i = 0; i < t.n; i++) if (keep(i)) d += Math.hypot(t.x[i] - sx / c, t.y[i] - sy / c);
  return d / c;
}

/** Mean distance between group centres over the mean distance of members to their own centre. */
function separation(t, groupOf, k) {
  const cx = new Array(k).fill(0), cy = new Array(k).fill(0), cnt = new Array(k).fill(0);
  let inner = 0, between = 0, pairs = 0;
  for (let i = 0; i < t.n; i++) { const g = groupOf(i); if (g >= 0) { cx[g] += t.x[i]; cy[g] += t.y[i]; cnt[g]++; } }
  for (let g = 0; g < k; g++) { cx[g] /= cnt[g]; cy[g] /= cnt[g]; }
  for (let i = 0; i < t.n; i++) { const g = groupOf(i); if (g >= 0) inner += Math.hypot(t.x[i] - cx[g], t.y[i] - cy[g]); }
  for (let a = 0; a < k; a++) for (let b = a + 1; b < k; b++) { between += Math.hypot(cx[a] - cx[b], cy[a] - cy[b]); pairs++; }
  return (between / pairs) / (inner / cnt.reduce((x, y) => x + y, 0));
}

const KINDS = {
  person: { style: "circle", label: "Person" }, fact: { style: "dot", label: "Fact" },
  mentions: { style: "line", label: "Names" }, co_occurs: { style: "faint", label: "Named together" },
};

test("the layout settles, with every position a number", () => {
  const g = random(300, 600, 1);
  g.nodes.push({ id: "alone" }, { id: "also alone", size: 50 });
  const t = L.create(g.nodes, g.edges.concat([{ source: "n1", target: "missing" }, { source: "n2", target: "n2" }]), {});
  assert.equal(t.m, 600, "links to unknown nodes and to themselves are dropped");
  const ticks = settle(t);
  assert.ok(t.done && ticks < 600, "settled after " + ticks + " ticks");
  assert.ok(finite(t), "no NaN or Infinity");
  assert.ok(L.energy(t) < 0.01, "energy " + L.energy(t));
  assert.equal(L.tick(t, 5), L.energy(t), "a settled layout does not tick");
});

test("nodes that start on one spot come apart without NaN", () => {
  const g = random(120, 200, 2);
  const flat = L.create(g.nodes, g.edges, {});
  flat.x.fill(0); flat.y.fill(0);
  const t = L.create(g.nodes, g.edges, {}, flat);  // a warm start from a layout with every node on (0, 0)
  L.reheat(t, 1);
  settle(t);
  assert.ok(t.done && finite(t));
  let closest = Infinity;
  for (let i = 0; i < t.n; i++) for (let j = i + 1; j < t.n; j++) closest = Math.min(closest, Math.hypot(t.x[i] - t.x[j], t.y[i] - t.y[j]));
  assert.ok(closest > 4, "closest pair " + closest.toFixed(2));
});

test("hubs do not pull everything in", () => {
  const isHub = (t) => (i) => t.ids[i].startsWith("hub") ? -1 : t.nodes[i].group;
  const g = clusters(6, 25, 2, 3);
  const kept = L.create(g.nodes, g.edges, {});  // two hubs with 150 links each, over the default 40
  const sprung = L.create(g.nodes, g.edges, { hubDegree: 1e9 });  // the same graph with the hubs as springs
  const none = L.create(clusters(6, 25, 0, 3).nodes, clusters(6, 25, 0, 3).edges, {});
  settle(kept); settle(sprung); settle(none);
  assert.deepEqual([kept.hub[150], kept.hub[151], kept.hub[0], sprung.hub[150]], [1, 1, 0, 0]);
  const ring = (t) => (i) => isHub(t)(i) >= 0;
  const sKept = spread(kept, ring(kept)), sSprung = spread(sprung, ring(sprung)), sNone = spread(none, () => true);
  assert.ok(sKept > 0.8 * sNone, "with hubs the rings spread " + sKept.toFixed(0) + ", without " + sNone.toFixed(0));
  assert.ok(sSprung < 0.6 * sKept, "as springs the hubs pull the rings in to " + sSprung.toFixed(0));
  assert.ok(separation(kept, isHub(kept), 6) > 1.3 * separation(sprung, isHub(sprung), 6), "the rings stay apart");
});

test("a node linked only to a hub stays near it", () => {
  const nodes = [{ id: "me" }], edges = [];
  for (let i = 0; i < 60; i++) { nodes.push({ id: "f" + i }); edges.push({ source: "f" + i, target: "me" }); }
  for (let i = 0; i < 20; i++) { nodes.push({ id: "c" + i }); edges.push({ source: "c" + i, target: "c" + ((i + 1) % 20) }, { source: "c" + i, target: "me" }); }
  const t = L.create(nodes, edges, {});
  settle(t);
  assert.equal(t.hub[0], 1);
  let far = 0;
  for (let i = 1; i <= 60; i++) far = Math.max(far, Math.hypot(t.x[i] - t.x[0], t.y[i] - t.y[0]));
  assert.ok(far < 200, "farthest satellite " + far.toFixed(0) + " away");
});

test("fit() shows every node whole inside the padding", () => {
  const t = L.create(random(400, 700, 4).nodes, random(400, 700, 4).edges, {});
  settle(t);
  for (const [w, hgt, pad] of [[800, 500, 24], [320, 640, 10], [1600, 300, 40]]) {
    const v = L.fit(t, w, hgt, pad);
    for (let i = 0; i < t.n; i++) {
      const sx = t.x[i] * v.k + v.x, sy = t.y[i] * v.k + v.y, r = t.r[i] * v.k, e = 1e-6;
      assert.ok(sx - r >= pad - e && sx + r <= w - pad + e && sy - r >= pad - e && sy + r <= hgt - pad + e, "node " + i + " in " + w + "x" + hgt);
    }
  }
  const one = L.create([{ id: "x" }], [], {}), v1 = L.fit(one, 800, 500, 24);
  assert.equal(v1.k, 2, "one node: zoomed in no more than 2x");
  assert.ok(Math.abs(one.x[0] * v1.k + v1.x - 400) < 1e-9 && Math.abs(one.y[0] * v1.k + v1.y - 250) < 1e-9, "one node: centred");
  const none = L.fit(L.create([], [], {}), 800, 500);
  assert.ok(none.k > 0 && Number.isFinite(none.x) && Number.isFinite(none.y));
});

test("1,500 nodes with 4,000 edges tick within one frame", () => {
  const g = random(1500, 4000, 5);
  let t0 = performance.now();
  const t = L.create(g.nodes, g.edges, {});
  const made = performance.now() - t0;
  L.tick(t, 10);  // let the JIT compile the hot loops first
  const runs = [];
  for (let b = 0; b < 3; b++) { t0 = performance.now(); L.tick(t, 10); runs.push((performance.now() - t0) / 10); }
  const per = runs.sort((a, b) => a - b)[1];
  const ticks = 40 + settle(t);
  console.log("1,500 nodes, 4,000 edges: create " + made.toFixed(1) + " ms, a tick " + per.toFixed(2) + " ms (median of 3x10), settled after " + ticks + " ticks");
  assert.ok(per < 16, "a tick took " + per.toFixed(2) + " ms");
  assert.ok(t.done && finite(t));
});

test("a warm start keeps places and pins, and places a newcomer by its neighbour", () => {
  const g = random(80, 120, 6);
  const a = L.create(g.nodes, g.edges, {});
  settle(a);
  a.pinned[3] = 1;
  const b = L.create(g.nodes.concat([{ id: "new" }]), g.edges.concat([{ source: "new", target: "n0" }]), {}, a);
  for (let i = 0; i < a.n; i++) assert.ok(b.x[i] === a.x[i] && b.y[i] === a.y[i]);
  assert.equal(b.pinned[3], 1);
  assert.ok(b.alpha <= 0.3, "a mostly known graph starts cool");
  const at = b.index.get("new");
  assert.ok(Math.hypot(b.x[at] - b.x[0], b.y[at] - b.y[0]) < 40, "the newcomer starts next to n0");
});

test("computed colours become rgba() for the canvas", () => {
  const C = G.polyGraphColor;
  assert.equal(C("rgb(1, 2, 3)"), "rgba(1,2,3,1)");
  assert.equal(C("rgba(10, 20, 30, 0.5)"), "rgba(10,20,30,0.5)");
  assert.equal(C("rgb(1 2 3 / 50%)"), "rgba(1,2,3,0.5)");
  assert.equal(C("color(srgb 1 0.5 0)"), "rgba(255,128,0,1)");
  assert.equal(C("color(srgb 0.2 0.4 0.6 / 0.25)"), "rgba(51,102,153,0.25)");
  assert.equal(C("oklch(0.7 0.1 200)"), null, "other forms go to the canvas as they are");
});

test("search ranks an exact label first, then a start, then a word, then anywhere", () => {
  const nodes = [{ id: "a", label: "Old Lisbon notes" }, { id: "b", label: "Lisbon" }, { id: "c", label: "Lisbon trip" }, { id: "d", label: "Paris", kind: "lisbonian" }];
  const t = L.create(nodes, [], {}), look = G.polyGraphLook(t, {}), into = new Uint8Array(4);
  assert.deepEqual(G.polyGraphMatch(t, look, " LISBON ", into), { count: 3, best: 1 });
  assert.deepEqual(Array.from(into), [1, 1, 1, 0]);
  assert.equal(G.polyGraphMatch(t, look, "trip", into).best, 2);
  assert.equal(G.polyGraphMatch(t, look, "notes", into).best, 0);
  assert.deepEqual(G.polyGraphMatch(t, look, "", into), { count: 0, best: -1 });
});

function fakeCanvas() {
  const calls = { fill: 0, stroke: 0, text: 0 }, on = {};
  const ctx = new Proxy({}, {
    get(target, key) {
      if (key in target) return target[key];
      if (key === "measureText") return (s) => ({ width: 7 * String(s).length });
      if (key === "fill" || key === "stroke") return () => { calls[key]++; };
      if (key === "fillText") return () => { calls.text++; };
      return () => {};
    },
    set(target, key, value) { target[key] = value; return true; },
  });
  return {
    width: 0, height: 0, style: {}, calls, on,
    getContext: () => ctx,
    getBoundingClientRect: () => ({ left: 0, top: 0 }),
    addEventListener: (type, fn) => { on[type] = fn; },
    removeEventListener: (type, fn) => { if (on[type] === fn) delete on[type]; },
    setPointerCapture: () => {},
    fire(type, x, y, extra) {
      on[type](Object.assign({ type, clientX: x, clientY: y, pointerId: 1, pointerType: "mouse", button: 0, preventDefault() {} }, extra));
    },
  };
}

function frames(max) {  // runs queued animation frames until none are left
  let n = 0;
  while (queue.size && n < max) {
    const [id, f] = queue.entries().next().value;
    queue.delete(id);
    f(performance.now() + 1000);  // a second on: the entrance is over
    n++;
  }
  return n;
}

function where(v, i) { const s = v.state, t = s.t; return [t.x[i] * s.view.k + s.view.x, t.y[i] * s.view.k + s.view.y]; }

test("the view settles, draws, and answers the pointer", () => {
  queue.clear();
  const g = random(60, 90, 7);
  const t = L.create(g.nodes, g.edges, {}), look = G.polyGraphLook(t, KINDS), canvas = fakeCanvas();
  const seen = { select: [], open: [], pins: [] };
  const v = G.polyGraphView(canvas, { style: { color: "" } }, {
    select: (n) => seen.select.push(n), open: (n) => seen.open.push(n), hover: () => {}, pins: (c) => seen.pins.push(c),
  });
  v.resize(800, 500); v.theme(); v.setLayout(t, look);
  assert.equal(canvas.width, 1600, "the canvas has devicePixelRatio pixels");
  assert.equal(v.state.colors[0], "rgba(255,230,204,1)");
  assert.equal(v.state.colors[2], "rgba(4,28,28,1)");
  frames(2000);
  assert.ok(t.done && queue.size === 0, "the frame loop stops once the layout rests");
  assert.ok(canvas.calls.fill > 0 && canvas.calls.stroke > 0 && canvas.calls.text > 0, "drew nodes, edges and labels");

  let [x, y] = where(v, 0);
  canvas.fire("pointerdown", x, y); canvas.fire("pointerup", x, y);
  assert.equal(seen.select.at(-1), g.nodes[0], "a click selects the node");
  canvas.fire("pointerdown", 2, 2); canvas.fire("pointerup", 2, 2);
  assert.equal(seen.select.at(-1), null, "a click on the background selects nothing");

  canvas.fire("pointerdown", x, y); canvas.fire("pointermove", x + 60, y + 30); canvas.fire("pointerup", x + 60, y + 30);
  assert.equal(t.pinned[0], 1, "a dragged node is pinned");
  assert.equal(seen.pins.at(-1), 1);
  frames(2000);
  [x, y] = where(v, 0);
  canvas.fire("dblclick", x, y);
  assert.equal(t.pinned[0], 0, "a double click frees it");
  canvas.fire("dblclick", x, y);
  assert.equal(seen.open.at(-1), g.nodes[0], "a double click on a free node opens it");
  frames(2000);  // freeing the node warmed the layout up again: let it rest, so the search below can be measured

  const k = v.state.view.k;
  canvas.fire("wheel", 400, 250, { deltaY: -120, deltaMode: 0 });
  assert.ok(v.state.view.k > k, "the wheel zooms in");
  const found = v.setSearch("node 42");
  assert.deepEqual(found, { count: 1, best: 42 });
  frames(2000);
  [x, y] = where(v, 42);
  assert.ok(Math.abs(x - 400) < 1 && Math.abs(y - 250) < 1, "search centres the best match");
  assert.equal(v.setSearch("node 42"), null, "the same query does nothing");

  v.setHidden(true);
  v.setSelected("n5");
  assert.equal(queue.size, 0, "no frames while the page is hidden");
  v.setHidden(false);
  assert.equal(queue.size, 1);
  v.destroy();
  assert.deepEqual(Object.keys(canvas.on), [], "listeners are removed");
  queue.clear();
});

test("with reduced motion the layout rests before anything is drawn, and then stays still", () => {
  queue.clear();
  reduced = true;
  const g = random(200, 300, 8);
  const t = L.create(g.nodes, g.edges, {}), canvas = fakeCanvas();
  const v = G.polyGraphView(canvas, { style: { color: "" } }, { select() {}, open() {}, hover() {}, pins() {} });
  reduced = false;
  v.resize(800, 500); v.setLayout(t, G.polyGraphLook(t, KINDS));
  let drawnEarly = false;
  while (queue.size) {
    const before = canvas.calls.fill;
    frames(1);
    if (!t.done && canvas.calls.fill > before) drawnEarly = true;
  }
  assert.ok(t.done, "laid out to rest");
  assert.ok(!drawnEarly, "nothing drawn before the rest");
  assert.ok(canvas.calls.fill > 0, "then drawn once");
  v.destroy();
});

function walk(node, visit) {
  if (Array.isArray(node)) { node.forEach((c) => walk(c, visit)); return; }
  if (!node || typeof node !== "object") return;
  visit(node);
  walk(node.children, visit);
}

test("PolyGraph renders a canvas, a toolbar, a legend and a listbox of every node", () => {
  const g = random(30, 40, 9);
  const found = { canvas: null, list: null, options: 0, buttons: [], legend: 0 };
  walk(G.PolyGraph({ nodes: g.nodes, edges: g.edges, kinds: KINDS, selected: "n3", search: "" }), (el) => {
    if (el.type === "canvas") found.canvas = el;
    if (el.props.role === "listbox") found.list = el;
    if (el.props.role === "option") found.options++;
    if (el.type === "button") found.buttons.push(el.props["aria-label"]);
    if (el.props.className === "poly-graph-legend") found.legend = el.children[0].length;
  });
  assert.equal(found.canvas.props.role, "img");
  assert.match(found.canvas.props["aria-label"], /30 items and 40 links/);
  assert.equal(found.list.props.tabIndex, 0);
  assert.equal(found.options, 30);
  assert.deepEqual(found.buttons, ["Zoom in", "Zoom out", "Fit to view", "Freeze layout"]);
  assert.equal(found.legend, 4, "persons, facts, and both kinds of link");
  const texts = [];
  walk(G.PolyGraph({ nodes: [], edges: [], emptyText: "No facts yet." }), (el) => { el.children.forEach((c) => { if (typeof c === "string") texts.push(c); }); });
  assert.deepEqual(texts, ["No facts yet."]);
  const said = [];
  walk(G.PolyGraph({ nodes: [{ id: "a", label: "Alpha", group: 3 }], edges: [] }), (el) => { if (el.props.role === "option") said.push(el.children[0]); });
  assert.deepEqual(said, ["Alpha, group 3, 0 neighbours"], "the list names the group the canvas shows by colour");
});
