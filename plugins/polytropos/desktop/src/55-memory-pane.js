/* --- p2-memory-ui: the memory graph as a pane, docked beside the chat as a tab on the right edge until it is opened.
   The same GET /memory/graph, model (58-memory-ui-model.js) and graph (20-graph.js) as the web dashboard's Memory
   view: scripts/build_desktop.py shares both files. While the pane shows, it asks every 10 s, so a fact the agent
   stores appears within seconds, marked new. Its look is the pack's own graph (a shape per kind, a legend, no time
   rings), so it does not pass for Hermes's Star map. A Desktop plugin has no stylesheet: while a pane is mounted, one
   style element holds the graph's CSS (a copy of 20-graph.css that tests/test_p2_memory_ui_desktop.py keeps equal) and
   the pane's own. Correct, Confirm and Forget stay in the web dashboard. docs/dev/memory-ui.md. */

const MemPaneId = "memory-graph";
const MemPaneMs = 10000;
const MemPaneLimit = 300;
const MemPaneCanDraw = typeof HTMLCanvasElement === "function";

const MemGraphCss = String.raw`
/* The graph (20-graph.js). The canvas reads these --pg-* tokens with getComputedStyle, so every colour is a Hermes
   theme variable. The chains cover the dashboard (--color-*, with --midground-base and --background-base where its
   build drops --color-foreground and --color-background) and the Desktop app (--dt-*). */
.poly-graph {
  --pg-fg: var(--color-foreground, var(--color-card-foreground, var(--dt-foreground, var(--midground-base, currentColor))));
  --pg-muted: var(--color-muted-foreground, var(--dt-muted-foreground, color-mix(in srgb, var(--pg-fg) 65%, transparent)));
  --pg-bg: var(--color-card, var(--color-background, var(--dt-card, var(--background-base, Canvas))));
  --pg-sunk: var(--color-secondary, var(--dt-secondary, var(--pg-bg)));
  --pg-line: var(--color-border, var(--dt-border, color-mix(in srgb, var(--pg-fg) 18%, transparent)));
  --pg-edge: color-mix(in srgb, var(--pg-muted) 55%, transparent);
  --pg-ring: var(--color-ring, var(--dt-ring, var(--pg-fg)));
  --pg-primary: var(--color-primary, var(--dt-primary, var(--pg-fg)));
  --pg-success-hue: var(--color-success, var(--dt-success, #4ade80));
  --pg-warning-hue: var(--color-warning, var(--dt-warning, #ffbd38));
  --pg-danger-hue: var(--color-destructive, var(--dt-destructive, #fb2c36));
  --pg-success: var(--pg-success-hue);
  --pg-warning: var(--pg-warning-hue);
  --pg-danger: var(--pg-danger-hue);
  --pg-mix1: color-mix(in srgb, var(--pg-primary) 50%, var(--pg-success));
  --pg-mix2: color-mix(in srgb, var(--pg-success) 50%, var(--pg-warning));
  --pg-mix3: color-mix(in srgb, var(--pg-warning) 50%, var(--pg-danger));
  --pg-mix4: color-mix(in srgb, var(--pg-danger) 50%, var(--pg-primary));
  position: relative; display: flex; flex-direction: column; gap: 8px; min-width: 0; color: var(--pg-fg);
}
/* Hermes keeps success, warning and destructive the same on every theme, about 1.4:1 on a light canvas (Nous Blue,
   the Desktop's light mode). Mixed 40% toward a grey of the canvas's opposite lightness, they keep 3.6:1 there and
   4.6:1 on the dark themes. Not toward --pg-fg: on Nous Blue that is a saturated blue, which muddies them (2.3:1). */
@supports (color: oklch(from red calc(1 - l) 0 0)) {
  .poly-graph {
    --pg-ink: oklch(from var(--pg-bg) calc(1 - l) 0 0);
    --pg-success: color-mix(in srgb, var(--pg-success-hue) 60%, var(--pg-ink));
    --pg-warning: color-mix(in srgb, var(--pg-warning-hue) 60%, var(--pg-ink));
    --pg-danger: color-mix(in srgb, var(--pg-danger-hue) 60%, var(--pg-ink));
  }
}
.poly-graph-stage { position: relative; overflow: hidden; background: var(--pg-bg); border: 1px solid var(--pg-line); border-radius: var(--radius, 0.5rem); }
.poly-graph-focus .poly-graph-stage { outline: 2px solid var(--pg-ring); outline-offset: 2px; }
.poly-graph-canvas { display: block; width: 100%; height: 100%; touch-action: none; cursor: grab; }
.poly-graph-tools { position: absolute; top: 8px; right: 8px; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px; max-width: calc(100% - 16px); }
.poly-graph-btn {
  font: inherit; font-size: 0.8rem; line-height: 1; min-width: 28px; height: 28px; padding: 0 9px; cursor: pointer;
  color: var(--pg-fg); background: var(--pg-sunk); border: 1px solid var(--pg-line); border-radius: var(--radius, 0.5rem);
  transition: border-color 0.15s, background 0.15s;
}
.poly-graph-btn:hover:not([aria-disabled="true"]) { border-color: var(--pg-muted); }
.poly-graph-btn[aria-disabled="true"] { opacity: 0.55; cursor: default; }
.poly-graph-btn:focus-visible { outline: 2px solid var(--pg-ring); outline-offset: 2px; }
.poly-graph-btn[aria-pressed="true"] { border-color: var(--pg-fg); background: color-mix(in srgb, var(--pg-fg) 16%, var(--pg-sunk)); }
.poly-graph-foot { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 18px; color: var(--pg-muted); font-size: 0.8rem; }
.poly-graph-legend { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 4px 14px; }
.poly-graph-legend li { display: inline-flex; align-items: center; gap: 6px; }
.poly-graph-sw { width: 14px; height: 14px; flex: none; }
.poly-graph-status { margin: 0; color: var(--pg-fg); overflow-wrap: anywhere; }
.poly-graph-empty { align-items: center; justify-content: center; border: 1px dashed var(--pg-line); border-radius: var(--radius, 0.5rem); color: var(--pg-muted); font-size: 0.88rem; padding: 16px; text-align: center; }
.poly-graph-list, .poly-graph-hidden {
  position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0;
}
.poly-graph-c-fg { color: var(--pg-fg); }
.poly-graph-c-muted { color: var(--pg-muted); }
.poly-graph-c-line { color: var(--pg-line); }
.poly-graph-c-edge { color: var(--pg-edge); }
.poly-graph-c-primary { color: var(--pg-primary); }
.poly-graph-c-success { color: var(--pg-success); }
.poly-graph-c-warning { color: var(--pg-warning); }
.poly-graph-c-danger { color: var(--pg-danger); }
`;

const MemPaneCss = String.raw`
.poly-mem-pane {
  --pm-fg: var(--dt-foreground, var(--ui-text-primary, currentColor));
  --pm-muted: var(--dt-muted-foreground, var(--ui-text-tertiary, currentColor));
  --pm-line: var(--dt-border, var(--ui-stroke-secondary, currentColor));
  display: flex; flex-direction: column; gap: 10px; box-sizing: border-box; height: 100%; min-height: 0; overflow: auto;
  padding: 12px; color: var(--pm-fg); font-size: 0.8125rem;
}
.poly-mem-pane-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 10px; }
.poly-mem-pane-note { margin: 0; color: var(--pm-muted); font-size: 0.75rem; }
.poly-mem-pane-problem { margin: 0; overflow-wrap: anywhere; }
.poly-mem-pane-search {
  box-sizing: border-box; width: 100%; padding: 5px 8px; font: inherit; color: inherit; background: transparent;
  border: 1px solid var(--pm-line); border-radius: var(--radius, 6px);
}
.poly-mem-pane :focus-visible { outline: 2px solid var(--dt-ring, var(--pm-fg)); outline-offset: 1px; }
.poly-mem-pane-rows { list-style: none; margin: 0; padding: 0; }
.poly-mem-pane-row {
  display: block; width: 100%; padding: 5px 4px; font: inherit; color: inherit; text-align: left; overflow-wrap: anywhere;
  background: none; border: 0; border-bottom: 1px solid var(--pm-line); cursor: pointer;
}
.poly-mem-pane-row[aria-pressed="true"] { box-shadow: inset 3px 0 0 var(--pm-fg); }
.poly-mem-pane-kind { color: var(--pm-muted); }
.poly-mem-pane-detail { display: flex; flex-direction: column; gap: 4px; padding-top: 8px; border-top: 1px solid var(--pm-line); overflow-wrap: anywhere; }
.poly-mem-pane-detail h3 { margin: 0; font-size: 0.8125rem; font-weight: 600; }
.poly-mem-pane-detail p { margin: 0; }
.poly-mem-pane-sr { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; border: 0; }
@media (prefers-reduced-motion: reduce) {
  .poly-mem-pane *, .poly-graph * { transition: none !important; animation: none !important; }
}
`;

/** One style element for the graph and the pane, there while at least one pane is mounted. */
const MemPaneStyle = { users: 0, el: null };

function MemUseStyles() {
  useEffect(function () {
    if (typeof document === "undefined" || typeof document.createElement !== "function" || !document.head) return undefined;
    if (MemPaneStyle.users++ === 0) {
      const el = document.createElement("style");
      el.setAttribute("data-polytropos", "memory-pane");
      el.textContent = MemGraphCss + "\n" + MemPaneCss;  // text, never HTML
      document.head.appendChild(el);
      MemPaneStyle.el = el;
    }
    return function () {
      if (--MemPaneStyle.users === 0 && MemPaneStyle.el) { MemPaneStyle.el.remove(); MemPaneStyle.el = null; }
    };
  }, []);
}

/** Whether the pane is on screen: host.paneVisibility says so on a Desktop that has it (the active tab of an open
    zone); without it, a mounted pane counts as shown. */
function MemUsePaneVisible() {
  const atom = useMemo(function () {
    const host = SDK.host;
    return host && typeof host.paneVisibility === "function" ? host.paneVisibility(ID + ":" + MemPaneId) : null;
  }, []);
  const [on, setOn] = useState(function () { return atom ? !!atom.get() : true; });
  useEffect(function () {
    if (!atom) return undefined;
    setOn(!!atom.get());
    return atom.listen(function (value) { setOn(!!value); });
  }, [atom]);
  return on;
}

/** Whether the Desktop's window shows: a hidden window asks nothing. */
function MemUsePageShown() {
  const [on, setOn] = useState(function () { return !document.hidden; });
  useEffect(function () {
    function seen() { setOn(!document.hidden); }
    document.addEventListener("visibilitychange", seen);
    return function () { document.removeEventListener("visibilitychange", seen); };
  }, []);
  return on;
}

/** The profile and connection the Desktop shows (scopeKey()), followed as the person switches. */
function MemUseScope() {
  const [scope, setScope] = useState(scopeKey);
  useEffect(function () {
    function moved() { setScope(scopeKey()); }
    const offProfile = SDK.host.state.profile.listen(moved), offConnection = SDK.host.state.connectionId.listen(moved);
    moved();
    return function () { offProfile(); offConnection(); };
  }, []);
  return scope;
}

/** The pane's state after an answer for `scope`: the graph, or a problem beside the last good graph of the same scope,
    and the facts that are new since the pane's first answer there. Holographic numbers facts in order, so a fact with
    a bigger number than the newest seen so far is new. The marks last until the profile or connection changes. */
function MemPaneTake(g, scope, data, problem) {
  const same = g.scope === scope;
  if (!data) return Object.assign({}, same ? g : { data: null, fresh: {}, newest: 0 }, { scope: scope, problem: problem, at: Date.now(), arrived: [] });
  let fresh = same ? g.fresh : {};
  const arrived = [];
  if (same && g.data) {
    (data.nodes || []).forEach(function (n) { if (n.kind === "fact" && n.fact > g.newest && !fresh[n.id]) arrived.push(n); });
  }
  if (arrived.length) {
    fresh = Object.assign({}, fresh);
    arrived.forEach(function (n) { fresh[n.id] = true; });
  }
  return { scope: scope, data: data, problem: null, at: Date.now(), fresh: fresh,
    newest: Math.max(MemNewestFact(data), same ? g.newest : 0), arrived: arrived };
}

function MemPaneNum(n) { return Number(n || 0).toLocaleString(); }
function MemPanePlural(n, word) { return MemPaneNum(n) + " " + word + (n === 1 ? "" : "s"); }

function MemPane() {
  MemUseStyles();
  const visible = MemUsePaneVisible(), page = MemUsePageShown(), scope = MemUseScope();
  const [got, setGot] = useState({ scope: null, data: null, problem: null, at: 0, fresh: {}, newest: 0, arrived: [] });
  const [typed, setTyped] = useState("");
  const [picked, setPicked] = useState(null);
  const asking = visible && page;
  useEffect(function () {
    if (!asking) return undefined;
    let alive = true;
    function load() {
      const ctx = live, asked = scopeKey();
      if (!alive || !ctx) return;
      ctx.rest("/memory/graph?limit=" + MemPaneLimit).then(function (data) {
        if (alive && live === ctx && scopeKey() === asked) setGot(function (g) { return MemPaneTake(g, asked, data, null); });
      }, function (error) {
        if (alive && live === ctx && scopeKey() === asked) setGot(function (g) { return MemPaneTake(g, asked, null, problemOf(error).text); });
      });
    }
    const first = setTimeout(load, 0);  // a tick later: after a switch, Hermes points its requests at the new profile first
    const timer = setInterval(load, MemPaneMs);
    return function () { alive = false; clearTimeout(first); clearInterval(timer); };
  }, [asking, scope]);
  const mine = got.scope === scope ? got : null;
  const data = MemUseSteady(mine ? mine.data : null, scope);
  const fresh = mine ? mine.fresh : null;
  const filter = useMemo(MemFilterStart, []);
  const model = useMemo(function () {
    return MemGraphModel(data, filter, null, function (n) { return !!(fresh && fresh[n.id]); });
  }, [data, filter, fresh]);
  const index = useMemo(function () {
    const out = {};
    model.nodes.forEach(function (n) { out[n.id] = n; });
    return out;
  }, [model]);
  const sel = picked && index[picked] ? picked : null;
  const arrived = mine ? mine.arrived : [];
  const totals = MemTotals(data);
  const all = totals.reduce(function (a, t) { return a + t.total; }, 0);
  const empty = data && data.problem ? data.problem : "Holographic holds no facts yet. The agent stores them as you talk, and they show here within seconds.";
  return h("div", { className: "poly-mem-pane" },
    h("div", { className: "poly-mem-pane-head" },
      h("p", { className: "poly-mem-pane-note", role: "status" }, !mine ? (asking ? "Loading the memory graph…" : "The graph loads while this pane shows.")
        : !data ? "Could not load the memory graph."
        : MemPaneNum(model.nodes.length) + " of " + MemPaneNum(all) + " shown" + (Object.keys(fresh || {}).length ? ", " + MemPaneNum(Object.keys(fresh).length) + " new" : "")),
      mine && mine.at ? h("p", { className: "poly-mem-pane-note" }, "Checked at " + new Date(mine.at).toLocaleTimeString()) : null),
    mine && mine.problem ? h("p", { className: "poly-mem-pane-problem", role: "alert" }, mine.problem + (data ? " The graph shows the last answer." : "")) : null,
    data && data.problem && (data.nodes || []).length ? h("p", { className: "poly-mem-pane-problem", role: "alert" }, data.problem) : null,
    data ? h("input", { type: "search", className: "poly-mem-pane-search", value: typed, maxLength: 200, placeholder: "Search names and facts",
      "aria-label": "Search the memory graph", onChange: function (e) { setTyped(e.target.value); } }) : null,
    data ? (MemPaneCanDraw
      ? h(PolyGraph, { nodes: model.nodes, edges: model.edges, kinds: MemKinds, selected: sel, search: typed, height: 420,
          hubDegree: data.hub_degree || 40, label: "Memory graph", emptyText: empty,
          onSelect: function (n) { setPicked(n ? n.id : null); }, onOpen: function (n) { setPicked(n.id); } })
      : h(MemPaneList, { model: model, typed: typed, selected: sel, empty: empty, onPick: setPicked })) : null,
    sel ? h(MemPaneDetail, { node: index[sel] }) : null,
    h("p", { className: "poly-mem-pane-sr", "aria-live": "polite" }, arrived.length
      ? MemPanePlural(arrived.length, "new fact") + ": " + arrived.map(function (n) { return MemLabelOf(n); }).slice(0, 3).join("; ") : ""));
}

/** The graph as rows, for a Desktop that draws no canvas. */
function MemPaneList(props) {
  const q = props.typed.trim().toLowerCase();
  const rows = props.model.nodes.filter(function (n) { return !q || n.label.toLowerCase().indexOf(q) >= 0; });
  if (!rows.length) return h("p", { className: "poly-mem-pane-note" }, q ? "Nothing shown matches “" + props.typed.trim() + "”." : props.empty);
  return h("ul", { className: "poly-mem-pane-rows", "aria-label": "Memory graph, every item" }, rows.slice(0, 200).map(function (n) {
    return h("li", { key: n.id }, h("button", { type: "button", className: "poly-mem-pane-row", "aria-pressed": n.id === props.selected,
      onClick: function () { props.onPick(n.id); } }, n.label, h("span", { className: "poly-mem-pane-kind" }, " · " + MemKinds[n.kind].label + (n.badge ? ", " + n.badge : ""))));
  }));
}

/** The selected item, in short. */
function MemPaneDetail(props) {
  const n = props.node, r = n.raw || {};
  const day = function (d) {
    const t = typeof d === "string" ? Date.parse(d.slice(0, 10) + "T00:00:00Z") : NaN;
    return isFinite(t) ? new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : null;
  };
  const lines = [MemKinds[n.kind].label + (n.badge ? ", " + n.badge : "")];
  if (n.kind === "fact") {
    lines.push((r.status === "ended" ? "Ended" : "Current") + ", " + (r.trust_level || "unknown") + " trust" +
      (typeof r.recalls === "number" ? ", recalled " + MemPanePlural(r.recalls, "time") : ""));
    if (day(r.first)) lines.push("Stored " + day(r.first) + (r.rec && r.rec !== r.first && day(r.rec) ? ", this version " + day(r.rec) : ""));
    lines.push("Correct, confirm or forget it in the Memory view of the Polytropos tab in Hermes's web dashboard.");
  } else if (n.kind === "person" || n.kind === "name") {
    if (typeof r.facts === "number") lines.push(MemPanePlural(r.facts, "fact") + " in the store");
    if ((r.aliases || []).length) lines.push("Also called " + r.aliases.join(", "));
  } else if (n.kind === "note") {
    lines.push(r.path);
  }
  return h("div", { className: "poly-mem-pane-detail", role: "region", "aria-label": "Selected item" },
    h("h3", null, n.label), lines.map(function (line, i) { return h("p", { key: i }, line); }));
}

POLY.panes.push({ id: MemPaneId, title: "Memory graph",
  render: function () {
    return h(Guard, { fallback: h("p", { style: { padding: 12 } }, "The memory graph hit a problem. Choose Reload in its tab menu to load it again.") }, h(MemPane));
  },
  // hideOnly: this is the plugin's only pane, and Hermes turns a one-pane plugin off when its pane is closed. Show and hide (Cmd+K, the tab menu) replace Close.
  data: { placement: "main", dock: { pane: "workspace", pos: "right" }, defaultCollapsed: true, width: "420px", hideOnly: true } });
