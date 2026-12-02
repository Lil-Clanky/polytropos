// --- the Setup view (p2-onboarding): the first-run checklist. GET /onboarding/checklist gives every step's live state
// and the actions that complete it; a step whose action this server lacks, or may not run, shows the command instead.
// The welcome dialog (73-slot-onboarding.js) and the Overview's card lead here. docs/dev/onboarding.md is the contract.

const OnbWord = { ok: "Done", todo: "To do", wait: "Waits", skipped: "Skipped", unknown: "Not checked", na: "Not for this machine" };
const OnbTone = { ok: "ok", unknown: "warn" };  // every other state is plain
const OnbSettled = ["ok", "skipped", "na"];  // the states that need nothing more
const OnbReplay = { subs: new Set() };  // the welcome dialog listens here, for Show the welcome again

/** Save the welcome's answer or a step's mark (PUT /onboarding), then show it wherever it is polled. */
function OnbSave(change) {
  return send("PUT", "/onboarding", change).then(function (saved) {
    ["/onboarding", "/onboarding/checklist"].forEach(function (path) { if (polls[path]) refresh(path, true); });
    return saved;
  });
}

function OnbShowWelcome() { OnbReplay.subs.forEach(function (show) { show(true); }); }

function OnbSetup(props) {
  const list = usePoll("/onboarding/checklist", 15000);
  const actions = usePoll("/actions", 60000);
  const [reopened, setReopened] = useState(false);  // the checklist again, after setup was finished
  const [change, setChange] = useState({ busy: null, failed: null, error: null });  // a mark or Finish on its way
  const d = list.data;
  if (!d) {
    if (list.missing) {
      return h(Card, { title: "Setup" }, h(EmptyState, null, "This dashboard still runs a Polytropos server without the setup checklist. Restart hermes dashboard to finish the update."));
    }
    if (list.error) return h(ErrorState, { error: list.error, title: "Could not check the setup", onRetry: list.reload });
    return h(Card, { title: "Setup" }, h(Skeleton, { lines: 4, label: "Checking what is set up" }));
  }
  const byId = {};
  ((actions.data && actions.data.actions) || []).forEach(function (a) { byId[a.id] = a; });
  const ctx = { actions: actions, byId: byId, change: change,
    recheck: function () { list.reload(); actions.reload(); if (props.reload) props.reload(); },
    save: function (key, body) {
      setChange({ busy: key, failed: null, error: null });
      OnbSave(body).then(function () { setChange({ busy: null, failed: null, error: null }); },
        function (e) { setChange({ busy: null, failed: key, error: problem(e) }); });
    } };
  const done = d.state === "done";
  if (done && !reopened) return h(OnbAllSet, { data: d, ctx: ctx, onReopen: function () { setReopened(true); } });
  return h("div", { className: "poly-stack poly-onb" },
    h(OnbHeader, { counts: d.counts, done: done, onSummary: function () { setReopened(false); } }),
    list.error ? h("p", { className: "poly-muted poly-onb-stale", role: "status" }, "Could not check again (" + list.error + "), so the steps show the last answer.") : null,
    h("ol", { className: "poly-onb-steps", "aria-label": "Setup steps" }, (d.steps || []).map(function (s, i) {
      return h(OnbStep, { key: s.id, step: s, n: i + 1, ctx: ctx });
    })));
}

function OnbHeader(props) {
  const c = props.counts || { ready: 0, total: 0 };
  const said = c.ready + " of " + plural(c.total, "step") + " done";
  return h(Card, { title: "Set up Polytropos", className: "poly-onb-header", extra: h("span", { className: "poly-muted" }, said) },
    h("p", { className: "poly-onb-lead" }, "Each step checks this profile as it is now and offers the one action that completes it. Where this server cannot run that action, the command is there to copy. Optional steps can be skipped."),
    h(Bar, { value: c.total ? (100 * c.ready) / c.total : 0, tone: c.total && c.ready >= c.total ? "ok" : null, label: said }),
    props.done ? h("div", { className: "poly-onb-back" }, h(Button, { variant: "ghost", onClick: props.onSummary }, "Back to the summary")) : null);
}

function OnbStep(props) {
  const s = props.step, ctx = props.ctx;
  const [restart, setRestart] = useState(false);  // an action ran whose change the gateway loads when it starts again
  return h("li", { className: "poly-onb-step poly-onb-step-" + s.state, style: { "--poly-i": props.n - 1 } },
    h("span", { className: "poly-onb-num", "aria-hidden": "true" }, s.state === "ok" ? "✓" : String(props.n)),
    h("div", { className: "poly-onb-body" },
      h("div", { className: "poly-onb-step-head" },
        h("h3", { className: "poly-onb-step-title" }, s.title),
        h(Badge, { tone: OnbTone[s.state] || "plain" }, OnbWord[s.state] || s.state),
        s.optional ? h("span", { className: "poly-muted poly-onb-optional" }, "optional") : null),
      s.detail ? h("p", { className: "poly-onb-detail" }, s.detail) : null,
      s.warning ? h("p", { className: "poly-onb-warning", role: "note" }, h("strong", null, "Warning: "), s.warning) : null,
      s.items ? h("ul", { className: "poly-onb-items" }, s.items.map(function (item) { return h(OnbItem, { key: item.id, item: item, ctx: ctx }); })) : null,
      s.providers ? h(OnbProviders, { providers: s.providers }) : null,
      s.id === "done" ? h(OnbFinish, { step: s, ctx: ctx }) : h(OnbDo, { step: s, ctx: ctx, onRestart: function () { setRestart(true); } }),
      restart ? h(OnbRestart, { onDone: ctx.recheck }) : null,
      h(OnbMarks, { step: s, ctx: ctx })));
}

/** Whether this tab has a view: another package's views come with that package. */
function OnbHasView(id) { return POLY.views.some(function (v) { return v.id === id; }); }

/** What completes a step: its actions as buttons when GET /actions lists them as able to run here, else the command
    to copy, which also shows once one of them failed. A step without actions whose link is a view of this tab is
    completed there, so its command shows only while the tab lacks that view. While GET /actions loads the buttons
    stay off; after an action's job ends the checklist checks again. */
function OnbDo(props) {
  const s = props.step, ctx = props.ctx;
  const [failed, setFailed] = useState(false);  // the last run of one of its actions failed: the manual way shows too
  if (s.state === "skipped" || s.state === "na") return null;
  const wanted = s.actions || [];
  const loading = !ctx.actions.data && !ctx.actions.error;
  const runnable = wanted.filter(function (a) { const e = ctx.byId[a.id]; return !!e && e.available === true; });
  const out = (loading ? wanted : runnable).map(function (a) {
    return h(ActionButton, { key: a.id, action: ctx.byId[a.id], label: a.label, variant: s.state === "ok" ? "outline" : "primary",
      why: loading ? noEntry(ctx.actions) : null,
      onDone: function (result, error) {
        setFailed(!!error);
        if (!error && a.restart && props.onRestart) props.onRestart();
        ctx.recheck();
      } });
  });
  const manual = !loading && !runnable.length;
  if (manual) {
    wanted.forEach(function (a) {
      const e = ctx.byId[a.id];
      if (e) out.push(h("p", { key: "why-" + a.id, className: "poly-onb-why" }, a.label + " cannot run here: " + (e.why || "this server does not allow it now.")));
    });
    if (wanted.length && ctx.actions.error && !ctx.actions.missing) out.push(h("p", { key: "why", className: "poly-onb-why" }, noEntry(ctx.actions)));
  }
  const inView = !wanted.length && !!s.link && !!s.link.view && OnbHasView(s.link.view);
  if (s.command && !inView && (manual || failed)) {
    out.push(h(CopyCommand, { key: "command", command: s.command, note: failed && !manual ? (s.command_note ? "or by hand, " + s.command_note : "or by hand") : s.command_note }));
  }
  if (s.link) out.push(h(OnbLink, { key: "link", link: s.link }));
  return out.length ? h("div", { className: "poly-onb-do" }, out) : null;
}

/** A step's link: a view of the tab when this tab has it, else the page it names (FreeLLMAPI's own dashboard). */
function OnbLink(props) {
  const l = props.link;
  if (l.view && OnbHasView(l.view)) {
    return h("p", { className: "poly-onb-link" }, h(ViewLink, { view: l.view }, l.label, " ", h(Icon, { name: "arrow" })));
  }
  if (!l.href || !/^https?:\/\//.test(l.href)) return null;
  return h("p", { className: "poly-onb-link" },
    h("a", { href: l.href, target: "_blank", rel: "noopener noreferrer", className: "poly-link" },
      l.label, " ", h(Icon, { name: "external" }), h("span", { className: "poly-sr" }, " (opens in a new tab)")),
    l.loopback_only ? h("span", { className: "poly-muted poly-onb-link-note" }, " It opens only in a browser on the machine that runs FreeLLMAPI.") : null);
}

/** After an action whose change the gateway loads when it starts: Restart gateway through Hermes's own API, after a
    question (it stops the chats that are running), followed the way Hermes's pages follow it, then the checklist
    checks again. On a Hermes whose SDK lacks that API, the command. */
function OnbRestart(props) {
  const hermes = SDK.api;  // Hermes's API client: its restart is this profile's gateway
  const [run, setRun] = useState({ phase: "idle", asking: false, error: null });
  const alive = useRef(true), timer = useRef(null), polls = useRef(0);
  useEffect(function () { alive.current = true; return function () { alive.current = false; clearTimeout(timer.current); }; }, []);
  const said = h("span", null, "The gateway loads the change when it starts again.");
  if (!hermes || typeof hermes.restartGateway !== "function") {
    return h("div", { className: "poly-onb-restart", role: "status" }, said,
      h(CopyCommand, { command: "hermes gateway restart", note: "where the gateway runs; it stops the chats that are running" }));
  }
  function finish(error) {
    if (!alive.current) return;
    setRun({ phase: error ? "failed" : "done", asking: false, error: error });
    notify(error ? "The gateway did not restart" : "Gateway restarted", error ? "error" : "success");
    if (props.onDone) props.onDone();
  }
  function follow() {  // Hermes's own pages ask for the action's state every 1.5 s until it ends
    if (typeof hermes.getActionStatus !== "function") { finish(null); return; }
    if (++polls.current > 80) { finish("Hermes did not say whether the gateway restarted. Its System page shows the gateway's state."); return; }
    hermes.getActionStatus("gateway-restart", 5).then(function (s) {
      if (!alive.current) return;
      if (s && s.running) { timer.current = setTimeout(follow, 1500); return; }
      const code = s ? s.exit_code : null;
      finish(code == null || code === 0 ? null : "The restart ended with exit code " + code + ".");
    }, function () { if (alive.current) timer.current = setTimeout(follow, 1500); });
  }
  function start() {
    polls.current = 0;
    setRun({ phase: "busy", asking: false, error: null });
    Promise.resolve().then(function () { return hermes.restartGateway(); }).then(follow, function (e) { finish(problem(e)); });
  }
  const busy = run.phase === "busy";
  return h("div", { className: "poly-onb-restart" }, said,
    h("div", { className: "poly-action" },
      h(Button, { disabled: busy, "aria-busy": busy, onClick: function () { if (!busy) setRun({ phase: run.phase, asking: true, error: run.error }); } },
        busy ? h("span", { className: "poly-spinner", "aria-hidden": "true" }) : null, busy ? "Restarting the gateway…" : "Restart gateway"),
      run.phase === "done" ? h("span", { className: "poly-action-done", role: "status" }, "Restarted") : null,
      run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null),
    h(ConfirmDialog, { open: run.asking, title: "Restart the gateway?", destructive: true, confirmLabel: "Restart gateway", cancelLabel: "Cancel",
      description: "The gateway stops and starts again, so it loads the change. Chats that are running stop, and connected channels reconnect afterwards.",
      onConfirm: start, onCancel: function () { setRun({ phase: run.phase, asking: false, error: run.error }); } }));
}

/** One of the token savers, with its own state and action. */
function OnbItem(props) {
  const it = props.item, ctx = props.ctx;
  const [restart, setRestart] = useState(false);
  function restarted() { setRestart(true); }
  return h("li", { className: "poly-onb-item poly-onb-item-" + it.state },
    h("div", { className: "poly-onb-item-head" },
      h("strong", null, it.title), h(Badge, { tone: OnbTone[it.state] || "plain" }, OnbWord[it.state] || it.state)),
    it.detail ? h("p", { className: "poly-onb-detail" }, it.detail) : null,
    it.id === "rtk" && it.state === "ok" ? h(OnbRtkSaved) : null,
    it.id === "graphify" && it.state === "ok" ? h(OnbGraphs) : null,
    it.levels ? h(OnbLevel, { item: it, ctx: ctx, onRestart: restarted }) : null,
    h(OnbDo, { step: it, ctx: ctx, onRestart: restarted }),
    restart ? h(OnbRestart, { onDone: ctx.recheck }) : null);
}

// rtk's savings and graphify's projects come from the routes of the Token savers view (p2-rtk-graphify): nothing shows
// while this server lacks them, and a failure says so in a line.

function OnbNoRead(props) {
  return props.poll.error && !props.poll.missing ? h("p", { className: "poly-muted poly-onb-saved" }, props.what + ": " + props.poll.error) : null;
}

/** What rtk saved so far, and whose turns that counts. */
function OnbRtkSaved() {
  const r = usePoll("/rtk?days=7", 60000), d = r.data;
  if (!d) return h(OnbNoRead, { poll: r, what: "Could not read rtk's savings" });
  if (!d.installed) return null;
  if (d.error) return h("p", { className: "poly-muted poly-onb-saved" }, "rtk gave no count: " + d.error);
  const total = d.total || {};
  const share = typeof total.pct === "number" ? ", " + Math.round(total.pct) + "% of the command output it shrank" : "";
  const whose = d.scope === "profile" ? "This profile's own count: its per-profile ledger is on."
    : "The count covers every agent on this machine, unless the per-profile ledger in Token savers is on.";
  return h("p", { className: "poly-onb-saved" }, "Saved so far: " + tokens(total.saved) + " tokens" + share + ". ", h("span", { className: "poly-muted" }, whose));
}

/** How many of the projects Hermes knows for this profile have a code graph. */
function OnbGraphs() {
  const g = usePoll("/graphify", 60000), d = g.data;
  if (!d) return h(OnbNoRead, { poll: g, what: "Could not list the projects" });
  const projects = d.projects || [];
  if (!projects.length) return h("p", { className: "poly-muted poly-onb-saved" }, "Hermes knows no project folder for this profile yet.");
  const mapped = projects.filter(function (p) { return !!p.graph; }).length;
  return h("p", { className: "poly-onb-saved" }, num(mapped) + " of " + plural(projects.length, "project") + " that Hermes knows for this profile " + (mapped === 1 ? "has" : "have") + " a code graph.");
}

/** ponytail's level: a choice, then ponytail.set_level when this server runs it, else the command to copy. */
function OnbLevel(props) {
  const it = props.item, ctx = props.ctx;
  const [level, setLevel] = useState(it.level);
  useEffect(function () { setLevel(it.level); }, [it.level]);
  const la = it.level_action, entry = la && ctx.byId[la.id];
  const from = it.level_source === "PONYTAIL_DEFAULT_MODE" ? "set by PONYTAIL_DEFAULT_MODE in " + (it.level_where || "this profile's .env")
    : it.level_source === "ponytail's default" ? "ponytail's default" : "from " + it.level_source;
  let apply = null;
  if (level !== it.level) {
    const args = {};
    if (la) args[la.arg] = level;
    apply = entry && entry.available === true
      ? h(ActionButton, { key: level, action: entry, label: "Use level " + level, args: args,
        onDone: function (result, error) { if (!error && la.restart && props.onRestart) props.onRestart(); ctx.recheck(); } })
      : h(CopyCommand, { key: level, command: String(it.level_command || "").replace("{level}", level), note: "then restart the gateway" });
  }
  return h("div", { className: "poly-onb-level" },
    h("label", { htmlFor: "poly-onb-ponytail-level", className: "poly-onb-level-label" }, "Level"),
    h(Select, { id: "poly-onb-ponytail-level", value: level, options: it.levels, label: "ponytail's level", onChange: setLevel }),
    h("span", { className: "poly-muted" }, from),
    apply);
}

/** The providers that log or train on prompts: those Polytropos keeps off first, the rest folded. */
function OnbProviders(props) {
  const list = props.providers || [];
  const off = list.filter(function (p) { return p.off_by_default; }), rest = list.filter(function (p) { return !p.off_by_default; });
  function row(p) {
    return h("li", { key: p.id, className: "poly-onb-provider" },
      h("strong", null, p.name),
      p.on === true ? h(Badge, { tone: "warn" }, "on") : p.on === false ? h(Badge, { tone: "ok" }, "off") : null,
      p.logs ? h(Badge, null, "logs") : null,
      p.trains ? h(Badge, null, "trains") : null,
      p.human_review ? h(Badge, null, "human review") : null,
      p.note ? h("span", { className: "poly-muted poly-onb-provider-note" }, p.note) : null);
  }
  return h("div", { className: "poly-onb-providers" },
    off.length ? h("p", { className: "poly-onb-providers-head" }, "Off unless you choose them:") : null,
    off.length ? h("ul", { className: "poly-onb-provider-list" }, off.map(row)) : null,
    rest.length ? h("details", { className: "poly-onb-more" },
      h("summary", null, "Other providers with a privacy note"), h("ul", { className: "poly-onb-provider-list" }, rest.map(row))) : null);
}

/** Skip an optional step, or mark one only you can check as done; and the way back. */
function OnbMarks(props) {
  const s = props.step, ctx = props.ctx;
  if (!s.optional) return null;
  const busy = ctx.change.busy === s.id;
  function mark(value) { const marks = {}; marks[s.id] = value; ctx.save(s.id, { marks: marks }); }
  let buttons = null;
  if (s.mark && (s.state === "skipped" || s.mark === "done")) {
    const undo = s.mark === "done" ? "Undo" : "Undo skip";
    buttons = h(Button, { variant: "ghost", disabled: busy, "aria-label": undo + ": " + s.title, onClick: function () { mark(null); } }, undo);
  } else if (s.state !== "ok" && s.state !== "na") {
    const skip = s.skip_label || "Skip";
    buttons = [
      s.by_hand ? h(Button, { key: "done", disabled: busy, "aria-label": "Mark as done: " + s.title, onClick: function () { mark("done"); } }, "Mark as done") : null,
      h(Button, { key: "skip", variant: "ghost", disabled: busy, "aria-label": skip + ": " + s.title, onClick: function () { mark("skipped"); } }, skip)];
  }
  const error = ctx.change.failed === s.id ? h("p", { className: "poly-action-error", role: "alert" }, "Could not save: " + ctx.change.error) : null;
  return buttons || error ? h("div", { className: "poly-onb-marks" }, buttons, error) : null;
}

function OnbFinish(props) {
  const s = props.step, ctx = props.ctx;
  const last = s.last_turn ? h("p", { className: "poly-muted poly-onb-last" }, "The router's last turn: " + ago(s.last_turn) + ". ",
    h(ViewLink, { view: "log" }, "Open the routing log")) : null;
  if (s.state === "ok") return last;
  const open = s.open || 0;
  return h("div", { className: "poly-onb-finish" },
    last,
    h("p", null, open ? plural(open, "step") + " still open. You can finish now and come back to Setup at any time." : "Every step is done or skipped."),
    h(Button, { variant: "primary", disabled: ctx.change.busy === "done", onClick: function () { ctx.save("done", { state: "done" }); } }, "Finish setup"),
    ctx.change.failed === "done" ? h("p", { className: "poly-action-error", role: "alert" }, "Could not save: " + ctx.change.error) : null);
}

/** Setup is finished: each step in a line, what needs a look now with its fix, and the way back to the checklist. */
function OnbAllSet(props) {
  const d = props.data, ctx = props.ctx;
  const steps = (d.steps || []).filter(function (s) { return s.id !== "done"; });
  const look = steps.filter(function (s) { return OnbSettled.indexOf(s.state) < 0; });
  return h(Card, { title: "All set", className: "poly-onb-allset", extra: h(Button, { variant: "ghost", onClick: props.onReopen }, "Show the checklist") },
    h("p", { className: "poly-onb-lead" }, look.length ? "Setup is finished. " + (look.length === 1 ? "One step needs" : plural(look.length, "step") + " need") + " a look now."
      : "Setup is finished, and every step is still in place."),
    h("ul", { className: "poly-onb-summary", "aria-label": "Setup steps" }, steps.map(function (s) {
      return h("li", { key: s.id, className: "poly-onb-summary-row" },
        h(StatusDot, { state: s.state === "ok" ? "ok" : OnbSettled.indexOf(s.state) >= 0 ? "off" : "warn" }),
        h("span", null, s.title), h("span", { className: "poly-muted" }, OnbWord[s.state] || s.state));
    })),
    look.map(function (s) {
      return h("div", { key: s.id, className: "poly-onb-look" },
        h("p", { className: "poly-onb-detail" }, h("strong", null, s.title + ". "), s.detail || ""),
        s.warning ? h("p", { className: "poly-onb-warning", role: "note" }, h("strong", null, "Warning: "), s.warning) : null,
        h(OnbDo, { step: s, ctx: ctx }));
    }),
    h("div", { className: "poly-inline poly-onb-allset-links" },
      h(ViewLink, { view: "log" }, "Open the routing log ", h(Icon, { name: "arrow" })),
      h(Button, { variant: "ghost", onClick: OnbShowWelcome }, "Show the welcome again")));
}

/** The Overview's card while setup is not finished: how far it is, the next step, and the way to Setup. */
function OnbSetupCard() {
  const list = usePoll("/onboarding/checklist", 60000);
  const d = list.data, c = d && d.counts;
  if (!d || d.state === "done" || !c || c.ready >= c.total) return null;
  const next = (d.steps || []).filter(function (s) { return s.id !== "done" && OnbSettled.indexOf(s.state) < 0; })[0];
  const said = c.ready + " of " + plural(c.total, "step") + " done";
  return h(Card, { title: "Setup", className: "poly-onb-card", extra: h("span", { className: "poly-muted" }, said) },
    h(Bar, { value: c.total ? (100 * c.ready) / c.total : 0, label: said }),
    next ? h("p", { className: "poly-onb-next" }, "Next: " + next.title) : null,
    h(ViewLink, { view: "setup" }, "Open Setup ", h(Icon, { name: "arrow" })));
}

POLY.views.push({ id: "setup", label: "Setup", order: 85, Component: OnbSetup });
POLY.overviewCards.push({ id: "setup", order: 5, Component: OnbSetupCard });
POLY.help.push(
  { view: "setup", term: "Local model", text: "A model that runs on this machine, through Ollama or the llama.cpp server Hermes runs. The turns it takes never leave the machine." },
  { view: "setup", term: "Token savers", text: "ponytail asks for shorter replies, rtk shrinks command output and graphify maps code, so each turn sends fewer tokens. Each one is optional." },
  { view: "setup", term: "Logs, trains, human review", text: "What a provider says it does with your prompts: keeps them, learns from them, or lets people read them." },
  { view: "setup", term: "Skip", text: "Marks an optional step as not wanted, so it counts as handled. Undo skip brings it back." });
