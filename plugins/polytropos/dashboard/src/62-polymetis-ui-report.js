// --- Polymetis: the report and Polymetis's files, parts of the Polymetis view (54-view-skills.js). The report has
// the numbers of hermes polymetis report (GET /polymetis/report: Polymetis's own report.summary) [100], the tips
// split into sent and not sent [84], and what the log adds: level reasons, tokens per level, turns per day and the
// best scores against min_score [93].
// p2-polymetis-ui

const PM_LEVEL_ORDER = ["none", "lean", "full", "undecided"];

function PmCounts(mapping, words) {
  const list = Object.entries(PmMapping(mapping));
  return list.length ? list.map(function (e) { return ((words && words[e[0]]) || PmWord(e[0])) + " " + PmNum(e[1], 0); }).join(", ") : "none";
}

function PmShare(part, whole) { return whole ? " (" + PmPercent(part / whole) + ")" : ""; }

/** Chats per level as one bar of parts, with a legend that says the numbers. */
function PmLevelBar(props) {
  const levels = PmMapping(props.levels);
  const keys = PM_LEVEL_ORDER.filter(function (k) { return levels[k]; }).concat(Object.keys(levels).filter(function (k) { return PM_LEVEL_ORDER.indexOf(k) < 0 && levels[k]; }));
  const total = keys.reduce(function (n, k) { return n + levels[k]; }, 0);
  if (!total) return h("p", { className: "poly-muted" }, "No chat in this window.");
  return h("div", null,
    h("div", { className: "poly-pm-levels", "aria-hidden": "true" }, keys.map(function (k) {
      return h("span", { key: k, className: "poly-pm-level poly-pm-level-" + k, style: { flexGrow: levels[k] } });
    })),
    h("ul", { className: "poly-legend poly-pm-legend" }, keys.map(function (k) {
      return h("li", { key: k }, h("span", { className: "poly-pm-swatch poly-pm-level-" + k, "aria-hidden": "true" }), k + " " + PmNum(levels[k], 0) + PmShare(levels[k], total));
    })));
}

/** Columns of a count per bucket, as an image whose name says what matters; `mark` draws a line at a bucket. */
function PmColumns(props) {
  const values = props.items.map(function (i) { return i.value; }), top = Math.max.apply(null, values.concat([1]));
  return h("div", { className: "poly-pm-columns" + (props.className ? " " + props.className : ""), role: "img", "aria-label": props.label },
    props.items.map(function (i, n) {
      return h("span", { key: n, className: "poly-pm-column" + (i.marked ? " poly-pm-column-mark" : "") + (i.dim ? " poly-pm-column-dim" : ""), title: i.title },
        h("span", { className: "poly-pm-column-fill", style: { height: (100 * i.value) / top + "%" } }));
    }));
}

function PmReport(props) {
  const rep = props.report, d = rep.data;
  const chips = h("div", { className: "poly-chips", role: "group", "aria-label": "Report window" }, [7, 30, 90].map(function (n) {
    const on = props.days === n;
    return h("button", { key: n, type: "button", className: "poly-chip" + (on ? " poly-chip-on" : ""), "aria-pressed": on, "aria-label": "Report of the last " + n + " days",
      onClick: function () { props.setDays(n); } }, n + " days");
  }));
  let body;
  if (!d) {
    body = rep.error ? h(ErrorState, { error: rep.error, title: "Could not read the report", onRetry: rep.reload }) : h(Skeleton, { lines: 5, label: "Reading the report" });
  } else {
    const sm = PmMapping(d.summary), ex = PmMapping(d.extras), tips = PmMapping(sm.tips), loaded = PmMapping(sm.loaded);
    body = !sm.turns ? h(React.Fragment, null,
      h(EmptyState, null, "No turn in the last " + PmCount(d.days, "day") + (d.log_lines ? "; the log has older ones." : ". Polymetis logs each turn while it is on and log is on.")),
      h(Section, { title: "Skills no turn loaded" }, h(PmUnused, { unused: sm.unused, days: d.days, state: props.state })))
    : h(React.Fragment, null,
      rep.error ? h(Problem, { text: "Could not read the report again (" + rep.error + "). This shows the last answer." }) : null,
      d.source === "polytropos" ? h("div", { className: "poly-notes poly-notes-calm" }, h("p", null, "This Polymetis has no report of its own, so Polytropos counted these numbers from its log by the same rules. " +
        "A newer Polymetis adds the comparison of the experiment and its proposal:"), h(PmUpdate, { state: props.state })) : null,
      h("div", { className: "poly-stats" },
        h(Stat, { value: sm.sessions, label: "chats" }), h(Stat, { value: sm.turns, label: "turns" }),
        h(Stat, { value: tips.sent, label: "turns with a tip sent" }), h(Stat, { value: loaded.turns, label: "turns that loaded a skill" })),
      h(Section, { title: "Tips" },
        h("ul", { className: "poly-pm-facts" },
          h("li", null, "With a tip sent: " + PmNum(tips.loaded_with_tip, 0) + " of " + PmCount(tips.sent, "turn") + " loaded a skill the tip named" + PmShare(tips.loaded_with_tip, tips.sent) + "."),
          h("li", null, "Would tip, not sent: " + PmNum(tips.loaded_without_tip, 0) + " of " + PmCount(tips.not_sent, "turn") + " loaded a skill the tip would have named" +
            PmShare(tips.loaded_without_tip, tips.not_sent) + ". These ran with tips off, or in the experiment's group without skills."),
          h("li", null, "Loaded without a matching tip: " + PmNum(loaded.without_matching_tip, 0) + " of the " + PmCount(loaded.turns, "turn") + " that loaded a skill."))),
      h(Section, { title: "Levels per chat" }, h(PmLevelBar, { levels: sm.levels }),
        h("p", { className: "poly-muted poly-small" }, "Why: " + PmCounts(ex.level_reasons, { match: "a match", no_match: "no match", no_index: "no skill index", upgrade: "moved up to lean", ablation: "the experiment" }) + ".")),
      h(KeyValue, { items: [
        ["Platforms", PmCounts(sm.platforms) + " turns"],
        ["Loaded most", Object.keys(PmMapping(sm.most_loaded)).length ? PmCounts(sm.most_loaded, {}) : "no skill loaded"],
        ["Local requests", Object.keys(PmMapping(sm.local)).length ? PmCounts(sm.local) + " turns" + (typeof sm.local_misses === "number" ? "; " + PmNum(sm.local_misses, 0) + " whose tip named a skill the local request left out" : "")
          : "none prepared: no turn went to a local model while smaller local requests were on"],
        ["Tokens per turn by level", PmTokens(ex.tokens_by_level)],
        ["Tokens per turn by local request", Object.keys(PmMapping(ex.tokens_by_variant)).length ? PmTokens(ex.tokens_by_variant) : null],
        ["Outcomes", PmCounts(sm.outcomes)],
        ["Tool errors", PmNum(sm.tool_errors, 0)],
        ["Corrections and repeats", PmNum(sm.corrections, 0) + " turns the next message corrected, " + PmNum(sm.repeats, 0) + " it repeated"],
      ] }),
      PmList(ex.per_day).length ? h(Section, { title: "Turns per day" }, h(PmPerDay, { days: ex.per_day })) : null,
      h(Section, { title: "Best score per turn" }, h(PmBest, { best: ex.best_scores, min: (props.state.settings || {}).min_score })),
      h(Section, { title: "Skills no turn loaded" }, h(PmUnused, { unused: sm.unused, days: d.days, state: props.state })),
      h("p", { className: "poly-muted poly-small" }, "The same numbers as ", h("code", null, "hermes polymetis report --days " + d.days), ", from " + PmCount(d.log_lines, "line") + " of log."));
  }
  return h(Card, { title: "Report", className: "poly-pm-report", extra: chips }, body);
}

function PmTokens(groups) {
  const list = Object.entries(PmMapping(groups));
  return list.length ? list.map(function (e) { return e[0] + " " + PmNum(e[1].tokens, 0) + " over " + PmCount(e[1].turns, "turn"); }).join("; ") : "no turn with a model call";
}

function PmPerDay(props) {
  const days = props.days, total = days.reduce(function (n, x) { return n + x.turns; }, 0);
  const top = days.reduce(function (m, x) { return x.turns > m.turns ? x : m; }, days[0]);
  return h(PmColumns, { className: "poly-pm-perday", label: PmCount(total, "turn") + " over " + PmCount(days.length, "day") + (top.turns ? "; most on " + PmDay(top.day) + ", " + PmNum(top.turns, 0) : "") + ".",
    items: days.map(function (x) { return { value: x.turns, title: PmDay(x.day) + ": " + PmCount(x.turns, "turn") + ", " + PmNum(x.tips, 0) + " with a tip sent, " + PmNum(x.loaded, 0) + " loaded a skill" }; }) });
}

/** [93] How the best skill of each turn scored, against min_score: where to set it. */
function PmBest(props) {
  const bins = PmList(props.best && props.best.bins), min = props.min;
  if (!bins.length) return h("p", { className: "poly-muted" }, "No turn with candidates in this window.");
  const total = bins.reduce(function (n, b) { return n + b.turns; }, 0);
  const below = typeof min === "number" ? bins.reduce(function (n, b) { return n + (b.to != null && b.to <= min ? b.turns : 0); }, 0) : null;
  return h("div", null,
    h(PmColumns, { className: "poly-pm-best", label: PmCount(total, "turn") + " by their best score" + (below != null ? "; " + PmNum(below, 0) + " scored below min_score " + PmNum(min) : "") + ".",
      items: bins.map(function (b) {
        return { value: b.turns, dim: typeof min === "number" && b.to != null && b.to <= min, marked: typeof min === "number" && b.from <= min && (b.to == null || min < b.to),
          title: PmNum(b.from) + (b.to == null ? " and more" : " to " + PmNum(b.to)) + ": " + PmCount(b.turns, "turn") };
      }) }),
    h("p", { className: "poly-muted poly-small" }, "From " + PmNum(bins[0].from) + " on the left to " + PmNum(bins[bins.length - 1].from) + " and more on the right. " +
      (below != null ? "Paler: below min_score " + PmNum(min) + ", so no tip, and a new session starts at none. The outlined column holds min_score." : "")));
}

/** [104] Polymetis's own files in this profile, and the one action on them. */
function PmFiles(props) {
  const fl = usePoll("/polymetis/files", 60000), d = fl.data;
  let body;
  if (!d) body = fl.error ? h(ErrorState, { error: fl.error, title: "Could not list Polymetis's files", onRetry: fl.reload }) : h(Skeleton, { lines: 2, label: "Listing Polymetis's files" });
  else if (!PmList(d.files).length) body = h(EmptyState, null, d.folder ? "Polymetis has written no file yet." : "Polymetis has no folder of its own here yet: it makes one at its first turn.");
  else {
    const kinds = { log: "decision log", index: "skill index", status: "status", other: "other" };
    body = h(Table, { caption: "Polymetis's files", columns: ["File", "Holds", "Size", "Changed"] }, PmList(d.files).map(function (f) {
      return h("tr", { key: f.name }, h("td", { className: "poly-mono" }, f.name), h("td", null, kinds[f.kind] || f.kind), h("td", null, PmSize(f.bytes)), h("td", null, PmTime(f.modified)));
    }));
  }
  return h(Card, { title: "Polymetis's files", className: "poly-pm-files" },
    d && d.folder ? h("p", null, "In ", h("code", { className: "poly-mono" }, d.folder)) : null,
    body,
    h("p", { className: "poly-muted poly-small" }, "They stay on this machine. The log holds each turn's platform, model, level, skills, scores and counts, never the messages."),
    h(PmAction, { acts: props.acts, id: "polymetis.clear_decisions", label: "Clear the decision log", variant: "danger", onDone: function () { fl.reload(); } }));
}
