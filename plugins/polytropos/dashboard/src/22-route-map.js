// --- the route map: a request's path through its route, drawn when a log row opens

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

const STEP_WORD = { skip: "Passed over: ", fail: "Failed: ", answer: "Answered: " };

function MapStep(props) {
  const step = props.step, i = props.index;
  const branch = step.kind === "skip" || step.kind === "fail";
  const node = h("div", { className: "poly-node poly-node-" + step.kind },
    STEP_WORD[step.kind] ? h("span", { className: "poly-sr" }, STEP_WORD[step.kind]) : null,
    h("div", { className: "poly-node-title" }, step.slot ? modelOf(step.slot) : step.title),
    step.slot ? h("div", { className: "poly-node-up" }, upstreamOf(step.slot)) : null,
    step.kind === "answer" ? h(AnswerDetail, { row: step.row }) : h("div", { className: "poly-node-sub" }, step.sub));
  return h("div", { className: "poly-map-col" + (branch ? " poly-map-branch" : "") + (i === 0 ? " poly-map-first" : "") + (props.last ? " poly-map-last" : ""), style: { "--poly-i": i } },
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
    row.memory === "stripped" ? h("div", { className: "poly-node-memory" }, "Recalled memory stayed on this machine") : null,
    row.memory === "dropped" ? h("div", { className: "poly-node-memory poly-node-dropped" }, "Recalled memory left out to fit") : null,
    row.shaped ? h("div", null, "request shaped: " + row.shaped) : null,
    row.retried ? h("div", null, "sent again after a broken answer") : null);
}
