// --- p2-ponytail: the Ponytail view's board, laid out like ponytail's own board (its hooks/band/board.ts): the
// projects and the period, four numbers with their trend, the period per day, the chats, twelve weeks of activity with
// the active days and the streak, the level per chat, and a lane for Claude Code read from ponytail's band files.
// GET /ponytail/board (docs/dev/ponytail.md). Numbers and dates follow the dashboard's language.

const PtPeriods = [[7, "7 days"], [30, "30 days"], [90, "90 days"], [365, "1 year"]];
const PtMetrics = {
  busy: { label: "Busy time", pick: function (d) { return d.busy_s; }, fmt: PtDuration },
  tokens: { label: "Tokens", pick: function (d) { return d.tokens_in + d.tokens_out; }, fmt: PtTokens },
  chats: { label: "Chats", pick: function (d) { return d.chats; }, fmt: PtCount },
  cost: { label: "Cost", pick: function (d) { return d.cost; }, fmt: PtMoney },
};
const PtHeatDays = 84;  // twelve weeks, as on ponytail's board
const PtLevelOrder = ["ultra", "full", "lite", "off", "none"];
const PtShownRows = 50;

/** The dashboard's language (Hermes sets it on the page), else the browser's. */
function PtLocale() { return (document.documentElement && document.documentElement.lang) || undefined; }

function PtFormat(n, options) {
  try { return new Intl.NumberFormat(PtLocale(), options).format(n); } catch (e) { return String(n); }
}
function PtCount(n) { return typeof n === "number" ? PtFormat(n) : "unknown"; }
function PtTokens(n) {
  if (typeof n !== "number") return "unknown";
  return n < 1000 ? PtFormat(n) : PtFormat(n, { notation: "compact", maximumFractionDigits: 1 });
}
function PtMoney(n) {
  if (typeof n !== "number") return "unknown";
  if (n > 0 && n < 0.01) return "under " + PtFormat(0.01, { style: "currency", currency: "USD" });
  return PtFormat(n, { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
/** Busy time as ponytail's board writes agent time: seconds while it is short, then minutes, then hours. */
function PtDuration(s) {
  if (typeof s !== "number") return "unknown";
  s = Math.round(s);
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m " + (s % 60) + "s";
  const m = Math.round(s / 60);
  return Math.floor(m / 60) + "h " + (m % 60) + "m";
}
function PtDate(day, options) {
  try { return new Date(day + "T12:00:00").toLocaleDateString(PtLocale(), options || { day: "numeric", month: "short" }); } catch (e) { return day; }
}
function PtWhen(t) {
  try { return new Date(t * 1000).toLocaleString(PtLocale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch (e) { return clock(t); }
}
function PtIso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
/** The local date `n` days after an ISO date (noon, so a change of summer time cannot skip a day). */
function PtShift(day, n) { const d = new Date(day + "T12:00:00"); d.setDate(d.getDate() + n); return PtIso(d); }
/** The ISO dates from `first` to `last`, oldest first. */
function PtDays(first, last) {
  const out = [];
  for (let day = first; day <= last && out.length < 800; day = PtShift(day, 1)) out.push(day);
  return out;
}
/** Per day of `keys`, the sum of `pick` over the rows of GET /ponytail/board's daily, of one project or all. */
function PtSums(daily, project, keys, pick) {
  const by = {};
  daily.forEach(function (d) { if (!project || d.project === project) by[d.day] = (by[d.day] || 0) + (pick(d) || 0); });
  return keys.map(function (k) { return by[k] || 0; });
}
function PtTotal(values) { return values.reduce(function (a, v) { return a + v; }, 0); }
/** A project's colour, in the order the server ranks them; other projects and chats without a folder are grey. */
function PtColor(projects, id) {
  if (id === "*other") return "poly-pt-c-other";
  if (id === "*none") return "poly-pt-c-none";
  return "poly-pt-c" + (Math.max(0, projects.findIndex(function (p) { return p.id === id; })) % 6);
}
function PtProjectLabel(projects, id) {
  const p = projects.find(function (x) { return x.id === id; });
  return p ? p.label : id === "*none" ? "No folder" : "Other projects";
}
/** A chat's cost in words: $0 for FreeLLMAPI, Ollama and plan turns, Hermes's figure otherwise, never a made-up one. */
function PtCost(row) {
  if (row.cost_kind === "unknown" || row.cost == null) return "no price";
  if (row.cost_kind === "estimated") return "about " + PtMoney(row.cost);
  if (row.cost_kind === "partial") return PtMoney(row.cost) + " and a part without a price";
  return PtMoney(row.cost);
}
/** Tests after the last change, as ponytail's band says them. */
function PtTestsText(t) {
  if (!t || t.state === "none") return "not run";
  if (t.state === "pass") return (t.passed != null ? PtCount(t.passed) + " " : "") + "passed";
  if (t.state === "fail") return (t.failed != null ? PtCount(t.failed) + " " : "") + "failed";
  return "stale";
}
function PtTests(props) {
  const state = props.tests ? props.tests.state : "none";
  const tone = { pass: "ok", fail: "bad", stale: "warn" }[state] || "plain";
  return h(Badge, { tone: tone, title: state === "stale" ? "Code changed after the last test run" : undefined }, PtTestsText(props.tests));
}
/** Calls left to a definition the chat removed or renamed, as ponytail's band counts them. */
function PtOpen(props) {
  return props.open > 0 ? h(Badge, { tone: "warn" }, PtCount(props.open) + (props.open === 1 ? " caller open" : " callers open")) : null;
}
/** The button that shows a chart's numbers as a table, for anyone who cannot read the chart. */
function PtAsTable(props) {
  return h(Button, { variant: "ghost", "aria-pressed": props.on, onClick: function () { props.set(!props.on); } }, "Show as a table");
}
function PtLevel(props) {
  const on = props.level === "lite" || props.level === "full" || props.level === "ultra";
  return h(Badge, { tone: on ? "local" : "plain" }, props.level === "none" ? "no marker" : props.level || "unknown");
}
/** Reuse as ponytail counts it: no share below three names, where one new helper would read as 0%. */
function PtReuse(row) {
  if (row.reuse != null) return row.reuse + "%";
  return row.reused + row.created ? "too few names" : "no change";
}

/** A small line of the values per day, under a number; the number and its note say it in words. */
function PtSpark(props) {
  const v = props.values, top = Math.max.apply(null, v.concat([0]));
  if (v.length < 2 || top <= 0) return h("div", { className: "poly-pt-spark poly-pt-spark-none", "aria-hidden": "true" });
  const points = v.map(function (x, i) { return ((i * 100) / (v.length - 1)).toFixed(2) + "," + (28 - (x / top) * 24).toFixed(2); }).join(" ");
  return h("svg", { className: "poly-pt-spark", viewBox: "0 0 100 30", preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false" },
    h("polygon", { className: "poly-pt-spark-fill", points: "0,30 " + points + " 100,30" }),
    h("polyline", { className: "poly-pt-spark-line", points: points, pathLength: 1 }));
}

function PtKpi(props) {
  const delta = props.delta;
  return h(Card, { className: "poly-pt-kpi poly-pt-kpi-" + props.id },
    h("div", { className: "poly-pt-kpi-label" }, props.label),
    h("div", { className: "poly-pt-kpi-value" }, props.value),
    h("div", { className: "poly-muted poly-pt-kpi-note" },
      delta == null ? "last " + props.days + " days" : (delta > 0 ? "+" : "") + delta + "% on the " + props.days + " days before"),
    props.note ? h("div", { className: "poly-muted poly-pt-kpi-note" }, props.note) : null,
    h(PtSpark, { values: props.values }));
}

/** The period per day: a bar per day, stacked by project, with the measure picked above it. Screen readers get every
    day with activity in words; a button shows the same as a table. */
function PtPerDay(props) {
  const [table, setTable] = useState(false);
  const M = PtMetrics[props.metric], keys = props.keys;
  const layers = props.projects.filter(function (p) { return !props.project || p.id === props.project; }).map(function (p) {
    return { p: p, values: PtSums(props.daily, p.id, keys, M.pick) };
  });
  const totals = keys.map(function (_, i) { return layers.reduce(function (a, l) { return a + l.values[i]; }, 0); });
  const max = Math.max.apply(null, totals.concat([0]));
  if (max <= 0) return h(EmptyState, null, "Nothing to show for " + M.label.toLowerCase() + " in this period.");
  const W = keys.length * 10, bars = [];
  keys.forEach(function (k, i) {
    let y = 100;
    layers.forEach(function (l) {
      const height = (l.values[i] / max) * 100;
      if (height <= 0) return;
      y -= height;
      bars.push(h("rect", { key: k + l.p.id, x: i * 10 + 1.5, y: y, width: 7, height: height, className: PtColor(props.projects, l.p.id) }));
    });
  });
  const active = keys.map(function (k, i) { return [k, i]; }).filter(function (x) { return totals[x[1]] > 0; });
  const mid = keys[Math.floor((keys.length - 1) / 2)];
  const parts = function (i) {
    return layers.filter(function (l) { return l.values[i] > 0; }).map(function (l) { return l.p.label + " " + M.fmt(l.values[i]); }).join(", ");
  };
  return h("div", { className: "poly-pt-perday" },
    table ? h(Table, { columns: layers.length > 1 ? ["Day", M.label, "Per project"] : ["Day", M.label], caption: M.label + " per day, newest first" },
      active.slice().reverse().map(function (x) {
        return h("tr", { key: x[0] }, h("td", null, PtDate(x[0], { weekday: "short", day: "numeric", month: "short" })),
          h("td", { className: "poly-mono" }, M.fmt(totals[x[1]])), layers.length > 1 ? h("td", null, parts(x[1])) : null);
      }))
      : h("div", null,
        h("svg", { className: "poly-pt-bars", viewBox: "0 0 " + W + " 100", preserveAspectRatio: "none", "aria-hidden": "true", focusable: "false" },
          h("g", { className: "poly-pt-bars-grow" }, bars)),
        h("div", { className: "poly-pt-axis", "aria-hidden": "true" },
          h("span", null, PtDate(keys[0])), keys.length > 2 ? h("span", null, PtDate(mid)) : null, h("span", null, PtDate(keys[keys.length - 1]))),
        h("ul", { className: "poly-sr" }, active.map(function (x) {
          return h("li", { key: x[0] }, PtDate(x[0], { weekday: "long", day: "numeric", month: "long" }) + ": " + M.fmt(totals[x[1]]) +
            (layers.length > 1 ? ", " + parts(x[1]) : ""));
        }))),
    h("div", { className: "poly-pt-chart-foot" },
      h("ul", { className: "poly-legend poly-pt-legend" }, layers.map(function (l) {
        return h("li", { key: l.p.id }, h("i", { className: "poly-key " + PtColor(props.projects, l.p.id) }), l.p.label + " ",
          h("strong", null, M.fmt(PtTotal(l.values))));
      })),
      h(PtAsTable, { on: table, set: setTable })));
}

/** The chats of the period, newest first, as ponytail's board lists its sessions. */
function PtChats(props) {
  const q = props.query.trim().toLowerCase();
  const rows = props.rows.filter(function (r) {
    if (props.project && r.project !== props.project) return false;
    return !q || [r.title, PtProjectLabel(props.projects, r.project), r.model || "", r.source || ""].join(" ").toLowerCase().indexOf(q) >= 0;
  });
  const most = Math.max.apply(null, rows.map(function (r) { return r.busy_s; }).concat([1]));
  const search = h(Input, { id: "poly-pt-search", type: "search", className: "poly-pt-search", value: props.query, placeholder: "Search chats",
    "aria-label": "Search chats", onChange: function (e) { props.onQuery(e.target.value); } });
  return h(Card, { title: "Chats", className: "poly-pt-chats", extra: search },
    rows.length ? h(Table, { columns: ["Chat", "Busy time", "Cost", "Tokens in / out", "Turns", "Level", "Tests", "Reuse"], caption: "Chats in this period" },
      rows.slice(0, PtShownRows).map(function (r) {
        return h("tr", { key: r.id },
          h("td", { className: "poly-pt-chat" },
            h("div", { className: "poly-pt-chat-title", title: r.title || undefined }, r.title || "Untitled chat"),
            h("div", { className: "poly-muted poly-pt-sub" }, [props.project ? null : PtProjectLabel(props.projects, r.project), PtWhen(r.started), r.model, r.source]
              .filter(Boolean).join(" · ")),
            h("span", { className: "poly-pt-chat-bar " + PtColor(props.projects, r.project), style: { width: Math.max(4, (100 * r.busy_s) / most) + "%" }, "aria-hidden": "true" })),
          h("td", { className: "poly-mono" }, PtDuration(r.busy_s)),
          h("td", { className: "poly-mono" }, PtCost(r)),
          h("td", { className: "poly-mono" }, PtTokens(r.tokens_in) + " / " + PtTokens(r.tokens_out)),
          h("td", { className: "poly-mono" }, PtCount(r.turns)),
          h("td", null, h(PtLevel, { level: r.level })),
          h("td", null, h(PtTests, { tests: r.tests }), r.open > 0 ? " " : null, h(PtOpen, { open: r.open })),
          h("td", { className: "poly-mono", title: r.reuse == null ? undefined : r.reused + " reused, " + r.created + " new" }, PtReuse(r)));
      }))
      : h(EmptyState, null, q ? "No chat matches." : "No chats in this period."),
    rows.length > PtShownRows || props.more ? h("p", { className: "poly-muted poly-small" },
      (rows.length > PtShownRows ? "The newest " + PtShownRows + " of " + plural(rows.length, "chat") + " are listed. " : "") +
      (props.more ? plural(props.more, "older chat") + " of this period are not sent to the page." : "")) : null);
}

/** Corner points of a hexagon with its tip up. */
function PtHex(cx, cy, r) {
  let d = "";
  for (let k = 0; k < 6; k++) {
    const a = (Math.PI / 3) * k - Math.PI / 2;
    d += (k ? "L" : "M") + (cx + r * Math.cos(a)).toFixed(1) + "," + (cy + r * Math.sin(a)).toFixed(1);
  }
  return d + "Z";
}

/** The last twelve weeks as ponytail's honeycomb: a column per week, a row per weekday, darker for more busy time.
    The active days and the streak count from it; the facts are of the period. */
function PtActivity(props) {
  const [table, setTable] = useState(false);
  const keys = PtDays(PtShift(props.today, 1 - PtHeatDays), props.today);
  const vals = PtSums(props.daily, props.project, keys, function (d) { return d.busy_s; });
  const max = Math.max.apply(null, vals.concat([0]));
  const r = 17, w = Math.sqrt(3) * r, left = 44, top = r + 2, firstDow = new Date(keys[0] + "T12:00:00").getDay();
  const cols = Math.ceil((keys.length + firstDow) / 7), right = left + cols * w + w / 2, ly = top + 6 * r * 1.5 + r + 20;
  const cells = keys.map(function (k, i) {
    const pos = i + firstDow, row = pos % 7, col = Math.floor(pos / 7), a = max ? vals[i] / max : 0;
    return h("path", { key: k, d: PtHex(left + col * w + (row % 2 ? w / 2 : 0), top + row * r * 1.5, r - 2),
      className: "poly-pt-heat poly-pt-heat-" + (vals[i] ? Math.min(4, Math.ceil(a * 4)) : 0), style: { animationDelay: col * 25 + "ms" } },
      h("title", null, PtDate(k) + ": " + (vals[i] ? PtDuration(vals[i]) : "no chat")));
  });
  const names = [1, 3, 5].map(function (n) {  // Monday, Wednesday and Friday of a week that starts on a Monday
    try { return new Date(2024, 0, n).toLocaleDateString(PtLocale(), { weekday: "short" }); } catch (e) { return ["Mon", "Wed", "Fri"][(n - 1) / 2]; }
  });
  const active = vals.filter(function (v) { return v > 0; }).length;
  let run = 0, longest = 0, streak = 0;
  vals.forEach(function (v) { run = v > 0 ? run + 1 : 0; longest = Math.max(longest, run); });
  for (let j = vals[vals.length - 1] > 0 ? vals.length - 1 : vals.length - 2; j >= 0 && vals[j] > 0; j--) streak++;  // today may still come
  const best = vals.indexOf(max);
  const f = props.facts || {};
  const facts = [
    ["Busiest day", f.busiest_day ? PtDate(f.busiest_day.day) + " · " + PtDuration(f.busiest_day.busy_s) : "none"],
    ["Longest chat", f.longest ? PtDuration(f.longest.busy_s) + (f.longest.title ? " · " + f.longest.title : "") : "none"],
    ["Average per chat", f.avg_busy_s != null ? PtDuration(f.avg_busy_s) : "none"],
    ["Average cost per chat", f.avg_cost != null ? PtMoney(f.avg_cost) + " (" + plural(f.priced, "priced chat") + ")" : "no priced chat"],
  ];
  return h(Card, { title: "Activity", className: "poly-pt-activity", extra: h(PtAsTable, { on: table, set: setTable }) },
    h("p", { className: "poly-muted poly-pt-sub" }, "Busy time per day, last 12 weeks"),
    table ? (active ? h(Table, { columns: ["Day", "Busy time"], caption: "Busy time per active day, last 12 weeks, newest first" },
      keys.map(function (k, i) { return [k, vals[i]]; }).filter(function (x) { return x[1] > 0; }).reverse().map(function (x) {
        return h("tr", { key: x[0] }, h("td", null, PtDate(x[0], { weekday: "short", day: "numeric", month: "short" })),
          h("td", { className: "poly-mono" }, PtDuration(x[1])));
      })) : h(Empty, null, "No active day in the last 12 weeks."))
    : h("svg", { className: "poly-pt-honey", viewBox: "0 0 " + Math.ceil(right + 2) + " " + Math.ceil(ly + 10), role: "img",
      "aria-label": "Busy time per day, last 12 weeks: " + plural(active, "active day") +
        (max > 0 ? ", the most on " + PtDate(keys[best]) + " with " + PtDuration(max) : "") },
      cells,
      names.map(function (n, i) { return h("text", { key: i, x: 0, y: top + (1 + 2 * i) * r * 1.5 + 4, className: "poly-pt-heat-day" }, n); }),
      h("text", { x: right - 40 - 4 * 15 - 14, y: ly + 4, textAnchor: "end", className: "poly-pt-heat-day" }, "Less"),
      [1, 2, 3, 4].map(function (b, i) { return h("path", { key: b, d: PtHex(right - 40 - (3 - i) * 15 - 15, ly, 6.5), className: "poly-pt-heat poly-pt-heat-" + b }); }),
      h("text", { x: right, y: ly + 4, textAnchor: "end", className: "poly-pt-heat-day" }, "More")),
    h("div", { className: "poly-pt-heroes" },
      h("div", null, h("div", { className: "poly-pt-hero-label" }, "Active days"),
        h("div", { className: "poly-pt-hero-value" }, PtCount(active)),
        h("div", { className: "poly-muted poly-pt-sub" }, Math.round((100 * active) / PtHeatDays) + "% of the last " + PtHeatDays + " days")),
      h("div", null, h("div", { className: "poly-pt-hero-label" }, "Streak"),
        h("div", { className: "poly-pt-hero-value" }, plural(streak, "day")),
        h("div", { className: "poly-muted poly-pt-sub" }, "longest " + plural(longest, "day")))),
    h(KeyValue, { items: facts }));
}

/** ponytail's level per chat, from the markers its hook writes into the messages it changes. */
function PtLevels(props) {
  const chats = props.levels.chats || {}, turns = props.levels.turns || {};
  const order = PtLevelOrder.filter(function (l) { return chats[l] || turns[l]; });
  const total = PtTotal(order.map(function (l) { return chats[l] || 0; }));
  return h(Card, { title: "Level per chat", className: "poly-pt-levels" },
    total ? h("div", null,
      h("div", { className: "poly-pt-split", "aria-hidden": "true" }, order.filter(function (l) { return chats[l]; }).map(function (l) {
        return h("span", { key: l, className: "poly-pt-lv-" + l, style: { flexGrow: chats[l] } });
      })),
      h("ul", { className: "poly-legend" }, order.map(function (l) {
        return h("li", { key: l }, h("i", { className: "poly-key poly-pt-lv-" + l }), (l === "none" ? "no marker" : l) + " ",
          h("strong", null, plural(chats[l] || 0, "chat")), ", " + plural(turns[l] || 0, "turn"));
      })),
      h("p", { className: "poly-muted poly-small" }, "A chat's level is the last one ponytail wrote into it; no marker means ponytail changed none of its messages. All projects."))
      : h(EmptyState, null, "No chats in this period."));
}

/** Claude Code's sessions from ponytail's own band, read only and labelled as such. */
function PtClaudeCode(props) {
  const lane = props.lane;
  if (!lane) return null;
  const rows = (lane.rows || []).filter(function (r) { return r.day >= props.first; });
  const sum = function (pick) { return PtTotal(rows.map(pick)); };
  return h(Card, { title: "Claude Code (read only, from ponytail's band files)", label: "Claude Code, read only", className: "poly-pt-lane" },
    h("p", { className: "poly-muted poly-small" }, "ponytail's band writes these in Claude Code; Polytropos only reads them, from " +
      plural(lane.files, "file") + " in " + lane.folder + ". Cost is the API price Claude Code reports, not a bill."),
    lane.skipped ? h("p", { className: "poly-pt-warn poly-small" }, plural(lane.skipped, "file") + " could not be read as a band file, so " +
      (lane.skipped === 1 ? "its" : "their") + " sessions are missing here.") : null,
    rows.length ? h("div", { className: "poly-stats poly-pt-lane-stats" },
      h(Stat, { value: rows.length, label: "sessions" }),
      h(Stat, { value: PtDuration(sum(function (r) { return r.busy_s; })), label: "agent time" }),
      h(Stat, { value: PtMoney(sum(function (r) { return r.cost; })), label: "cost" }),
      h(Stat, { value: PtTokens(sum(function (r) { return r.tokens; })), label: "tokens" })) : null,
    rows.length ? h(Table, { columns: ["Session", "Project", "Started", "Agent time", "Cost", "Tokens", "Turns", "Tests", "Level"], caption: "Claude Code sessions in this period" },
      rows.slice(0, PtShownRows).map(function (r, i) {
        return h("tr", { key: r.day + r.time + i },
          h("td", { className: "poly-pt-chat" }, h("div", { className: "poly-pt-chat-title" }, r.name || "Untitled session"),
            r.model ? h("div", { className: "poly-muted poly-pt-sub" }, r.model) : null),
          h("td", null, r.project || "none"),
          h("td", { className: "poly-mono" }, PtDate(r.day) + (r.time ? " " + r.time : "")),
          h("td", { className: "poly-mono" }, PtDuration(r.busy_s)),
          h("td", { className: "poly-mono" }, PtMoney(r.cost)),
          h("td", { className: "poly-mono" }, PtTokens(r.tokens)),
          h("td", { className: "poly-mono" }, PtCount(r.turns)),
          h("td", null, r.tests || (r.level === "import" ? "not recorded" : "not run"), r.open > 0 ? " " : null, h(PtOpen, { open: r.open })),
          h("td", null, r.level || "unknown"));
      })) : h(EmptyState, null, "No Claude Code session in this period."),
    rows.length > PtShownRows ? h("p", { className: "poly-muted poly-small" }, "The newest " + PtShownRows + " of " + plural(rows.length, "session") + " are listed.") : null);
}

/** Text for the card's XML: escaped, so a project's name cannot break the image. */
function PtXml(s) {
  return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&apos;" }[c]; });
}

/** The theme's colours where the card shows, resolved through a hidden probe as the graph reads them, so the saved
    image looks like the page. A see-through card takes the first solid background behind it; CSS system colours when
    the page gives none. */
function PtThemeColors(probe) {
  const out = { bg: "Canvas", text: "CanvasText", muted: "GrayText", accent: "Highlight" };
  if (!probe || !probe.style || typeof window.getComputedStyle !== "function") return out;
  const cs = window.getComputedStyle(probe);
  const read = function (name) { probe.style.color = "var(" + name + ")"; return cs.color; };
  const seen = function (c) { return c && c !== "transparent" && !/^rgba\([^)]*,\s*0\)$/.test(c) ? c : null; };
  const solid = function (c) { return seen(c) && c.indexOf("rgba(") < 0 && c.indexOf("/") < 0 ? c : null; };  // no alpha at all
  out.text = seen(read("--poly-text")) || out.text;
  out.muted = seen(read("--poly-muted")) || out.muted;
  out.accent = seen(read("--poly-local")) || out.accent;
  let bg = solid(read("--poly-card"));
  probe.style.color = "";
  for (let el = probe.parentElement; !bg && el; el = el.parentElement) bg = solid(window.getComputedStyle(el).backgroundColor);
  out.bg = bg || out.bg;
  return out;
}

/** The share card as an SVG of 1200 by 630, as ponytail's board makes it: the scope, busy time large, cost, tokens and
    chats, and a bar per day of busy time. */
function PtCardSvg(n, c) {
  const W = 1200, x0 = 72, base = 560, high = 180, bw = n.bars.length ? (W - 2 * x0) / n.bars.length : 0, fill = PtXml;
  const bars = n.bars.map(function (v, i) {
    const height = Math.max(0, v) * high;
    return height > 0 ? "<rect x=\"" + (x0 + i * bw + bw * 0.15).toFixed(1) + "\" y=\"" + (base - height).toFixed(1) + "\" width=\"" +
      Math.max(1, bw * 0.7).toFixed(1) + "\" height=\"" + height.toFixed(1) + "\" fill=\"" + fill(c.accent) + "\"/>" : "";
  }).join("");
  const stat = function (y, label, value) {
    return "<text x=\"760\" y=\"" + y + "\" font-size=\"22\" fill=\"" + fill(c.muted) + "\">" + PtXml(label) + "</text><text x=\"1128\" y=\"" + y +
      "\" text-anchor=\"end\" font-size=\"30\" font-family=\"ui-monospace, monospace\" fill=\"" + fill(c.text) + "\">" + PtXml(value) + "</text>";
  };
  return "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 1200 630\" width=\"1200\" height=\"630\" font-family=\"system-ui, sans-serif\">" +
    "<rect width=\"1200\" height=\"630\" fill=\"" + fill(c.bg) + "\"/>" +
    "<text x=\"72\" y=\"98\" font-size=\"30\" font-weight=\"600\" fill=\"" + fill(c.text) + "\">ponytail in Hermes</text>" +
    "<text x=\"1128\" y=\"98\" text-anchor=\"end\" font-size=\"22\" fill=\"" + fill(c.muted) + "\">" + PtXml(n.scope) + "</text>" +
    "<text x=\"72\" y=\"196\" font-size=\"24\" fill=\"" + fill(c.muted) + "\">Busy time</text>" +
    "<text x=\"68\" y=\"292\" font-size=\"96\" font-weight=\"600\" font-family=\"ui-monospace, monospace\" fill=\"" + fill(c.text) + "\">" + PtXml(n.busy) + "</text>" +
    stat(172, "Cost", n.cost) + stat(228, "Tokens", n.tokens) + stat(284, "Chats", n.chats) + bars +
    "<text x=\"72\" y=\"606\" font-size=\"16\" fill=\"" + fill(c.muted) + "\">Measured in Hermes by Polytropos</text></svg>";
}

/** [45] The share card of the scope and period on screen, to save as PNG or SVG. It names the project, no chat. */
function PtShare(props) {
  const probe = useRef(null);
  const [colors, setColors] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(function () {  // Hermes rewrites its colour variables on <html> when the theme changes; the graph follows it so too
    const read = function () { setColors(PtThemeColors(probe.current)); };
    const mo = typeof MutationObserver === "function" ? new MutationObserver(read) : null;
    if (mo) mo.observe(document.documentElement, { attributes: true, attributeFilter: ["style", "class", "data-theme"] });
    read();
    return function () { if (mo) mo.disconnect(); };
  }, []);
  const d = props.d, keys = props.keys, project = props.project;
  const sum = function (pick) { return PtTotal(PtSums(d.daily, project, keys, pick)); };
  const perDay = PtSums(d.daily, project, keys, PtMetrics.busy.pick), top = Math.max.apply(null, perDay.concat([0]));
  const n = { scope: props.label + " · last " + props.days + " days", busy: PtDuration(PtTotal(perDay)),
    cost: (sum(function (x) { return x.estimated || 0; }) > 0 ? "about " : "") + PtMoney(sum(PtMetrics.cost.pick)),
    tokens: PtTokens(sum(PtMetrics.tokens.pick)), chats: PtCount(sum(PtMetrics.chats.pick)),
    bars: perDay.map(function (v) { return top > 0 ? v / top : 0; }) };
  const svg = PtCardSvg(n, colors || PtThemeColors(null));
  const files = typeof Blob === "function" && typeof URL !== "undefined" && typeof URL.createObjectURL === "function" &&
    typeof document.createElement === "function";
  const png = files && typeof Image === "function";
  function download(blob, name) {
    const a = document.createElement("a"), url = URL.createObjectURL(blob);
    a.href = url;
    a.download = name;
    a.hidden = true;
    document.body.appendChild(a);  // a link outside the page does not download in every browser
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
  }
  function asSvg() { download(new Blob([svg], { type: "image/svg+xml" }), "ponytail-card.svg"); }
  function asPng() {  // drawn from the SVG on a canvas; the SVG when this browser cannot
    setBusy(true);
    const img = new Image();
    const fallback = function () { setBusy(false); asSvg(); notify("Saved as SVG: this browser could not draw the PNG", "error"); };
    img.onload = function () {
      try {
        const canvas = document.createElement("canvas");
        canvas.width = 1200;
        canvas.height = 630;
        canvas.getContext("2d").drawImage(img, 0, 0);
        canvas.toBlob(function (blob) { if (!blob) { fallback(); return; } setBusy(false); download(blob, "ponytail-card.png"); });
      } catch (e) { fallback(); }
    };
    img.onerror = fallback;
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  }
  return h(Card, { title: "Share card", className: "poly-pt-share", label: "Share card" },
    h("span", { ref: probe, hidden: true }),
    h("img", { className: "poly-pt-share-img", src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg), width: 1200, height: 630,
      alt: "Share card: " + n.scope + ", busy time " + n.busy + ", cost " + n.cost + ", " + n.tokens + " tokens, " + n.chats + " chats" }),
    files ? h("div", { className: "poly-inline poly-pt-share-save" },
      png ? h(Button, { disabled: busy, "aria-busy": busy, onClick: asPng }, busy ? "Saving…" : "Save PNG") : null,
      h(Button, { variant: png ? "ghost" : undefined, onClick: asSvg }, "Save SVG"))
      : h("p", { className: "poly-muted poly-small" }, "This browser cannot save a file from the page."),
    h("p", { className: "poly-muted poly-small" }, "In this theme's colours, with busy time per day along the bottom. It names the project shown and no chat."));
}

function PtBoard() {
  const [days, setDays] = useState(30);
  const [scope, setScope] = useState("");
  const [metric, setMetric] = useState("busy");
  const [query, setQuery] = useState("");
  const [share, setShare] = useState(false);
  const b = usePoll("/ponytail/board?days=" + days, 60000);
  const d = b.data && b.data.days === days ? b.data : null;
  const projects = (d && d.projects) || [];
  const project = projects.some(function (p) { return p.id === scope; }) ? scope : "";
  const periods = h(TabsList, { className: "poly-pt-periods", role: "group", "aria-label": "Period" }, PtPeriods.map(function (p) {
    return h(TabsTrigger, { key: p[0], value: String(p[0]), active: days === p[0], "aria-pressed": days === p[0],
      onClick: function () { setDays(p[0]); } }, p[1]);
  }));
  let body;
  if (b.missing) body = h(EmptyState, null, "This dashboard runs a Polytropos without the Ponytail board. Restart hermes dashboard to finish the update.");
  else if (!d && b.error) body = h(ErrorState, { error: b.error, title: "Could not read the board", onRetry: b.reload });
  else if (!d) body = h(Card, { title: "Board" }, h(Skeleton, { lines: 4, label: "Loading the board" }));
  else if (!d.found) body = h(EmptyState, null, "This profile has no session store yet. Hermes keeps one (state.db) from its first chat.");
  else if (d.problem) body = h(ErrorState, { error: d.problem, title: "Could not read Hermes's session store", onRetry: b.reload });
  else body = h(PtBoardBody, { d: d, days: days, project: project, metric: metric, setMetric: setMetric, query: query, setQuery: setQuery });
  const keys = d && d.found && !d.problem ? PtDays(d.period_since, d.today) : null;
  const chatsOf = function (id) { return keys ? PtTotal(PtSums(d.daily, id, keys, PtMetrics.chats.pick)) : 0; };
  return h("div", { className: "poly-stack poly-pt-board" },
    h("div", { className: "poly-pt-top" },
      h("div", null,
        h("h2", { className: "poly-pt-title" }, project ? PtProjectLabel(projects, project) : "All projects"),
        h("p", { className: "poly-muted poly-pt-sub" }, keys ? plural(chatsOf(project), "chat") + " in the last " + days + " days" : "Chats in Hermes, from its session store")),
      h("div", { className: "poly-pt-actions" }, periods,
        keys ? h(Button, { variant: "ghost", "aria-expanded": share, onClick: function () { setShare(!share); } }, "Share card") : null)),
    keys && projects.length ? h("div", { className: "poly-chips poly-pt-projects", role: "group", "aria-label": "Project" },
      [{ id: "", label: "All projects" }].concat(projects).map(function (p) {
        const on = p.id === project;
        return h("button", { key: p.id || "*all", type: "button", className: "poly-chip" + (on ? " poly-chip-on" : ""), "aria-pressed": on,
          onClick: function () { setScope(p.id); } },
          p.id ? h("i", { className: "poly-key " + PtColor(projects, p.id), "aria-hidden": "true" }) : null,
          p.label + " ", h("span", { className: "poly-muted" }, PtCount(chatsOf(p.id))));
      })) : null,
    d && b.error ? h(Problem, { text: "Could not refresh the board: " + b.error }) : null,
    share && keys ? h(PtShare, { d: d, keys: keys, project: project, days: days, label: project ? PtProjectLabel(projects, project) : "All projects" }) : null,
    body,
    d ? h(PtClaudeCode, { lane: d.claude_code, first: d.period_since }) : null);
}

function PtBoardBody(props) {
  const d = props.d, days = props.days, project = props.project;
  const keys = PtDays(d.period_since, d.today), before = PtDays(PtShift(d.period_since, -days), PtShift(d.period_since, -1));
  const sum = function (pick) { return PtTotal(PtSums(d.daily, project, keys, pick)); };
  const tokensIn = sum(function (x) { return x.tokens_in; }), tokensOut = sum(function (x) { return x.tokens_out; });
  const unpriced = sum(function (x) { return x.unpriced; }), estimated = sum(function (x) { return x.estimated || 0; });
  const cost = sum(PtMetrics.cost.pick);
  // An estimate in the sum makes the sum an estimate; $0 is explained only when it is all there is.
  const about = function (id) { return id === "cost" && estimated > 0 ? "about " : ""; };
  const costNote = [estimated ? plural(estimated, "session") + " estimated" : null, unpriced ? plural(unpriced, "session") + " without a price" : null]
    .filter(Boolean).join(", ") || (cost === 0 && sum(PtMetrics.chats.pick) > 0 ? "$0: FreeLLMAPI, Ollama or a plan" : null);
  function kpi(id, note) {
    const M = PtMetrics[id], values = PtSums(d.daily, project, keys, M.pick);
    const now = PtTotal(values), was = PtTotal(PtSums(d.daily, project, before, M.pick));
    return h(PtKpi, { key: id, id: id, label: M.label, value: about(id) + M.fmt(now), values: values, days: days, note: note,
      delta: was > 0 ? Math.round((100 * (now - was)) / was) : null });
  }
  const M = PtMetrics[props.metric];
  const total = sum(M.pick);
  return h("div", { className: "poly-stack" },
    h("div", { className: "poly-pt-kpis" },
      kpi("chats"), kpi("busy"), kpi("cost", costNote),
      kpi("tokens", PtTokens(tokensIn) + " in, " + PtTokens(tokensOut) + " out")),
    h(Card, { className: "poly-pt-chart", title: M.label + " per day",
      extra: h("div", { className: "poly-chips", role: "group", "aria-label": "Measure" }, Object.keys(PtMetrics).map(function (id) {
        return h("button", { key: id, type: "button", className: "poly-chip" + (props.metric === id ? " poly-chip-on" : ""),
          "aria-pressed": props.metric === id, onClick: function () { props.setMetric(id); } }, PtMetrics[id].label);
      })) },
      h("div", { className: "poly-pt-big" }, about(props.metric) + M.fmt(total), h("span", { className: "poly-muted poly-pt-sub" }, " in the last " + days + " days")),
      h(PtPerDay, { keys: keys, daily: d.daily, projects: d.projects, project: project, metric: props.metric })),
    h("div", { className: "poly-pt-grid" },
      h(PtChats, { rows: d.sessions, more: d.more, projects: d.projects, project: project, query: props.query, onQuery: props.setQuery }),
      h("div", { className: "poly-stack" },
        h(PtActivity, { daily: d.daily, project: project, today: d.today, facts: (d.facts || {})[project || "*all"] }),
        h(PtLevels, { levels: d.levels || {} }))),
    h("p", { className: "poly-muted poly-small" }, "From Hermes's session store, read only. Busy time is the agent's time from a message to its last " +
      "reply, at most two hours a turn. Cost is $0 for FreeLLMAPI, Ollama and plan turns, else the cost Hermes recorded, with " +
      "\"about\" when Hermes estimated it; a turn without one has no price, never an invented one. Tests, reuse and callers left " +
      "open come from Polytropos's ponytail hook, which keeps no command output and no file content."));
}
