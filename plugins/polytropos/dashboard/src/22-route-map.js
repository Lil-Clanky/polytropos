// --- the route map: the way a turn takes through its route, drawn as it happens and replayed when a finished turn
// opens; one component for both (docs/dev/live-ui.md). LiveModelOfTurn makes its model from a live turn object
// (docs/dev/live.md), LiveModelOfLines from the trace lines of one turn. It uses only h, the hooks and 12-format.js,
// so the Desktop can share this file.

const LiveGeometry = {  // px: a stop's column, the height of the line, how far a model passed over bends away, and from where
  full: { col: 150, y: 12, drop: 34, lead: 46, r: 5 },
  mini: { col: 22, y: 7, drop: 8, lead: 9, r: 3 },
};
const LiveBranches = { skip: true, fail: true, hop: true };  // stops that bend away from the line
const LiveFailWords = { "connection refused": "not running (connection refused)", "timed out": "timed out",
  guard_stop: "the memory guard stopped it", "broken tool call": "broke a tool call", "no finish reason": "ended without a finish reason" };
const LiveHopWords = { rate_limited: "rate limited", timeout: "timed out", context_too_large: "request too large",
  upstream_error: "provider error", auth_error: "key refused" };

function LiveNumber(v) { return typeof v === "number" && isFinite(v) ? v : null; }
function LiveObject(v) { return v && typeof v === "object" && !Array.isArray(v) ? v : {}; }
function LiveList(v) { return Array.isArray(v) ? v : []; }
function LiveFailText(why) { return LiveFailWords[why] || (typeof why === "string" && why ? why : "failed"); }
function LiveHopText(why) { return LiveHopWords[why] || (typeof why === "string" && why ? why.replace(/_/g, " ") : "failed"); }
// upstream/model; FreeLLMAPI may name a model without its provider, and a fusion label (fusion(a+b -> c)) is one name
function LivePlain(slot) { return slot.indexOf("/") > 0 && slot.indexOf("(") < 0; }
function LiveModelName(slot) { return typeof slot === "string" && slot ? (LivePlain(slot) ? modelOf(slot) : slot) : "unknown model"; }
function LiveUpstream(slot) { return typeof slot === "string" && LivePlain(slot) ? upstreamOf(slot) : ""; }
/** FreeLLMAPI's X-Routed-Via when no model answered: its cache, or its answer to an earlier try of the request. */
function LiveViaWord(via) { return via === "cache" ? "FreeLLMAPI's cache" : via === "idempotency" ? "FreeLLMAPI's replay of an earlier answer" : null; }
function LiveWhereWord(local) { return local === true ? "locally" : local === false ? "in the cloud" : ""; }
function LiveLower(text) { return text.charAt(0).toLowerCase() + text.slice(1); }

/** A new stop of a request. Its id stays while the turn grows, so a stop that is drawn is not drawn again. */
function LivePush(req, stop) {
  stop.id = req.index + "." + req.stops.length;
  req.stops.push(stop);
  return stop;
}

/** The newest try of `slot` in a request, else its newest try of any model. */
function LiveTried(req, slot) {
  let any = null;
  for (let i = req.stops.length - 1; i >= 0; i--) {
    const s = req.stops[i];
    if (s.kind !== "model") continue;
    if (s.slot === slot) return s;
    if (!any) any = s;
  }
  return any;
}

/** FreeLLMAPI's own attempts behind its model auto, and what answered there. One rule for a live turn and a replay:
    any via but the model asked, unless that model is on this machine, whose servers name none. */
function LiveHops(req, d, from, local, t) {
  const hops = LiveList(d.hops).slice(0, 10);
  hops.forEach(function (hop) {
    hop = LiveObject(hop);
    LivePush(req, { kind: "hop", slot: typeof hop.model === "string" ? hop.model : null, why: hop.why, ms: LiveNumber(hop.ms), t: t });
  });
  const more = (LiveNumber(d.hops_total) || 0) - hops.length;
  if (more > 0) LivePush(req, { kind: "hop", slot: null, more: more, t: t });
  if (typeof d.via === "string" && d.via && d.via !== from && local !== true) {
    LivePush(req, { kind: "via", slot: d.via, local: LiveViaWord(d.via) ? null : false, from: from, t: t });
  }
}

/** The route model of a live turn object: the turn's decision, then each request's stops in order and its end. */
function LiveModelOfTurn(turn) {
  const m = { turn: turn.turn, session: turn.session || null, platform: turn.platform || null, started: LiveNumber(turn.started),
    running: turn.running === true, tier: turn.tier || null, reason: turn.reason || null, usage: turn.usage || null,
    duration_ms: LiveNumber(turn.duration_ms), decision: null, requests: [] };
  let req = null;
  LiveList(turn.steps).forEach(function (s) {
    if (!s || typeof s !== "object") return;
    const d = LiveObject(s.detail), t = LiveNumber(s.t_ms);
    if (s.kind === "started" || !req) {  // each request starts with started; the oldest steps may be gone (200 kept)
      req = { index: m.requests.length, at: t || 0, stops: [], end: null };
      m.requests.push(req);
      if (s.kind === "started") return;
    }
    if (s.kind === "classifying") {
      if (!m.decision || m.decision.state !== "done") m.decision = { state: "running", slot: s.slot || null, t: t };
    } else if (s.kind === "decided") {
      m.decision = { state: "done", tier: d.tier || m.tier, reason: d.reason || m.reason, classifier_ms: LiveNumber(d.classifier_ms),
        model: d.model || null, why: s.why || null, slot: m.decision ? m.decision.slot : null, t: t };
    } else if (s.kind === "skip") {
      const tried = req.stops[req.stops.length - 1];  // fresh memory readings can refuse a model right after trying it
      if (tried && tried.kind === "model" && tried.slot === s.slot) Object.assign(tried, { kind: "skip", why: s.why, detail: d });
      else LivePush(req, { kind: "skip", slot: s.slot, local: s.local, why: s.why, detail: d, t: t });
    } else if (s.kind === "trying") {
      LivePush(req, { kind: "model", slot: s.slot, local: s.local, detail: d, t: t });
    } else if (s.kind === "routed") {
      LiveHops(req, d, s.slot, s.local, t);
    } else if (s.kind === "failed" && !d.end) {
      const tried = LiveTried(req, s.slot);
      if (tried) {
        Object.assign(tried, { kind: "fail", why: s.why, ms: LiveNumber(d.ms) });
        req.stops.slice(req.stops.indexOf(tried)).forEach(function (v) { if (v.kind === "via") Object.assign(v, { kind: "fail", why: s.why }); });
      }
    } else if (s.kind === "waiting") {
      LivePush(req, { kind: "wait", why: s.why, seconds: LiveNumber(d.seconds), t: t });
    } else if (s.kind === "thinking" || s.kind === "answering") {
      LivePush(req, { kind: s.kind, slot: s.slot, local: s.local, t: t });
    } else if (s.kind === "done" || s.kind === "cut" || s.kind === "stopped" || s.kind === "failed") {
      req.end = { kind: s.kind, slot: s.slot || null, local: s.local, why: s.why || null, t: t, duration_ms: LiveNumber(d.duration_ms),
        usage: d.usage || null, pressure: d.pressure || null };
    }  // a kind of a newer router: left out
  });
  return LiveSettle(m);
}

/** The route model of a turn from its trace lines, oldest first: one request per line. A line is written when its
    request ends, so a request started `duration_ms` before its `time`. */
function LiveModelOfLines(lines) {
  const first = lines[0], last = lines[lines.length - 1];
  function begin(r) { return (LiveNumber(r.time) || 0) - (LiveNumber(r.duration_ms) || 0) / 1000; }
  const m = { turn: first.turn || null, session: first.session || null, platform: first.platform || null, started: begin(first),
    running: false, tier: last.tier || null, reason: last.reason || null, usage: null, duration_ms: null, requests: [],
    decision: { state: "done", tier: first.tier || null, reason: first.reason || null, classifier_ms: LiveNumber(first.classifier_ms),
      why: first.classifier_why || null, model: first.model && first.model !== "auto" ? first.model : null } };
  let tin = 0, tout = 0, counted = false;
  lines.forEach(function (r) {
    const at = Math.max(0, Math.round((begin(r) - m.started) * 1000));
    const req = { index: m.requests.length, at: at, stops: [], end: null };
    const tried = [];
    LiveList(r.skipped).forEach(function (s, i) {
      s = LiveObject(s);
      tried.push({ kind: "skip", slot: s.slot, why: s.why, detail: { need: s.need, window: s.window }, t: LiveNumber(s.t), n: i });
    });
    LiveList(r.failed).forEach(function (f, i) {
      f = LiveObject(f);
      tried.push({ kind: "fail", slot: f.slot, why: f.why, ms: LiveNumber(f.ms), t: LiveNumber(f.t), n: 100 + i });
    });
    // in the order the router went, when the line says when (its t); else as it lists them, passed over first
    if (tried.every(function (e) { return e.t != null; })) tried.sort(function (a, b) { return a.t - b.t || a.n - b.n; });
    tried.forEach(function (e) { e.t = e.t != null ? at + e.t : null; LivePush(req, e); });
    const ttft = LiveNumber(r.ttft_ms), think = LiveNumber(r.thinking_ms), took = LiveNumber(r.duration_ms);
    if (r.slot) {
      LivePush(req, { kind: "model", slot: r.slot, local: typeof r.local === "boolean" ? r.local : null,
        detail: { memory: r.memory || null, ponytail: r.ponytail || null }, t: null });
      LiveHops(req, { hops: r.hops, hops_total: r.hops_total, via: r.served_by }, r.slot, r.local, null);
      if (ttft != null && think) LivePush(req, { kind: "thinking", t: at + ttft - think, until: at + ttft });
      if (ttft != null) LivePush(req, { kind: "answering", t: at + ttft, until: took != null ? at + took : null });
    }
    req.end = { kind: r.ended || (r.slot ? "done" : "failed"), slot: r.slot || null, local: typeof r.local === "boolean" ? r.local : null,
      why: r.ended_why || r.error || null, t: took != null ? at + took : null, duration_ms: took, usage: r.usage || null,
      tokens_est: LiveNumber(r.tokens_est), pressure: r.pressure || null, retried: !!r.retried, shaped: r.shaped || null };
    if (r.usage && typeof r.usage.in === "number") { tin += r.usage.in; tout += LiveNumber(r.usage.out) || 0; counted = true; }
    m.requests.push(req);
  });
  m.usage = counted ? { in: tin, out: tout } : null;
  m.duration_ms = Math.max(0, Math.round(((LiveNumber(last.time) || 0) - m.started) * 1000));
  return LiveSettle(m);
}

/** What a model knows once its stops are in: the model that answers each request (it lights up at its first chunk,
    or at the end without a stream), when each stop ended, and the stop that runs now. */
function LiveSettle(m) {
  if (!m.decision) m.decision = m.tier ? { state: "done", tier: m.tier, reason: m.reason } : { state: m.running ? "waiting" : "none" };
  m.requests.forEach(function (req) {
    const end = req.end, spoke = req.stops.some(function (s) { return s.kind === "thinking" || s.kind === "answering"; });
    if ((end && (end.kind === "done" || end.kind === "cut")) || spoke) {  // stopped before a word: nobody answered
      for (let i = req.stops.length - 1; i >= 0; i--) {
        const s = req.stops[i];
        if (s.kind === "via" || (s.kind === "model" && (!end || !end.slot || s.slot === end.slot))) { s.lit = true; break; }
      }
    }
    req.stops.forEach(function (s, i) {
      if (s.until != null) return;
      const next = req.stops[i + 1];
      s.until = next && next.t != null ? next.t : end && end.t != null ? end.t : null;
    });
  });
  const last = m.requests[m.requests.length - 1];
  m.current = m.running && (!last || !last.end) ? (last && last.stops.length ? last.stops[last.stops.length - 1].id : "route") : null;
  return m;
}

/** The model that answers the newest request (lit), else null. */
function LiveAnswerOf(m) {
  const req = m.requests[m.requests.length - 1];
  return req ? req.stops.filter(function (s) { return s.lit; })[0] || null : null;
}

function LiveAnswerName(stop) { return stop.kind === "via" ? LiveViaWord(stop.slot) || stop.slot : LiveModelName(stop.slot); }

/** How the turn got its route, in words. */
function LiveReasonText(dec) {
  const r = dec.reason || "";
  if (r === "classifier") return "classifier" + (dec.classifier_ms != null ? " · " + seconds(dec.classifier_ms) : "");
  if (r === "classifier_error") return "the classifier gave no answer" + (dec.why ? ": " + dec.why : "");
  if (r.indexOf("hint:") === 0) return "channel hint: " + r.slice(5);
  if (r.indexOf("model:") === 0) return "Hermes asked for the model " + r.slice(6);
  return dec.why === "routes identical" ? "default route; every route starts alike" : "default route";
}

/** What the turn does now, or how its newest request ended: "Thinking on qwen3:8b locally". */
function LivePhaseWords(m) {
  const req = m.requests[m.requests.length - 1], answer = LiveAnswerOf(m);
  const on = function (s) { return s ? " on " + LiveAnswerName(s) + (s.local != null ? " " + LiveWhereWord(s.local) : "") : ""; };
  if (!req) return m.running ? "Starting" : "Nothing recorded";
  if (req.end) {
    const e = req.end;
    if (e.kind === "done") return answer ? "Answered by " + LiveAnswerName(answer) + (answer.local != null ? " " + LiveWhereWord(answer.local) : "") : "Done";
    if (e.kind === "cut") return "Cut off" + (e.why ? ": " + LiveFailText(e.why) : "");
    if (e.kind === "stopped") return "Stopped by Hermes";
    return "No model took it" + (e.why ? ": " + LiveFailText(e.why) : "");
  }
  if (!m.running) return "Ended without a word from the router";
  const s = req.stops[req.stops.length - 1];
  if (!s) {
    const dec = m.decision;
    return dec.state === "running" ? "Classifying the request" : dec.state === "done" && dec.tier ? "Sending it on the " + dec.tier + " route" : "Choosing a route";
  }
  if (s.kind === "model") return "Trying " + LiveModelName(s.slot) + (s.local != null ? " " + LiveWhereWord(s.local) : "");
  if (s.kind === "via") return "Waiting for " + LiveAnswerName(s) + (LiveViaWord(s.slot) ? "" : " through FreeLLMAPI");
  if (s.kind === "wait") return "Waiting for a model to take the connection";
  if (s.kind === "thinking") return "Thinking" + on(answer);
  if (s.kind === "answering") return "Answering" + on(answer);
  return "Trying the next model";
}

/** The route of the newest request in one line, for a strip: "complex route · 1 passed over · answered by qwen3:8b locally · 6.0 s". */
function LiveRouteLine(m) {
  const req = m.requests[m.requests.length - 1] || { stops: [] };
  const count = function (kind) { return req.stops.filter(function (s) { return s.kind === kind; }).length; };
  const passed = count("skip"), failed = count("fail");
  return [m.decision.tier ? m.decision.tier + " route" : null, passed ? passed + " passed over" : null, failed ? failed + " failed" : null,
    LiveLower(LivePhaseWords(m)), m.duration_ms != null && !m.running ? seconds(m.duration_ms) : null].filter(Boolean).join(" · ");
}

/** The words of a stop: a word for screen readers (what it is), its title, a line under it and notes. `now` is the
    time into the turn, for the stop that runs now; `ended`: its request has ended. */
function LiveStopText(s, m, now, ended) {
  const notes = [], running = now != null;
  function lasted(from, to) { return from != null && to != null ? seconds(Math.max(0, to - from)) : running && from != null ? seconds(Math.max(0, now - from)) : null; }
  if (s.kind === "route") {
    const dec = m.decision;
    if (dec.state === "running") return { word: "Now: ", title: "Classifying", sub: (dec.slot ? LiveModelName(dec.slot) + " picks the route" : "picking the route") + (running && dec.t != null ? " · " + lasted(dec.t, null) : ""), notes: notes };
    if (dec.state !== "done" || !dec.tier) return { word: running ? "Now: " : "", title: running ? "Choosing a route" : "Route unknown", sub: null, notes: notes };
    return { word: "Route: ", title: dec.tier + " route", sub: LiveReasonText(dec), notes: notes };
  }
  if (s.kind === "skip") return { word: "Passed over: ", title: LiveModelName(s.slot), sub: skipText({ why: s.why, need: (s.detail || {}).need, window: (s.detail || {}).window }), notes: notes };
  if (s.kind === "fail") return { word: "Failed: ", title: LiveModelName(s.slot), sub: LiveFailText(s.why) + (s.ms != null ? " after " + seconds(s.ms) : ""), notes: notes };
  if (s.kind === "hop") {
    return { word: "FreeLLMAPI tried: ", title: s.more ? plural(s.more, "more model") : LiveModelName(s.slot),
      sub: s.more ? "also failed inside FreeLLMAPI" : (LiveUpstream(s.slot) ? LiveUpstream(s.slot) + ", " : "") + LiveHopText(s.why) + (s.ms != null ? " after " + seconds(s.ms) : ""), notes: notes };
  }
  if (s.kind === "model" || s.kind === "via") {
    const d = s.detail || {}, viaWord = s.kind === "via" ? LiveViaWord(s.slot) : null;
    if (d.memory === "stripped") notes.push("stored memory stayed on this machine");
    if (d.memory === "dropped") notes.push("recalled memory left out to fit");
    if (d.ponytail === "stripped") notes.push("ponytail's rules left out");
    const where = s.local === true ? "local" : s.local === false ? "cloud" : null;
    const sub = viaWord ? "no model asked" : s.kind === "via" ? (LiveUpstream(s.slot) ? LiveUpstream(s.slot) + " · " : "") + "through FreeLLMAPI" : [LiveUpstream(s.slot), where].filter(Boolean).join(" · ");
    return { word: s.lit ? (ended ? "Answered: " : "Answering: ") : running ? "Now trying: " : "Tried: ", title: viaWord || LiveModelName(s.slot), sub: sub + (running && s.t != null ? " · " + lasted(s.t, null) : ""), notes: notes };
  }
  if (s.kind === "wait") return { word: running ? "Now: " : "Waited: ", title: "Waiting", sub: "every model refused the connection" + (s.seconds != null ? "; tries again after " + s.seconds + " s" : ""), notes: notes };
  if (s.kind === "thinking" || s.kind === "answering") {
    return { word: running ? "Now: " : "", title: s.kind === "thinking" ? "Thinking" : "Answering", sub: lasted(s.t, s.until), notes: notes };
  }
  const e = s.end || {}, u = e.usage;
  if (e.retried) notes.push("sent again after a broken answer");
  if (e.shaped) notes.push("request shaped: " + e.shaped);
  if (e.pressure) notes.push("memory pressure: " + e.pressure);
  const used = u && typeof u.in === "number" ? tokens(u.in) + " in · " + tokens(u.out) + " out" : e.tokens_est != null ? "≈" + tokens(e.tokens_est) + " tokens in" : null;
  const took = e.duration_ms != null ? seconds(e.duration_ms) : null;
  if (e.kind === "done") return { word: "End: ", title: "Done", sub: [took, used].filter(Boolean).join(" · ") || null, notes: notes };
  if (e.kind === "cut") return { word: "End: ", title: "Cut off", sub: LiveFailText(e.why || "no finish reason") + (took ? " · " + took : ""), notes: notes };
  if (e.kind === "stopped") return { word: "End: ", title: "Stopped", sub: "Hermes stopped the turn" + (took ? " · " + took : ""), notes: notes };
  return { word: "End: ", title: "No model took it", sub: e.why ? LiveFailText(e.why) : "every model failed", notes: notes };
}

/** The mark of a stop on the line: a ring for a model passed over, a diamond for a failure, a filled dot for the
    model that answered, a bar at the end; shapes, so no state rests on colour alone. */
function LiveMark(s, x, y, g, style, now) {
  const r = g.r, kind = s.kind === "end" ? "end-" + s.end.kind : s.kind;
  const cls = "poly-live-mark poly-live-mark-" + kind + (s.lit ? " poly-live-mark-lit poly-live-" + (s.local === true ? "local" : "cloud") : "") + (now ? " poly-live-now" : "");
  let mark;
  if (s.kind === "fail" || kind === "end-failed") mark = h("path", { className: cls, d: "M" + x + " " + (y - r - 1) + "L" + (x + r + 1) + " " + y + "L" + x + " " + (y + r + 1) + "L" + (x - r - 1) + " " + y + "Z" });
  else if (s.kind === "end") mark = h("rect", { className: cls, x: x - 2, y: y - r - 2, width: 4, height: 2 * r + 4 });
  else mark = h("circle", { className: cls, cx: x, cy: y, r: s.kind === "hop" || s.kind === "thinking" || s.kind === "answering" ? r - 1 : r });
  return h("g", { key: s.id + "m", style: style },
    s.lit ? h("circle", { className: "poly-live-halo poly-live-" + (s.local === true ? "local" : "cloud"), cx: x, cy: y, r: r + 5 }) : null, mark);
}

/** The drawing of the stops: the line from stop to stop, a bend away to each model passed over or failed, a mark per
    stop. Paths draw themselves (pathLength 1, in CSS); `delay` gives each stop its turn. */
function LiveDrawing(m, stops, g, delay) {
  const parts = [], width = stops.length * g.col, height = g.y + g.drop + g.r + 4;
  stops.forEach(function (s, i) {
    const x = i * g.col + g.col / 2, style = { "--poly-live-d": delay(i) + "ms" }, now = m.current === s.id;
    if (i > 0) parts.push(h("path", { key: s.id + "r", className: "poly-live-rail" + (now ? " poly-live-flow" : ""), d: "M" + (x - g.col) + " " + g.y + "H" + x, pathLength: 1, style: style }));
    if (LiveBranches[s.kind]) {
      const y2 = g.y + g.drop;
      parts.push(h("path", { key: s.id + "b", className: "poly-live-spur poly-live-spur-" + s.kind, pathLength: 1, style: style,
        d: "M" + (x - g.lead) + " " + g.y + "C" + (x - g.lead / 3) + " " + g.y + " " + x + " " + (g.y + g.drop / 4) + " " + x + " " + (y2 - g.r) }));
      parts.push(LiveMark(s, x, y2, g, style, now));
    } else parts.push(LiveMark(s, x, g.y, g, style, now));
  });
  return h("svg", { className: "poly-live-svg", width: width, height: height, viewBox: "0 0 " + width + " " + height, "aria-hidden": "true", focusable: "false" }, parts);
}

/** The words under one stop of the line. */
function LiveStop(props) {
  const s = props.stop, t = LiveStopText(s, props.model, props.current ? props.now : null, props.ended);
  return h("li", { className: "poly-live-stop poly-live-stop-" + s.kind + (LiveBranches[s.kind] ? " poly-live-branch" : "") + (s.lit ? " poly-live-lit poly-live-" + (s.local === true ? "local" : "cloud") : "") + (props.current ? " poly-live-current" : ""),
    style: { "--poly-live-d": props.delay + "ms" }, "aria-current": props.current ? "step" : undefined },
    t.word ? h("span", { className: "poly-sr" }, t.word) : null,
    h("span", { className: "poly-live-stop-title" }, t.title),
    t.sub ? h("span", { className: "poly-live-stop-sub" }, t.sub) : null,
    t.notes.map(function (note) { return h("span", { key: note, className: "poly-live-stop-note" }, note); }));
}

/** The route map of a turn. `model`: from LiveModelOfTurn or LiveModelOfLines; `now`: epoch seconds, for what still
    runs; `mini`: the small form for a strip, the line alone (its words are the caller's). A turn of several requests
    (a tool loop) draws one at a time: the newest, which a running turn follows, or the one picked. Stops that are
    there at the first drawing come one by one, as a replay; stops that arrive later appear as they happen. */
function RouteMap(props) {
  const m = props.model, mini = !!props.mini;
  const [pick, setPick] = useState(null);
  const first = useRef(null);
  const n = m.requests.length;
  const index = !mini && pick != null && pick < n ? pick : n - 1;
  const req = m.requests[index] || { index: 0, stops: [], end: null };
  const stops = [{ id: "route", kind: "route" }].concat(req.stops, req.end ? [{ id: req.index + ".end", kind: "end", end: req.end }] : []);
  if (first.current == null) first.current = { count: stops.length, step: m.running ? 45 : 110 };
  const delay = function (i) { return i < first.current.count ? i * first.current.step : 0; };
  const g = mini ? LiveGeometry.mini : LiveGeometry.full;
  const drawing = LiveDrawing(m, stops, g, delay);
  if (mini) return h("span", { className: "poly-live-mini", "aria-hidden": "true" }, drawing);
  const now = m.running && m.started != null ? ((props.now || Date.now() / 1000) - m.started) * 1000 : null;
  return h("div", { className: "poly-live-map", role: "group", "aria-label": props.label || "Route of this turn" },
    // at an end a button stays focusable (aria-disabled, not disabled), so the keyboard does not fall back to the page
    n > 1 ? h("div", { className: "poly-live-reqs", role: "group", "aria-label": "Requests of this turn" },
      h("button", { type: "button", className: "poly-live-req", "aria-disabled": index === 0 ? "true" : undefined, "aria-label": "Earlier request",
        onClick: function () { if (index > 0) setPick(index - 1); } }, "‹"),
      h("span", { className: "poly-live-req-label" }, "Request " + (index + 1) + " of " + n + (index === n - 1 && m.running ? ", running" : "")),
      h("button", { type: "button", className: "poly-live-req", "aria-disabled": index === n - 1 ? "true" : undefined, "aria-label": "Later request",
        onClick: function () { if (index < n - 1) setPick(index + 1 >= n - 1 ? null : index + 1); } }, "›")) : null,
    h("div", { className: "poly-live-map-scroll" },
      h("div", { className: "poly-live-canvas", style: { width: stops.length * g.col + "px" } },
        drawing,
        h("ol", { className: "poly-live-stops", style: { gridTemplateColumns: "repeat(" + stops.length + ", " + g.col + "px)" } },
          stops.map(function (s, i) {
            return h(LiveStop, { key: s.id, stop: s, model: m, delay: delay(i), current: m.current === s.id, now: now, ended: !!req.end });
          })))));
}
