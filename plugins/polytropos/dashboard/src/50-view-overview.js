// --- the Overview: the registered overview cards, top to bottom. Each gets { status, summary, reload, openRow }.

function Overview(props) {
  const summary = usePoll("/summary?days=7", 30000);
  const cardProps = Object.assign({}, props, { summary: summary.data, summaryError: summary.error, reloadSummary: summary.reload });
  return h("div", { className: "poly-stack" }, ordered(POLY.overviewCards).map(function (c) {
    return h(ErrorBoundary, { key: c.id, inline: true }, h(c.Component, cardProps));
  }));
}

function Health(props) {
  const s = props.status;
  if (!s) return null;
  const fl = s.freellmapi || {}, g = s.guard || {}, ol = s.ollama || [];
  const hl = fl.health;  // the server's verdict, as in the attention list; null when its check failed
  const flState = hl ? { fail: "bad", warn: "warn" }[hl.level] || "ok" : !fl.running ? "bad" : !fl.healthy ? "warn" : "ok";
  const olState = !ol.length ? "off" : ol.every(function (o) { return o.running; }) ? "ok" : "bad";
  const gState = g.allowed === true ? "ok" : g.allowed === false ? "warn" : "off";
  const mem = (s.memory || {}).provider, facts = (s.memory || {}).facts, mode = (s.router || {}).memory_mode;
  const store = mem ? "provider " + mem + (facts != null ? " · " + plural(facts, "fact") : "") : null;
  // With built-in memory only, everything the agent remembers is in MEMORY.md and USER.md, which go to every model.
  const memory = mode === "strip" && mem ? { state: "ok", line: "Recalled facts stay on this machine", detail: "MEMORY.md and USER.md still go to every model · " + store }
    : mode === "strip" ? { state: "off", line: "Built-in memory only", detail: "MEMORY.md and USER.md go to every model, cloud ones too" }
    : mode === "allow" ? { state: "warn", line: "Cloud models get recalled facts", detail: store || "built-in memory only" }
    : { state: "off", line: "Router not found", detail: store || "built-in memory only" };
  return h("div", { className: "poly-health" },
    h(HealthTile, { icon: "cloud", state: flState, title: "FreeLLMAPI",
      line: hl && hl.state !== "healthy" ? hl.title : !fl.running ? "Not running" : fl.healthy ? "Healthy" + (fl.ready != null ? " · " + fl.ready + " providers ready" : "") : "Answers, but " + (fl.reason || "is not ready"),
      detail: (fl.url || "") + (fl.version ? " · v" + fl.version : "") + (hl || fl.key ? "" : " · no key in this profile") }),
    h(HealthTile, { icon: "cpu", state: olState, title: "Ollama",
      line: !ol.length ? "No local upstream in the routes" : ol.map(function (o) { return o.running ? (o.loaded.length ? o.loaded.join(", ") + " loaded" : "Running, nothing loaded") : "Not running"; }).join("; "),
      detail: ol.map(function (o) { return o.url + (o.version ? " · v" + o.version : ""); }).join(" · ") }),
    h(HealthTile, { icon: "shield", state: gState, title: "Memory guard",
      line: g.allowed === true ? "Local models may run" : g.allowed === false ? "Local turns paused: " + g.reason : "Could not read memory: " + g.reason,
      detail: g.pressure ? "pressure " + g.pressure : "" }),
    h(HealthTile, { icon: "brain", state: memory.state, title: "Memory", line: memory.line, detail: memory.detail }));
}

function HealthTile(props) {
  return h("div", { className: "poly-tile poly-tile-" + props.state },
    h("div", { className: "poly-tile-head" }, h(Icon, { name: props.icon }), h("span", { className: "poly-tile-title" }, props.title), h(StatusDot, { state: props.state })),
    h("div", { className: "poly-tile-line" }, props.line),
    props.detail ? h("div", { className: "poly-tile-detail" }, props.detail) : null);
}

/** Nothing was passed over today. When no request went local either, the routes say whether one could, and the fix
    is where it is: a model joins a route under Settings, Routes, but a local upstream only in config.yaml. */
function NothingPassedOver(props) {
  const settings = usePoll(props.wentLocal ? null : "/settings", 60000);
  const r = settings.data && settings.data.router;
  const plain = h(EmptyState, null, "No local model was passed over today.");
  if (props.wentLocal || !r || !r.values) return plain;
  function local(slot) { return slotIsLocal(r.upstreams, slot); }
  if (Object.keys(r.values.routes || {}).some(function (k) { return r.values.routes[k].some(local); })) return plain;
  if (!(r.upstreams || []).some(function (u) { return u.local; })) {
    return h(EmptyState, { action: h(CopyCommand, { command: "hermes config edit", note: "opens config.yaml" }) },
      "The router has no local upstream, so every request goes to the cloud. A local model needs an upstream with local: true under plugins.entries.polytropos-router.upstreams.");
  }
  return (r.slots || []).some(local)
    ? h(EmptyState, { action: h(ViewLink, { view: "settings" }, "Add one under Settings, Routes") }, "No route has a local model, so every request goes to the cloud.")
    : h(EmptyState, { action: h(ViewLink, { view: "models" }, "See the local models") }, "No route has a local model, and Polytropos finds none to add.");
}

/** Today's numbers, and why the local model was passed over. */
function TodayCards(props) {
  const s = props.summary;
  if (!s) {
    return props.summaryError ? h(ErrorState, { error: props.summaryError, title: "Could not count today's requests", onRetry: props.reloadSummary })
      : h(Card, { title: "Today" }, h(Skeleton, { lines: 3, label: "Counting today's requests" }));
  }
  const skips = Object.entries(s.skipped || {});
  const skipMax = Math.max(1, ...skips.map(function (e) { return e[1]; }));
  const mem = s.memory || {}, used = s.tokens || {}, served = s.served_by || [], series = s.series || [];
  return h("div", { className: "poly-grid poly-grid-2" },
    h(Card, { title: "Today", extra: h("span", { className: "poly-muted" }, s.turns ? plural(s.turns, "turn") : "") },
      h("div", { className: "poly-stats" },
        h(Stat, { value: s.requests, label: "requests to the router", trend: series.map(dayTotal), trendLabel: "Requests per day, last " + plural(series.length, "day") }),
        h(Stat, { value: s.fallbacks, label: "fell back to the next model" }),
        h(Stat, { value: s.failed, label: "no model took it" }),
        h(Stat, { value: s.classifier_ms != null ? seconds(s.classifier_ms) : "none", label: "classifier, average per request" })),
      h(Split, { local: s.local, cloud: s.cloud }),
      h("div", { className: "poly-tokens" },
        h("span", null, "Tokens in ", h("strong", null, tokens(used.in))),
        h("span", null, "out ", h("strong", null, tokens(used.out))),
        s.retried ? h("span", null, "sent again after a broken answer ", h("strong", null, num(s.retried))) : null,
        mem.stripped ? h("span", null, "recalled memory kept from the cloud ", h("strong", null, num(mem.stripped))) : null,
        mem.dropped ? h("span", null, "recalled memory left out to fit ", h("strong", null, num(mem.dropped))) : null),
      served.length ? h(Section, { title: "Answered by, today" },
        h("ul", { className: "poly-reasons" }, served.map(function (x) {
          return h("li", { key: x.name },
            h("div", { className: "poly-reason-head" }, h("span", null, x.name), h("strong", null, plural(x.count, "request"))),
            h(Bar, { value: (100 * x.count) / served[0].count }));
        }))) : null),
    h(Card, { title: "Why the local model was passed over today" },
      skips.length ? h("ul", { className: "poly-reasons" }, skips.map(function (e) {
        return h("li", { key: e[0] },
          h("div", { className: "poly-reason-head" }, h("span", null, (SKIP[e[0]] ? SKIP[e[0]]({}) : e[0]).replace(/^./, function (c) { return c.toUpperCase(); })), h("strong", null, plural(e[1], "request"))),
          h(Bar, { value: (100 * e[1]) / skipMax }),
          h("div", { className: "poly-reason-why" }, SKIP_LONG[e[0]] || ""));
      }))
        : !s.requests ? h(EmptyState, null, "No requests today yet.")
        : h(NothingPassedOver, { wentLocal: s.local > 0 })));
}

function WeekCard(props) {
  return props.summary ? h(Card, { title: "Last 7 days", extra: h("span", { className: "poly-muted" }, "requests per day") }, h(Week, { series: props.summary.series })) : null;
}

function LatestCards(props) {
  return h("div", { className: "poly-grid poly-grid-2" },
    h(Card, { title: "Latest requests", extra: h(ViewLink, { view: "log" }, "Open the routing log ", h(Icon, { name: "arrow" })) },
      h(MiniLog, { onOpen: props.openRow, status: props.status })),
    h(DoctorCard, { status: props.status, reload: props.reload }));
}

function MiniLog(props) {
  const log = usePoll("/traces?limit=6", 8000);
  const rows = (log.data && log.data.rows) || [];
  const off = ((props.status || {}).router || {}).traces === false;
  if (log.error && !log.data) return h(ErrorState, { error: log.error, title: "Could not read the log", onRetry: log.reload });
  if (!log.data) return h(Skeleton, { lines: 4, label: "Loading the latest requests" });
  if (!rows.length) {
    return off ? h(EmptyState, { action: h(ViewLink, { view: "settings" }, "Turn it on under Settings, Router") }, "The routing log is off, so requests are not written down.")
      : h(EmptyState, null, "No requests yet. They show here as soon as a turn runs.");
  }
  return h("ul", { className: "poly-mini" }, rows.map(function (r) {
    return h("li", { key: r.time + ":" + (r.turn || "") },
      h("button", { type: "button", className: "poly-mini-row", onClick: function () { props.onOpen(r); } },
        h("span", { className: "poly-mono poly-muted" }, clock(r.time)),
        r.slot ? h(Where, { local: r.local }) : h(Badge, { tone: "bad" }, "error"),
        h("span", { className: "poly-mini-model" }, r.slot ? (r.served_by || modelOf(r.slot)) : (r.error || "")),
        h("span", { className: "poly-muted" }, r.tier)));
  }));
}

/** A doctor fix: a command to copy when it is one (a note in brackets after it stays text), else plain text. */
function DoctorFix(props) {
  const m = /^((?:hermes|ollama|sudo|npm|npx|uv|pip|brew|winget|git|systemctl|launchctl)\s[^()]*?)\s*(\((.+)\))?$/.exec(props.text);
  return m ? h(CopyCommand, { command: m[1], note: m[3] }) : h("div", { className: "poly-muted" }, props.text);
}

function DoctorCard(props) {
  const [state, setState] = useState({ running: false, error: null, open: false, last: null, lines: [] });
  const last = state.last || (props.status || {}).doctor;  // the status is cached for a few seconds
  const counts = (last && last.counts) || {};
  const poll = useRef(null), alive = useRef(true);
  useEffect(function () { alive.current = true; return function () { alive.current = false; clearTimeout(poll.current); }; }, []);
  function again() {  // while the page is hidden, wait until it shows again, as usePoll does
    if (!document.hidden) { poll.current = setTimeout(watch, 2000); return; }
    document.addEventListener("visibilitychange", function on() {
      if (document.hidden) return;
      document.removeEventListener("visibilitychange", on);
      if (alive.current) watch();
    });
  }
  function watch() {
    api("/doctor").then(function (d) {
      if (!alive.current) return;
      if (d.running) { again(); return; }
      const stopped = d.error || null;  // the server's verdict, by its own clock, with the run's output
      setState(function (s) { return Object.assign({}, s, { running: false, last: d.last, open: true, error: stopped, lines: stopped ? d.lines || [] : [] }); });
      notify(stopped ? "The doctor stopped early" : "Doctor finished", stopped ? "error" : "success");
      props.reload();
    }, failed);
  }
  function failed(e) { if (alive.current) setState(function (s) { return Object.assign({}, s, { running: false, error: problem(e) }); }); }
  function run() {
    setState(function (s) { return Object.assign({}, s, { running: true, error: null, lines: [] }); });
    post("/doctor").then(watch, failed);
  }
  const results = (last && last.results) || [];
  const order = { fail: 0, warn: 1, info: 2, ok: 3 };
  const sorted = results.slice().sort(function (a, b) { return order[a.status] - order[b.status]; });
  return h(Card, { title: "Doctor", className: state.running ? "poly-running" : "",
    extra: h(Button, { onClick: run, disabled: state.running, "aria-busy": state.running }, h(Icon, { name: "stethoscope" }), state.running ? " Running the doctor…" : " Run the doctor") },
    h("div", { className: "poly-doctor-line" },
      last ? [h("span", { key: "t" }, "Last run " + ago(last.time)),
        ["fail", "warn", "ok", "info"].filter(function (k) { return counts[k]; }).map(function (k) { return h(Badge, { key: k, tone: PartsDoctorLookOf(k)[0] }, PartsDoctorCount(k, counts[k])); })]
        : h("span", { className: "poly-muted" }, "Not run from here yet. It checks FreeLLMAPI, the programs, the router settings and this machine; it starts no services.")),
    h(Problem, { text: state.error }),
    state.lines.length ? h("details", { className: "poly-job-log" }, h("summary", null, "Show the output"), h("pre", null, state.lines.join("\n"))) : null,
    sorted.length ? h("details", { className: "poly-doctor", open: state.open },
      h("summary", null, "Show the results"),
      h("ul", null, sorted.map(function (r, i) {
        return h("li", { key: i, className: "poly-doctor-" + r.status, style: { "--poly-i": i } },
          h("span", { className: "poly-doctor-status" }, r.status),
          h("span", null, h("strong", null, r.label), r.detail ? ": " + r.detail : "", r.fix ? h(DoctorFix, { text: r.fix }) : null));
      }))) : null,
    h("p", { className: "poly-doctor-more" }, h(ViewLink, { view: "doctor" }, "Open the Doctor view ", h(Icon, { name: "arrow" }))));
}

POLY.views.push({ id: "overview", label: "Overview", order: 10, Component: Overview });
POLY.overviewCards.push({ id: "health", order: 20, Component: Health });
POLY.overviewCards.push({ id: "today", order: 30, Component: TodayCards });
POLY.overviewCards.push({ id: "week", order: 40, Component: WeekCard });
POLY.overviewCards.push({ id: "latest", order: 50, Component: LatestCards });
POLY.help.push(
  { view: "overview", term: "Request", text: "One call from Hermes to the router: every model call of a turn counts, tool calls and Hermes's own titles and summaries too. A turn is one message and its answer." },
  { view: "overview", term: "Fell back", text: "The first model of the route did not answer, so the router went on to the next one." },
  { view: "overview", term: "Passed over", text: "The router skipped a local model before asking it, for the reason shown." },
  { view: "overview", term: "Recalled memory", text: "Facts Hermes's memory provider adds to a turn. With memory_to_cloud: strip the router keeps them away from cloud models; MEMORY.md and USER.md are part of every prompt and go along." });
