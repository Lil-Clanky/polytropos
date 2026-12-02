/* Polytropos tab for Hermes's web dashboard: status, the routing log with a route map per request, models, free
   quota and Polymetis's skill choices. Plain React through Hermes's plugin SDK, no build step. All text is set as text,
   never as HTML. */
(function () {
  "use strict";
  const SDK = window.__HERMES_PLUGIN_SDK__;
  if (!SDK || !window.__HERMES_PLUGINS__) return;
  const React = SDK.React;
  const { useState, useEffect, useRef, useCallback } = SDK.hooks;
  const h = React.createElement;
  const API = "/api/plugins/polytropos";
  const REDUCED = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  function api(path, init) { return SDK.fetchJSON(API + path, init); }
  function post(path) { return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); }
  function message(error) { return (error && (error.message || String(error))) || "Something went wrong"; }

  // --- hooks

  /** Fetch path every `ms` while the page is visible; again at once when it becomes visible. */
  function usePoll(path, ms) {
    const [state, setState] = useState({ data: null, error: null, loading: true });
    const timer = useRef(null);
    const load = useCallback(function () {
      return api(path).then(
        function (data) { setState({ data: data, error: null, loading: false }); },
        function (error) { setState(function (s) { return { data: s.data, error: message(error), loading: false }; }); });
    }, [path]);
    useEffect(function () {
      let alive = true;
      function tick() {
        if (!alive) return;
        if (!document.hidden) load();
        timer.current = setTimeout(tick, ms);
      }
      function onVisible() { if (!document.hidden) load(); }
      tick();
      document.addEventListener("visibilitychange", onVisible);
      return function () { alive = false; clearTimeout(timer.current); document.removeEventListener("visibilitychange", onVisible); };
    }, [load, ms]);
    return Object.assign({}, state, { reload: load });
  }

  /** A number that counts up to `value` once it changes. */
  function useCountUp(value, ms) {
    const [shown, setShown] = useState(REDUCED ? value : 0);
    const from = useRef(0);
    useEffect(function () {
      if (typeof value !== "number" || REDUCED) { setShown(value); return; }
      const start = performance.now(), begin = from.current, span = ms || 700;
      let frame;
      function step(now) {
        const t = Math.min(1, (now - start) / span), eased = 1 - Math.pow(1 - t, 3);
        setShown(Math.round(begin + (value - begin) * eased));
        if (t < 1) frame = requestAnimationFrame(step); else from.current = value;
      }
      frame = requestAnimationFrame(step);
      return function () { cancelAnimationFrame(frame); from.current = value; };
    }, [value]);
    return shown;
  }

  /** False on the first paint, then true: lets bars grow from zero with a CSS transition. */
  function useArrived() {
    const [arrived, setArrived] = useState(REDUCED);
    useEffect(function () { const f = requestAnimationFrame(function () { setArrived(true); }); return function () { cancelAnimationFrame(f); }; }, []);
    return arrived;
  }

  /** The current time, ticking every second, for countdowns. */
  function useNow(ms) {
    const [now, setNow] = useState(Date.now());
    useEffect(function () { const t = setInterval(function () { setNow(Date.now()); }, ms || 1000); return function () { clearInterval(t); }; }, []);
    return now;
  }

  // --- formatting

  function num(n) { return typeof n === "number" ? n.toLocaleString("en-US") : "—"; }
  function tokens(n) {
    if (typeof n !== "number") return "—";
    return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n / 1e3) + "k" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n);
  }
  function bytes(n) {
    if (typeof n !== "number") return "—";
    return n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.round(n / 1e6) + " MB";
  }
  function seconds(ms) { return typeof ms === "number" ? (ms >= 10000 ? Math.round(ms / 1000) + " s" : (ms / 1000).toFixed(1) + " s") : "—"; }
  function clock(t) {
    const d = new Date(t * 1000), today = new Date();
    const hm = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === today.toDateString() ? hm : d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + " " + hm;
  }
  function ago(t) {
    if (!t) return "never";
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " d ago";
  }
  function until(iso, now) {
    if (!iso) return null;
    const s = Math.round((Date.parse(iso) - now) / 1000);
    if (!(s > 0)) return "now";
    const hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60);
    return hh ? hh + " h " + mm + " min" : mm ? mm + " min " + (s % 60) + " s" : (s % 60) + " s";
  }
  function modelOf(slot) { return slot ? slot.slice(slot.indexOf("/") + 1) : ""; }
  function upstreamOf(slot) { return slot ? slot.slice(0, slot.indexOf("/")) : ""; }
  function pct(part, whole) { return whole ? Math.round((100 * part) / whole) : 0; }

  const SKIP = {
    window: function (s) { return s && s.need ? "too big for its window: needs " + tokens(s.need) + ", window " + tokens(s.window) : "too big for its window"; },
    guard: function () { return "the memory guard paused local models"; },
    fit: function () { return "does not fit in free memory"; },
    canary: function () { return "failed its tool check, so it went last"; },
  };
  const SKIP_LONG = {
    window: "The request was larger than the local model's context window.",
    guard: "Memory pressure was too high to run a local model safely.",
    fit: "The model and its context would not fit next to what was loaded.",
    canary: "The model failed stack-canary's tool-calling checks.",
  };
  function skipText(s) { return (SKIP[s.why] || function () { return s.why; })(s); }
  function routeReason(row) {
    const r = row.reason || "";
    if (r === "classifier") return "classifier" + (row.classifier_ms != null ? " · " + seconds(row.classifier_ms) : "");
    if (r === "classifier_error") return "classifier gave no answer";
    if (r.indexOf("hint:") === 0) return "channel hint: " + r.slice(5);
    return "default route";
  }

  // --- small pieces

  const ICONS = {
    activity: "M22 12h-4l-3 9L9 3l-3 9H2",
    cloud: "M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z",
    cpu: "M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 9h6v6H9z",
    shield: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z",
    brain: "M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Zm0 0a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z",
    stethoscope: "M11 2v2M5 2v2M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1M8 15a6 6 0 0 0 12 0v-3M20 10a2 2 0 1 0 0 0",
    arrow: "M5 12h14M13 6l6 6-6 6",
    external: "M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6",
    key: "M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z",
    spark: "M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z",
  };
  function Icon(props) {
    return h("svg", { className: "poly-icon " + (props.className || ""), viewBox: "0 0 24 24", "aria-hidden": "true" },
      h("path", { d: ICONS[props.name] || ICONS.activity }));
  }
  function Dot(props) { return h("span", { className: "poly-dot poly-dot-" + props.state, "aria-hidden": "true" }); }
  function Pill(props) {
    return h("span", { className: "poly-pill poly-pill-" + (props.tone || "plain") + (props.className ? " " + props.className : ""), title: props.title }, props.children);
  }
  function Where(props) {
    return props.local ? h(Pill, { tone: "local" }, "local") : h(Pill, { tone: "cloud" }, "cloud");
  }
  function Button(props) {
    return h("button", Object.assign({ type: "button" }, props, { className: "poly-btn " + (props.className || "") }), props.children);
  }
  function Card(props) {
    return h("section", { className: "poly-card " + (props.className || ""), style: props.style, "aria-label": props.label },
      props.title ? h("header", { className: "poly-card-head" },
        h("h3", { className: "poly-card-title" }, props.title), props.extra || null) : null,
      props.children);
  }
  function Empty(props) { return h("p", { className: "poly-empty" }, props.children); }
  function Problem(props) { return props.text ? h("p", { className: "poly-problem", role: "alert" }, props.text) : null; }
  function Bar(props) {
    const arrived = useArrived();
    return h("span", { className: "poly-bar " + (props.className || ""), title: props.title },
      h("span", { className: "poly-bar-fill", style: { width: (arrived ? Math.max(0, Math.min(100, props.value)) : 0) + "%" } }));
  }
  function Count(props) { return h("span", { className: "poly-count" }, num(useCountUp(props.value))); }
  function Stat(props) {
    return h("div", { className: "poly-stat" },
      h("div", { className: "poly-stat-value" }, typeof props.value === "number" ? h(Count, { value: props.value }) : props.value),
      h("div", { className: "poly-stat-label" }, props.label));
  }

  // --- the route map: the request's path through the route, drawn when a log row opens

  function RouteMap(props) {
    const row = props.row;
    const steps = [{ kind: "start", title: row.platform || "turn", sub: row.session ? "session " + String(row.session).slice(-6) : "Hermes" },
      { kind: "route", title: (row.tier || "?") + " route", sub: routeReason(row) }];
    (row.skipped || []).forEach(function (s) { steps.push({ kind: "skip", slot: s.slot, sub: skipText(s), why: s.why }); });
    (row.failed || []).forEach(function (f, i, all) {
      const again = i > 0 && all[i - 1].slot === f.slot;  // the router tries refused upstreams once more after 2 s
      steps.push({ kind: "fail", slot: f.slot, sub: (again ? "tried again after 2 s: " : "") + (f.why === "connection refused" ? "not running (connection refused)" : f.why) });
    });
    if (row.slot) steps.push({ kind: "answer", slot: row.slot, row: row });
    else steps.push({ kind: "error", title: "No model took it", sub: row.error || "error" });
    const branched = steps.some(function (s) { return s.kind === "skip" || s.kind === "fail"; });
    return h("div", { className: "poly-map" + (branched ? " poly-map-branched" : ""), role: "group", "aria-label": "Route of this request" },
      h("div", { className: "poly-map-cols", style: { "--poly-steps": steps.length } },
        steps.map(function (step, i) { return h(MapStep, { key: i, step: step, index: i, last: i === steps.length - 1 }); })));
  }

  function MapStep(props) {
    const step = props.step, i = props.index;
    const branch = step.kind === "skip" || step.kind === "fail";
    const style = { "--poly-i": i };
    const node = h("div", { className: "poly-node poly-node-" + step.kind },
      step.slot ? h("div", { className: "poly-node-title" }, modelOf(step.slot)) : h("div", { className: "poly-node-title" }, step.title),
      step.slot ? h("div", { className: "poly-node-up" }, upstreamOf(step.slot)) : null,
      step.kind === "answer" ? h(AnswerDetail, { row: step.row }) : h("div", { className: "poly-node-sub" }, step.sub));
    return h("div", { className: "poly-map-col" + (branch ? " poly-map-branch" : "") + (i === 0 ? " poly-map-first" : "") + (props.last ? " poly-map-last" : ""), style: style },
      h("span", { className: "poly-map-line" }),
      branch ? h("span", { className: "poly-map-junction" }) : null,
      branch ? h("span", { className: "poly-map-drop poly-map-drop-" + step.kind }) : null,
      node);
  }

  function AnswerDetail(props) {
    const row = props.row, usage = row.usage || {};
    return h("div", { className: "poly-node-sub" },
      row.served_by ? h("div", null, "served by ", h("strong", null, row.served_by)) : null,
      h("div", null, (usage.in != null ? tokens(usage.in) + " in · " + tokens(usage.out) + " out" : "≈" + tokens(row.tokens_est) + " tokens") + " · " + seconds(row.duration_ms)),
      row.memory === "stripped" ? h("div", { className: "poly-node-memory" }, "Stored memories stayed on this machine") : null,
      row.memory === "dropped" ? h("div", { className: "poly-node-memory" }, "Recalled memory left out to fit") : null,
      row.shaped ? h("div", null, "request shaped: " + row.shaped) : null,
      row.retried ? h("div", null, "sent again after a broken answer") : null);
  }

  // --- views

  function Health(props) {
    const s = props.status;
    if (!s) return null;
    const fl = s.freellmapi || {}, g = s.guard || {}, ol = s.ollama || [];
    const flState = !fl.running ? "bad" : !fl.healthy ? "warn" : "ok";
    const olState = !ol.length ? "off" : ol.every(function (o) { return o.running; }) ? "ok" : "bad";
    const gState = g.allowed === true ? "ok" : g.allowed === false ? "warn" : "off";
    const mem = (s.memory || {}).provider, facts = (s.memory || {}).facts, mode = (s.router || {}).memory_mode;
    return h("div", { className: "poly-health" },
      h(HealthTile, { icon: "cloud", state: flState, title: "FreeLLMAPI",
        line: !fl.running ? "Not running" : fl.healthy ? "Healthy" + (fl.ready != null ? " · " + fl.ready + " providers ready" : "") : "Answers, but " + (fl.reason || "is not ready"),
        detail: (fl.url || "") + (fl.version ? " · v" + fl.version : "") + (fl.key ? "" : " · no key in this profile") }),
      h(HealthTile, { icon: "cpu", state: olState, title: "Ollama",
        line: !ol.length ? "No local upstream in the routes" : ol.map(function (o) { return o.running ? (o.loaded.length ? o.loaded.join(", ") + " loaded" : "Running, nothing loaded") : "Not running"; }).join("; "),
        detail: ol.map(function (o) { return o.url + (o.version ? " · v" + o.version : ""); }).join(" · ") }),
      h(HealthTile, { icon: "shield", state: gState, title: "Memory guard",
        line: g.allowed === true ? "Local models may run" : g.allowed === false ? "Local turns paused: " + g.reason : "Could not read memory: " + g.reason,
        detail: g.pressure ? "pressure " + g.pressure : "" }),
      h(HealthTile, { icon: "brain", state: mode === "strip" ? "ok" : mode === "allow" ? "warn" : "off", title: "Memory",
        line: mode === "strip" ? "Stored memories stay on this machine" : mode === "allow" ? "Cloud models get stored memories" : "Router not found",
        detail: mem ? "provider " + mem + (facts != null ? " · " + num(facts) + " facts" : "") : "built-in memory only" }));
  }

  function HealthTile(props) {
    return h("div", { className: "poly-tile poly-tile-" + props.state },
      h("div", { className: "poly-tile-head" }, h(Icon, { name: props.icon }), h("span", { className: "poly-tile-title" }, props.title), h(Dot, { state: props.state })),
      h("div", { className: "poly-tile-line" }, props.line),
      props.detail ? h("div", { className: "poly-tile-detail" }, props.detail) : null);
  }

  function Split(props) {
    const arrived = useArrived(), total = props.local + props.cloud;
    const local = total ? (100 * props.local) / total : 0;
    return h("div", { className: "poly-split", role: "img", "aria-label": props.local + " local and " + props.cloud + " cloud requests" },
      h("div", { className: "poly-split-bar" },
        h("span", { className: "poly-split-local", style: { width: (arrived ? local : 0) + "%" } }),
        h("span", { className: "poly-split-cloud", style: { width: (arrived ? 100 - local : 0) + "%" } })),
      h("div", { className: "poly-split-legend" },
        h("span", null, h("i", { className: "poly-key poly-key-local" }), "Local ", h("strong", null, num(props.local)), " (" + pct(props.local, total) + "%)"),
        h("span", null, h("i", { className: "poly-key poly-key-cloud" }), "Cloud ", h("strong", null, num(props.cloud)), " (" + pct(props.cloud, total) + "%)")));
  }

  function Week(props) {
    const series = props.series || [], arrived = useArrived();
    const max = Math.max(1, ...series.map(function (d) { return d.local + d.cloud + d.failed; }));
    return h("div", { className: "poly-week", role: "img", "aria-label": "Requests per day, local and cloud" },
      series.map(function (d, i) {
        const total = d.local + d.cloud + d.failed;
        const label = new Date(d.day + "T12:00:00").toLocaleDateString("en-GB", { weekday: "short" });
        return h("div", { key: d.day, className: "poly-week-day", title: d.day + ": " + d.local + " local, " + d.cloud + " cloud" + (d.failed ? ", " + d.failed + " failed" : "") },
          h("div", { className: "poly-week-stack", style: { height: (arrived ? (100 * total) / max : 0) + "%", transitionDelay: (i * 40) + "ms" } },
            h("span", { className: "poly-week-failed", style: { flexGrow: d.failed } }),
            h("span", { className: "poly-week-cloud", style: { flexGrow: d.cloud } }),
            h("span", { className: "poly-week-local", style: { flexGrow: d.local } })),
          h("div", { className: "poly-week-label" }, label));
      }));
  }

  function Overview(props) {
    const s = props.summary, status = props.status;
    const skips = s ? Object.entries(s.skipped || {}) : [];
    const skipMax = Math.max(1, ...skips.map(function (e) { return e[1]; }));
    return h("div", { className: "poly-stack" },
      h(Health, { status: status }),
      h(RouterNotes, { status: status }),
      !s ? h(Card, { title: "Today" }, h(Empty, null, "Loading…")) :
      h("div", { className: "poly-grid poly-grid-2" },
        h(Card, { title: "Today", extra: h("span", { className: "poly-muted" }, s.turns ? num(s.turns) + " turns" : "") },
          h("div", { className: "poly-stats" },
            h(Stat, { value: s.requests, label: "requests" }),
            h(Stat, { value: s.fallbacks, label: "fell back" }),
            h(Stat, { value: s.failed, label: "no model took it" }),
            h(Stat, { value: s.classifier_ms != null ? seconds(s.classifier_ms) : "—", label: "classifier, average" })),
          h(Split, { local: s.local, cloud: s.cloud }),
          h("div", { className: "poly-tokens" },
            h("span", null, "Tokens in ", h("strong", null, tokens(s.tokens.in))),
            h("span", null, "out ", h("strong", null, tokens(s.tokens.out))),
            s.memory && (s.memory.stripped || s.memory.dropped) ? h("span", null, "memories kept local ", h("strong", null, num((s.memory.stripped || 0) + (s.memory.dropped || 0)))) : null)),
        h(Card, { title: "Why the local model was passed over" },
          skips.length ? h("ul", { className: "poly-reasons" }, skips.map(function (e) {
            return h("li", { key: e[0] },
              h("div", { className: "poly-reason-head" }, h("span", null, (SKIP[e[0]] ? SKIP[e[0]]({}) : e[0]).replace(/^./, function (c) { return c.toUpperCase(); })), h("strong", null, num(e[1]))),
              h(Bar, { value: (100 * e[1]) / skipMax }),
              h("div", { className: "poly-reason-why" }, SKIP_LONG[e[0]] || ""));
          })) : h(Empty, null, "Every request that could go local, did."))),
      s ? h(Card, { title: "Last 7 days" }, h(Week, { series: s.series })) : null,
      h("div", { className: "poly-grid poly-grid-2" },
        h(Card, { title: "Latest requests", extra: h(Button, { className: "poly-link", onClick: function () { props.go("log"); } }, "Open the routing log ", h(Icon, { name: "arrow" })) },
          h(MiniLog, { onOpen: props.openRow })),
        h(DoctorCard, { status: status, reload: props.reload })));
  }

  function RouterNotes(props) {
    const r = (props.status || {}).router || {};
    const notes = [];
    if (r.installed === false) notes.push("The router plugin is not installed in this profile.");
    else if (r.default === false) notes.push("The router is not this profile's default model. Run `hermes polytropos setup` to make it so.");
    if (r.traces === false) notes.push("The routing log is off (save_traces: false), so these views stay empty.");
    if (r.memory_mode === "strip" && r.last_trace && !r.trace_memory_mode) notes.push("The last request came from an older router that does not filter memories. Update the router plugin.");
    return notes.length ? h("div", { className: "poly-notes", role: "status" }, notes.map(function (n, i) { return h("p", { key: i }, n); })) : null;
  }

  function MiniLog(props) {
    const log = usePoll("/traces?limit=6", 8000);
    const rows = (log.data && log.data.rows) || [];
    if (log.error) return h(Problem, { text: log.error });
    if (!rows.length) return h(Empty, null, log.loading ? "Loading…" : "No requests yet. They show here as soon as a turn runs.");
    return h("ul", { className: "poly-mini" }, rows.map(function (r) {
      return h("li", { key: r.time + ":" + (r.turn || "") },
        h("button", { type: "button", className: "poly-mini-row", onClick: function () { props.onOpen(r); } },
          h("span", { className: "poly-mono poly-muted" }, clock(r.time)),
          r.slot ? h(Where, { local: r.local }) : h(Pill, { tone: "bad" }, "error"),
          h("span", { className: "poly-mini-model" }, r.slot ? (r.served_by || modelOf(r.slot)) : (r.error || "")),
          h("span", { className: "poly-muted" }, r.tier)));
    }));
  }

  function DoctorCard(props) {
    const [state, setState] = useState({ running: false, error: null, open: false, last: null });
    const last = state.last || (props.status || {}).doctor;  // the status is cached for a few seconds
    const counts = (last && last.counts) || {};
    const poll = useRef(null);
    useEffect(function () { return function () { clearTimeout(poll.current); }; }, []);
    function watch() {
      api("/doctor").then(function (d) {
        if (d.running) { poll.current = setTimeout(watch, 2000); return; }
        setState(function (s) {
          const same = d.last && s.started && d.last.time < s.started;  // no new results: the run did not get far
          return Object.assign({}, s, { running: false, last: d.last, open: true,
            error: same || (!d.last && d.exit_code) ? "The doctor stopped before it saved results (exit code " + d.exit_code + ")" : null });
        });
        props.reload();
      }, function (e) { setState(function (s) { return Object.assign({}, s, { running: false, error: message(e) }); }); });
    }
    function run() {
      setState(function (s) { return Object.assign({}, s, { running: true, error: null, started: Date.now() / 1000 }); });
      post("/doctor").then(watch, function (e) { setState(function (s) { return Object.assign({}, s, { running: false, error: message(e) }); }); });
    }
    const results = (last && last.results) || [];
    const order = { fail: 0, warn: 1, info: 2, ok: 3 };
    const sorted = results.slice().sort(function (a, b) { return order[a.status] - order[b.status]; });
    return h(Card, { title: "Doctor", className: state.running ? "poly-running" : "",
      extra: h(Button, { onClick: run, disabled: state.running, "aria-busy": state.running }, h(Icon, { name: "stethoscope" }), state.running ? " Running…" : " Run doctor") },
      h("div", { className: "poly-doctor-line", "aria-live": "polite" },
        last ? [h("span", { key: "t" }, "Last run " + ago(last.time)),
          ["fail", "warn", "ok", "info"].filter(function (k) { return counts[k]; }).map(function (k) { return h(Pill, { key: k, tone: k === "fail" ? "bad" : k === "warn" ? "warn" : k === "ok" ? "ok" : "plain" }, counts[k] + " " + k); })]
          : h("span", { className: "poly-muted" }, "Not run from here yet. It checks FreeLLMAPI, the programs, the router settings and this machine; it starts no services.")),
      h(Problem, { text: state.error }),
      sorted.length ? h("details", { className: "poly-doctor", open: state.open },
        h("summary", null, "Show the results"),
        h("ul", null, sorted.map(function (r, i) {
          return h("li", { key: i, className: "poly-doctor-" + r.status, style: { "--poly-i": i } },
            h("span", { className: "poly-doctor-status" }, r.status),
            h("span", null, h("strong", null, r.label), r.detail ? ": " + r.detail : "", r.fix ? h("div", { className: "poly-muted" }, r.fix) : null));
        }))) : null);
  }

  function RoutingLog(props) {
    const [kind, setKind] = useState("all");
    const [rows, setRows] = useState([]);
    const [more, setMore] = useState(false);
    const [open, setOpen] = useState(props.focus ? keyOf(props.focus) : null);
    const [error, setError] = useState(null);
    const seen = useRef(new Set());
    const fresh = useRef(new Set());
    const shown = useRef(kind);  // a reply for a filter left meanwhile is dropped
    shown.current = kind;
    const load = useCallback(function () {
      return api("/traces?limit=50&kind=" + kind).then(function (d) {
        if (shown.current !== kind) return;
        setError(null);
        fresh.current = new Set(d.rows.map(keyOf).filter(function (k) { return seen.current.size && !seen.current.has(k); }));
        d.rows.forEach(function (r) { seen.current.add(keyOf(r)); });
        setRows(function (old) {  // by key, never by time: times can be out of order, equal, or step back
          const top = new Set(d.rows.map(keyOf));
          const below = old.filter(function (r) { return !top.has(keyOf(r)); });
          // no row in common: more came in than one poll returns, as while the tab was hidden, so start again at the top
          return below.length < old.length ? d.rows.concat(below) : d.rows;
        });
        setMore(function (m) { return m || d.more; });
      }, function (e) { setError(message(e)); });
    }, [kind]);
    useEffect(function () { seen.current = new Set(); setRows([]); setMore(false); }, [kind]);
    useEffect(function () {
      let alive = true, t;
      function tick() { if (!alive) return; if (!document.hidden) load(); t = setTimeout(tick, 5000); }
      tick();
      return function () { alive = false; clearTimeout(t); };
    }, [load]);
    function older() {
      if (!rows.length) return;
      const asked = kind;
      api("/traces?limit=50&kind=" + kind + "&skip=" + rows.length).then(function (d) {  // by place in the log
        if (shown.current !== asked) return;
        d.rows.forEach(function (r) { seen.current.add(keyOf(r)); });
        setRows(function (old) {  // rows written since the last poll shift the page down: drop what shows already
          const have = new Set(old.map(keyOf));
          return old.concat(d.rows.filter(function (r) { return !have.has(keyOf(r)); }));
        });
        setMore(d.more);
      }, function (e) { setError(message(e)); });
    }
    return h(Card, { title: "Routing log", className: "poly-log-card",
      extra: h("div", { className: "poly-chips", role: "group", "aria-label": "Filter the log" },
        [["all", "All"], ["local", "Local"], ["cloud", "Cloud"], ["fallbacks", "Fell back"], ["errors", "Errors"]].map(function (k) {
          return h("button", { key: k[0], type: "button", "aria-pressed": kind === k[0], className: "poly-chip" + (kind === k[0] ? " poly-chip-on" : ""), onClick: function () { setKind(k[0]); } }, k[1]);
        })) },
      h(Problem, { text: error }),
      rows.length ? h("div", { className: "poly-table-wrap" },
        h("table", { className: "poly-table" },
          h("thead", null, h("tr", null, ["Time", "Where", "Route", "Answered by", "Tried", "Tokens in / out", "Took"].map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
          h("tbody", null, rows.map(function (r) {
            const k = keyOf(r), isOpen = open === k;
            const tried = (r.skipped || []).length + (r.failed || []).length;
            return h(React.Fragment, { key: k },  // keyed, so a new row on top leaves the others and an open map in place
              h("tr", { className: "poly-row" + (fresh.current.has(k) ? " poly-row-new" : "") + (isOpen ? " poly-row-open" : "") + (r.error ? " poly-row-error" : ""),
                tabIndex: 0, "aria-expanded": isOpen, onClick: function () { setOpen(isOpen ? null : k); },
                onKeyDown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(isOpen ? null : k); } } },
                h("td", { className: "poly-mono" }, clock(r.time)),
                h("td", null, r.slot ? h(Where, { local: r.local }) : h(Pill, { tone: "bad" }, "error"), r.profile == null ? h(Pill, { tone: "plain", title: "Written by a router before 0.4.0, which did not name its profile" }, "?") : null),
                h("td", null, h("strong", null, r.tier), h("span", { className: "poly-muted" }, " · " + routeReason(r))),
                h("td", { className: "poly-answer" }, r.slot ? (r.served_by || modelOf(r.slot)) : (r.error || ""),
                  r.memory ? h(Icon, { name: "brain", className: "poly-memory-mark" }) : null),
                h("td", null, tried ? h("span", { className: "poly-tried" }, (r.skipped || []).map(function (s, i) { return h("i", { key: "s" + i, className: "poly-tried-skip", title: s.slot + ": " + skipText(s) }); }),
                  (r.failed || []).map(function (f, i) { return h("i", { key: "f" + i, className: "poly-tried-fail", title: f.slot + ": " + f.why }); })) : h("span", { className: "poly-muted" }, "—")),
                h("td", { className: "poly-mono" }, r.usage ? tokens(r.usage.in) + " / " + tokens(r.usage.out) : "≈" + tokens(r.tokens_est)),
                h("td", { className: "poly-mono" }, seconds(r.duration_ms))),
              isOpen ? h("tr", { className: "poly-row-map" }, h("td", { colSpan: 7 }, h(RouteMap, { row: r }))) : null);
          })))) : h(Empty, null, "No requests in this filter yet."),
      more ? h("div", { className: "poly-more" }, h(Button, { onClick: older }, "Show older requests")) : null);
  }
  function keyOf(r) { return r.time + ":" + (r.turn || "") + ":" + (r.slot || r.error || "") + ":" + (r.duration_ms || 0); }

  function Models() {
    const m = usePoll("/models", 30000);
    const local = (m.data && m.data.local) || [], cloud = (m.data && m.data.cloud) || {};
    return h("div", { className: "poly-stack" },
      h(Problem, { text: m.error }),
      h(Card, { title: "Local models", extra: h("span", { className: "poly-muted" }, "fits: the model plus its context, next to what is loaded and a 4 GB reserve") },
        local.length ? h("div", { className: "poly-table-wrap" }, h("table", { className: "poly-table" },
          h("thead", null, h("tr", null, ["Model", "Size", "Context memory", "Fits", "Loaded", "Tool check", "In routes"].map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
          h("tbody", null, local.map(function (x) {
            return h("tr", { key: x.upstream + "/" + x.name },
              h("td", null, h("strong", null, x.name), h("div", { className: "poly-muted" }, [x.params, x.quantization, x.family].filter(Boolean).join(" · ")), x.cloud ? h(Pill, { tone: "cloud" }, "runs in the cloud") : null),
              h("td", { className: "poly-mono" }, bytes(x.size)),
              h("td", { className: "poly-mono" }, x.kv != null ? bytes(x.kv) + " at " + tokens(x.window) : "—"),
              h("td", null, x.fits === true ? h(Pill, { tone: "ok" }, "fits") : x.fits === false ? h(Pill, { tone: "bad" }, "too big") : h("span", { className: "poly-muted" }, "unknown")),
              h("td", null, x.loaded ? h("span", null, h(Dot, { state: "ok" }), " loaded") : h("span", { className: "poly-muted" }, "no")),
              h("td", null, x.tools === "pass" ? h(Pill, { tone: "ok" }, "pass") : x.tools === "fail" ? h(Pill, { tone: "bad" }, "fail") : h("span", { className: "poly-muted" }, "not tested")),
              h("td", null, x.routes.length ? x.routes.map(function (r) { return h(Pill, { key: r, tone: "plain" }, r); }) : h("span", { className: "poly-muted" }, "—")));
          })))) : h(Empty, null, m.loading ? "Loading…" : "No local Ollama upstream in the router's settings, or Ollama is not running.")),
      h(Card, { title: "Free cloud models (FreeLLMAPI)" },
        cloud.available === false ? h(Empty, null, cloud.reason) :
        (cloud.models || []).length ? h("ul", { className: "poly-cloud" }, cloud.models.map(function (x) {
          const tone = x.status === "ready" || x.ready === true ? "ok" : x.status === "needsKey" || x.status === "no_key" ? "warn" : "bad";
          return h("li", { key: x.id }, h("span", { className: "poly-mono" }, x.id),
            h(Pill, { tone: tone }, x.status === "needsKey" ? "needs a key" : x.status || (x.ready ? "ready" : "unavailable")),
            x.tools ? h(Pill, { tone: x.tools === "pass" ? "ok" : "bad" }, "tools " + x.tools) : null);
        })) : h(Empty, null, m.loading ? "Loading…" : "FreeLLMAPI lists no models.")));
  }

  function Quota() {
    const q = usePoll("/quota", 30000);
    const now = useNow(1000);
    const d = q.data || {};
    if (q.error) return h(Problem, { text: q.error });
    if (!q.data) return h(Card, { title: "Free quota" }, h(Empty, null, "Loading…"));
    if (!d.available) return h(Card, { title: "Free quota" }, h(Empty, null, d.reason));
    const keyLink = function (platform) { return d.add_key + (platform ? "?add=" + encodeURIComponent(platform) : ""); };
    const links = !!d.add_key;  // the server sends it for an http(s) address only
    return h("div", { className: "poly-stack" },
      h(Card, { title: "Free quota", extra: links ? h("a", { className: "poly-link", href: keyLink(""), target: "_blank", rel: "noreferrer" }, "Open FreeLLMAPI ", h(Icon, { name: "external" })) : null },
        (d.pools || []).length ? h("ul", { className: "poly-pools" }, d.pools.map(function (p, i) {
          const left = typeof p.remaining_pct === "number" ? p.remaining_pct : pct(p.remaining, p.limit);
          return h("li", { key: p.pool, className: p.low_balance ? "poly-pool-low" : "", style: { "--poly-i": i } },
            h("div", { className: "poly-pool-head" },
              h("strong", null, p.platform), h("span", { className: "poly-muted" }, p.pool.split("::")[1] || ""),
              p.low_balance ? h(Pill, { tone: "bad", className: "poly-pulse" }, "LOW") : null,
              h("span", { className: "poly-pool-left" }, num(p.remaining) + " of " + num(p.limit) + " left")),
            h(Bar, { value: left, className: left < 10 ? "poly-bar-bad" : left < 30 ? "poly-bar-warn" : "poly-bar-ok", title: left + "% left" }),
            h("div", { className: "poly-pool-foot poly-muted" },
              p.reset_at ? h("span", null, "resets in " + until(p.reset_at, now)) : null,
              p.rate_per_min != null ? h("span", null, p.rate_per_min + " requests/min lately") : null,
              p.estimated_exhaustion_at ? h("span", null, "runs out in " + until(p.estimated_exhaustion_at, now)) : null,
              p.low_balance && links ? h("a", { className: "poly-link", href: keyLink(p.platform), target: "_blank", rel: "noreferrer" }, h(Icon, { name: "key" }), " Add a key") : null));
        })) : h(Empty, null, "FreeLLMAPI reports no quota yet: providers send their limits after the first requests.")),
      (d.providers || []).length ? h(Card, { title: "Providers" },
        h("ul", { className: "poly-providers" }, d.providers.map(function (p) {
          const tone = p.status === "healthy" ? "ok" : p.status === "rate_limited" ? "warn" : p.status === "invalid" ? "bad" : "plain";
          return h("li", { key: p.platform },
            h(Dot, { state: tone === "ok" ? "ok" : tone === "warn" ? "warn" : tone === "bad" ? "bad" : "off" }),
            h("strong", null, p.name || p.platform),
            h(Pill, { tone: tone }, String(p.status).replace("_", " ")),
            h("span", { className: "poly-muted" }, p.keys + (p.keys === 1 ? " key" : " keys") + (p.resume_at ? " · back in " + until(p.resume_at, now) : "") + (p.last_error ? " · " + p.last_error : "")),
            links ? h("a", { className: "poly-link", href: keyLink(p.platform), target: "_blank", rel: "noreferrer" }, "Add a key") : null);
        }))) : null);
  }

  function Skills() {
    const s = usePoll("/skills", 30000);
    const d = s.data || {};
    if (s.error) return h(Problem, { text: s.error });
    if (!s.data) return h(Card, { title: "Skill choices" }, h(Empty, null, "Loading…"));
    if (!d.installed) return h(Card, { title: "Skill choices" }, h(Empty, null, "Polymetis is not installed in this profile. It comes with the pack: `hermes plugins pack install`."));
    const apply = d.apply || [], levels = Object.entries(d.levels || {}), total = levels.reduce(function (n, e) { return n + e[1]; }, 0);
    const tips = d.tips || { turns: 0, hits: 0 };
    return h("div", { className: "poly-stack" },
      h("div", { className: "poly-notes poly-notes-calm" }, h("p", null,
        apply.length ? "Polymetis applies " + apply.join(" and ") + "." : "Polymetis runs in shadow mode: it decides and logs, but changes no request. Turn on tips or local tools in its settings.")),
      h("div", { className: "poly-grid poly-grid-3" },
        h(Card, { title: "Levels per chat" },
          total ? h("div", null,
            h("div", { className: "poly-levels" }, levels.map(function (e) { return h("span", { key: e[0], className: "poly-level poly-level-" + e[0], style: { flexGrow: e[1] }, title: e[0] + ": " + e[1] }); })),
            h("ul", { className: "poly-legend" }, levels.map(function (e) { return h("li", { key: e[0] }, h("i", { className: "poly-key poly-level-" + e[0] }), e[0] + " " + pct(e[1], total) + "%"); })))
            : h(Empty, null, "No decisions yet.")),
        h(Card, { title: "Tips that were used" },
          h(Stat, { value: tips.turns ? pct(tips.hits, tips.turns) + "%" : "—", label: tips.hits + " of " + tips.turns + " turns with a tip loaded that skill" })),
        h(Card, { title: "Offered and used" },
          h(Stat, { value: d.used || 0, label: "skills loaded, of " + num(d.offered) + " offered in " + num(d.records) + " turns" }))),
      h("div", { className: "poly-grid poly-grid-2" },
        h(Card, { title: "Most used skills" },
          (d.top_used || []).length ? h("ul", { className: "poly-reasons" }, d.top_used.map(function (u) {
            return h("li", { key: u.name }, h("div", { className: "poly-reason-head" }, h("span", null, u.name), h("strong", null, u.count)),
              h(Bar, { value: (100 * u.count) / d.top_used[0].count }));
          })) : h(Empty, null, "No skill was loaded yet.")),
        h(Card, { title: "Never offered or used" },
          (d.unused || []).length ? h("div", null, h("p", { className: "poly-muted" }, "In " + d.span_days + " days these skills were never a candidate and never loaded. Blocking them keeps the skill index short."),
            h("ul", { className: "poly-unused" }, d.unused.map(function (n) { return h("li", { key: n }, h(Pill, { tone: "plain" }, n)); })))
            : h(Empty, null, d.span_days >= 14 ? "Every skill in the index was a candidate at least once." : "Polymetis suggests skills to block after 14 days of decisions."))),
      h(Card, { title: "Recent decisions" },
        (d.recent || []).length ? h("div", { className: "poly-table-wrap" }, h("table", { className: "poly-table" },
          h("thead", null, h("tr", null, ["Time", "Platform", "Level", "Candidates", "Tip", "Used"].map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
          h("tbody", null, d.recent.map(function (r, i) {
            return h("tr", { key: i },
              h("td", { className: "poly-mono" }, clock(r.time)),
              h("td", null, r.platform),
              h("td", null, h(Pill, { tone: "level-" + r.level }, r.level), h("span", { className: "poly-muted" }, " " + (r.level_reason || ""))),
              h("td", { className: "poly-muted" }, (r.candidates || []).slice(0, 3).map(function (c) { return c[0] + " " + c[1]; }).join(", ")),
              h("td", null, (r.tip || []).join(", ") || "—"),
              h("td", null, (r.used_skills || []).join(", ") || "—"));
          })))) : h(Empty, null, "No decisions in the last 30 days.")));
  }

  // --- memory

  function Memory() {
    const [store, setStore] = useState("");  // a store by its name, never by its place in the list
    const [query, setQuery] = useState("");
    const [typed, setTyped] = useState("");
    const [data, setData] = useState(null);
    const [error, setError] = useState(null);
    const [gone, setGone] = useState({});
    const [asking, setAsking] = useState(null);
    const [note, setNote] = useState(null);
    const load = useCallback(function () {
      return api("/memory?store=" + encodeURIComponent(store) + "&q=" + encodeURIComponent(query)).then(function (d) { setData(d); setError(null); },
        function (e) { setError(message(e)); });
    }, [store, query]);
    useEffect(function () { load(); }, [load]);
    useEffect(function () { const t = setTimeout(function () { setQuery(typed.trim()); }, 300); return function () { clearTimeout(t); }; }, [typed]);
    useEffect(function () {  // while qmd indexes, look again now and then
      if (!data || !data.reindexing) return;
      const t = setTimeout(load, 3000);
      return function () { clearTimeout(t); };
    }, [data, load]);
    function forget(fact) {
      setAsking(null);
      api("/memory/forget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ store: fact.store, id: fact.id }) }).then(function () {
        setGone(function (g) { const n = Object.assign({}, g); n[fact.store + "\n" + fact.id] = true; return n; });  // ids are per store
        setNote("Forgotten. Holographic will not recall it again; copies in earlier sessions stay where they are.");
        setTimeout(load, 450);
      }, function (e) { setNote(null); setError(message(e)); });
    }
    function reindex() {
      post("/memory/reindex").then(load, function (e) { setError(message(e)); });
    }
    if (!data) return h(Card, { title: "Memory" }, error ? h(Problem, { text: error }) : h(Empty, null, "Loading…"));
    const confirm = C_confirm();
    return h("div", { className: "poly-stack" },
      h(Problem, { text: error }),
      h("div", { className: "poly-grid poly-grid-2" },
        h(Card, { title: "Memory provider" },
          data.provider ? h("div", { className: "poly-stats" },
            h(Stat, { value: data.total == null ? "—" : data.total, label: "facts in " + (data.provider === "holographic" ? "Holographic" + (data.holographic ? " " + data.holographic : "") : data.provider) }),
            h(Stat, { value: data.embeddings ? "on" : "off", label: data.embeddings ? "search by meaning, with " + (data.embedding_model || "a local model") : "search by meaning (by words only now)" }),
            h(Stat, { value: data.budget ? tokens(data.budget) : "no limit", label: "recall per turn, tokens" }))
            : h(Empty, null, "No memory provider: Hermes keeps only MEMORY.md and USER.md. Set up Holographic with hermes polytropos install --only memory."),
          data.hidden ? h("p", { className: "poly-muted poly-small" }, data.hidden + " facts are not shown, because they look like a secret or an instruction to the model.") : null),
        h(Card, { title: "Always in the prompt" },
          h("p", { className: "poly-muted poly-small" }, "Hermes puts MEMORY.md and USER.md in every system prompt, so every model gets them, cloud models too. Keep secrets out."),
          data.builtin.map(function (b) {
            return h("details", { key: b.name, className: "poly-builtin" },
              h("summary", null, h("strong", null, b.name), h("span", { className: "poly-muted" }, " " + b.entries.length + (b.entries.length === 1 ? " entry" : " entries") + (b.limit ? " · " + pct(b.chars, b.limit) + "% of " + num(b.limit) + " characters" : ""))),
              b.limit ? h(Bar, { value: pct(b.chars, b.limit), className: b.chars > b.limit ? "poly-bar-bad" : b.chars > 0.85 * b.limit ? "poly-bar-warn" : "poly-bar-ok" }) : null,
              b.entries.length ? h("ul", { className: "poly-entries" }, b.entries.map(function (e, i) { return h("li", { key: i }, e); })) : h(Empty, null, "Empty."));
          }))),
      data.provider === "holographic" ? h(Card, { title: "Facts", className: "poly-facts-card",
        extra: h("div", { className: "poly-inline" },
          data.stores.length > 1 ? h("select", { className: "poly-input", value: data.store, "aria-label": "Store", onChange: function (e) { setStore(e.target.value); } },
            data.stores.map(function (s) { return h("option", { key: s, value: s }, s); })) : null,
          h("input", { className: "poly-input", type: "search", placeholder: "Search facts", value: typed, "aria-label": "Search facts", onChange: function (e) { setTyped(e.target.value); } })) },
        note ? h("p", { className: "poly-notes poly-notes-calm", role: "status" }, note) : null,
        data.problem ? h(Problem, { text: data.problem }) : null,
        !query && data.facts.length < data.total ? h("p", { className: "poly-muted poly-small" }, "The " + num(data.facts.length) + " newest of " + num(data.total) + " facts are listed. Search looks in " + (data.searched < data.total ? "the newest " + num(data.searched) + "." : "all of them.")) :
          query && data.searched < data.total ? h("p", { className: "poly-muted poly-small" }, "Search looks in the newest " + num(data.searched) + " of " + num(data.total) + " facts.") : null,
        data.facts.length ? h("ul", { className: "poly-facts" }, data.facts.map(function (f) {
          return h("li", { key: f.id, className: "poly-fact" + (gone[data.store + "\n" + f.id] ? " poly-fact-gone" : "") },
            h("div", { className: "poly-fact-text" }, f.text),
            h("div", { className: "poly-fact-meta" },
              h("span", { className: "poly-mono poly-muted" }, "#" + f.id),
              f.cat ? h(Pill, { tone: "plain" }, f.cat) : null,
              f.trust_level ? h(Pill, { tone: f.trust_level === "low" ? "warn" : "plain" }, "trust " + f.trust_level) : null,
              (f.ents || []).slice(0, 4).map(function (e) { return h(Pill, { key: String(e), tone: "cloud" }, String(e)); }),
              h("button", { type: "button", className: "poly-link poly-forget", "aria-label": "Forget fact #" + f.id, onClick: function () { setAsking(Object.assign({}, f, { store: data.store })); } }, "Forget")));  // the store it was listed from
        })) : h(Empty, null, query ? "No fact matches." : "Holographic holds no facts yet. The agent stores them as you talk."),
        confirm && asking ? h(confirm, { open: true, title: "Forget this fact?", description: "“" + asking.text + "” goes for good, with its history. Holographic will not recall it again.",
          confirmLabel: "Forget", cancelLabel: "Keep", onConfirm: function () { forget(asking); }, onCancel: function () { setAsking(null); } }) : null,
        !confirm && asking ? h("div", { className: "poly-ask", role: "alertdialog", "aria-label": "Forget this fact?" },
          h("p", null, "Forget “" + asking.text + "” for good?"),
          h("div", { className: "poly-save-row" }, h(Button, { onClick: function () { forget(asking); } }, "Forget"), h(Button, { className: "poly-ghost", onClick: function () { setAsking(null); } }, "Keep"))) : null) : null,
      data.vault ? h(Card, { title: "Notes folder", extra: h(Button, { onClick: reindex, disabled: data.reindexing }, data.reindexing ? "Indexing…" : "Index again") },
        h("div", { className: "poly-stats" },
          h(Stat, { value: data.vault.notes, label: "notes in " + data.vault.path }),
          h(Stat, { value: data.vault.indexed ? ago(data.vault.indexed) : "never", label: "last indexed by qmd" })),
        data.vault.exists ? null : h(Problem, { text: "The folder is gone. Set it up again with hermes polytropos install --only memory --vault <folder>." }),
        h("p", { className: "poly-muted poly-small" }, "The agent searches it with notes_search and reads a note with notes_read. Requests to cloud models leave out what those tools return; the reference lists the exceptions, such as a context compression.")) : null);
  }
  function C_confirm() { return SDK.components && SDK.components.ConfirmDialog; }

  // --- settings

  function Switch(props) {
    return h("button", { id: props.id, type: "button", role: "switch", "aria-checked": !!props.on, "aria-label": props.label, "aria-describedby": props["aria-describedby"],
      className: "poly-switch" + (props.on ? " poly-switch-on" : ""), onClick: function () { props.onChange(!props.on); } },
      h("span", { className: "poly-switch-knob" }));
  }

  /** A setting: its label names the control with the same id, and its help and error describe it. */
  function Field(props) {
    const help = props.id + "-help", error = props.id + "-error";
    const describedBy = [props.help ? help : null, props.error ? error : null].filter(Boolean).join(" ") || undefined;
    return h("div", { className: "poly-field" },
      h("div", { className: "poly-field-text" },
        h("label", { className: "poly-field-label", htmlFor: props.id }, props.label),
        props.help ? h("div", { id: help, className: "poly-field-help" }, props.help) : null,
        props.error ? h("div", { id: error, className: "poly-field-error", role: "alert" }, props.error) : null),
      h("div", { className: "poly-field-control" }, React.Children.map(props.children, function (child) {
        return React.isValidElement(child) ? React.cloneElement(child, { "aria-describedby": describedBy }) : child;
      })));
  }

  function NumberInput(props) {
    return h("input", { id: props.id, type: "number", className: "poly-input poly-input-num", value: props.value == null ? "" : props.value,
      min: props.min, max: props.max, step: props.step || 1, "aria-describedby": props["aria-describedby"],
      onChange: function (e) { const v = e.target.value; props.onChange(v === "" ? null : Number(v)); } });
  }

  function Choice(props) {
    return h("select", { id: props.id, className: "poly-input", value: props.value == null ? "" : props.value,
      "aria-describedby": props["aria-describedby"], onChange: function (e) { props.onChange(e.target.value); } },
      props.options.map(function (o) { const v = Array.isArray(o) ? o[0] : o, l = Array.isArray(o) ? o[1] : o; return h("option", { key: v, value: v }, l); }));
  }

  /** A list whose rows slide to their new place when the order changes (FLIP). */
  function useFlip(keys) {
    const refs = useRef({}), last = useRef({});
    React.useLayoutEffect(function () {
      const now = {};
      Object.keys(refs.current).forEach(function (k) { const el = refs.current[k]; if (el) now[k] = el.getBoundingClientRect().top; });
      if (!REDUCED) Object.keys(now).forEach(function (k) {
        const el = refs.current[k], before = last.current[k];
        if (el && before != null && before !== now[k]) {
          el.style.transition = "none";
          el.style.transform = "translateY(" + (before - now[k]) + "px)";
          void el.offsetHeight;  // the browser takes the old place first, so the slide has a start
          requestAnimationFrame(function () { el.style.transition = "transform 0.3s cubic-bezier(0.22, 1, 0.36, 1)"; el.style.transform = ""; });
        }
      });
      last.current = now;
    }, [keys.join("|")]);
    return function (k) { return function (el) { refs.current[k] = el; }; };
  }

  function RouteList(props) {
    const slots = props.slots, local = props.isLocal;
    const ref = useFlip(slots);
    const [adding, setAdding] = useState("");
    const free = props.options.filter(function (o) { return slots.indexOf(o) < 0; });
    function move(i, by) {
      const next = slots.slice(), j = i + by;
      if (j < 0 || j >= next.length) return;
      const t = next[i]; next[i] = next[j]; next[j] = t;
      props.onChange(next);
    }
    return h("div", { className: "poly-route" },
      h("div", { className: "poly-route-head" }, h("strong", null, props.name), h("span", { className: "poly-muted" }, props.name === "simple" ? " then the models of complex" : "")),
      h("ol", { className: "poly-route-list" }, slots.map(function (s, i) {
        return h("li", { key: s, ref: ref(s), className: "poly-route-item" },
          h("span", { className: "poly-route-n" }, i + 1),
          h(Where, { local: local(s) }),
          h("span", { className: "poly-mono poly-route-slot" }, s),
          h("span", { className: "poly-route-buttons" },
            h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Move " + s + " up", disabled: i === 0, onClick: function () { move(i, -1); } }, "↑"),
            h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Move " + s + " down", disabled: i === slots.length - 1, onClick: function () { move(i, 1); } }, "↓"),
            h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Remove " + s, disabled: slots.length === 1, onClick: function () { props.onChange(slots.filter(function (x) { return x !== s; })); } }, "×")));
      })),
      free.length ? h("div", { className: "poly-route-add" },
        h("select", { className: "poly-input", value: adding, "aria-label": "Model to add to " + props.name, onChange: function (e) { setAdding(e.target.value); } },
          h("option", { value: "" }, "Add a model…"), free.map(function (o) { return h("option", { key: o, value: o }, o); })),
        h(Button, { disabled: !adding, onClick: function () { props.onChange(slots.concat([adding])); setAdding(""); } }, "Add")) : null);
  }

  function Chips(props) {
    const [text, setText] = useState("");
    const id = "poly-chips-" + props.name;
    function add() { const v = text.trim(); if (v && props.value.indexOf(v) < 0) props.onChange(props.value.concat([v])); setText(""); }
    return h("div", { className: "poly-chipedit" },
      h("ul", { className: "poly-chiplist" }, props.value.map(function (v) {
        return h("li", { key: v }, h("span", { className: "poly-chipedit-item" }, v,
          h("button", { type: "button", "aria-label": "Remove " + v, onClick: function () { props.onChange(props.value.filter(function (x) { return x !== v; })); } }, "×")));
      })),
      h("div", { className: "poly-route-add" },
        h("input", { id: props.id, className: "poly-input", list: id, value: text, placeholder: props.placeholder || "Add…",
          "aria-label": props.label, "aria-describedby": props["aria-describedby"],
          onChange: function (e) { setText(e.target.value); }, onKeyDown: function (e) { if (e.key === "Enter") { e.preventDefault(); add(); } } }),
        props.suggestions ? h("datalist", { id: id }, props.suggestions.map(function (s) { return h("option", { key: s, value: s }); })) : null,
        h(Button, { disabled: !text.trim(), onClick: add }, "Add")));
  }

  /** JSON with its keys sorted, so two values compare equal whatever order the server sent their keys in. */
  function stable(value) {
    return JSON.stringify(value, function (k, v) {
      return v && typeof v === "object" && !Array.isArray(v) ? Object.keys(v).sort().reduce(function (o, key) { o[key] = v[key]; return o; }, {}) : v;
    });
  }

  /** One settings card: keeps its own draft, saves only the keys that changed, and shows saving and saved. */
  function Section(props) {
    const [draft, setDraft] = useState(props.values);
    const [state, setState] = useState({ phase: "idle", error: null, field: null });
    const base = useRef(stable(props.values));
    const saved = useRef({});
    const values = stable(props.values);
    useEffect(function () {  // new values from the server: take them, except the keys edited here and not saved yet
      const before = JSON.parse(base.current), justSaved = saved.current;
      setDraft(function (d) {
        const next = Object.assign({}, props.values);
        Object.keys(d).forEach(function (k) { if (!(k in justSaved) && stable(d[k]) !== stable(before[k])) next[k] = d[k]; });
        return next;
      });
      base.current = values;
      saved.current = {};
    }, [values]);
    const dirty = stable(draft) !== base.current;
    function set(key, value) { setDraft(function (d) { const n = Object.assign({}, d); n[key] = value; return n; }); if (state.phase === "saved") setState({ phase: "idle" }); }
    function save() {
      const before = JSON.parse(base.current), changed = {};
      Object.keys(draft).forEach(function (k) { if (stable(draft[k]) !== stable(before[k])) changed[k] = draft[k]; });
      setState({ phase: "saving", error: null, field: null });
      api("/settings/" + props.section, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(changed) }).then(function (res) {
        saved.current = changed;  // these take the server's form, which may differ from what was typed
        setState({ phase: "saved", error: null, field: null });
        props.onSaved(res.view);
      }, function (e) {
        let body = e && e.body;
        if (typeof body === "string") { try { body = JSON.parse(body); } catch (x) { body = null; } }
        const detail = body && typeof body.detail === "object" ? body.detail : null;
        setState({ phase: "idle", error: (detail && detail.message) || message(e), field: detail && detail.field });
      });
    }
    return h(Card, { title: props.title, className: "poly-settings-card" + (dirty ? " poly-dirty" : ""),
      extra: h("span", { className: "poly-applies" }, props.applies) },
      props.render(draft, set, state.field),
      h(Problem, { text: state.error }),
      h("div", { className: "poly-save-row" },
        h(Button, { className: "poly-save" + (state.phase === "saved" ? " poly-save-done" : ""), disabled: !dirty || state.phase === "saving", onClick: save, "aria-live": "polite" },
          state.phase === "saving" ? "Saving…" : state.phase === "saved" && !dirty ? h("span", { className: "poly-check" }, "✓ Saved") : "Save"),
        h(Button, { className: "poly-ghost", disabled: !dirty || state.phase === "saving", onClick: function () { setDraft(JSON.parse(base.current)); setState({ phase: "idle" }); } }, "Revert")));
  }

  function Settings() {
    const [data, setData] = useState(null);
    const [error, setError] = useState(null);
    useEffect(function () { api("/settings").then(setData, function (e) { setError(message(e)); }); }, []);
    if (error) return h(Problem, { text: error });
    if (!data) return h(Card, { title: "Settings" }, h(Empty, null, "Loading…"));
    const r = data.router, pm = data.polymetis, mem = data.memory, rv = r.values || {};
    const localUp = {}; (r.upstreams || []).forEach(function (u) { localUp[u.name] = u.local; });
    function isLocal(slot) { const up = slot.slice(0, slot.indexOf("/")), m = slot.slice(slot.indexOf("/") + 1); return !!localUp[up] && !/(^|[:-])cloud$/.test(m); }
    const routeNames = Object.keys(rv.routes || {});
    return h("div", { className: "poly-stack" },
      !r.values ? h(Problem, { text: r.problem }) : r.problem ? h(Problem, { text: "The router's settings have an error, so it runs on its defaults: " + r.problem }) : null,
      // each card gets only the keys it edits: a save sends those that changed, so cards never undo each other
      r.values ? h(Section, { section: "router", title: "Routes", applies: "From the next turn", onSaved: setData,
        values: { routes: rv.routes, default_route: rv.default_route, channel_hints: rv.channel_hints, classifier: rv.classifier },
        render: function (d, set, bad) {
          return h("div", { className: "poly-form" },
            h("div", { className: "poly-routes" }, Object.keys(d.routes).map(function (name) {
              return h(RouteList, { key: name, name: name, slots: d.routes[name], options: r.slots, isLocal: isLocal,
                onChange: function (next) { const routes = Object.assign({}, d.routes); routes[name] = next; set("routes", routes); } });
            })),
            h(Field, { id: "poly-default-route", label: "Default route", help: "When the classifier is off or gives no answer.", error: bad === "default_route" ? "Pick a route that exists" : null },
              h(Choice, { id: "poly-default-route", value: d.default_route, options: routeNames, onChange: function (v) { set("default_route", v); } })),
            h(Field, { id: "poly-classifier", label: "Classifier", help: "Picks simple or complex per turn. A cloud classifier sees up to 2,000 characters of the message, never its recalled memory." },
              h("div", { className: "poly-inline" },
                h(Choice, { id: "poly-classifier", value: d.classifier ? d.classifier.model : "", options: [["", "Off: always the default route"]].concat(r.slots.map(function (s) { return [s, s]; })),
                  onChange: function (v) { set("classifier", v ? { model: v, max_tokens: d.classifier ? d.classifier.max_tokens : 16, timeout_s: d.classifier ? d.classifier.timeout_s : 8 } : null); } }),
                d.classifier ? h("label", { className: "poly-inline-label" }, "timeout s ", h(NumberInput, { value: d.classifier.timeout_s, min: 1, max: 60, step: 0.5, onChange: function (v) { set("classifier", Object.assign({}, d.classifier, { timeout_s: v })); } })) : null)),
            h(Field, { id: "poly-hints", label: "Channel hints", help: "Turns from these platforms take this route and skip the classifier." },
              h(Hints, { id: "poly-hints", value: d.channel_hints, platforms: r.platforms, routes: routeNames, onChange: function (v) { set("channel_hints", v); } })));
        } }) : null,
      r.values ? h(Section, { section: "router", title: "Router", applies: "From the next turn", onSaved: setData,
        values: { show_steps: rv.show_steps, save_traces: rv.save_traces, cloud_window_default: rv.cloud_window_default, context_windows: rv.context_windows },
        render: function (d, set) {
          return h("div", { className: "poly-form" },
            h(Field, { id: "poly-steps", label: "Show the router's steps", help: "As the reasoning of each reply: how the turn got its route and which model answered." },
              h(Switch, { id: "poly-steps", label: "Show the router's steps", on: d.show_steps, onChange: function (v) { set("show_steps", v); } })),
            h(Field, { id: "poly-traces", label: "Routing log", help: "One line per request, without message text, for this tab. At most about 10 MB." },
              h(Switch, { id: "poly-traces", label: "Routing log", on: d.save_traces, onChange: function (v) { set("save_traces", v); } })),
            (r.upstreams || []).map(function (u) {
              return h(Field, { key: u.name, id: "poly-window-" + u.name, label: "Context window of " + u.name,
                help: (u.local ? "Local" : "Cloud") + " · " + u.base_url + (u.api_key_env ? " · key " + u.api_key_env : "") + (u.local ? ". 0 sends it nothing." : ". 0 means the default below.") },
                h(NumberInput, { id: "poly-window-" + u.name, value: d.context_windows[u.name], min: 0, max: 10000000, step: 1024, onChange: function (v) { const w = Object.assign({}, d.context_windows); w[u.name] = v || 0; set("context_windows", w); } }));
            }),
            h(Field, { id: "poly-cloud-window", label: "Window of a cloud model without one", help: "Hermes needs at least 64,000 tokens." },
              h(NumberInput, { id: "poly-cloud-window", value: d.cloud_window_default, min: 64000, max: 10000000, step: 1000, onChange: function (v) { set("cloud_window_default", v); } })),
            h("p", { className: "poly-muted poly-small" }, "Where an upstream is and which key it uses change only in config.yaml: from here a save could send a key elsewhere."));
        } }) : null,
      h(Section, { section: "memory", title: "Memory", applies: "From the next turn", onSaved: setData, values: mem.provider === "holographic" ? mem.values : { memory_to_cloud: mem.values.memory_to_cloud },
        render: function (d, set) {
          return h("div", { className: "poly-form" },
            h(Field, { id: "poly-memory-cloud", label: "Stored memories and cloud models", help: d.memory_to_cloud === "strip" ? "Recalled memory and memory tool results stay on this machine; MEMORY.md and USER.md still go along." : "Cloud models get recalled memory and memory tool results." },
              h(Choice, { id: "poly-memory-cloud", value: d.memory_to_cloud, options: [["strip", "Keep them on this machine"], ["allow", "Send them along"]], onChange: function (v) { set("memory_to_cloud", v); } })),
            "prefetch_max_tokens" in d ? h(Field, { id: "poly-recall", label: "Recall per turn, in tokens", help: "Holographic's budget. 0 means no limit; local models may then have to leave recall out." },
              h(NumberInput, { id: "poly-recall", value: d.prefetch_max_tokens, min: 0, max: 20000, step: 100, onChange: function (v) { set("prefetch_max_tokens", v || 0); } })) : null);
        } }),
      h(Section, { section: "polytropos", title: "This machine", applies: "From the next turn", onSaved: setData, values: data.polytropos.values,
        render: function (d, set) {
          return h("div", { className: "poly-form" },
            h(Field, { id: "poly-guard", label: "Pause local turns under memory pressure", help: "A local model at high memory pressure can freeze this machine." },
              h(Switch, { id: "poly-guard", label: "Pause local turns under memory pressure", on: d.guard_hook, onChange: function (v) { set("guard_hook", v); } })),
            h(Field, { id: "poly-awake", label: "Keep the machine awake during a turn", help: "For two hours at most." },
              h(Switch, { id: "poly-awake", label: "Keep the machine awake during a turn", on: d.awake, onChange: function (v) { set("awake", v); } })));
        } }),
      pm.installed ? h(Section, { section: "polymetis", title: "Polymetis", applies: "Mostly from the next session; an ablation after a gateway restart", onSaved: setData, values: pm.values,
        render: function (d, set, bad) {
          return h("div", { className: "poly-form" },
            h(Field, { id: "poly-apply-tips", label: "Give strong models a tip", help: "One or two relevant skills, named in the turn. Off is shadow mode: deciding and logging only." },
              h(Switch, { id: "poly-apply-tips", label: "Tips", on: d.apply.indexOf("tips") >= 0, onChange: function (v) { set("apply", v ? d.apply.concat(["tips"]) : d.apply.filter(function (x) { return x !== "tips"; })); } })),
            h(Field, { id: "poly-apply-local", label: "Smaller requests for local models", help: "Local models behind the router get only the tools below and the chosen skills." },
              h(Switch, { id: "poly-apply-local", label: "Local tools", on: d.apply.indexOf("local_tools") >= 0, onChange: function (v) { set("apply", v ? d.apply.concat(["local_tools"]) : d.apply.filter(function (x) { return x !== "local_tools"; })); } })),
            h(Field, { id: "poly-min-score", label: "Least match for a tip", help: "Below this score a turn gets no skill at all.", error: bad === "min_score" ? "From 0 to 1000" : null },
              h(NumberInput, { id: "poly-min-score", value: d.min_score, min: 0, max: 1000, step: 0.5, onChange: function (v) { set("min_score", v); } })),
            h(Field, { id: "poly-max-tips", label: "Skills per tip" },
              h(NumberInput, { id: "poly-max-tips", value: d.max_tips, min: 0, max: 5, onChange: function (v) { set("max_tips", v); } })),
            h(Field, { id: "poly-pin", label: "Always offer", help: "Pinned skills come first." },
              h(Chips, { id: "poly-pin", name: "pin", label: "Skill to pin", value: d.pin, suggestions: pm.skills, onChange: function (v) { set("pin", v); } })),
            h(Field, { id: "poly-block", label: "Never offer", help: "Blocked skills leave the index from the next turn." },
              h(Chips, { id: "poly-block", name: "block", label: "Skill to block", value: d.block, suggestions: pm.skills, onChange: function (v) { set("block", v); } })),
            h(Field, { id: "poly-local-tools", label: "Tools for local models" },
              h(Chips, { id: "poly-local-tools", name: "local_tools", label: "Tool", value: d.local_tools, onChange: function (v) { set("local_tools", v); } })),
            h(Field, { id: "poly-levels", label: "Level per platform", help: "none: no skills; lean: a short list; full: Hermes's own." },
              h(Hints, { id: "poly-levels", value: d.platform_levels, platforms: pm.platforms, routes: pm.levels, onChange: function (v) { set("platform_levels", v); } })),
            h(Field, { id: "poly-log", label: "Log Polymetis's choices", help: "Needed for the Skills view." },
              h(Switch, { id: "poly-log", label: "Log", on: d.log, onChange: function (v) { set("log", v); } })));
        } }) : null);
  }

  function Hints(props) {
    const entries = Object.entries(props.value || {});
    const [platform, setPlatform] = useState("");
    const free = props.platforms.filter(function (p) { return !(p in (props.value || {})); });
    function update(k, v) { const n = Object.assign({}, props.value); if (v == null) delete n[k]; else n[k] = v; props.onChange(n); }
    return h("div", { className: "poly-hints" },
      entries.map(function (e) {
        return h("div", { key: e[0], className: "poly-hint" }, h("span", { className: "poly-mono" }, e[0]),
          h(Choice, { value: e[1], options: props.routes, onChange: function (v) { update(e[0], v); } }),
          h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Remove " + e[0], onClick: function () { update(e[0], null); } }, "×"));
      }),
      h("div", { className: "poly-route-add" },
        h("select", { id: props.id, className: "poly-input", value: platform, "aria-label": "Platform to add", "aria-describedby": props["aria-describedby"], onChange: function (e) { setPlatform(e.target.value); } },
          h("option", { value: "" }, "Add a platform…"), free.map(function (p) { return h("option", { key: p, value: p }, p); })),
        h(Button, { disabled: !platform, onClick: function () { update(platform, props.routes[0]); setPlatform(""); } }, "Add")));
  }

  // --- the page

  const VIEWS = [["overview", "Overview"], ["log", "Routing log"], ["models", "Models"], ["quota", "Quota"], ["skills", "Skills"], ["memory", "Memory"], ["settings", "Settings"]];

  function remembered() { try { return sessionStorage.getItem("poly-view"); } catch (e) { return null; } }
  function remember(name) { try { sessionStorage.setItem("poly-view", name); } catch (e) { /* storage off */ } }

  function Page() {
    // Hermes drops the hash when it adds ?profile=, so the view also lives in sessionStorage
    const initial = (location.hash || "").replace("#", "") || remembered();
    const [view, setView] = useState(VIEWS.some(function (v) { return v[0] === initial; }) ? initial : "overview");
    const [focus, setFocus] = useState(null);
    const status = usePoll("/status", 15000);
    const summary = usePoll("/summary?days=7", 30000);
    function go(name) {
      setView(name);
      remember(name);
    }
    function openRow(row) { setFocus(row); go("log"); }
    const s = status.data, router = (s && s.router) || {};
    return h("div", { className: "poly poly-page" },
      h("div", { className: "poly-head" },
        h("div", null,  // Hermes shows the tab's label as the page title
          h("p", { className: "poly-sub" },
            s ? [router.version ? "router " + router.version : "no router", s.versions && s.versions.polytropos ? "pack " + s.versions.polytropos : null,
              router.memory_mode ? "memory: " + router.memory_mode : null, "updated " + ago(s.time)].filter(Boolean).join(" · ") : "Loading…")),
        h("nav", { className: "poly-nav", "aria-label": "Polytropos views" }, VIEWS.map(function (v) {
          return h("button", { key: v[0], type: "button", className: "poly-nav-item" + (view === v[0] ? " poly-nav-on" : ""), "aria-current": view === v[0] ? "page" : undefined, onClick: function () { go(v[0]); } }, v[1]);
        }))),
      h(Problem, { text: status.error }),
      h("div", { className: "poly-view", key: view },
        view === "overview" ? h(Overview, { status: s, summary: summary.data, go: go, openRow: openRow, reload: status.reload }) :
        view === "log" ? h(RoutingLog, { focus: focus }) :
        view === "models" ? h(Models) :
        view === "quota" ? h(Quota) :
        view === "settings" ? h(Settings) :
        view === "memory" ? h(Memory) :
        h(Skills)));
  }

  // --- cards on Hermes's own pages

  function tabHref() { return "polytropos" + location.search; }

  function AnalyticsCard() {
    const s = usePoll("/summary?days=7", 60000);
    const d = s.data;
    if (!d) return null;
    const week = (d.series || []).reduce(function (a, x) { return { local: a.local + x.local, cloud: a.cloud + x.cloud }; }, { local: 0, cloud: 0 });
    return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polytropos routing, last 7 days",
      extra: h("a", { className: "poly-link", href: tabHref() }, "Open Polytropos ", h(Icon, { name: "arrow" })) },
      h("p", { className: "poly-muted" }, "Hermes counts every turn as the model auto. This is where those turns went."),
      h(Split, { local: week.local, cloud: week.cloud }),
      h(Week, { series: d.series })));
  }

  function SkillsCard() {
    const s = usePoll("/skills", 60000);
    const d = s.data;
    if (!d || !d.installed) return null;
    const tips = d.tips || { turns: 0, hits: 0 };
    return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polymetis skill choices",
      extra: h("a", { className: "poly-link", href: tabHref(), onClick: function () { remember("skills"); } }, "Details ", h(Icon, { name: "arrow" })) },
      h("p", { className: "poly-muted" }, (d.apply || []).length ? "Applies " + d.apply.join(" and ") + "." : "Shadow mode: deciding and logging only."),
      h("div", { className: "poly-stats" },
        h(Stat, { value: d.records || 0, label: "decisions, 30 days" }),
        h(Stat, { value: tips.turns ? pct(tips.hits, tips.turns) + "%" : "—", label: "tips used" }),
        h(Stat, { value: (d.unused || []).length, label: "never used" }))));
  }

  function HeaderStatus() {
    const s = usePoll("/status", 60000);
    const d = s.data;
    if (!d) return null;
    const fl = d.freellmapi || {}, g = d.guard || {};
    const state = !fl.running ? "bad" : !fl.healthy || g.allowed === false ? "warn" : "ok";
    const text = state === "ok" ? "Polytropos: FreeLLMAPI healthy, local models may run" :
      !fl.running ? "Polytropos: FreeLLMAPI is not running" : "Polytropos: " + (!fl.healthy ? "FreeLLMAPI is not ready" : "local turns paused, " + g.reason);
    return h("a", { className: "poly poly-header-pill", href: tabHref(), title: text, "aria-label": text }, h(Dot, { state: state }), "poly");
  }

  const P = window.__HERMES_PLUGINS__;
  P.register("polytropos", Page);
  if (P.registerSlot) {
    P.registerSlot("polytropos", "analytics:top", AnalyticsCard);
    P.registerSlot("polytropos", "skills:top", SkillsCard);
    P.registerSlot("polytropos", "header-right", HeaderStatus);
  }
})();
