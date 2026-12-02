// --- the routing log: the router's requests, newest first, polled every 5 s; a row opens its route map

const LOG_CAP = 300;  // rows kept while polling; Show older requests adds more on purpose
const LOG_FILTERS = [["all", "All"], ["local", "Local"], ["cloud", "Cloud"], ["fallbacks", "Fell back"], ["errors", "Errors"]];

function keyOf(r) { return r.time + ":" + (r.turn || "") + ":" + (r.slot || r.error || "") + ":" + (r.duration_ms || 0); }

/** What happened to recalled memory, in words: kept from a cloud model, or left out of a local one to fit. */
function memoryMark(mode) {
  if (mode === "stripped") return h("span", { className: "poly-memory-mark" }, h(Icon, { name: "brain" }), " recalled memory kept local");
  if (mode === "dropped") return h("span", { className: "poly-memory-mark poly-memory-dropped" }, h(Icon, { name: "brain" }), " recalled memory left out to fit");
  return null;
}

function RoutingLog(props) {
  const traces = ((props.status || {}).router || {}).traces;
  const [kind, setKind] = useState("all");
  const [rows, setRows] = useState([]);
  const [loaded, setLoaded] = useState(false);  // the first answer for this filter came
  const [more, setMore] = useState(false);
  const [open, setOpen] = useState(props.focus ? keyOf(props.focus) : null);
  const [error, setError] = useState(null);
  const kept = useRef([]);  // the rows shown, for the poll that merges into them
  const seen = useRef(new Set());
  const fresh = useRef(new Set());
  const cap = useRef(LOG_CAP);
  const shown = useRef(kind);  // a reply for a filter left meanwhile is dropped
  shown.current = kind;
  function keep(next) {
    kept.current = next;
    seen.current = new Set(next.map(keyOf));
    setRows(next);
  }
  const load = useCallback(function () {
    return api("/traces?limit=50&kind=" + kind).then(function (d) {
      if (shown.current !== kind) return;
      const old = kept.current, top = new Set(d.rows.map(keyOf));
      // by key, never by time: times can be out of order, equal, or step back
      const below = old.filter(function (r) { return !top.has(keyOf(r)); });
      // no row in common: more came in than one poll returns, as while the tab was hidden, so start again at the top
      const all = below.length < old.length ? d.rows.concat(below) : d.rows;
      fresh.current = new Set(d.rows.map(keyOf).filter(function (k) { return seen.current.size && !seen.current.has(k); }));
      keep(all.slice(0, cap.current));
      setError(null);
      setLoaded(true);
      setMore(function (m) { return m || d.more || all.length > cap.current; });
    }, function (e) { if (shown.current === kind) setError(problem(e)); });
  }, [kind]);
  useEffect(function () {
    keep([]);
    cap.current = LOG_CAP;
    setLoaded(false);
    setMore(false);
    setError(null);
  }, [kind]);
  useEffect(function () {
    let alive = true, t;
    function tick() { if (!alive) return; if (!document.hidden) load(); t = setTimeout(tick, 5000); }
    tick();
    return function () { alive = false; clearTimeout(t); };
  }, [load]);
  function older() {
    if (!kept.current.length) return;
    const asked = kind;
    api("/traces?limit=50&kind=" + kind + "&skip=" + kept.current.length).then(function (d) {  // by place in the log
      if (shown.current !== asked) return;
      const have = new Set(kept.current.map(keyOf));  // rows written since the last poll shift the page down
      const next = kept.current.concat(d.rows.filter(function (r) { return !have.has(keyOf(r)); }));
      cap.current = Math.max(cap.current, next.length);
      keep(next);
      setMore(d.more);
    }, function (e) { setError(problem(e)); });
  }
  const legacy = rows.some(function (r) { return r.profile == null; });
  return h(Card, { title: "Routing log", className: "poly-log-card",
    extra: h("div", { className: "poly-chips", role: "group", "aria-label": "Filter the log" }, LOG_FILTERS.map(function (k) {
      return h("button", { key: k[0], type: "button", "aria-pressed": kind === k[0], className: "poly-chip" + (kind === k[0] ? " poly-chip-on" : ""), onClick: function () { setKind(k[0]); } }, k[1]);
    })) },
    h(ErrorState, { error: error, title: "Could not read the log", onRetry: load }),
    traces === false ? h(EmptyState, { action: h(ViewLink, { view: "settings" }, "Turn it on under Settings, Router") },
      "The routing log is off (save_traces: false), so new requests are not written down.") : null,
    rows.length ? h(Table, { caption: "Requests, newest first. Press Enter on a row to see its route.", columns: ["Time", "Where", "Route", "Answered by", "Tried", "Tokens in / out", "Took"] },
      rows.map(function (r) {
        const k = keyOf(r), isOpen = open === k;
        const skipped = (r.skipped || []).length, failed = (r.failed || []).length;
        return h(React.Fragment, { key: k },  // keyed, so a new row on top leaves the others and an open map in place
          h("tr", { className: "poly-row" + (fresh.current.has(k) ? " poly-row-new" : "") + (isOpen ? " poly-row-open" : "") + (r.error ? " poly-row-error" : ""),
            tabIndex: 0, "aria-expanded": isOpen, onClick: function () { setOpen(isOpen ? null : k); },
            onKeyDown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(isOpen ? null : k); } } },
            h("td", { className: "poly-mono" }, clock(r.time)),
            h("td", null, r.slot ? h(Where, { local: r.local }) : h(Badge, { tone: "bad" }, "error"),
              r.profile == null ? h(Badge, { tone: "plain" }, "?", h("span", { className: "poly-sr" }, " from a router before 0.4.0, without a profile")) : null),
            h("td", null, h("strong", null, r.tier), h("span", { className: "poly-muted" }, " · " + routeReason(r))),
            h("td", { className: "poly-answer" }, h("span", { className: "poly-answer-name" }, r.slot ? (r.served_by || modelOf(r.slot)) : (r.error || "")), memoryMark(r.memory)),
            h("td", null, skipped || failed ? h("span", { className: "poly-tried" },
              skipped ? h("span", { className: "poly-tried-skip" }, h("i", { "aria-hidden": "true" }), skipped + " passed over") : null,
              failed ? h("span", { className: "poly-tried-fail" }, h("i", { "aria-hidden": "true" }), failed + " failed") : null)
              : h("span", { className: "poly-muted" }, "none")),
            h("td", { className: "poly-mono" }, r.usage ? tokens(r.usage.in) + " / " + tokens(r.usage.out) : "≈" + tokens(r.tokens_est)),
            h("td", { className: "poly-mono" }, seconds(r.duration_ms))),
          isOpen ? h("tr", { className: "poly-row-map" }, h("td", { colSpan: 7 }, h(RouteMap, { row: r }))) : null);
      }))
      : !loaded && !error ? h(Skeleton, { lines: 6, label: "Loading the log" })
      : loaded && traces !== false ? h(EmptyState, null, kind === "all" ? "No requests yet. They show here as soon as a turn runs." : "No requests in this filter yet.")
      : null,
    legacy ? h("p", { className: "poly-muted poly-small" }, "? marks a line from a router before 0.4.0, which did not name its profile.") : null,
    more ? h("div", { className: "poly-more" }, h(Button, { onClick: older }, "Show older requests")) : null);
}

POLY.views.push({ id: "log", label: "Routing log", order: 20, Component: RoutingLog });
POLY.help.push(
  { view: "log", term: "Where", text: "Local: a model on this machine answered. Cloud: a model of a cloud provider, through FreeLLMAPI or a key of your own." },
  { view: "log", term: "Tried", text: "Models the router passed over or that failed before one answered. Open a row to see each with its reason." },
  { view: "log", term: "Tokens in / out", text: "What the model reported; ≈ marks the router's own estimate when it reported nothing." });
