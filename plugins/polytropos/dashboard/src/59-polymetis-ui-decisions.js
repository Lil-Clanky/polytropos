// --- Polymetis: its decisions as turns run, a part of the Polymetis view (54-view-skills.js). Each turn's level,
// candidates and tip in words, from Polymetis's live file and its log (GET /polymetis/decisions), with the routing
// log's requests of the turn, matched by the hashed turn id (docs/dev/live.md). Filtered, and paged without a cap.
// p2-polymetis-ui

const PM_FILTERS = ["platform", "level", "tip", "loaded", "outcome", "arm"];
const PM_NO_FILTER = { platform: "", level: "", tip: "", loaded: "", outcome: "", arm: "" };
const PM_PAGE = 50;
const PM_PHASE = { started: "started", classifying: "the router classifies it", decided: "the router chose a route", skip: "the router skipped a model",
  trying: "trying a model", routed: "sent to a model", failed: "a model failed, trying the next", waiting: "waiting for a model",
  thinking: "the model thinks", answering: "the model answers", done: "answered", cut: "cut off", stopped: "stopped" };
const PM_VARIANT = { full: "full: all its tools and Hermes's skill index", lean: "lean: local_tools, skill_view and the session's own skills",
  none: "none: local_tools without a skill index", bare: "bare: no tools and no skill index, to fit its window" };

function PmQuery(days, f, skill) {
  const q = new URLSearchParams();
  q.set("days", String(days));
  PM_FILTERS.forEach(function (k) { if (f[k]) q.set(k, f[k]); });
  if (skill) q.set("skill", skill);
  return q.toString();
}

function PmNames(v) { return PmList(v).filter(function (n) { return typeof n === "string" && n; }); }
function PmWord(code) { return String(code || "unknown").replace(/_/g, " "); }

/** The models that answered a turn, up to 3: the router's requests of it where the routing log has them, else
    Polymetis's log. A running turn has none yet; a finished one without any names the model it asked for. */
function PmAnswered(r) {
  const names = PmNames(r.answered_by);
  return names.length ? names.join(", ") : r.live ? null : r.model || null;
}

/** Why the session of a decision has its level, in a sentence. */
function PmLevelWhy(r) {
  const reason = r.level_reason || "", min = typeof r.min_score === "number" ? " (" + PmNum(r.min_score) + ")" : "";
  if (reason === "match") return "lean: a skill scored at least min_score" + min + " at the session's first turn, so a local model gets only the session's own skills.";
  if (reason === "no_match") return "none: no skill scored min_score" + min + " at the session's first turn, so it gets no tips and a local model no skill index.";
  if (reason === "upgrade") return "lean: the session started at none, and moved to lean at its first turn whose best skill scored min_score" + min + ".";
  if (reason === "no_index") return "none: the session's requests carried no skill index, so there was nothing to rank.";
  if (reason === "ablation") return "none: the session is in the experiment's group without skills.";
  if (reason.indexOf("platform:") === 0) return (r.level || "?") + ": platform_levels sets it for " + reason.slice(9) + ".";
  return r.level ? r.level + (reason ? " (" + PmWord(reason) + ")" : "") + "." : "Not decided yet: the turn runs.";
}

/** Why a candidate is or is not in the tip, by Polymetis's rules (docs/poly-panel.md, explain). */
function PmWhy(r, name, score, best) {
  const tip = PmNames(r.tip);
  if (tip.indexOf(name) >= 0) return r.tip_given ? "named in the tip" : "the tip would name it";
  if (r.level === "none") return "no tip at the level none";
  if (typeof r.min_score === "number" && score < r.min_score) return "below min_score";
  if (score < best / 2) return "below half of the best";
  if (typeof r.max_tips === "number" && tip.length >= r.max_tips) return "over max_tips";
  return "";
}

function PmTipText(r) {
  const tip = PmNames(r.tip);
  if (tip.length && r.tip_given) return "Tip sent, naming " + PmWords(tip) + ".";
  if (tip.length) {
    return "A tip would name " + PmWords(tip) + ". Not sent: " + (r.arm === "ablation" ? "the session is in the experiment's group without skills."
      : "tips were off (Watch, or only smaller local requests).");
  }
  if (r.live && r.candidates == null) return "No tip yet: the turn is not ranked yet.";
  if (r.level === "none") return "No tip: the level none gives none.";
  return "No tip: no skill scored min_score" + (typeof r.min_score === "number" ? " (" + PmNum(r.min_score) + ")" : "") + ".";
}

function PmTools(v) {
  if (Array.isArray(v)) return v.join(", ");
  return Object.entries(PmMapping(v)).map(function (e) { return e[0] + " ×" + PmNum(e[1], 0); }).join(", ");
}

function PmDecisions(props) {
  const s = props.state, skill = props.skill;
  const [days, setDays] = useState(7);
  const [f, setF] = useState(PM_NO_FILTER);
  const query = PmQuery(days, f, skill);
  const first = usePoll("/polymetis/decisions?" + query + "&limit=" + PM_PAGE, 5000);
  const [list, setList] = useState({ query: null, rows: [], total: 0 });
  const [older, setOlder] = useState({ busy: false, error: null });
  const [open, setOpen] = useState({});
  const asked = useRef(query), stale = useRef(null);
  if (asked.current !== query) stale.current = first.data;  // until the new path answers, the poll still holds the old one's
  asked.current = query;
  useEffect(function () {  // a new first page: keep the older rows shown before, unless nothing of it is left
    const d = first.data;
    if (!d || d === stale.current) return;
    const rows = PmList(d.rows);
    setList(function (old) {
      const keys = new Set(rows.map(function (r) { return r.key; }));
      if (old.query !== query || !old.rows.some(function (r) { return keys.has(r.key); })) return { query: query, rows: rows, total: d.total, facets: d.facets, running: d.running };
      const kept = old.rows.filter(function (r) { return !keys.has(r.key) && !r.live; });
      return { query: query, rows: rows.concat(kept), total: d.total, facets: d.facets, running: d.running };
    });
  }, [first.data, query]);
  useEffect(function () { setOlder({ busy: false, error: null }); }, [query]);
  function more() {
    const q = query, have = list.rows;
    setOlder({ busy: true, error: null });
    api("/polymetis/decisions?" + q + "&skip=" + have.length + "&limit=" + PM_PAGE).then(function (d) {
      if (asked.current !== q) return;  // the filters changed while it read
      setList(function (old) {
        const keys = new Set(old.rows.map(function (r) { return r.key; }));
        return Object.assign({}, old, { rows: old.rows.concat(PmList(d.rows).filter(function (r) { return !keys.has(r.key); })), total: d.total });
      });
      setOlder({ busy: false, error: null });
    }, function (e) { if (asked.current === q) setOlder({ busy: false, error: problem(e) }); });
  }
  function filter(k) { return function (v) { setF(Object.assign({}, f, { [k]: v })); }; }
  const shown = list.query === query ? list : null;
  const facets = (shown && shown.facets) || {};
  const filtered = skill || PM_FILTERS.some(function (k) { return f[k]; });
  function options(values, words, current) {
    const all = PmList(values).slice();
    if (current && all.indexOf(current) < 0) all.push(current);
    return all.map(function (v) { return [v, (words && words[v]) || PmWord(v)]; });
  }
  const bar = h("div", { className: "poly-pm-filters", role: "group", "aria-label": "Filter the decisions" },
    h(Select, { id: "poly-pm-f-days", label: "Days", value: String(days), options: [["1", "Last day"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"]],
      onChange: function (v) { setDays(Number(v)); } }),
    h(Select, { id: "poly-pm-f-platform", label: "Platform", value: f.platform, placeholder: "Every platform", options: options(facets.platforms, null, f.platform), onChange: filter("platform") }),
    h(Select, { id: "poly-pm-f-level", label: "Level", value: f.level, placeholder: "Every level", options: [["none", "none"], ["lean", "lean"], ["full", "full"], ["undecided", "undecided"]], onChange: filter("level") }),
    h(Select, { id: "poly-pm-f-tip", label: "Tip", value: f.tip, placeholder: "Tip or not", options: [["sent", "Tip sent"], ["not_sent", "Would tip, not sent"], ["none", "No tip"]], onChange: filter("tip") }),
    h(Select, { id: "poly-pm-f-loaded", label: "Loaded", value: f.loaded, placeholder: "Loaded or not", options: [["yes", "Loaded a skill"], ["no", "Loaded none"]], onChange: filter("loaded") }),
    h(Select, { id: "poly-pm-f-outcome", label: "Outcome", value: f.outcome, placeholder: "Every outcome", options: options(["running"].concat(PmList(facets.outcomes)), null, f.outcome), onChange: filter("outcome") }),
    h(Select, { id: "poly-pm-f-arm", label: "Experiment group", value: f.arm, placeholder: "Every group", options: options(["normal", "ablation", "none"], PM_ARM_WORD, f.arm), onChange: filter("arm") }),
    skill ? h("span", { className: "poly-chip poly-chip-on poly-pm-skill-chip" }, "Skill: " + skill,
      h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Show the decisions of every skill, not only " + skill, onClick: function () { props.setSkill(""); } }, "×")) : null,
    filtered ? h(Button, { variant: "ghost", onClick: function () { setF(PM_NO_FILTER); props.setSkill(""); } }, "Clear filters") : null);
  let body;
  if (!shown) {
    body = first.error ? h(ErrorState, { error: first.error, title: "Could not read the decisions", onRetry: first.reload })
      : h(Skeleton, { lines: 4, label: "Reading the decisions" });
  } else if (!shown.rows.length) {
    body = filtered ? h(EmptyState, { action: h(Button, { onClick: function () { setF(PM_NO_FILTER); props.setSkill(""); } }, "Clear filters") }, "No decision of the last " + PmCount(days, "day") + " matches these filters.")
      : s.log && !s.log.on ? h(EmptyState, { action: h(PmSaveButton, { label: "Turn the log on", changes: { log: true } }) }, "The log is off, so Polymetis writes no decision down.")
      : h(EmptyState, null, "No decision in the last " + PmCount(days, "day") + ". Polymetis decides at each turn of a chat while it is on" + (s.enabled ? "." : ", and it is off now."));
  } else {
    body = h(React.Fragment, null,
      first.error ? h(Problem, { text: "Could not read new decisions (" + first.error + "). These are the last ones read." }) : null,
      h(Table, { caption: "Polymetis's decisions, newest first", className: "poly-pm-decisions", columns: ["Time", "Platform", "Level", "Tip", "Loaded", "Answered by", "Outcome"] },
        shown.rows.map(function (r) {
          const on = !!open[r.key], id = "poly-pm-d-" + r.key.replace(/[^A-Za-z0-9_-]/g, "_");
          function toggle() { setOpen(Object.assign({}, open, { [r.key]: !on })); }
          return h(React.Fragment, { key: r.key },
            h("tr", { className: "poly-row poly-pm-row" + (on ? " poly-row-open" : "") + (r.live ? " poly-pm-live" : ""), onClick: toggle },
              h("td", null, h("button", { type: "button", className: "poly-pm-rowbtn", "aria-expanded": on, "aria-controls": on ? id : undefined,
                "aria-label": (r.live ? "Running turn" : "Decision") + " at " + PmTime(r.time) + (r.platform ? " on " + r.platform : "") + ": " + (on ? "hide" : "show") + " the details",
                onClick: function (e) { if (e && e.stopPropagation) e.stopPropagation(); toggle(); } }, PmTime(r.time))),
              h("td", null, r.platform || "unknown"),
              h("td", null, h(Badge, { tone: r.level ? "level-" + r.level : "plain" }, r.level || "undecided")),
              h("td", null, PmNames(r.tip).length ? PmNames(r.tip).join(", ") + (r.tip_given ? "" : " (not sent)") : "none"),
              h("td", null, PmNames(r.used_skills).join(", ") || "none"),
              h("td", { className: "poly-mono" }, PmAnswered(r) || (r.live ? "not yet" : "unknown")),
              h("td", null, r.live ? h("span", { className: "poly-pm-running" }, h(StatusDot, { state: "ok" }), (r.route && PM_PHASE[r.route.phase]) || "running") : PmWord(r.outcome))),
            on ? h("tr", { className: "poly-row-map poly-pm-detail-row" }, h("td", { colSpan: 7, id: id }, h(PmDecisionDetail, { row: r, state: s, openRow: props.openRow }))) : null);
        })),
      h("div", { className: "poly-more poly-pm-more" },
        h("span", { className: "poly-muted", role: "status" }, "Showing " + PmNum(shown.rows.length, 0) + " of " + PmCount(shown.total, "decision") +
          (shown.running ? "; " + PmNum(shown.running, 0) + " running now" : "") + "."),
        shown.total > shown.rows.length ? h(Button, { disabled: older.busy, "aria-busy": older.busy, onClick: more }, older.busy ? "Reading older decisions…" : "Show older decisions") : null,
        h(Problem, { text: older.error ? "Could not read older decisions: " + older.error : null })));
  }
  return h(Card, { title: "Decisions", className: "poly-pm-decisions-card" },
    h("p", { className: "poly-muted" }, "Each turn as Polymetis decided it, newest first, with the turns that run now. Open one for the why, and for its requests in the routing log."),
    bar, body);
}

/** One decision in words: the session's level, the candidates against min_score, the tip, the local request, the
    turn, its settings, and the router's requests of the turn. */
function PmDecisionDetail(props) {
  const r = props.row, cands = PmList(r.candidates).filter(function (c) { return Array.isArray(c) && c.length > 1; });
  const best = cands.reduce(function (m, c) { return Math.max(m, Number(c[1]) || 0); }, 0);
  const pins = PmNames(r.pin), route = r.route;
  return h("div", { className: "poly-stack poly-pm-detail" },
    route ? h("p", { className: "poly-pm-now" }, h(StatusDot, { state: "ok" }), "Now: " + (PM_PHASE[route.phase] || PmWord(route.phase)) + (route.slot ? ", " + route.slot : ""),
      route.slot ? h(Where, { local: !!route.local }) : null) : null,
    h("p", null, h("strong", null, "Level "), PmLevelWhy(r)),
    cands.length ? h("div", null,
      h("p", { className: "poly-small poly-muted" }, "The best candidates, scored by the words they share with the message. The line marks min_score."),
      h("ol", { className: "poly-pm-cands" }, cands.map(function (c) {
        const score = Number(c[1]) || 0, why = PmWhy(r, c[0], score, best);
        return h("li", { key: c[0], className: "poly-pm-cand" },
          h("span", { className: "poly-mono poly-pm-cand-name" }, c[0], pins.indexOf(c[0]) >= 0 ? h(Badge, { tone: "plain", className: "poly-pm-tag" }, "pinned") : null),
          h(PmScore, { score: score, top: best, min: r.min_score, tone: PmNames(r.tip).indexOf(c[0]) >= 0 ? "ok" : null }),
          h("span", { className: "poly-pm-cand-score" }, PmNum(score) + (why ? " · " + why : "")));
      }))) : h("p", { className: "poly-muted" }, r.candidates == null ? "No candidates: the turn was not ranked" + (r.live ? " yet." : ".") : "No skill shared a word with the message."),
    h("p", null, h("strong", null, "Tip "), PmTipText(r)),
    h("p", null, h("strong", null, "Local request "), r.local ? (PM_VARIANT[r.local] || r.local) + (PmNames(r.chosen).length ? ". The session's skills: " + PmNames(r.chosen).join(", ") + "." : ".")
      : "none prepared: the turn went to a cloud model, or smaller local requests were off."),
    h(KeyValue, { items: [
      ["Answered by", PmAnswered(r)],
      ["Tokens", r.tokens_in != null ? PmNum(r.tokens_in, 0) + " in, " + PmNum(r.tokens_out, 0) + " out" + (r.api_calls != null ? ", over " + PmCount(r.api_calls, "API call") : "") : null],
      ["Took", typeof r.duration_ms === "number" ? PmNum(r.duration_ms / 1000, 1) + " s" : null],
      ["Loaded skills", PmNames(r.used_skills).join(", ") || (r.live ? null : "none")],
      ["Tools used", PmTools(r.used_tools) || null],
      ["Tool errors", r.tool_errors ? PmNum(r.tool_errors, 0) : null],
      ["Outcome", r.live ? null : PmWord(r.outcome) + (r.correction ? ", the next message corrected it" : "") + (r.repeat ? ", the next message repeated it" : "")],
      ["Group", r.arm ? PM_ARM_WORD[r.arm] || r.arm : null],
      ["Settings then", "apply " + (PmNames(r.apply).join(" and ") || "nothing (Watch)") + (r.min_score != null ? ", min_score " + PmNum(r.min_score) : "") +
        (r.max_tips != null ? ", max_tips " + PmNum(r.max_tips, 0) : "") + (pins.length ? ", pins " + pins.join(", ") : "")],
    ] }),
    h(Section, { title: "Requests in the routing log" }, h(PmRequests, { row: r, state: props.state, openRow: props.openRow })));
}

function PmRequests(props) {
  const reqs = props.row.requests;
  if (reqs == null) {
    const f = (props.state && props.state.features) || {};
    return f.turn_id
      ? h("p", { className: "poly-muted" }, "This turn was logged before Polymetis wrote turn ids, so it cannot be matched to the routing log.")
      : h(React.Fragment, null, h("p", { className: "poly-muted" }, "This Polymetis writes no turn id, so its turns cannot be matched to the routing log. Update it:"), h(PmUpdate, { state: props.state }));
  }
  if (!reqs.length) {
    return h("p", { className: "poly-muted" }, props.row.live ? "No request of this turn in the routing log yet."
      : "No request of this turn is in the routing log: it went to a model without the Polytropos router, or before the router logged turns.");
  }
  return h("ul", { className: "poly-pm-requests" }, reqs.map(function (q, i) { return h(PmRequest, { key: i, req: q, openRow: props.openRow }); }));
}

function PmRequest(props) {
  const q = props.req;
  const [map, setMap] = useState(false);
  return h("li", { className: "poly-pm-request" },
    h("div", { className: "poly-inline" },
      h("span", null, PmTime(q.time)), h(Where, { local: !!q.local }),
      h("span", { className: "poly-mono" }, q.slot || q.error || "no model answered"),
      q.tier ? h("span", { className: "poly-muted" }, q.tier + " route") : null,
      h(Button, { variant: "ghost", "aria-expanded": map, onClick: function () { setMap(!map); } }, map ? "Hide the route" : "Show the route"),
      // the routing log opens a row of its first page only, which holds the newest 50 requests
      typeof props.openRow === "function" && q.on_first_page ? h(Button, { variant: "ghost", onClick: function () { props.openRow(q); } }, "Open in the routing log") : null),
    typeof props.openRow === "function" && !q.on_first_page ? h("p", { className: "poly-muted poly-small" },
      "Older than the routing log's first page of 50 requests, so it cannot open there; Show older requests in the routing log reaches it.") : null,
    map ? h(RouteMap, { model: LiveModelOfLines([q]), label: "Route of this request" }) : null);
}
