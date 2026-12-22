/* Words and route nodes for a live turn or a routing-log row: the steps the web dashboard's route map draws (the route,
   models passed over, failed tries, the model that answered), said with the same words from 12-format.js. */

const DkPhaseWord = { started: "Starting", classifying: "Classifying", decided: "Routing", skip: "Passing over",
                   trying: "Trying", routed: "Trying", failed: "Retrying", waiting: "Waiting", thinking: "Thinking on",
                   answering: "Answering on", done: "Answered by", cut: "Cut off on", stopped: "Stopped on" };
const DkNoModel = ["started", "classifying", "decided", "failed", "waiting"];
const DkEndWord = { done: "answered", cut: "cut off", stopped: "stopped" };  // how the answering model's node ends
const DkMarkWord = { local: "local", cloud: "cloud", mixed: "local + cloud", none: "no model" };
const DkMarkLong = { local: "Runs on this machine", cloud: "Runs on cloud models",
                       mixed: "Local or cloud, as the route decides", none: "No model in its route" };

/** The model a turn or step names: the one behind FreeLLMAPI's auto when it said, else the slot's. */
function DkModel(t) {
  return modelOf(t.via && t.via.indexOf("/") > 0 ? t.via : t.slot || "");
}

/** "Trying qwen3:8b": what a running turn does now, for the status bar and screen readers. */
function DkPhaseText(t) {
  const word = DkPhaseWord[t.phase] || t.phase || "Starting", m = DkModel(t);
  return DkNoModel.indexOf(t.phase) >= 0 || !m ? word : word + " " + m;
}

function DkReason(r) {
  const why = r.reason || "";
  return why.indexOf("model:") === 0 ? "asked for " + why.slice(6) : routeReason(r);
}

/** The nodes of a live turn's newest request, left to right: its route, then each model it passed over or tried. */
function DkTurnNodes(t) {
  const steps = Array.isArray(t.steps) ? t.steps : [];
  let from = 0;
  steps.forEach((s, i) => { if (s.kind === "started") from = i; });  // a tool loop: each request starts again
  const nodes = [];
  if (t.tier) nodes.push({ key: "r", kind: "route", title: t.tier + " route", sub: DkReason(t) });
  const lastTry = () => { for (let i = nodes.length - 1; i >= 0; i--) if (nodes[i].slot) return nodes[i]; return null; };
  steps.slice(from).forEach((s, i) => {
    const d = s.detail || {};
    if (s.kind === "classifying" && !t.tier) nodes.push({ key: "c", kind: "route", title: "Classifying", sub: modelOf(s.slot || "") });
    else if (s.kind === "skip") nodes.push({ key: "s" + i, kind: "skip", title: modelOf(s.slot || ""), sub: skipText(Object.assign({ why: s.why }, d)) });
    else if (s.kind === "trying") nodes.push({ key: "t" + i, kind: "try", slot: s.slot, local: s.local, title: modelOf(s.slot || ""), sub: "trying" });
    else if (s.kind === "routed" && lastTry()) {
      const n = lastTry();
      n.sub = (d.via ? "via " + d.via : n.sub) + (d.hops_total ? ", after " + plural(d.hops_total, "failed try", "failed tries") : "");
    } else if (s.kind === "failed" && !d.end && lastTry()) Object.assign(lastTry(), { kind: "fail", sub: s.why || "failed" });
    else if (s.kind === "waiting") nodes.push({ key: "w" + i, kind: "wait", title: "Waiting", sub: (d.seconds || "a few") + " s, then once more" });
    else if ((s.kind === "thinking" || s.kind === "answering") && lastTry()) Object.assign(lastTry(), { kind: "answer", sub: s.kind });
    else if (DkEndWord[s.kind] && lastTry()) Object.assign(lastTry(), { kind: "answer", sub: DkEndWord[s.kind] });
    else if (s.kind === "failed" && d.end) nodes.push({ key: "e", kind: "fail", title: "No model answered", sub: s.why || "error" });
  });
  return nodes;
}

/** The nodes of a routing-log row: as the web dashboard's route map, without the start node. */
function DkRowNodes(row) {
  const nodes = [{ key: "r", kind: "route", title: (row.tier || "?") + " route", sub: DkReason(row) }];
  (row.skipped || []).forEach((s, i) => nodes.push({ key: "s" + i, kind: "skip", title: modelOf(s.slot || ""), sub: skipText(s) }));
  (row.failed || []).forEach((f, i) => nodes.push({ key: "f" + i, kind: "fail", title: modelOf(f.slot || ""),
    sub: f.why === "connection refused" ? "not running (connection refused)" : f.why || "failed" }));
  nodes.push(row.slot ? { key: "a", kind: "answer", local: !!row.local, slot: row.slot,
                          title: modelOf(row.served_by && row.served_by.indexOf("/") > 0 ? row.served_by : row.slot),
                          sub: (row.local ? "local" : "cloud") + (row.duration_ms != null ? " · " + seconds(row.duration_ms) : "") }
    : { key: "e", kind: "fail", title: "No model took it", sub: row.error || "error" });
  return nodes;
}

/** The one line a finished turn folds to: { tone, text }. */
function DkSummary(t) {
  if (!t.slot || (t.phase === "failed" && t.running !== true)) {
    const last = (t.steps || []).slice(-1)[0];
    return { tone: "bad", text: "No model answered" + (last && last.why ? " (" + last.why + ")" : "") };
  }
  const u = t.usage || {}, parts = [DkModel(t), t.local ? "local" : "cloud"];
  if (t.duration_ms != null) parts.push(seconds(t.duration_ms));
  if (u.in != null || u.out != null) parts.push(tokens(u.in) + " in · " + tokens(u.out) + " out");
  if (t.phase === "cut") parts.push("cut off");
  if (t.phase === "stopped") parts.push("stopped");
  return { tone: t.local ? "local" : "cloud", text: parts.join(" · ") };
}

/** "Groq: 12% of requests left, out in about 20 min". */
function DkPoolText(p) {
  const left = typeof p.remaining_pct === "number" ? Math.round(p.remaining_pct) + "% of " + (p.metric || "quota") + " left"
    : "runs low";
  return (p.name || p.platform || p.pool || "A pool") + ": " + left
    + (p.minutes_left ? ", out in about " + p.minutes_left + " min" : "");
}

/** The web dashboard's Polytropos tab at a view, on the dashboard at `base` (GET /desktop/dashboard), for the profile
    the Desktop shows. */
function DkDashboardUrl(base, viewId) {
  const p = profileName();
  return base + "/polytropos?view=" + encodeURIComponent(viewId)
    + (p === "default" ? "" : "&profile=" + encodeURIComponent(p));
}
