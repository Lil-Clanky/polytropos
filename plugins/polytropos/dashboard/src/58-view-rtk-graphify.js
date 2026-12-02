// --- Token savers (p2-rtk-graphify): rtk, which shortens what the agent's commands print before the model reads it,
// and graphify, which answers questions about a project's code from a graph instead of many files. The numbers come
// from GET /rtk, /rtk/projects and /graphify, with a graph's /graphify/graph, /report and /explain; the controls run the
// actions of actions_rtk_graphify.py, and Hermes's own plugin switch for rtk's Hermes plugin. Contract:
// docs/dev/rtk-graphify.md.

const RgDays = [7, 30, 90];
const RgCommand = /^[A-Za-z0-9_.+\/-]{1,40}( [A-Za-z0-9_.+\/=:-]{1,40}){0,3}$/;  // as the server's rtk.exclude.* take it
const RgPlugin = "rtk-rewrite";
const RgProfile = /^[a-z0-9][a-z0-9_-]{0,63}$/;  // a profile name as Hermes allows it, safe on a command line
const RgKinds = {
  code: { style: "circle", label: "Code" },
  document: { style: "square", label: "Document" },
  paper: { style: "triangle", label: "Paper" },
  image: { style: "box", label: "Image" },
  rationale: { style: "diamond", label: "Rationale" },
  concept: { style: "ring", label: "Concept" },
  EXTRACTED: { style: "line", label: "Found in the source" },
  INFERRED: { style: "dashed", label: "Inferred" },
  AMBIGUOUS: { style: "alert", label: "Uncertain" },
};
const RgLiveLook = {  // [dot, word] per state of GET /rtk's live
  ok: ["ok", "Working"], stopped: ["bad", "Stopped rewriting"], idle: ["off", "Nothing to rewrite"],
  unknown: ["off", "Cannot tell"], off: ["warn", "Off in this profile"],
};
const RgQueryKinds = {  // the kinds of graphify's query log
  query: "Questions", explain: "Explain a name", path: "Path between two names", section: "Report section",
  mcp_query: "Questions over MCP",
};

/** The entries of the GET /actions poll by id. */
function RgEntries(acts) {
  const out = {};
  ((acts.data && acts.data.actions) || []).forEach(function (a) { out[a.id] = a; });
  return out;
}

// the actions' labels, as actions_rtk_graphify.py and actions.py give them, for a button the server has no entry for
const RgLabels = {
  "install.rtk": "Install rtk", "install.graphify": "Install graphify", "rtk.ledger.on": "Count this profile apart",
  "rtk.ledger.off": "Count with the whole machine", "rtk.history": "Keep rtk's history", "rtk.exclude.add": "Exclude from rtk",
  "rtk.exclude.remove": "Stop excluding", "rtk.telemetry.off": "Turn off rtk's telemetry", "rtk.repair": "Complete rtk's settings",
  "graphify.build": "Build the graph", "graphify.hook.on": "Keep fresh on commit", "graphify.hook.off": "Stop rebuilding on commit",
  "graphify.hint.on": "Add the hint for Hermes", "graphify.hint.off": "Remove the hint", "graphify.log.on": "Turn on the query log",
  "graphify.log.off": "Turn off the query log",
};

/** An action's button: the server's entry of it, or off with the reason when the server has none. */
function RgAction(props) {
  const entry = props.byId[props.id];
  return h(ActionButton, { action: entry, label: props.label || (entry && entry.label) || RgLabels[props.id] || props.id, args: props.args, variant: props.variant || "outline",
    why: entry ? null : noEntry(props.acts), onDone: props.onDone });
}

function RgSize(n) {
  if (typeof n !== "number") return "unknown";
  return n >= 1e6 ? (n / 1e6).toFixed(1) + " MB" : n >= 1e3 ? Math.round(n / 1e3) + " kB" : plural(n, "byte");
}

/** A duration in milliseconds, in seconds, minutes or hours. */
function RgDuration(ms) {
  if (typeof ms !== "number") return "unknown";
  return ms < 60000 ? seconds(ms) : ms < 7200000 ? Math.round(ms / 60000) + " min" : (ms / 3600000).toFixed(1) + " h";
}

/** A setting: its name, the control and a line on what it does. */
function RgRow(props) {
  return h("div", { className: "poly-rg-row" },
    h("div", { className: "poly-rg-row-name" }, props.name),
    h("div", { className: "poly-rg-row-body" },
      h("div", { className: "poly-inline" }, props.children),
      props.note ? h("p", { className: "poly-muted poly-rg-note" }, props.note) : null));
}

/** Whether rtk still rewrites the agent's commands, as a line with a mark that is not colour alone. */
function RgLive(props) {
  const l = props.live || {}, look = RgLiveLook[l.state];
  if (!look) return null;
  return h("div", { className: "poly-rg-live poly-rg-live-" + l.state, role: l.state === "stopped" ? "alert" : undefined },
    h(StatusDot, { state: look[0] }),
    h("p", null, h("strong", null, look[1] + ": "), l.text || ""));
}

/** rtk's Hermes plugin in this profile: Hermes's own switch when its SDK has one, else the command for this profile. */
function RgPluginSwitch(props) {
  const p = props.plugin || {}, sdkApi = SDK.api;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  if (!p.installed) {
    return h(RgAction, { id: "install.rtk", label: "Install rtk and its Hermes plugin", byId: props.byId, acts: props.acts, onDone: props.onDone });
  }
  const can = !!(sdkApi && typeof sdkApi.enableAgentPlugin === "function" && typeof sdkApi.disableAgentPlugin === "function");
  if (!can) {
    const profile = RgProfile.test(props.profile || "") ? "-p " + props.profile + " " : "";
    return p.enabled ? h("span", null, "On") : h(CopyCommand, { command: "hermes " + profile + "plugins enable " + RgPlugin, note: "then restart the gateway" });
  }
  function flip(on) {
    setBusy(true);
    Promise.resolve(on ? sdkApi.enableAgentPlugin(RgPlugin) : sdkApi.disableAgentPlugin(RgPlugin)).then(function (res) {
      setBusy(false);
      setNote(res && res.restart_required ? "Restart the gateway, so the change takes effect." : null);
      notify(on ? "rtk's Hermes plugin is on" : "rtk's Hermes plugin is off");
      props.onDone();
    }, function (e) {
      setBusy(false);
      notify(problem(e), "error");
    });
  }
  return h("span", { className: "poly-inline" },
    h(Switch, { on: !!p.enabled, disabled: busy, label: "Rewrite this profile's commands with rtk", onChange: flip }),
    h("span", null, p.enabled ? "On" : "Off"),
    note ? h("span", { className: "poly-muted", role: "status" }, note) : null);
}

/** What rtk's telemetry does: rtk sends only when config.toml turns it on, the user agreed, and no variable stops it. */
function RgTelemetryNote(s) {
  if (s.telemetry_sending) return "rtk sends anonymous usage numbers to its makers: it is on in config.toml and you agreed to it.";
  if (s.telemetry && s.telemetry_env_off) return "On in config.toml, but RTK_TELEMETRY_DISABLED=1 stops it for the agent, so rtk sends nothing.";
  if (s.telemetry) return "On in config.toml, but rtk sends nothing until you agree, which rtk asks itself.";
  return s.telemetry_env_off ? "Off, and RTK_TELEMETRY_DISABLED=1 keeps it off." : "Off, as rtk ships: it sends nothing.";
}

function RgRtkSettings(props) {
  const d = props.d, s = d.settings || {}, ledger = d.ledger || {};
  const [history, setHistory] = useState(null);
  const [draft, setDraft] = useState("");
  const pass = { byId: props.byId, acts: props.acts, onDone: props.onDone };
  const chosen = history == null ? s.history_days : history;
  const command = draft.trim(), fits = RgCommand.test(command);
  return h(Section, { title: "Settings", className: "poly-rg-settings" },
    s.problem ? h("div", { className: "poly-problem poly-rg-config", role: "alert" }, h("p", null, s.problem + "."),
      (s.repair || []).length ? h(RgAction, Object.assign({ id: "rtk.repair" }, pass)) : null) : null,
    h(RgRow, { name: "In this profile", note: "rtk's Hermes plugin rewrites the agent's terminal commands into rtk's shorter ones before they run." },
      h(RgPluginSwitch, Object.assign({ plugin: d.plugin, profile: d.profile }, pass))),
    h(RgRow, { name: "Counting", note: ledger.on
      ? "rtk counts this profile's commands in a file of its own" + (ledger.started ? "." : ". Nothing is counted there yet: it starts after the gateway's next restart.")
      : "rtk counts every agent on this machine in one file, so the numbers above are more than Hermes's own." },
      ledger.on ? h(RgAction, Object.assign({ id: "rtk.ledger.off", variant: "ghost" }, pass)) : h(RgAction, Object.assign({ id: "rtk.ledger.on" }, pass))),
    h(RgRow, { name: "History", note: "How long rtk keeps the record of each command. Older days drop out of the numbers." },
      h(Select, { label: "Days of history rtk keeps", value: String(chosen),
        options: (s.history_choices || []).map(function (n) { return [String(n), plural(n, "day")]; }),
        onChange: function (v) { setHistory(Number(v)); } }),
      chosen !== s.history_days ? h(RgAction, Object.assign({}, pass, { id: "rtk.history", label: "Keep " + plural(chosen, "day"), args: { days: chosen },
        onDone: function () { setHistory(null); props.onDone(); } })) : null),
    h(RgRow, { name: "Left alone", note: "rtk passes these commands through as they are, for every agent. A word matches its start: git log also covers git log --stat." },
      (s.exclude || []).length ? h("ul", { className: "poly-rg-excluded", "aria-label": "Commands rtk leaves alone" }, s.exclude.map(function (c) {
        return h("li", { key: c }, h("code", null, c),
          h(RgAction, Object.assign({}, pass, { id: "rtk.exclude.remove", label: "Stop excluding " + c, args: { command: c }, variant: "ghost" })));
      })) : h("span", { className: "poly-muted" }, "none"),
      h(Input, { className: "poly-input poly-rg-draft", value: draft, placeholder: "git log", "aria-label": "A command for rtk to leave alone",
        onChange: function (e) { setDraft(e.target.value); } }),
      fits ? h(RgAction, Object.assign({}, pass, { id: "rtk.exclude.add", label: "Leave " + command + " alone", args: { command: command },
        onDone: function (res, err) { if (!err) setDraft(""); props.onDone(); } }))
        : command ? h("span", { className: "poly-muted" }, "Letters, digits and . _ + / - only, at most four words.") : null),
    h(RgRow, { name: "Telemetry", note: RgTelemetryNote(s) },
      h("span", null, s.telemetry_sending ? "Sending" : s.telemetry ? "On, sends nothing" : "Off"),
      s.telemetry ? h(RgAction, Object.assign({ id: "rtk.telemetry.off" }, pass)) : null),
    h("p", { className: "poly-muted poly-rg-note" }, "rtk keeps these settings in " + (s.path || "its config.toml") + ", for every agent and profile on this machine. Uninstall puts back what Polytropos changed there."));
}

/** What rtk saved per project folder. Each folder is one `rtk gain` on the server, so it is asked only when opened. */
function RgRtkProjects(props) {
  const r = usePoll("/rtk/projects?days=" + props.days, 300000);
  const d = r.data;
  if (!d) {
    return r.error ? h(ErrorState, { title: "Could not load the numbers per project", error: r.error, onRetry: r.reload })
      : h(Skeleton, { lines: 3, label: "Loading the numbers per project" });
  }
  const rows = d.projects || [];
  return h("div", { className: "poly-stack" },
    d.error ? h(ErrorState, { title: "rtk gave no numbers per project", error: d.error, onRetry: r.reload }) : null,
    rows.length ? h(Table, { columns: ["Project", "Estimated tokens saved", "Commands", "Output cut", "Run time"],
      caption: "What rtk saved per project folder in " + plural(d.days, "day") }, rows.map(function (row) {
      return h("tr", { key: row.root },
        h("th", { scope: "row" }, row.name, h("span", { className: "poly-muted poly-rg-path poly-rg-cell-path" }, row.root)),
        h("td", null, num(row.saved)), h("td", null, num(row.commands)),
        h("td", null, typeof row.pct === "number" ? row.pct + "%" : "unknown"), h("td", null, RgDuration(row.time_ms)));
    })) : d.error ? null : h(EmptyState, null, "rtk recorded no commands in the folders Hermes knows in the last " + plural(d.days, "day") + "."),
    d.more ? h("p", { className: "poly-muted poly-rg-note" }, plural(d.more, "more folder") + " not counted: the panel asks rtk about 20 folders at most, for 30 seconds.") : null,
    h("p", { className: "poly-muted poly-rg-note" }, "rtk counts a command for the folder it ran in and the folders above it, so a folder's numbers hold those of the folders in it."));
}

function RgRtk(props) {
  const [days, setDays] = useState(30);
  const [perProject, setPerProject] = useState(false);
  const r = usePoll("/rtk?days=" + days, 60000);
  const last = useRef(null);
  if (r.data) last.current = r.data;
  const d = r.data || last.current;  // the other period's numbers until this one's arrive
  const reload = function () { r.reload(); };
  const pass = { byId: props.byId, acts: props.acts, onDone: reload };
  const title = "rtk: shorter command output";
  if (!d) {
    return h(Card, { title: title, label: "rtk" }, r.error
      ? h(ErrorState, { title: "Could not load rtk's numbers", error: r.error, onRetry: reload })
      : h(Skeleton, { lines: 4, label: "Loading rtk's numbers" }));
  }
  if (!d.installed) {
    return h(Card, { title: title, label: "rtk" }, h(EmptyState, { action: h(RgAction, Object.assign({ id: "install.rtk", label: "Install rtk", variant: "primary" }, pass)) },
      "rtk is not installed. It shortens what the agent's commands print, such as git status or a test run, before the model reads it, so each turn sends fewer tokens."));
  }
  const p = d.period || {}, t = d.total || {}, scope = d.scope === "profile" ? "this profile" : "all agents on this machine";
  const each = p.commands ? p.time_ms / p.commands : null;
  const chips = h("div", { className: "poly-chips", role: "group", "aria-label": "Period of rtk's numbers" }, RgDays.map(function (n) {
    return h("button", { key: n, type: "button", "aria-pressed": days === n, className: "poly-chip" + (days === n ? " poly-chip-on" : ""),
      onClick: function () { setDays(n); } }, plural(n, "day"));
  }));
  return h(Card, { title: title, extra: chips, label: "rtk" },
    r.error ? h(ErrorState, { title: "Could not refresh rtk's numbers", error: r.error, onRetry: reload }) : null,
    h(RgLive, { live: d.live }),
    d.error ? h(ErrorState, { title: "rtk gave no numbers", error: d.error, onRetry: reload }) : h("div", { className: "poly-stats" },
      h(Stat, { value: p.saved, label: "estimated tokens saved in " + plural(p.days, "day") + ", " + scope,
        trend: (p.series || []).map(function (x) { return x.saved; }), trendLabel: "Estimated tokens saved per day" }),
      h(Stat, { value: p.commands, label: "commands rewritten in " + plural(p.days, "day") }),
      h(Stat, { value: typeof p.pct === "number" ? p.pct + "%" : "none yet", label: "of their output cut" }),
      h(Stat, { value: RgDuration(p.time_ms), label: "those commands ran" + (each != null ? ", " + RgDuration(each) + " each on average" : "") }),
      h(Stat, { value: t.saved, label: "estimated tokens saved in all the history rtk keeps" })),
    h("p", { className: "poly-muted poly-rg-note" }, (d.scope === "profile"
      ? "These are this profile's own numbers, from its ledger."
      : "rtk counts every agent on this machine in one file, so these numbers are more than Hermes's own.") +
      " rtk counts its days in UTC and estimates tokens from the size of what it cut, about four characters a token: not the tokens a provider counts or bills."),
    h(Section, { title: "Per project", className: "poly-rg-per-project", extra: h(Button, { variant: "ghost", "aria-expanded": perProject,
      onClick: function () { setPerProject(!perProject); } }, perProject ? "Hide the numbers per project" : "Show the numbers per project") },
      perProject ? h(RgRtkProjects, { days: days }) : null),
    h(RgRtkSettings, { d: d, byId: props.byId, acts: props.acts, onDone: reload }));
}

/** The share of a graph's links that graphify found in the source, inferred, or doubts. */
function RgShares(gr) {
  if (!gr.edges || typeof gr.extracted !== "number") return null;
  return pct(gr.extracted, gr.edges) + "% found in the source, " + pct(gr.inferred || 0, gr.edges) + "% inferred, " +
    pct(gr.ambiguous || 0, gr.edges) + "% uncertain";
}

/** The agent's queries of a graph per kind, from the query log: how many, per day, how much each returned and took. */
function RgUsage(props) {
  const per = props.u.per_kind || {};
  const kinds = Object.keys(per).sort(function (a, b) { return per[b].count - per[a].count; });
  if (!kinds.length) return null;
  return h(Table, { className: "poly-rg-usage", columns: ["Kind", "Queries", "Per day", "Nodes returned, on average", "Time, on average"],
    caption: "The agent's queries of the graph of " + props.name + " by kind, in " + plural(props.days, "day") }, kinds.map(function (k) {
    const x = per[k];
    return h("tr", { key: k },
      h("th", { scope: "row" }, RgQueryKinds[k] || k),
      h("td", null, h("span", { className: "poly-inline" }, num(x.count), h(Sparkline, { values: x.series, label: (RgQueryKinds[k] || k) + " per day" }))),
      h("td", null, typeof x.per_day === "number" ? x.per_day.toFixed(2) : "unknown"),
      h("td", null, typeof x.nodes === "number" ? num(x.nodes) : "unknown"),
      h("td", null, typeof x.ms === "number" ? RgDuration(x.ms) : "unknown"));
  }));
}

/** graphify's report of a graph, as text in folding sections. Its path carries the build time, so a rebuild asks anew. */
function RgReport(props) {
  const p = props.p;
  const r = usePoll("/graphify/report?project=" + p.id + "&built=" + p.graph.built, 600000);
  const d = r.data;
  if (!d) {
    return r.error ? h(ErrorState, { title: "Could not load the report", error: r.error, onRetry: r.reload })
      : h(Skeleton, { lines: 4, label: "Loading the report" });
  }
  const sections = d.sections || [];
  return h("div", { className: "poly-rg-report", role: "region", "aria-label": "Report of " + p.name },
    sections.length ? sections.map(function (s, i) {
      return h("details", { key: i, className: "poly-rg-report-part", open: i === 0 },
        h("summary", null, s.title),
        h("ul", { className: "poly-rg-report-items" }, (s.items || []).map(function (it, j) {
          return h("li", { key: j, className: "poly-rg-report-" + it.type },
            it.type === "ol" ? it.n + ". " + it.text : it.text,
            it.sub ? h("span", { className: "poly-muted poly-rg-report-sub" }, it.sub) : null);
        })),
        s.more ? h("p", { className: "poly-muted poly-rg-note" }, plural(s.more, "more line") + " in GRAPH_REPORT.md.") : null);
    }) : h(EmptyState, null, "The report has no sections yet."),
    d.truncated ? h("p", { className: "poly-muted poly-rg-note" }, "The report goes on in graphify-out/GRAPH_REPORT.md.") : null);
}

function RgProject(props) {
  const p = props.p, gr = p.graph, u = p.usage;
  const [report, setReport] = useState(false);
  const pass = { byId: props.byId, acts: props.acts, onDone: props.onDone };
  const fresh = !gr ? h(Badge, { tone: "plain" }, "no graph yet")
    : p.git && !p.commits ? h(Badge, { tone: "plain" }, "no commits yet")
    : gr.fresh === true ? h(Badge, { tone: "ok" }, "up to date")
    : typeof gr.behind === "number" && gr.behind > 0 ? h(Badge, { tone: "warn" }, plural(gr.behind, "commit") + " behind")
    : h(Badge, { tone: "plain" }, "freshness unknown");
  return h("li", { className: "poly-rg-project" },
    h("div", { className: "poly-rg-project-head" }, h("strong", null, p.name), fresh,
      gr && gr.needs_update ? h(Badge, { tone: "warn" }, "documents changed") : null,
      h("span", { className: "poly-muted poly-rg-path" }, p.root)),
    gr ? h(KeyValue, { items: [
      ["Graph", gr.readable === false ? "too big to read here" : plural(gr.nodes, "node") + ", " + plural(gr.edges, "link") + ", " + plural(gr.communities, "community", "communities")],
      ["Links", gr.readable === false ? null : RgShares(gr)],
      ["Built", ago(gr.built) + (gr.version ? " with graphify " + gr.version : "")],
      ["Size", RgSize(gr.size)],
      ["Build cost", gr.cost ? tokens(gr.cost.input) + " tokens in and " + tokens(gr.cost.output) + " out, over " + plural(gr.cost.runs, "build") + " with a model" : "none: built from the code alone, without a model"],
      ["Documents", gr.needs_update ? "changed since the build. Rebuilding here reads the code only: for the documents, ask the agent to run the graphify skill with --update, which sends their text to its model." : null],
      ["Used", props.logOn ? (u ? plural(u.queries, "query", "queries") + " in " + plural(props.days, "day") + ", the last " + ago(u.last) : "no queries in " + plural(props.days, "day")) : null],
      ["Repository", p.repo && p.repo !== p.root ? p.repo : null],
      ["Rebuild on commit", p.hook === true ? "on" : p.hook === false ? "off" : p.git ? "unknown" : "not in a git repository"],
      ["Hint for Hermes", p.hint ? "in " + p.hint_file : "off"],
    ] }) : h("p", { className: "poly-muted" }, "Building the graph reads the code only: no model, no cost."),
    gr && props.logOn && u ? h(RgUsage, { u: u, name: p.name, days: props.days }) : null,
    h("div", { className: "poly-inline poly-rg-project-actions" },
      h(RgAction, Object.assign({}, pass, { id: "graphify.build", label: gr ? "Rebuild the graph" : "Build the graph", args: { project: p.id }, variant: gr ? "outline" : "primary" })),
      gr && gr.readable !== false ? h(Button, { onClick: props.onOpen, "aria-expanded": !!props.open, "aria-label": (props.open ? "Hide the graph of " : "Show the graph of ") + p.name },
        props.open ? "Hide the graph" : "Show the graph") : null,
      gr && gr.report ? h(Button, { variant: "ghost", onClick: function () { setReport(!report); }, "aria-expanded": report,
        "aria-label": (report ? "Hide the report of " : "Show the report of ") + p.name }, report ? "Hide the report" : "Show the report") : null,
      p.git ? h(RgAction, Object.assign({}, pass, { id: p.hook ? "graphify.hook.off" : "graphify.hook.on", args: { project: p.id }, variant: "ghost" })) : null,
      gr ? h(RgAction, Object.assign({}, pass, { id: p.hint ? "graphify.hint.off" : "graphify.hint.on", args: { project: p.id }, variant: "ghost",
        label: p.hint ? null : "Add the hint to " + p.hint_file })) : null),
    report && gr && gr.report ? h(RgReport, { p: p }) : null);
}

/** What one node of a graph is and what it links to, as graphify explain tells it; a linked name explains that one. */
function RgExplain(props) {
  const p = props.p;
  const e = usePoll("/graphify/explain?project=" + p.id + "&node=" + encodeURIComponent(props.node) + "&built=" + p.graph.built, 600000);
  const d = e.data;
  if (!d) {
    return e.error ? h(ErrorState, { title: "Could not explain this node", error: e.error, onRetry: e.reload })
      : h(Skeleton, { lines: 3, label: "Loading what the node links to" });
  }
  const links = d.connections || [];
  return h(Section, { title: d.label, className: "poly-rg-explain" },
    h(KeyValue, { items: [["Kind", (RgKinds[d.kind] || {}).label || d.kind], ["File", d.file ? d.file + (d.where ? " " + d.where : "") : null],
      ["Group", d.group], ["Links", plural(d.degree, "link")]] }),
    links.length ? h("ul", { className: "poly-rg-links", "aria-label": "What " + d.label + " links to" }, links.map(function (c, i) {
      const how = (RgKinds[c.confidence] || {}).label || c.confidence;
      const other = h(Button, { variant: "ghost", onClick: function () { props.onSelect(c.id); }, "aria-label": "Explain " + c.label }, c.label);
      return h("li", { key: c.id + " " + i },
        c.way === "out" ? [h("span", { key: "r" }, c.relation + " "), h("span", { key: "o" }, other)]
          : [h("span", { key: "o" }, other), h("span", { key: "r" }, " " + c.relation + " this")],
        h("span", { className: "poly-muted" }, ", " + how.toLowerCase()));
    })) : h("p", { className: "poly-muted" }, "It links to nothing."),
    d.more ? h("p", { className: "poly-muted poly-rg-note" }, "and " + plural(d.more, "more link")) : null);
}

function RgGraphView(props) {
  const p = props.p;
  const g = usePoll("/graphify/graph?project=" + p.id + "&built=" + p.graph.built, 600000);  // a rebuild asks anew
  const [selected, setSelected] = useState(null);
  const [search, setSearch] = useState("");
  const data = g.data;
  const title = "Graph of " + p.name;
  return h(Card, { title: title, label: title, extra: h(Button, { variant: "ghost", onClick: props.onClose, "aria-label": "Close the graph of " + p.name }, "Close") },
    !data ? (g.error ? h(ErrorState, { title: "Could not load the graph", error: g.error, onRetry: g.reload }) : h(Skeleton, { lines: 6, label: "Loading the graph" }))
      : h("div", { className: "poly-stack" },
        data.trimmed ? h("p", { className: "poly-muted" }, "It shows the " + num(data.nodes.length) + " best connected of " + plural(data.total_nodes, "node") + ".") : null,
        h(Input, { className: "poly-input poly-rg-find", value: search, placeholder: "Find a name", "aria-label": "Find in the graph",
          onChange: function (e) { setSearch(e.target.value); } }),
        h(PolyGraph, { nodes: data.nodes, edges: data.edges, kinds: RgKinds, label: "Code graph of " + p.name, search: search,
          selected: selected, onSelect: function (n) { setSelected(n ? n.id : null); }, height: 520, emptyText: "This graph has no nodes." }),
        selected ? h(RgExplain, { key: selected, p: p, node: selected, onSelect: setSelected })
          : h("p", { className: "poly-muted" }, "Choose a node to see what it links to.")));
}

/** graphify's version against the one Polytropos pins, and its skill in this profile: there, how old, how often used. */
function RgStatus(props) {
  const v = props.d.version || {}, s = props.d.skill || {}, pass = props.pass;
  const old = !!(v.installed && v.pinned && v.installed !== v.pinned);
  const stale = !!(s.present && s.version && v.installed && s.version !== v.installed);
  const used = s.uses != null ? "Hermes loaded it " + plural(s.uses, "time") + (s.last ? ", the last " + ago(s.last) : "") + "." : null;
  return h("div", { className: "poly-rg-status" },
    h(RgRow, { name: "Version", note: old ? "Polytropos is made for graphify " + v.pinned + ". Installing puts that version in place, and its skill in this profile." : null },
      h("span", null, v.installed ? "graphify " + v.installed + (old ? "" : v.pinned ? ", the version Polytropos pins" : "") : "unknown"),
      old ? h(RgAction, Object.assign({ id: "install.graphify", label: "Install graphify " + v.pinned }, pass)) : null),
    h(RgRow, { name: "Skill", note: !s.present ? "Without the skill the agent does not know the graph's commands. Installing graphify adds it to this profile."
      : stale ? "It came with graphify " + s.version + ", not " + v.installed + ": installing again writes it anew." + (used ? " " + used : "") : used },
      h("span", null, !s.present ? "not in this profile" : "in this profile" + (s.version ? ", from graphify " + s.version : "")),
      !s.present || stale ? h(RgAction, Object.assign({ id: "install.graphify", label: s.present ? "Write the skill anew" : "Add the skill" }, pass)) : null));
}

function RgGraphify(props) {
  const g = usePoll("/graphify", 60000);
  const [open, setOpen] = useState(null);  // the id of the project whose graph shows
  const reload = function () { g.reload(); };
  const pass = { byId: props.byId, acts: props.acts, onDone: reload };
  const title = "graphify: answers from a code graph";
  if (!g.data) {
    return h(Card, { title: title, label: "graphify" }, g.error
      ? h(ErrorState, { title: "Could not load the graphs", error: g.error, onRetry: reload })
      : h(Skeleton, { lines: 4, label: "Loading the graphs" }));
  }
  const d = g.data, list = d.projects || [], log = d.log || {};
  const shown = open ? list.filter(function (p) { return p.id === open && p.graph; })[0] : null;
  return h("div", { className: "poly-stack" },
    h(Card, { title: title, label: "graphify" },
      d.installed ? null : h(EmptyState, { action: h(RgAction, Object.assign({ id: "install.graphify", label: "Install graphify", variant: "primary" }, pass)) },
        "graphify is not installed. It turns a project's code into a graph of what calls and uses what, so the agent asks the graph instead of reading many files."),
      list.length ? h("ul", { className: "poly-rg-projects", "aria-label": "Projects" }, list.map(function (p) {
        return h(RgProject, Object.assign({ key: p.id, p: p, logOn: !!log.on, days: log.days || 30, open: open === p.id,
          onOpen: function () { setOpen(open === p.id ? null : p.id); } }, pass));
      })) : h(EmptyState, null, "Hermes knows no project folders in this profile yet. Add a project in Hermes, or set terminal.cwd, and it shows here."),
      d.installed ? h(RgStatus, { d: d, pass: pass }) : null,
      h(RgRow, { name: "Query log", note: log.on
        ? "graphify writes each query of the agent to a file in this profile, from the gateway's next restart on. The Used lines count them; the questions stay in that file."
        : "Off: graphify keeps no record of the agent's queries, so the panel cannot say how often a graph is used." },
        log.on ? h(RgAction, Object.assign({ id: "graphify.log.off", variant: "ghost" }, pass)) : h(RgAction, Object.assign({ id: "graphify.log.on" }, pass)))),
    shown ? h(RgGraphView, { key: shown.id, p: shown, onClose: function () { setOpen(null); } }) : null);
}

function RgSavers() {
  const acts = usePoll("/actions", 30000);
  const byId = RgEntries(acts);
  return h("div", { className: "poly-stack" }, h(RgRtk, { acts: acts, byId: byId }), h(RgGraphify, { acts: acts, byId: byId }));
}

POLY.views.push({ id: "savers", label: "Token savers", order: 70, Component: RgSavers });
POLY.help.push(
  { view: "savers", term: "rtk", text: "Rewrites the agent's terminal commands into shorter ones, such as git status into rtk git status, that print only what the model needs. It counts the tokens it saved." },
  { view: "savers", term: "Estimated tokens", text: "rtk counts a token for about every four characters of output it cut. A model's own tokenizer counts differently, so these are estimates, not the tokens a provider bills." },
  { view: "savers", term: "Ledger", text: "A file of this profile's own where rtk counts the agent's commands, so the numbers are Hermes's alone. Without it rtk counts every agent on the machine together." },
  { view: "savers", term: "graphify", text: "Builds a graph of a project's code: what calls, imports and uses what. The agent asks the graph a question instead of reading many files. Building from the code alone uses no model." },
  { view: "savers", term: "Up to date", text: "The graph was built at the commit the project is at now. Behind means commits came after it: rebuild, or let it rebuild on each commit." },
  { view: "savers", term: "Inferred link", text: "A link graphify reasoned out rather than found in the source, such as a call through a name it could not resolve. An uncertain link is one it doubts." },
  { view: "savers", term: "Documents changed", text: "Documents, papers or images in the project changed since the graph was built. graphify rebuilds code for free; the rest needs the graphify skill's --update, which sends their text to the agent's model." });
