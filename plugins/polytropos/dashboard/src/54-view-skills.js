// --- Polymetis: the view of Polymetis, the skill chooser (id "skills", the old Skills view). Its top turns it on and
// off and says what each mode changes, for which models and from when; then come the experiment, the decisions as
// turns run, the skills, a message to try, the report's numbers and its files (58-62). The routes are /polymetis/*
// (docs/dev/polymetis-ui.md). The text is English; numbers and dates follow the dashboard's language.
// p2-polymetis-ui; its other parts are 57-settings-polymetis.js, 58-63, 71-slot-skills.js and 73.

/** The dashboard's language, which Hermes sets on the page, for numbers and dates; else the browser's own. */
function PmLocale() {
  const root = document.documentElement;
  return (root && root.lang) || undefined;
}

/** A number or a date in the dashboard's language; the browser's when Hermes names one this browser lacks. */
function PmFormat(value, options) {
  try { return value.toLocaleString(PmLocale(), options); } catch (e) { return value.toLocaleString(undefined, options); }
}

function PmNum(n, digits) {
  return typeof n === "number" && isFinite(n) ? PmFormat(n, { maximumFractionDigits: digits == null ? 2 : digits }) : "unknown";
}
function PmCount(n, one, many) { return PmNum(n, 0) + " " + (n === 1 ? one : many || one + "s"); }
function PmPercent(fraction) {
  return typeof fraction === "number" && isFinite(fraction) ? PmFormat(fraction, { style: "percent", maximumFractionDigits: 0 }) : "unknown";
}

/** A day as Polymetis writes it (YYYY-MM-DD), in words. */
function PmDay(day) {
  const d = typeof day === "string" ? new Date(day + "T12:00:00") : null;
  return d && !isNaN(d.getTime()) ? PmFormat(d, { day: "numeric", month: "short", year: "numeric" }) : "unknown";
}

/** Today, or `days` later, as YYYY-MM-DD in this browser's time zone, the form a date field takes. */
function PmToday(days) {
  const d = new Date();
  d.setDate(d.getDate() + (days || 0));
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
}

/** A Unix time: its time of day when it is today, else its day and time. */
function PmTime(t) {
  if (typeof t !== "number") return "unknown";
  const d = new Date(t * 1000), today = d.toDateString() === new Date().toDateString();
  return PmFormat(d, today ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function PmSize(n) {
  if (typeof n !== "number") return "unknown";
  return n < 1024 ? PmCount(n, "byte") : n < 1048576 ? PmNum(n / 1024, 1) + " KB" : PmNum(n / 1048576, 1) + " MB";
}

/** A list or a mapping the server sent, or an empty one. */
function PmList(value) { return Array.isArray(value) ? value : []; }
function PmMapping(value) { return value && typeof value === "object" && !Array.isArray(value) ? value : {}; }
/** The command that moves Polymetis to newer code, as GET /polymetis/state gives it: the pack install for a pinned one. */
/** How to get a newer Polymetis: the command the server took from Hermes's install record (a pack install pins it),
    and why when it is the pack's. */
function PmUpdate(props) {
  const u = PmMapping(PmMapping(PmMapping(props.state).install).update);
  return h(CopyCommand, { command: u.command || "hermes plugins update polymetis", note: u.note || null });
}

/** The command that installs the same Polymetis again, for code that cannot be read. */
function PmReinstall(state) { return PmMapping(PmMapping(state).install).reinstall || "hermes plugins install Lil-Clanky/polymetis --force"; }

/** Names in a sentence: a, b and c. */
function PmWords(names) {
  const list = PmList(names);
  return list.length < 2 ? list.join("") : list.slice(0, -1).join(", ") + " and " + list[list.length - 1];
}

function PmCapital(text) { return text ? text.charAt(0).toUpperCase() + text.slice(1) : ""; }

/** apply with one feature turned on or off, in Polymetis's order, without anything it does not know. */
function PmApply(apply, feature, on) {
  return ["tips", "local_tools"].filter(function (f) { return f === feature ? on : PmList(apply).indexOf(f) >= 0; });
}

const PM_ARM_WORD = { normal: "with skills", ablation: "without skills", none: "in no group" };
const PM_ABLATION_WORD = { off: "off", set: "set", waiting: "waiting", running: "running", ended: "ended", refused: "refused" };
const PM_MODE_LINE = { watch: "On, watching: it decides and logs, and changes nothing a model gets", tips: "On: tips",
  local: "On: smaller local requests", both: "On: tips and smaller local requests" };

/** Polymetis in a line, with a state for its dot: for the Overview and the card on Hermes's Skills page. */
function PmSummary(s) {
  if (!s.enabled) return { state: "off", text: "Off in this profile", detail: "Hermes does not load Polymetis, so it decides, logs and changes nothing." };
  const g = s.gateway || {}, problems = PmList(s.problems).length;
  const bits = [s.log && s.log.on ? (s.log.last ? "last decision " + ago(s.log.last) : "no decision logged yet") : "the log is off"];
  const ab = s.ablation || {};
  if (ab.configured) bits.push("experiment " + (PM_ABLATION_WORD[ab.state] || ab.state));
  if (problems) bits.push(PmCount(problems, "problem"));
  if (g.stale) bits.push("the gateway runs an older Polymetis");
  return { state: problems || g.stale || (g.running && !g.loaded) ? "warn" : "ok", text: PM_MODE_LINE[s.mode] || "On", detail: bits.join(" · ") };
}

/** Save Polymetis's settings at once: only `changes`, through PUT /settings/polymetis, which checks them as Polymetis
    does. Resolves to the server's answer, or to null when it refused; a toast says which. */
function PmSave(changes) {
  return send("PUT", "/settings/polymetis", changes).then(function (res) {
    notify("Polymetis: saved", "success");
    refresh("/polymetis/state", true);
    return res;
  }, function (e) {
    notify("Polymetis could not save this: " + problem(e), "error");
    return null;
  });
}

/** A button that saves `changes` at once. `name` names it for screen readers when its text alone is not enough. */
function PmSaveButton(props) {
  const [busy, setBusy] = useState(false);
  return h(Button, { variant: props.variant, disabled: busy || props.disabled, "aria-busy": busy, "aria-label": props.name,
    onClick: function () {
      setBusy(true);
      PmSave(props.changes).then(function (res) { setBusy(false); if (props.onDone) props.onDone(res); });
    } }, busy ? props.label + "…" : props.label);
}

/** The server's actions by id ({ byId, poll }), from GET /actions, which the rest of the tab asks too. */
function PmUseActions() {
  const poll = usePoll("/actions", 60000);
  const byId = {};
  ((poll.data && poll.data.actions) || []).forEach(function (a) { byId[a.id] = a; });
  return { byId: byId, poll: poll };
}

/** A server action by id, through the server's own entry, which says whether it may run and what to confirm. Without
    an entry it stays off and says why. The state is read again when it ends. */
function PmAction(props) {
  const entry = props.acts.byId[props.id];
  return h(ActionButton, { action: entry, label: props.label, variant: props.variant, why: entry ? null : noEntry(props.acts.poll),
    onDone: function (result, error) {
      props.acts.poll.reload();
      refresh("/polymetis/state", true);
      if (props.onDone) props.onDone(result, error);
    } });
}

/** Scroll a part of the view into sight and move the focus there; at once under reduced motion. */
function PmScrollTo(el) {
  if (!el) return;
  const still = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  if (el.scrollIntoView) el.scrollIntoView({ behavior: still ? "auto" : "smooth", block: "start" });
  if (el.focus) el.focus({ preventScroll: true });
}

/** A skill's score as a bar with a line at min_score (none when `min` is unknown); the text beside it says both. */
function PmScore(props) {
  const top = Math.max(props.top || 0, props.min || 0, 0.01) * 1.15;
  const mark = typeof props.min === "number";
  return h("span", { className: "poly-pm-score" + (mark ? "" : " poly-pm-nomark"), style: mark ? { "--poly-pm-mark": (100 * props.min) / top + "%" } : undefined },
    h(Bar, { value: (100 * Math.max(0, props.score || 0)) / top, tone: props.tone }));
}

/** One mode of Polymetis: its name, whether it is on (in words, not by colour alone), its control and one line on
    what it changes, for which models and from when. */
function PmMode(props) {
  return h("li", { className: "poly-pm-mode" + (props.on ? " poly-pm-mode-on" : "") },
    h("div", { className: "poly-pm-mode-head" },
      h("span", { className: "poly-pm-mode-name" }, props.name),
      h("span", { className: "poly-pm-mode-state" }, props.word || (props.on ? "on" : "off")),
      props.control ? h("span", { className: "poly-pm-mode-control" }, props.control) : null),
    h("p", { className: "poly-pm-mode-line" }, props.line),
    props.children);
}

function PmView(props) {
  const st = usePoll("/polymetis/state", 15000);
  const acts = PmUseActions();
  const [days, setDays] = useState(30);
  const [skill, setSkill] = useState("");
  const places = useRef({});
  const s = st.data, installed = !!(s && s.installed);
  const report = usePoll(installed ? "/polymetis/report?days=" + days : null, 60000);
  function place(name) { return function (el) { places.current[name] = el; }; }
  if (!s) {
    return st.error ? h(ErrorState, { error: st.error, title: "Could not read Polymetis's state", onRetry: st.reload })
      : h(Card, { title: "Polymetis" }, h(Skeleton, { lines: 4, label: "Reading Polymetis's state" }));
  }
  if (!installed) return h(PmNotInstalled, { state: s, acts: acts });
  return h("div", { className: "poly-stack poly-pm" },
    st.error ? h(Problem, { text: "Could not read Polymetis's state again (" + st.error + "). This shows the last answer." }) : null,
    h(PmTop, { state: s, acts: acts, onExperiment: function () { PmScrollTo(places.current.experiment); } }),
    h("div", { ref: place("experiment"), className: "poly-pm-place", tabIndex: -1, role: "region", "aria-label": "Experiment" },
      h(PmExperiment, { state: s, report: report, days: days, acts: acts })),
    h("div", { ref: place("decisions"), className: "poly-pm-place", tabIndex: -1, role: "region", "aria-label": "Decisions" },
      h(PmDecisions, { state: s, skill: skill, setSkill: setSkill, openRow: props.openRow })),
    h(PmSkillTable, { state: s, days: days, onDecisions: function (name) { setSkill(name); PmScrollTo(places.current.decisions); } }),
    h(PmTry, { state: s }),
    h(PmReport, { state: s, report: report, days: days, setDays: setDays }),
    h(PmFiles, { acts: acts }));
}

/** [102] Not installed: what Polymetis does, and the install that works (Hermes's own command, with --enable). */
function PmNotInstalled(props) {
  const install = props.state.install || {};
  return h(Card, { title: "Polymetis" },
    h(EmptyState, { action: h("div", { className: "poly-stack poly-pm-install" },
      h(PmAction, { acts: props.acts, id: "polymetis.install", label: "Install Polymetis" }),
      install.command ? h(CopyCommand, { command: install.command, note: "or run this in a terminal" }) : null) },
      "Polymetis is not installed in this profile. It ranks the skills for each turn by the words of the message, can " +
      "name the best ones to the model as a tip, and can give local models smaller requests. It starts by watching: it " +
      "decides and logs, and changes nothing a model gets until you turn a mode on."));
}

/** [85] [88] The top: on or off, the modes, the facts of the running gateway, and the problems with their fixes. */
function PmTop(props) {
  const s = props.state, acts = props.acts, set = s.settings || {}, router = s.router || {}, ab = s.ablation || {};
  const apply = PmList(set.apply), tips = apply.indexOf("tips") >= 0, local = apply.indexOf("local_tools") >= 0;
  const [saving, setSaving] = useState(false);
  function save(changes) { setSaving(true); PmSave(changes).then(function () { setSaving(false); }); }
  const max = typeof set.max_tips === "number" ? set.max_tips : null;
  return h(Card, { title: "Polymetis", className: "poly-pm-top",
    extra: h("span", { className: "poly-inline" }, s.version ? h(Badge, { tone: "plain" }, "version " + s.version) : null,
      h(Badge, { tone: s.enabled ? "ok" : "plain" }, s.enabled ? "on" : "off")) },
    h("p", { className: "poly-muted poly-pm-intro" }, "Polymetis ranks this profile's skills for each turn by the words of the message. " +
      "It can name the best ones to the model as a tip, and give local models a smaller request. Each mode says what it changes, for which models and from when."),
    h(PmOnOff, { state: s, acts: acts }),
    !s.enabled ? h("p", { className: "poly-muted poly-small" }, "Polymetis is off, so none of these modes runs now. They still save, for when it is on.") : null,
    h("ul", { className: "poly-pm-modes", "aria-label": "What Polymetis changes" },
      h(PmMode, { name: "Watch", on: s.enabled && !apply.length, word: !apply.length ? "on" : "off",
        line: "Polymetis ranks the skills, gives each session a level and logs it. No model gets anything different. From the next turn.",
        control: apply.length ? h(Button, { disabled: saving, onClick: function () { save({ apply: [] }); } }, "Only watch") : null }),
      h(PmMode, { name: "Tips", on: s.enabled && tips,
        line: max === 0 ? "max_tips is 0, so no tip is sent even with tips on. Raise it under Settings, Polymetis."
          : "A turn whose best skill scores at least min_score (" + PmNum(set.min_score) + ") gets a hint in its message that names up to " +
            PmCount(max, "skill") + ". Every model gets it; only a local request that smaller local requests shape drops it. From the next turn.",
        control: h(Switch, { id: "poly-pm-tips", label: "Tips", on: tips, disabled: saving, onChange: function (on) { save({ apply: PmApply(apply, "tips", on) }); } }) }),
      h(PmMode, { name: "Smaller local requests", on: s.enabled && local,
        line: "A request that the Polytropos router sends to a local model gets only " + PmCount(PmList(set.local_tools).length, "tool") +
          " and the session's own skills, so more turns fit a local model. Cloud models get Hermes's request as it is. From the next turn; a running session keeps its level.",
        control: h(Switch, { id: "poly-pm-local", label: "Smaller local requests", on: local, disabled: saving, onChange: function (on) { save({ apply: PmApply(apply, "local_tools", on) }); } }) },
        router.installed === false ? h("p", { className: "poly-pm-warn" }, "The Polytropos router is not installed in this profile, so this changes no request.")
          : router.default === false ? h("div", null,
            h("p", { className: local ? "poly-pm-warn" : "poly-muted poly-small" }, "The router is not this profile's default model, so no request goes through it" + (local ? " and this changes nothing yet." : ". This needs it.")),
            local ? h(PmFix, { fix: { action: "router.make_default", label: "Make the router the default model", command: "hermes polytropos default" }, state: s, acts: acts }) : null)
          : null),
      h(PmMode, { name: "Experiment", on: !!ab.configured && ab.state !== "ended", word: ab.configured ? PM_ABLATION_WORD[ab.state] || ab.state : "off",
        line: "A share of new sessions runs without skills, for every model, and the report compares both groups. From the gateway's next load of the plugin.",
        control: h(Button, { variant: "ghost", onClick: props.onExperiment }, ab.configured ? "See the experiment" : "Set one up") })),
    h(PmFacts, { state: s }),
    h(PmNotes, { state: s }),
    h(PmProblems, { state: s, acts: acts, onExperiment: props.onExperiment }));
}

/** On or off, through Hermes's own enable and disable for this profile, with what each needs to count. */
function PmOnOff(props) {
  const s = props.state;
  return h("div", { className: "poly-pm-onoff" },
    h(StatusDot, { state: s.enabled ? "ok" : "off" }),
    h("div", { className: "poly-pm-onoff-text" },
      h("strong", null, s.enabled ? "On in this profile" : "Off in this profile"),
      h("p", { className: "poly-muted" }, s.enabled
        ? "Turning it off unloads it from this profile's running gateway at once. A chat open in a terminal (CLI or TUI) keeps it until that chat ends. Its settings and its log stay."
        : "Hermes does not load it, so it decides, logs and changes nothing. Turning it on loads it in the running gateway at once; a chat open in a terminal gets it when it starts again.")),
    h(PmAction, { key: s.enabled ? "off" : "on", acts: props.acts, id: s.enabled ? "polymetis.disable" : "polymetis.enable",
      label: s.enabled ? "Turn off Polymetis" : "Turn on Polymetis", variant: s.enabled ? "outline" : "primary" }));
}

function PmGatewayText(g) {
  if (!g.running) return "not running. Polymetis runs in each chat you start in a terminal, and in the gateway once it starts.";
  if (!g.loaded) return "runs, and has not loaded this Polymetis yet, or has started no turn since";
  return "runs Polymetis " + (g.version || "") + ", loaded " + PmTime(g.loaded_at) + (g.serving ? "" : ", no turn since") + (g.log === false ? ", with its log off" : "");
}

function PmBreakdown(counts, words) {
  return Object.entries(PmMapping(counts)).map(function (e) { return PmNum(e[1], 0) + " " + ((words || {})[e[0]] || e[0]); }).join(", ");
}

/** What the running gateway, the log, the open sessions and the saved skill index say now. */
function PmFacts(props) {
  const s = props.state, log = s.log || {}, open = s.open_sessions || {}, idx = s.index || {};
  return h(KeyValue, { items: [
    ["Gateway", PmGatewayText(s.gateway || {})],
    ["Log", log.on ? "on" + (log.last ? ", last decision " + ago(log.last) : ", no decision yet") + (log.bytes != null ? ", " + PmSize(log.bytes) : "")
      : "off: no new decision is written down"],
    ["Open sessions", open.total ? PmCount(open.total, "session") + (open.busy ? ", " + PmNum(open.busy, 0) + " running a turn" : "") +
      "; levels " + PmBreakdown(open.levels) + "; " + PmBreakdown(open.arms, PM_ARM_WORD) : null],
    ["Skill index", idx.skills ? PmCount(idx.skills, "skill") + ", as Hermes listed them on " + PmWords(idx.platforms)
      : "none saved yet: Polymetis saves the skills it sees at a turn's first request, while log is on"],
  ] });
}

/** Notes on the state: the log is off, the gateway runs older code, the code cannot be read, and Polymetis's lines in
    Hermes's error log. */
function PmNotes(props) {
  const s = props.state, g = s.gateway || {}, notes = [];
  if (s.log && !s.log.on) {
    notes.push(h("div", { key: "log", className: "poly-note" },
      h("p", null, "The log is off, so no new decision shows here, the report gets nothing new, and the first turn after a start gets no tip."),
      h(PmSaveButton, { label: "Turn the log on", changes: { log: true } })));
  }
  if (g.stale) {
    notes.push(h("div", { key: "stale", className: "poly-note" },
      h("p", null, "The gateway still runs Polymetis " + g.version + ", and " + s.version + " is installed. It runs the new code after a restart, which interrupts the chats that are running."),
      h(CopyCommand, { command: "hermes gateway restart" })));
  }
  if (s.importable === false) {
    notes.push(h("div", { key: "code", className: "poly-note" },
      h("p", null, "Polytropos cannot read Polymetis's code in this profile, so the check of its settings, Try a message and the report's own numbers are missing. Reinstall it."),
      h(CopyCommand, { command: PmReinstall(s) })));
  }
  const errors = PmList(s.errors);
  return h(React.Fragment, null,
    notes.length ? h("div", { className: "poly-notes poly-pm-notes" }, notes) : null,
    errors.length ? h("details", { className: "poly-pm-errors" },
      h("summary", null, "Polymetis in Hermes's error log, last 3 days: " + PmCount(errors.length, "line")),
      h("pre", null, errors.join("\n"))) : null);
}

/** [98] The settings' problems, as Polymetis reads them, and those the running processes found, each with its fix. */
function PmProblems(props) {
  const s = props.state, list = PmList(s.problems);
  if (!list.length) return null;
  return h(Section, { title: "Problems" },
    h("ul", { className: "poly-pm-problems" }, list.map(function (p, i) {
      return h("li", { key: p.key + ":" + i, className: "poly-pm-problem" },
        h(StatusDot, { state: "warn" }),
        h("div", null,
          h("p", null, h("strong", { className: "poly-mono" }, p.key), ": " + p.message +
            (p.source === "gateway" ? " (the running gateway says so)" : p.source === "process" ? " (a running process says so)" : "")),
          h(PmFix, { fix: p.fix, state: s, acts: props.acts, onExperiment: props.onExperiment })));
    })));
}

/** A problem's fix: quote the experiment's date, the experiment's card on this view, an action of the server (else its
    command to copy), a command, or the way to Settings. */
function PmFix(props) {
  const fix = props.fix, acts = props.acts;
  if (!fix) return null;
  if (fix.quote_until) {
    return h(PmSaveButton, { label: "Put the date in quotes", changes: { ablation: { share: (props.state.ablation || {}).share || 0, until: fix.quote_until } } });
  }
  if (fix.place === "experiment") {
    return props.onExperiment ? h(Button, { variant: "ghost", onClick: props.onExperiment }, "Change it under Experiment") : null;
  }
  if (fix.action) {
    const asked = acts.poll.data || acts.poll.error;  // while /actions loads, the button says it is checking
    return acts.byId[fix.action] || !asked ? h(PmAction, { acts: acts, id: fix.action, label: fix.label })
      : h(CopyCommand, { command: fix.command, note: "this server offers no button for it" });
  }
  if (fix.command) return h(CopyCommand, { command: fix.command, note: fix.note });
  if (fix.view) return h(ViewLink, { view: fix.view }, "Change it under Settings, Polymetis");
  return null;
}

POLY.views.push({ id: "skills", label: "Polymetis", order: 50, Component: PmView });
POLY.help.push(
  { view: "skills", term: "Watch", text: "Polymetis ranks the skills for each turn, gives each session a level and logs it, and changes nothing a model gets." },
  { view: "skills", term: "Tip", text: "A hint in a turn's message that names one or two skills that fit it. The model decides whether to load one." },
  { view: "skills", term: "Would tip, not sent", text: "The skills a tip would have named while tips were off, or in a session of the experiment's group without skills." },
  { view: "skills", term: "Level", text: "What a local model's requests carry in a session: none, no skills; lean, only the session's own; full, Hermes's whole index. It stays for the session, and changes requests only while smaller local requests are on." },
  { view: "skills", term: "Score and min_score", text: "How well a skill's name and description share the message's words. A skill needs min_score for a tip, and a new session for lean." },
  { view: "skills", term: "Candidate", text: "One of the 5 best skills of a turn, which the log keeps with their scores." },
  { view: "skills", term: "Variant", text: "The request prepared for a local model: full, lean, none, or bare, without tools, to fit a small window." },
  { view: "skills", term: "Pin and block", text: "A pinned skill ranks first and stays in lean local requests; a blocked one is never ranked or tipped. A block wins over a pin." },
  { view: "skills", term: "Experiment", text: "A share of new sessions runs without skills, so the report can compare both groups on tool errors, corrections, repeats, failed turns and tokens." },
  { view: "skills", term: "Group", text: "With or without skills: the experiment's group of a session that started while it ran." });
