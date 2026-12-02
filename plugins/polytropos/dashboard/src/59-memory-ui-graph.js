// --- p2-memory-ui: the memory graph card. PolyGraph (20-graph.js) draws what GET /memory/graph sent, under the
// filters; the list shows the same items as rows, for the keyboard, screen readers and a browser without a canvas. Typing
// lights matches in what is loaded; "Search all facts" asks the server once, for facts the graph did not load.

const MemCanDraw = typeof window.HTMLCanvasElement === "function";

function MemGraphCard(props) {
  const [filter, setFilter] = useState(MemFilterStart);
  const [mode, setMode] = useState(MemCanDraw ? "graph" : "list");
  const [typed, setTyped] = useState("");
  const [asked, setAsked] = useState("");  // the words sent to the server, "" for none
  const store = props.store, gone = props.gone;
  const found = usePoll(asked ? "/memory?store=" + encodeURIComponent(store) + "&q=" + encodeURIComponent(asked) : null, MemPollMs);
  const data = MemUseSteady(props.graph.data);
  const model = useMemo(function () {
    return MemGraphModel(data, filter, function (n) { return n.kind === "fact" && !!gone[store + "\n" + n.fact]; }, null);
  }, [data, filter, gone, store]);
  const index = useMemo(function () {
    const out = {};
    ((data && data.nodes) || []).forEach(function (n) { out[n.id] = n; });
    return out;
  }, [data]);
  const sel = props.selected ? props.selected.id : null;
  function setKind(kind, on) {
    setFilter(function (f) { const kinds = Object.assign({}, f.kinds); kinds[kind] = on; return Object.assign({}, f, { kinds: kinds }); });
  }
  function setFlag(name, on) { setFilter(function (f) { const n = Object.assign({}, f); n[name] = on; return n; }); }
  if (!data) {
    return h(Card, { title: "Memory graph", label: "Memory graph" }, props.graph.missing
      ? h(EmptyState, null, "The dashboard still runs an older Polytropos without the memory graph. Restart hermes dashboard to finish the update.")
      : props.graph.error ? h(ErrorState, { title: "Could not read the memory graph", error: props.graph.error, onRetry: props.graph.reload })
      : h(Skeleton, { lines: 6, label: "Loading the memory graph" }));
  }
  const totals = MemTotals(data);
  const all = totals.reduce(function (a, t) { return a + t.total; }, 0);
  const cut = totals.some(function (t) { return typeof t.sent === "number" && t.sent < t.total; });
  const empty = !(data.nodes || []).length ? (data.problem ? "Nothing to show while Holographic cannot answer." :
    "Holographic holds no facts yet. The agent stores them as you talk.") : "Nothing matches these filters.";
  const shownOf = function (kind) { return kind === "entity" ? (model.counts.person || 0) + (model.counts.name || 0) : model.counts[kind] || 0; };
  return h(Card, { title: "Memory graph", label: "Memory graph", className: "poly-mem-graph-card",
    extra: h(TabsList, { className: "poly-mem-modes" }, [["graph", "Graph"], ["list", "List"]].map(function (m) {
      const on = mode === m[0];
      return h(TabsTrigger, { key: m[0], value: m[0], active: on, "aria-current": on ? "true" : undefined,
        onClick: function () { setMode(m[0]); } }, m[1]);
    })) },
    data.problem ? h(Problem, { text: data.problem }) : null,
    h("div", { className: "poly-mem-tools" },
      (props.stores || []).length > 1 ? h("div", { className: "poly-mem-tool" },
        h("label", { htmlFor: "poly-mem-store", className: "poly-muted" }, "Store"),
        h(Select, { id: "poly-mem-store", label: "Store", value: store, options: props.stores, onChange: props.onStore })) : null,
      h("form", { className: "poly-mem-search", role: "search", onSubmit: function (e) { e.preventDefault(); setAsked(typed.trim()); } },
        h(Input, { id: "poly-mem-search", type: "search", value: typed, maxLength: 200, placeholder: "Search names, facts and notes",
          "aria-label": "Search the memory", onChange: function (e) { setTyped(e.target.value); } }),
        h(Button, { type: "submit", disabled: !typed.trim() }, "Search all facts"))),
    h("fieldset", { className: "poly-mem-filters" },
      h("legend", { className: "poly-sr" }, "Show"),
      MemKindNames.map(function (k) {
        return h(MemCheck, { key: k[0], id: "poly-mem-kind-" + k[0], label: k[1], checked: !!filter.kinds[k[0]], onChange: function (on) { setKind(k[0], on); } });
      }),
      h(MemCheck, { id: "poly-mem-ended", label: "Ended facts", checked: filter.ended, onChange: function (on) { setFlag("ended", on); } }),
      h(MemCheck, { id: "poly-mem-weak", label: "Only weak trust", checked: filter.weak, onChange: function (on) { setFlag("weak", on); } }),
      h(MemCheck, { id: "poly-mem-week", label: "Only this week", checked: filter.week, onChange: function (on) { setFlag("week", on); } })),
    h("div", { className: "poly-mem-count" },
      h("p", { role: "status" }, h("strong", null, num(model.nodes.length) + " of " + num(all) + " shown"),
        totals.length ? h("span", { className: "poly-muted" }, ": " + totals.map(function (t) { return t.label + " " + num(shownOf(t.kind)) + " of " + num(t.total); }).join(", ")) : null),
      cut && props.limit < 1000 ? h(Button, { variant: "ghost", onClick: function () { props.onLimit(1000); } }, "Load up to 1,000 of each") : null,
      cut && props.limit >= 1000 ? h("p", { className: "poly-muted poly-small" }, "The graph loads at most 1,000 of each kind. Search all facts finds the others.") : null),
    asked ? h(MemFound, { found: found, asked: asked, store: store, gone: gone, onShow: props.onSelect, onClear: function () { setAsked(""); } }) : null,
    h("div", { className: "poly-mem-body" },
      h("div", { className: "poly-mem-main" }, mode === "graph" && MemCanDraw
        ? h(PolyGraph, { nodes: model.nodes, edges: model.edges, kinds: MemKinds, selected: sel, search: typed, height: 560,
            hubDegree: data.hub_degree || 40, label: "Memory graph", emptyText: empty,
            onSelect: function (n) { props.onSelect(n ? n.id : null, false); }, onOpen: function (n) { props.onSelect(n.id, true); } })
        : h(MemList, { model: model, typed: typed, selected: sel, empty: empty, onSelect: props.onSelect, drawn: MemCanDraw })),
      h("div", { className: "poly-mem-side", role: "region", "aria-label": "Details" },
        h(MemDetails, { key: store + "\n" + (sel || ""), selected: props.selected, node: sel ? index[sel] || null : null, data: data, index: index,
          store: store, onSelect: props.onSelect, onChanged: props.onChanged, onForgot: props.onForgot }))));
}

/** A checkbox with its words beside it. */
function MemCheck(props) {
  return h("span", { className: "poly-mem-check" },
    h(Checkbox, { id: props.id, checked: props.checked, label: props.label, onChange: props.onChange }),
    h("label", { htmlFor: props.id }, props.label));
}

/** What the server found for a search that was sent: the newest 50 of the matching facts. */
function MemFound(props) {
  const f = props.found, d = f.data;
  const facts = d ? (d.facts || []).filter(function (x) { return !props.gone[props.store + "\n" + x.id]; }) : [];
  return h("div", { className: "poly-mem-results", role: "region", "aria-label": "Search results" },
    h("div", { className: "poly-section-head" },
      h("h4", { className: "poly-section-title" }, d ? plural(d.matched, "fact") + " match “" + props.asked + "”" : "Searching for “" + props.asked + "”"),
      h(Button, { variant: "ghost", onClick: props.onClear }, "Clear the search")),
    !d ? (f.error ? h(Problem, { text: f.error }) : h(Skeleton, { lines: 2, label: "Searching" })) : null,
    d && d.searched < d.total ? h("p", { className: "poly-muted poly-small" }, "The search looks in the newest " + num(d.searched) + " of " + num(d.total) + " facts.") : null,
    d && facts.length > 50 ? h("p", { className: "poly-muted poly-small" }, "The 50 newest are listed.") : null,
    d && !facts.length ? h(EmptyState, null, "No fact holds all of these words, in its text or its names.") : null,
    facts.length ? h("ul", { className: "poly-mem-found" }, facts.slice(0, 50).map(function (x) {
      return h("li", { key: x.id }, h(MemFactLink, { fact: x, onShow: props.onShow }),
        h("span", { className: "poly-muted" }, " · " + [x.status === "ended" ? "ended" : null, x.trust_level ? x.trust_level + " trust" : null,
          x.rec ? MemDay(x.rec) : null].filter(Boolean).join(" · ")));
    })) : null);
}

/** The graph as rows, one section per kind, filtered by what is typed: the graph's accessible twin. */
function MemList(props) {
  const [more, setMore] = useState({});
  const q = props.typed.trim().toLowerCase();
  const groups = MemKindNames.map(function (k) {
    return { kind: k[0], label: k[1], rows: props.model.nodes.filter(function (n) { return n.kind === k[0] && (!q || n.label.toLowerCase().indexOf(q) >= 0); }) };
  }).filter(function (g) { return g.rows.length; });
  const note = props.drawn ? null : h("p", { className: "poly-muted poly-small" }, "This browser draws no graph here, so the list shows every item.");
  if (!groups.length) {
    return h("div", null, note, h(EmptyState, null, q ? "Nothing loaded matches “" + props.typed.trim() + "”. Search all facts asks the server." : props.empty));
  }
  return h("div", { className: "poly-mem-list" }, note, groups.map(function (g) {
    const cap = more[g.kind] ? g.rows.length : 100;
    return h(Section, { key: g.kind, title: g.label + " (" + num(g.rows.length) + ")" },
      h("ul", { className: "poly-mem-rows" }, g.rows.slice(0, cap).map(function (n) {
        const on = n.id === props.selected;
        return h("li", { key: n.id }, h("button", { type: "button", className: "poly-mem-row" + (on ? " poly-mem-row-on" : ""), "aria-pressed": on,
          onClick: function () { props.onSelect(n.id, true); } },
          h("span", { className: "poly-mem-row-text" }, n.label), MemRowMeta(n)));
      })),
      g.rows.length > cap ? h(Button, { variant: "ghost", onClick: function () { const m = Object.assign({}, more); m[g.kind] = true; setMore(m); } },
        "Show all " + num(g.rows.length)) : null);
  }));
}

/** The words a row adds to its label: its badge, and a fact's trust. */
function MemRowMeta(n) {
  const r = n.raw || {}, words = [];
  if (n.badge) words.push(n.badge);
  if (n.kind === "fact" && r.trust_level && r.trust_level !== "weak") words.push(r.trust_level + " trust");
  if ((n.kind === "person" || n.kind === "name") && typeof r.facts === "number") words.push(plural(r.facts, "fact"));
  if (n.kind === "note" && typeof r.backlinks === "number" && r.backlinks) words.push(plural(r.backlinks, "backlink"));
  return words.length ? h("span", { className: "poly-mem-row-meta" }, words.join(" · ")) : null;
}
