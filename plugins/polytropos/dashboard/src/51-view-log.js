// --- the routing log: the router's turns, newest first. A turn that runs is on top and fills in live (GET /live); the
// others come from the trace lines, one per request, polled every 5 s and put together per turn of Hermes. A row
// opens the turn's route map and names its chat. The filters other than All list single requests, and a search
// narrows the rows loaded.

const LOG_CAP = 300;  // trace lines kept while polling; Show older requests adds more on purpose
const LOG_FILTERS = [["all", "All"], ["local", "Local"], ["cloud", "Cloud"], ["fallbacks", "Fell back"], ["errors", "Errors"]];
const LiveLogKeep = 60;  // s: a finished turn of /live stays a row until its trace lines are in

function keyOf(r) { return r.time + ":" + (r.turn || "") + ":" + (r.slot || r.error || "") + ":" + (r.duration_ms || 0); }

/** What happened to recalled memory, in words: kept from a cloud model, or left out of a local one to fit. */
function memoryMark(mode) {
  if (mode === "stripped") return h("span", { className: "poly-memory-mark" }, h(Icon, { name: "brain" }), " recalled memory kept local");
  if (mode === "dropped") return h("span", { className: "poly-memory-mark poly-memory-dropped" }, h(Icon, { name: "brain" }), " recalled memory left out to fit");
  return null;
}

/** The trace lines (newest first, as the server sends them) as turns, newest first, each with its lines oldest first.
    `apart`: a row per line, for a filter, which returns only the lines of a turn that match it. */
function LiveLogTurns(lines, apart) {
  const turns = new Map();
  lines.forEach(function (r) {
    const k = apart ? "line:" + keyOf(r) : LiveTurnKey(r);
    if (!turns.has(k)) turns.set(k, []);
    turns.get(k).unshift(r);
  });
  return Array.from(turns, function (e) { return { key: e[0], lines: e[1], model: LiveModelOfLines(e[1]) }; });
}

/** Whether `lines` hold the line of a finished turn the router named itself (r… for a request of no known turn, m…
    for a Hermes that names none). Its lines carry no turn id: the line is the one of its chat written at its end. */
function LiveLogLineIn(t, lines) {
  const end = Number(t.updated) || 0, session = t.session || null;
  return lines.some(function (r) { return !r.turn && (r.session || null) === session && Math.abs((Number(r.time) || 0) - end) <= 2; });
}

/** What a search looks in, lower case: the chat (its title, session id and platform), the route, and every model and
    reason in the turn's requests, the error that ended one included. */
function LiveLogText(m, title) {
  const parts = [title, m.session, m.platform, m.decision.tier];
  m.requests.forEach(function (req) {
    req.stops.concat(req.end ? [req.end] : []).forEach(function (s) { parts.push(s.slot, s.why, s.why && LiveFailText(s.why)); });
  });
  return parts.filter(function (p) { return typeof p === "string" && p; }).join("\n").toLowerCase();
}

/** A row's cells, from the turn's route model and its trace lines (none for a turn of /live). */
function LiveLogSummary(m, lines) {
  let skipped = 0, failed = 0, local = false, cloud = false, memory = null;
  m.requests.forEach(function (req) {
    req.stops.forEach(function (s) {
      if (s.kind === "skip") skipped++;
      else if (s.kind === "fail") failed++;
      if (s.lit) { if (s.local === true) local = true; else cloud = true; }
      if (s.detail && s.detail.memory) memory = s.detail.memory;
    });
  });
  const last = m.requests[m.requests.length - 1], end = last && last.end, answer = LiveAnswerOf(m);
  const error = !m.running && end && end.kind === "failed" ? LiveFailText(end.why || "every model failed") : null;
  let used;
  if (!lines) used = m.usage && typeof m.usage.in === "number" ? tokens(m.usage.in) + " / " + tokens(m.usage.out) : m.running ? "none yet" : "unknown";
  else {
    let tin = 0, tout = 0, est = 0, known = 0, guessed = 0;
    lines.forEach(function (r) {
      if (r.usage && typeof r.usage.in === "number") { tin += r.usage.in; tout += r.usage.out || 0; known++; }
      else if (typeof r.tokens_est === "number") { est += r.tokens_est; guessed++; }
    });
    used = !guessed ? (known ? tokens(tin) + " / " + tokens(tout) : "unknown") : !known ? "≈" + tokens(est) : "≈" + tokens(tin + est) + " / " + tokens(tout);
  }
  return {
    time: lines ? lines[lines.length - 1].time : m.started, skipped: skipped, failed: failed, local: local, cloud: cloud, memory: memory,
    error: error, used: used, legacy: !!lines && lines.some(function (r) { return r.profile == null; }),
    answer: m.running ? LivePhaseWords(m) : error || (answer ? LiveAnswerName(answer) : LivePhaseWords(m)),
    took: m.running && m.started != null ? Math.max(0, (LiveNowS() - m.started) * 1000) : m.duration_ms,
  };
}

function LiveLogRow(props) {
  const m = props.row.model, sum = LiveLogSummary(m, props.row.lines), isOpen = props.open, dec = m.decision;
  return h(React.Fragment, null,
    h("tr", { className: "poly-row" + (props.fresh ? " poly-row-new" : "") + (isOpen ? " poly-row-open" : "") + (sum.error ? " poly-row-error" : "") + (m.running ? " poly-live-row-running" : ""),
      tabIndex: 0, "aria-expanded": isOpen, onClick: props.onToggle,
      onKeyDown: function (e) {
        if (e.target && e.currentTarget && e.target !== e.currentTarget) return;  // a key on the chat link inside
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); props.onToggle(); }
      } },
      h("td", { className: "poly-mono", title: LiveMoment(sum.time) }, LiveClock(sum.time)),
      h("td", { className: "poly-live-chat-cell" }, h(LiveChatOf, { session: m.session, platform: m.platform, title: props.title })),
      h("td", null,
        m.running ? h("span", { className: "poly-live-running" }, h(LiveBeat), "running")
          : sum.error ? h(Badge, { tone: "bad" }, "error")
          : sum.local || sum.cloud ? [sum.local ? h(Where, { key: "local", local: true }) : null, sum.cloud ? h(Where, { key: "cloud", local: false }) : null]
          : h("span", { className: "poly-muted" }, "none"),
        sum.legacy ? h(Badge, { tone: "plain" }, "?", h("span", { className: "poly-sr" }, " from a router before 0.4.0, without a profile")) : null),
      h("td", null, dec.tier ? [h("strong", { key: "t" }, dec.tier), h("span", { key: "r", className: "poly-muted" }, " · " + LiveReasonText(dec))]
        : h("span", { className: "poly-muted" }, m.running ? "choosing" : "unknown")),
      h("td", { className: "poly-answer" }, h("span", { className: "poly-answer-name", title: sum.answer }, sum.answer), memoryMark(sum.memory)),
      h("td", null, sum.skipped || sum.failed ? h("span", { className: "poly-tried" },
        sum.skipped ? h("span", { className: "poly-tried-skip" }, h("i", { "aria-hidden": "true" }), sum.skipped + " passed over") : null,
        sum.failed ? h("span", { className: "poly-tried-fail" }, h("i", { "aria-hidden": "true" }), sum.failed + " failed") : null)
        : h("span", { className: "poly-muted" }, "none")),
      h("td", { className: "poly-mono" }, sum.used),
      h("td", { className: "poly-mono" }, seconds(sum.took),
        m.requests.length > 1 ? h("span", { className: "poly-live-requests" }, plural(m.requests.length, "request")) : null)),
    isOpen ? h("tr", { className: "poly-row-map" }, h("td", { colSpan: 8 }, h(RouteMap, { model: m, now: props.now }))) : null);
}

function RoutingLog(props) {
  const traces = ((props.status || {}).router || {}).traces;
  const [kind, setKind] = useState("all");
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState([]);  // trace lines, newest first
  const [loaded, setLoaded] = useState(false);  // the first answer for this filter came
  const [more, setMore] = useState(false);
  const [open, setOpen] = useState(props.focus ? LiveTurnKey(props.focus) : null);
  const [error, setError] = useState(null);
  const kept = useRef([]);  // the lines shown, for the poll that merges into them
  const cap = useRef(LOG_CAP);
  const shown = useRef(kind);  // a reply for a filter left meanwhile is dropped
  const look = useRef({ keys: null, fresh: new Set() });
  shown.current = kind;
  const feed = LiveUseFeed();
  function keep(next) {
    kept.current = next;
    setRows(next);
  }
  const load = useCallback(function () {
    return api("/traces?limit=50&kind=" + kind).then(function (d) {
      if (shown.current !== kind) return;
      const old = kept.current, top = new Set(d.rows.map(keyOf));
      // by key, never by time: times can be out of order, equal, or step back
      const below = old.filter(function (r) { return !top.has(keyOf(r)); });
      // no line in common: more came in than one poll returns, as while the tab was hidden, so start again at the top
      const all = below.length < old.length ? d.rows.concat(below) : d.rows;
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
  // a turn that stops running: its last trace line is written now, so read it now rather than in up to 5 s
  const running = LiveRunningTurns(feed).map(LiveTurnKey).sort().join(" ");
  const ran = useRef(running);
  useEffect(function () {
    const was = ran.current ? ran.current.split(" ") : [];
    ran.current = running;
    if (was.some(function (k) { return running.split(" ").indexOf(k) < 0; })) load();
  }, [running]);
  function older() {
    if (!kept.current.length) return;
    const asked = kind;
    api("/traces?limit=50&kind=" + kind + "&skip=" + kept.current.length).then(function (d) {  // by place in the log
      if (shown.current !== asked) return;
      const have = new Set(kept.current.map(keyOf));  // lines written since the last poll shift the page down
      const next = kept.current.concat(d.rows.filter(function (r) { return !have.has(keyOf(r)); }));
      cap.current = Math.max(cap.current, next.length);
      keep(next);
      setMore(d.more);
    }, function (e) { setError(problem(e)); });
  }
  const turns = kind === "all";  // else a row is a request: a filter matches requests, not whole turns
  const groups = useMemo(function () { return LiveLogTurns(rows, !turns); }, [rows, turns]);
  const have = new Set(groups.map(function (g) { return g.key; }));
  const nowS = LiveNowS();
  const live = !turns ? [] : ((feed.data && feed.data.turns) || []).filter(function (t) {
    return LiveIsRunning(t) || (loaded && !have.has(LiveTurnKey(t)) && !LiveLogLineIn(t, rows) && nowS - (Number(t.updated) || 0) < LiveLogKeep);
  }).map(function (t) { return { key: LiveTurnKey(t), lines: null, model: LiveModelOfTurn(t) }; });
  const liveKeys = new Set(live.map(function (r) { return r.key; }));
  const list = live.concat(groups.filter(function (g) { return !liveKeys.has(g.key); }));
  const keys = list.map(function (r) { return r.key; }).join(" ");
  if (look.current.keys !== keys) {  // turns new on top since the last change flash once; older ones paged in do not
    const before = look.current.keys ? new Set(look.current.keys.split(" ")) : null, fresh = new Set();
    if (before) {
      for (const r of list) {
        if (before.has(r.key)) { if (r.lines) break; continue; }
        fresh.add(r.key);
      }
    }
    look.current = { keys: keys, fresh: fresh };
  }
  const titleOf = LiveUseTitles(list.map(function (r) { return r.model.session; }));
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const found = !words.length ? list : list.filter(function (r) {
    const text = LiveLogText(r.model, titleOf(r.model.session));
    return words.every(function (w) { return text.indexOf(w) >= 0; });
  });
  const legacy = rows.some(function (r) { return r.profile == null; });
  return h(Card, { title: "Routing log", className: "poly-log-card",
    extra: h("div", { className: "poly-inline" },
      h("input", { className: "poly-input poly-live-search", type: "search", placeholder: "Search the log", value: query, "aria-label": "Search the log",
        onChange: function (e) { setQuery(e.target.value); } }),
      h("div", { className: "poly-chips", role: "group", "aria-label": "Filter the log" }, LOG_FILTERS.map(function (k) {
        return h("button", { key: k[0], type: "button", "aria-pressed": kind === k[0], className: "poly-chip" + (kind === k[0] ? " poly-chip-on" : ""), onClick: function () { setKind(k[0]); } }, k[1]);
      }))) },
    h(ErrorState, { error: error, title: "Could not read the log", onRetry: load }),
    traces === false ? h(EmptyState, { action: h(ViewLink, { view: "settings" }, "Turn it on under Settings, Router") },
      "The routing log is off (save_traces: false), so new requests are not written down.") : null,
    h("p", { className: "poly-sr", role: "status" }, words.length ? plural(found.length, turns ? "turn" : "request") + (found.length === 1 ? " matches" : " match") : ""),
    found.length ? h(Table, { caption: (turns ? "Turns, newest first; a turn that runs is on top." : "Requests, newest first.") + " Press Enter on a row to see its route.",
      columns: ["Time", "Chat", "Where", "Route", "Answered by", "Tried", "Tokens in / out", "Took"] },
      found.map(function (r) {
        const isOpen = open === r.key;
        return h(LiveLogRow, { key: r.key, row: r, open: isOpen, fresh: look.current.fresh.has(r.key), title: titleOf(r.model.session), now: nowS,
          onToggle: function () { setOpen(isOpen ? null : r.key); } });
      }))
      : list.length ? h(EmptyState, null, "No " + (turns ? "turns" : "requests") + " match this search.")
      : !loaded && !error ? h(Skeleton, { lines: 6, label: "Loading the log" })
      : loaded && traces !== false ? h(EmptyState, null, turns ? "No requests yet. They show here as soon as a turn runs." : "No requests in this filter yet.")
      : null,
    words.length && more ? h("p", { className: "poly-muted poly-small" }, "The search looks in the " + plural(rows.length, "request") + " loaded; Show older requests loads more.") : null,
    legacy ? h("p", { className: "poly-muted poly-small" }, "? marks a line from a router before 0.4.0, which did not name its profile.") : null,
    more ? h("div", { className: "poly-more" }, h(Button, { onClick: older }, "Show older requests")) : null);
}

POLY.views.push({ id: "log", label: "Routing log", order: 20, Component: RoutingLog });
POLY.help.push(
  { view: "log", term: "Chat", text: "The Hermes chat of the turn: its title where Hermes has one, else its session id, and the platform it came from. The link opens the chat in Hermes." },
  { view: "log", term: "Where", text: "Local: a model on this machine answered. Cloud: a model of a cloud provider, through FreeLLMAPI or a key of your own. A turn of several requests can show both." },
  { view: "log", term: "Tried", text: "Models the router passed over or that failed before one answered, over all requests of the turn. Open a row to see each with its reason." },
  { view: "log", term: "Tokens in / out", text: "What the models reported, summed over the row's requests; ≈ marks the router's own estimate where a model reported nothing." },
  { view: "log", term: "Turn", text: "One message to Hermes and all it did for it: often several requests to the router, one per round of tools. Under All a row is a turn, and its route map shows one request at a time; the other filters list the single requests that match." },
  { view: "log", term: "Search", text: "Narrows the rows loaded to those whose chat (its title, session id or platform), route, models or reasons, such as an error, hold every word you type. Show older requests loads more to search." },
  { view: "log", term: "Route map", text: "The way a request went: the route and why, each model tried (one passed over or failed bends away, with its reason), FreeLLMAPI's own attempts behind auto, the model that answered, which lights up, and how long it thought and answered." });
