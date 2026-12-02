// --- the Parts view: every part of the pack with its state, version against the pin, scope and place [22], what is
// new and who updates what [140] [179], a gateway that still runs older router code [30], stack-canary's verdicts [34],
// whatsapp-human-pace [41] and what the optional programs need and change [42]. GET /parts lists the parts and
// GET /parts/details adds the rest (docs/dev/parts.md). Every change runs on the server, through GET /actions.

const PartsKindNames = [["plugin", "Plugins"], ["service", "Services"], ["model", "Models"], ["program", "Programs"], ["mcp", "MCP servers"]];
const PartsScopeWords = { profile: "This profile", user: "Every profile of this user", machine: "This machine" };
// the views of this tab with a part's settings or data; a view this page does not have is left out
const PartsViewLinks = {
  polytropos: [["settings", "Settings"]], "polytropos-router": [["settings", "Router settings"], ["log", "Routing log"]],
  freellmapi: [["freellmapi", "FreeLLMAPI"], ["models", "Free cloud models"], ["quota", "Quota"]], ollama: [["models", "Local models"]],
  polymetis: [["settings", "Polymetis settings"], ["skills", "Skill choices"]], holographic: [["memory", "Memory"]],
  "embedding-model": [["memory", "Memory"]], qmd: [["memory", "Notes search"]], "stack-canary": [["models", "Models"]],
};
const PartsHermesPages = { "/plugins": "Hermes's Plugins page", "/mcp": "Hermes's MCP page" };
const PartsProgramIds = ["graphify", "ast-grep", "qmd", "opencode", "context7"];
const PartsCompanionIds = ["polymetis", "ponytail", "superpowers", "whatsapp-human-pace", "rtk", "graphify", "ast-grep", "qmd", "opencode", "context7", "stack-canary"];
const PartsVerdictTones = { pass: ["ok", "passes"], fail: ["bad", "fails"], unknown: ["plain", "unknown"] };
const PartsRestartCommand = "hermes gateway restart";
const PartsOldServer = "This dashboard still runs an older Polytropos server side, without this view's data. Stop hermes dashboard and start it again.";

/** Hermes's own dashboard at `path` (its Plugins or MCP page), under its base path, with the profile the URL names. */
function PartsHermesHref(path) {
  const profile = new URLSearchParams(location.search).get("profile");
  return basePath() + path + (profile ? "?profile=" + encodeURIComponent(profile) : "");
}

/** A link to a page of Hermes's own dashboard: a real link, followed in-app on a plain click, as ViewLink does. */
function PartsHermesLink(props) {
  const href = PartsHermesHref(props.path);
  return h("a", { href: href, className: "poly-link", onClick: function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(href);
  } }, props.children || PartsHermesPages[props.path] || props.path, " ", h(Icon, { name: "arrow" }));
}

/** A web page outside the dashboard, in a new tab. Only http and https: the address comes from the server. */
function PartsOutLink(props) {
  if (!/^https?:\/\//i.test(props.href || "")) return null;
  return h("a", { href: props.href, className: "poly-link", target: "_blank", rel: "noopener noreferrer" },
    props.children, h("span", { className: "poly-sr" }, " (opens in a new tab)"), " ", h(Icon, { name: "external" }));
}

/** The entries of GET /actions by id. */
function PartsById(actions) {
  const byId = {};
  ((actions.data && actions.data.actions) || []).forEach(function (a) { byId[a.id] = a; });
  return byId;
}

/** A server action by id. Without its entry of GET /actions the button stays off and says why. */
function PartsAction(props) {
  const entry = props.byId[props.id];
  return h(ActionButton, { action: entry, label: props.label || (entry ? null : props.id), args: props.args,
    variant: props.variant || "outline", why: entry ? null : noEntry(props.actions), onDone: props.onDone });
}

/** A part's state as a word, a dot and a badge tone: the word always says it. */
function PartsStateOf(p) {
  if (p.platform_ok === false) return { word: "Not for this machine", dot: "off", tone: "plain" };
  if (!p.installed) return { word: "Not installed", dot: "off", tone: "plain" };
  if (p.update_available) return { word: p.id === "polytropos" ? "Newer release out" : "Behind its pin", dot: "warn", tone: "warn" };
  if (p.enabled === false) return { word: "Off", dot: "off", tone: "plain" };
  return { word: p.enabled === true ? "On" : "Installed", dot: "ok", tone: "ok" };
}

/** Seconds as a delay a person reads: 45 s, 5 min. */
function PartsSpan(s) { return typeof s !== "number" ? "unknown" : s < 120 ? Math.round(s) + " s" : Math.round(s / 60) + " min"; }

/** How long until a time in seconds since the epoch: in 4 min, now. */
function PartsIn(t) {
  const s = Math.round(t - Date.now() / 1000);
  return s <= 0 ? "now" : "in " + PartsSpan(s);
}

/** The ids of the actions that move these parts to their pins, each once: a rollback moves a part away from it. */
function PartsFixes(parts) {
  const out = [];
  parts.forEach(function (p) { (p.actions || []).forEach(function (id) { if (out.indexOf(id) < 0 && id.indexOf("rollback.") !== 0) out.push(id); }); });
  return out;
}

// --- [30] the gateway still runs older router code

/** Restart the gateway through Hermes's own API, after Hermes's own question. Without that API (an older Hermes),
    the command to run where the gateway runs. */
function PartsRestartButton(props) {
  const hermes = SDK.api;  // Hermes's API client: its restart is the profile's own gateway
  const [run, setRun] = useState({ phase: "idle", asking: false, error: null });
  const timer = useRef(null), alive = useRef(true), polls = useRef(0);
  useEffect(function () { alive.current = true; return function () { alive.current = false; clearTimeout(timer.current); }; }, []);
  if (!hermes || typeof hermes.restartGateway !== "function") {
    return h(CopyCommand, { command: props.command || PartsRestartCommand, note: "Run it where the gateway runs. It interrupts the chats that are running." });
  }
  function finish(error) {
    if (!alive.current) return;
    setRun({ phase: error ? "failed" : "done", asking: false, error: error });
    notify(error ? "The gateway did not restart" : "Gateway restarted", error ? "error" : "success");
    if (props.onDone) props.onDone();
  }
  function follow() {  // as Hermes's own pages do: its status every 1.5 s until the restart ends
    if (typeof hermes.getActionStatus !== "function") { finish(null); return; }
    if (++polls.current > 80) { finish("Hermes did not say whether the gateway restarted. Its System page shows the gateway's state."); return; }
    hermes.getActionStatus("gateway-restart", 5).then(function (s) {
      if (!alive.current) return;
      if (s && s.running) { timer.current = setTimeout(follow, 1500); return; }
      const code = s ? s.exit_code : null;
      finish(code == null || code === 0 ? null : "The restart ended with exit code " + code + ((s.lines || []).length ? ": " + s.lines[s.lines.length - 1] : ""));
    }, function () { if (alive.current) timer.current = setTimeout(follow, 1500); });
  }
  function start() {
    polls.current = 0;
    setRun({ phase: "busy", asking: false, error: null });
    Promise.resolve().then(function () { return hermes.restartGateway(); }).then(follow, function (e) { finish(problem(e)); });
  }
  const busy = run.phase === "busy";
  return h("div", { className: "poly-action" },
    h(Button, { variant: "primary", disabled: busy, "aria-busy": busy,
      onClick: function () { if (!busy) setRun(function (r) { return Object.assign({}, r, { asking: true }); }); } },
      busy ? h("span", { className: "poly-spinner", "aria-hidden": "true" }) : null, busy ? "Restarting gateway…" : "Restart gateway"),
    run.phase === "done" ? h("span", { className: "poly-action-done", role: "status" }, "Restarted") : null,
    run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null,
    h(ConfirmDialog, { open: run.asking, title: "Restart gateway?", destructive: true, confirmLabel: "Restart gateway", cancelLabel: "Cancel",
      description: "This restarts the Hermes gateway process. Connected channels and active sessions will reconnect afterward. Chats that are running stop.",
      onConfirm: start, onCancel: function () { setRun(function (r) { return Object.assign({}, r, { asking: false }); }); } }));
}

function PartsGateway(props) {
  const g = props.gateway;
  if (!g) return null;
  if (g.error) return h(Problem, { text: g.error });
  if (!g.stale) return null;
  return h("div", { className: "poly-banner poly-parts-gateway", role: "status" },
    h(StatusDot, { state: "warn" }),
    h("div", null,
      h("strong", null, "Chats still run router " + g.stale.running + ", and " + g.stale.installed + " is installed"),
      h("p", null, "The gateway keeps the plugin code it loaded until it restarts. A restart loads the new code and interrupts the chats that are running."),
      h(PartsRestartButton, { command: g.command, onDone: props.onDone })));
}

// --- [140] [179] what is new, and who updates what

function PartsUpdates(props) {
  const u = props.updates && !props.updates.error ? props.updates : null;
  const parts = props.parts, own = u && u.polytropos;
  const pack = parts.filter(function (p) { return p.id === "polytropos"; })[0];
  const behind = parts.filter(function (p) { return p.installed && p.update_available && p.id !== "polytropos"; });
  const upstream = u ? (u.parts || []).filter(function (r) { return r.newer; }) : [];
  const checked = u ? u.checked : props.checked;
  const common = { byId: props.byId, actions: props.actions, onDone: props.onDone };
  return h(Card, { title: "Updates", className: "poly-parts-updates" },
    h("div", { className: "poly-inline" },
      h("span", { className: "poly-muted" }, checked ? "Checked " + ago(checked) + "." : "Not checked in the last day."),
      h(PartsAction, Object.assign({ id: "updates.check" }, common))),
    props.updates && props.updates.error ? h(Problem, { text: props.updates.error }) : null,
    h("div", { className: "poly-parts-pack" },
      own && own.newer ? h("p", null, h("strong", null, "Polytropos " + own.latest + " is out."),
        " This profile runs " + (own.current || "an unknown version") + ". ", h(PartsOutLink, { href: own.notes_url }, "Release notes"))
        : own && own.latest ? h("p", null, "Polytropos " + (own.current || own.latest) + " is the newest release.") : null,
      props.hermes ? h("p", null, "Hermes " + props.hermes + " runs this dashboard.") : null,
      h("p", null, "Hermes updates the pack's plugins itself, on ", h(PartsHermesLink, { path: "/plugins" }),
        " or with hermes plugins update, and each plugin's card says how it moves. Polytropos moves the programs and FreeLLMAPI to the versions it pins, here."),
      pack && pack.update_available && (pack.notes || []).length ? h("ul", { className: "poly-parts-notes" },
        pack.notes.map(function (n, i) { return h("li", { key: i }, n); })) : null),
    h(Section, { title: "Behind their pin" },
      behind.length ? [
        h("ul", { key: "list", className: "poly-parts-list" }, behind.map(function (p) {
          return h("li", { key: p.id },
            h("strong", null, p.name), ": ", h("span", { className: "poly-mono" }, p.version || "unknown"), " installed, pin ",
            h("span", { className: "poly-mono" }, p.pinned || "unknown"),
            (p.actions || []).length ? null : (p.notes || []).map(function (n, i) { return h("span", { key: i, className: "poly-muted poly-parts-why" }, n); }));
        })),
        h("div", { key: "fixes", className: "poly-parts-controls" }, PartsFixes(behind).map(function (id) {
          return h(PartsAction, Object.assign({ key: id, id: id, variant: id === "update.programs" ? "primary" : "outline" }, common));
        }))]
        : h(EmptyState, null, "Every installed part is at its pin.")),
    upstream.length ? h(Section, { title: "Newer upstream" },
      h(Table, { columns: ["Part", "Pinned", "Newest", "Notes"], caption: "Upstream releases newer than Polytropos's pins" }, upstream.map(function (r) {
        return h("tr", { key: r.name }, h("td", null, r.name), h("td", { className: "poly-mono" }, r.pinned), h("td", { className: "poly-mono" }, r.latest),
          h("td", null, r.notes_url ? h(PartsOutLink, { href: r.notes_url }, "Release notes", h("span", { className: "poly-sr" }, " of " + r.name + " " + r.latest)) : "none"));
      })),
      h("p", { className: "poly-muted poly-small" }, "Polytropos tests a new upstream release before a release of its own moves the pin.")) : null,
    u && (u.errors || []).length ? h("p", { className: "poly-muted poly-small" }, "Not checked: " + u.errors.join(", ") + ".") : null);
}

// --- [34] stack-canary

function PartsVerdict(props) {
  const t = PartsVerdictTones[props.verdict];
  return h(Badge, { tone: t ? t[0] : "plain" }, t ? t[1] : props.verdict ? String(props.verdict) : "not tested");
}

function PartsCanary(props) {
  const c = props.canary, common = { byId: props.byId, actions: props.actions, onDone: props.onDone };
  if (c.error) return h(Problem, { text: c.error });
  const checks = c.checks || [], matrix = c.matrix || {}, cloud = c.cloud || [], local = c.local || [], elsewhere = c.elsewhere || [];
  return h("div", { className: "poly-parts-canary" },
    h(Section, { title: "Cloud models in the routes" },
      cloud.length ? h(Table, { columns: ["Model", "Verdict"], caption: "stack-canary's verdicts on the cloud models in the routes" }, cloud.map(function (r) {
        return h("tr", { key: r.model }, h("td", { className: "poly-mono" }, r.model), h("td", null, h(PartsVerdict, { verdict: r.verdict })));
      })) : h(EmptyState, null, "No route has a cloud model on this machine."),
      h("p", { className: "poly-muted poly-small" }, c.tested ? "Tested here " + ago(c.tested) + ", one attempt per check." : "Not tested on this machine yet."),
      h(PartsAction, Object.assign({ id: "canary.run" }, common))),
    h(Section, { title: "Local models in the routes" },
      h("p", { className: "poly-muted" }, c.ollama ? "From stack-canary's published matrix, for Ollama " + c.ollama + "." : "Ollama is not installed, so the published verdicts do not apply."),
      local.length ? h(Table, { columns: ["Model", "Verdict"].concat(checks), caption: "stack-canary's checks of the local models in the routes" }, local.map(function (r) {
        return h("tr", { key: r.model },
          h("td", null, h("span", { className: "poly-mono" }, r.model),
            (r.passing || []).length ? h("div", { className: "poly-muted poly-parts-why" }, "Passes on Ollama " + r.passing.join(", ")) : null),
          h("td", null, h(PartsVerdict, { verdict: r.verdict })),
          (r.checks || []).map(function (x) {
            return h("td", { key: x.check, className: "poly-parts-check poly-parts-check-" + (x.status || "none") }, x.status || "not tested");
          }));
      })) : h(EmptyState, null, "No route has a local Ollama model."),
      h("p", { className: "poly-muted poly-small" }, matrix.fetched ? "Matrix downloaded " + ago(matrix.fetched) + ", " + plural(matrix.cells, "verdict") + "." : "The matrix has not been downloaded yet.",
        matrix.failed ? " The last download failed " + ago(matrix.failed) + "." : ""),
      h(PartsAction, Object.assign({ id: "canary.refresh" }, common))),
    elsewhere.length ? h("details", { className: "poly-parts-more" },
      h("summary", null, "Tested earlier, in no route now: " + plural(elsewhere.length, "model")),
      h("ul", { className: "poly-parts-list" }, elsewhere.map(function (r) {
        return h("li", { key: r.model }, h("span", { className: "poly-mono" }, r.model), " ", h(PartsVerdict, { verdict: r.verdict }));
      }))) : null);
}

// --- [41] whatsapp-human-pace

const PartsPaceFields = ["pacing", "humanize", "min_seconds", "max_seconds"];

function PartsPace(props) {
  const [draft, setDraft] = useState({});  // the edits not saved yet
  const [save, setSave] = useState({ busy: false, error: null, done: false });
  const p = props.pace;
  if (p.error) return h(Problem, { text: p.error });
  const d = Object.assign({}, p, draft);
  const changed = PartsPaceFields.filter(function (k) { return k in draft && draft[k] !== p[k]; });
  const lo = d.min_seconds, hi = d.max_seconds;
  const bad = typeof lo !== "number" || typeof hi !== "number" || lo < 0 || hi > 86400 ? "A delay is a number of seconds from 0 to 86400."
    : lo > hi ? "The shortest delay is longer than the longest." : null;
  function set(key, value) { setDraft(function (x) { const n = Object.assign({}, x); n[key] = value; return n; }); setSave({ busy: false, error: null, done: false }); }
  function submit() {
    const body = {};
    changed.forEach(function (k) { body[k] = d[k]; });
    if ("min_seconds" in body || "max_seconds" in body) { body.min_seconds = lo; body.max_seconds = hi; }  // the server takes them together
    setSave({ busy: true, error: null, done: false });
    send("PUT", "/parts/pace", body).then(function () {
      setDraft({});
      setSave({ busy: false, error: null, done: true });
      notify("whatsapp-human-pace saved");
      props.onSaved();
    }, function (e) { setSave({ busy: false, error: problem(e), done: false }); });
  }
  const w = p.waiting || {};
  // a minute past its time: a gateway that stopped held them, and /pace now releases only what a running one holds
  const left = !!w.next_due && w.next_due < Date.now() / 1000 - 60;
  return h("div", { className: "poly-parts-pace" },
    h(Field, { id: "poly-parts-pace-on", label: "Hold WhatsApp replies",
      help: p.pacing_from === ".env" && !("pacing" in draft) ? "HUMAN_PACE_DISABLED in this profile's .env sets this until you save it here." : "Off: replies go out at once. Chats that wait already keep their time." },
      h(Switch, { id: "poly-parts-pace-on", on: !!d.pacing, onChange: function (v) { set("pacing", v); } })),
    h(Field, { id: "poly-parts-pace-min", label: "Shortest delay, in seconds",
      help: (p.delay_from === ".env" ? "HUMAN_PACE_MIN_SECONDS and HUMAN_PACE_MAX_SECONDS in .env set the delay until you save one here. " : "") + "Now " + PartsSpan(lo) + " to " + PartsSpan(hi) + "." },
      h(NumberInput, { id: "poly-parts-pace-min", value: lo, min: 0, max: 86400, onChange: function (v) { set("min_seconds", v); } })),
    h(Field, { id: "poly-parts-pace-max", label: "Longest delay, in seconds", error: bad },
      h(NumberInput, { id: "poly-parts-pace-max", value: hi, min: 0, max: 86400, onChange: function (v) { set("max_seconds", v); } })),
    h(Field, { id: "poly-parts-pace-human", label: "Make replies read like a person's", help: "Off: WhatsApp replies keep the model's Markdown and emoji." },
      h(Switch, { id: "poly-parts-pace-human", on: !!d.humanize, onChange: function (v) { set("humanize", v); } })),
    h("div", { className: "poly-save-row" },
      save.done ? h("span", { className: "poly-action-done", role: "status" }, "Saved") : null,
      changed.length ? h(Button, { variant: "ghost", disabled: save.busy, onClick: function () { setDraft({}); } }, "Revert") : null,
      h(Button, { variant: "primary", disabled: !changed.length || !!bad || save.busy, "aria-busy": save.busy, onClick: submit }, save.busy ? "Saving…" : "Save")),
    save.error ? h(Problem, { text: save.error }) : null,
    h(KeyValue, { items: [
      ["Disclosure", p.disclosure ? "On: the first reply in a chat says “" + p.disclosure_text + "”" : "Off"],
      ["Waiting now", w.chats ? plural(w.chats, "chat") + ", " + plural(w.messages, "message") + (left ? ", held from before the gateway last stopped. Each chat's texts go along with its next message"
        : w.next_due ? ". The next answer goes out " + PartsIn(w.next_due) : "") : "No chat waits"]] }),
    h("p", { className: "poly-muted poly-small" }, "The disclosure is set in config.yaml, under plugins.entries.whatsapp-human-pace." + (left ? ""
      : " Only the gateway holds the waiting chats, so this page cannot send them early: send /pace now in a chat this gateway serves on another platform than WhatsApp.")));
}

// --- [42] the optional programs

function PartsProgram(props) {
  const i = props.info;
  if (!i) return null;
  if (i.error) return h(Problem, { text: i.error });
  const added = i.added || [];
  return h("div", { className: "poly-parts-program" },
    h("p", { className: "poly-muted" }, i.note),
    added.length ? h("div", null, "Install added to this profile:",
      h("ul", { className: "poly-parts-added" }, added.map(function (a) { return h("li", { key: a, className: "poly-mono" }, a); }))) : null,
    props.id === "context7" ? (i.key === true ? h("p", null, "An API key is set in its MCP entry.")
      : i.key === false ? h("p", null, "No API key, so it answers with lower rate limits. Hermes gives an MCP server only the variables of its own entry: add CONTEXT7_API_KEY to the env of the context7 entry on ", h(PartsHermesLink, { path: "/mcp" }), ".")
      : props.installed ? h("p", null, "This profile's config.yaml has no context7 entry, so its agent does not use it.") : null) : null,
    props.id === "qmd" && props.installed ? h("p", null, i.models_bytes ? "Its models take " + bytes(i.models_bytes) + " in " + i.models_dir + ", and qmd keeps them loaded while it runs."
      : "It has downloaded no models yet (" + i.models_dir + ").") : null,
    props.id === "opencode" && props.installed ? h("div", null,
      h("p", null, "OpenCode keeps its own copy of FreeLLMAPI's key, in " + i.auth_file + ". When the key changes, OpenCode stops getting answers until it gets the new one" + (i.setup_command ? ":" : ".")),
      // without a command, the router's address holds what the browser never gets, and the note says how instead
      i.setup_command ? h(CopyCommand, { command: i.setup_command, note: "Polytropos never reads that file." })
        : h("p", null, i.setup_note, " Polytropos never reads that file.")) : null);
}

// --- a part

/** The part's own section from GET /parts/details: verdicts, pace settings or a program's notes. */
function PartsExtra(props) {
  const p = props.part, d = props.details;
  if (p.id !== "stack-canary" && p.id !== "whatsapp-human-pace" && PartsProgramIds.indexOf(p.id) < 0) return null;
  if (!d) return props.loading ? h(Skeleton, { lines: 2, label: "Loading more about " + p.name }) : null;
  if (p.id === "stack-canary") return d.canary ? h(PartsCanary, { canary: d.canary, byId: props.byId, actions: props.actions, onDone: props.onDone }) : null;
  if (p.id === "whatsapp-human-pace") return p.installed && d.pace ? h(PartsPace, { pace: d.pace, onSaved: props.onDone }) : null;
  if (d.programs && d.programs.error) return h(Problem, { text: d.programs.error });
  return h(PartsProgram, { id: p.id, info: (d.programs || {})[p.id], installed: p.installed });
}

function PartsCard(props) {
  const p = props.part, st = PartsStateOf(p), common = { byId: props.byId, actions: props.actions, onDone: props.onDone };
  const [switched, setSwitched] = useState(null);  // what the last switch said: it stays when the button swaps
  const plugin = props.details && (props.details.toggles || {})[p.id];
  const turn = p.enabled === false ? "parts.enable" : "parts.disable";
  const links = (PartsViewLinks[p.id] || []).filter(function (l) { return POLY.views.some(function (v) { return v.id === l[0] && !v.hidden; }); });
  const where = p.where, notes = p.notes || [];
  const place = !where ? null : PartsHermesPages[where] ? h(PartsHermesLink, { path: where }) : /^https?:\/\//i.test(where)
    ? h(PartsOutLink, { href: where }, where) : h("span", { className: "poly-mono poly-parts-path" }, where);
  const wide = p.id === "stack-canary" || (p.id === "whatsapp-human-pace" && p.installed);
  return h(Card, { className: "poly-parts-card" + (wide ? " poly-parts-wide" : ""),
    title: h("span", { className: "poly-parts-name" }, h(StatusDot, { state: st.dot }), p.name), extra: h(Badge, { tone: st.tone }, st.word) },
    h("p", { className: "poly-parts-what" }, p.what),
    h(KeyValue, { items: [["Version", p.installed ? p.version || "unknown" : null], ["Pinned", p.pinned], ["Scope", PartsScopeWords[p.scope] || p.scope], ["Where", place]] }),
    notes.length ? h("ul", { className: "poly-parts-notes" }, notes.map(function (n, i) { return h("li", { key: i }, n); })) : null,
    h(PartsExtra, Object.assign({ part: p, details: props.details, loading: props.loading }, common)),
    h("div", { className: "poly-parts-controls" },
      // keyed by its action: the other button is a new one, without the Done and the log of this one
      plugin && p.installed ? h(PartsAction, Object.assign({}, common, { key: turn, id: turn, args: { part: p.id },
        label: (p.enabled === false ? "Turn on " : "Turn off ") + p.name,
        onDone: function (result) { setSwitched((result && result.message) || null); props.onDone(); } })) : null,
      (p.actions || []).map(function (id) { return h(PartsAction, Object.assign({ key: id, id: id }, common)); }),
      links.map(function (l) { return h(ViewLink, { key: l[0], view: l[0] }, l[1], " ", h(Icon, { name: "arrow" })); })),
    switched ? h("p", { className: "poly-muted poly-small poly-parts-switched", role: "status" }, switched) : null);
}

function PartsView() {
  const list = usePoll("/parts", 60000);
  const more = usePoll("/parts/details", 60000);
  const actions = usePoll("/actions", 60000);
  const byId = PartsById(actions);
  function reload() { list.reload(); more.reload(); actions.reload(); }
  if (!list.data) {
    if (list.missing) return h(Card, { title: "Parts" }, h(EmptyState, null, PartsOldServer));
    if (list.error) return h(ErrorState, { error: list.error, title: "Could not list the parts", onRetry: list.reload });
    return h(Card, { title: "Parts" }, h(Skeleton, { lines: 6, label: "Loading the parts" }));
  }
  const parts = list.data.parts || [], d = more.data || null;
  const known = PartsKindNames.map(function (k) { return k[0]; });
  const groups = PartsKindNames.concat([["other", "Other parts"]]).map(function (k) {
    return [k, parts.filter(function (p) { return k[0] === "other" ? known.indexOf(p.kind) < 0 : p.kind === k[0]; })];
  }).filter(function (g) { return g[1].length; });
  const common = { byId: byId, actions: actions, onDone: reload };
  return h("div", { className: "poly-stack poly-parts" },
    h(PartsGateway, { gateway: d && d.gateway, onDone: reload }),
    h(PartsUpdates, Object.assign({ parts: parts, updates: d && d.updates, hermes: d && d.hermes, checked: list.data.updates_checked }, common)),
    more.missing ? h("p", { className: "poly-muted" }, PartsOldServer)
      : !d && more.error ? h(ErrorState, { error: more.error, title: "Could not read more about the parts", onRetry: more.reload }) : null,
    groups.map(function (g) {
      return h(Section, { key: g[0][0], title: g[0][1] }, h("div", { className: "poly-grid poly-grid-2" }, g[1].map(function (p) {
        return h(PartsCard, Object.assign({ key: p.id, part: p, details: d, loading: !d && !more.error && !more.missing }, common));
      })));
    }));
}

// --- [51] the companions on the Overview

function PartsOverviewCard() {
  const list = usePoll("/parts", 60000);
  if (list.missing) return null;  // an older server: the Overview stays as it was
  if (!list.data) {
    return list.error ? h(ErrorState, { error: list.error, title: "Could not list the companions", onRetry: list.reload })
      : h(Card, { title: "Companions" }, h(Skeleton, { lines: 3, label: "Loading the companions" }));
  }
  const parts = (list.data.parts || []).filter(function (p) { return PartsCompanionIds.indexOf(p.id) >= 0; });
  const here = parts.filter(function (p) { return p.installed; }), absent = parts.filter(function (p) { return !p.installed; });
  return h(Card, { title: "Companions", extra: h(ViewLink, { view: "parts" }, "All parts ", h(Icon, { name: "arrow" })) },
    here.length ? h("ul", { className: "poly-parts-mini" }, here.map(function (p) {
      const st = PartsStateOf(p);
      return h("li", { key: p.id }, h(StatusDot, { state: st.dot }), h("span", null, p.name),
        h("span", { className: "poly-mono poly-muted" }, (p.version || "unknown") + (p.update_available && p.pinned ? ", pin " + p.pinned : "")),
        h("span", { className: "poly-muted" }, st.word));
    })) : h(EmptyState, null, "No companion is installed in this profile."),
    absent.length ? h("p", { className: "poly-muted poly-small" }, "Not installed: " + absent.map(function (p) { return p.name; }).join(", ") + ".") : null);
}

POLY.views.push({ id: "parts", label: "Parts", order: 70, Component: PartsView });
POLY.overviewCards.push({ id: "parts", order: 45, Component: PartsOverviewCard });
POLY.help.push(
  { view: "parts", term: "Pin", text: "The version of a part that this Polytropos release was tested with. versions.lock holds the pins, and a Polytropos release moves them." },
  { view: "parts", term: "Scope", text: "Where a part lives: in this profile only, for every profile of this user, or once for the whole machine." },
  { view: "parts", term: "Gateway", text: "The Hermes process that serves the chat platforms. It keeps the plugin code it loaded until it restarts." },
  { view: "parts", term: "Verdict", text: "Whether a model's tool calls work, by stack-canary's checks A1 to A6: it passes when all six pass and fails when one fails." },
  { view: "parts", term: "Turn off", text: "Turns a plugin off in this profile through Hermes's own switch. A running gateway keeps using it until it restarts." });
