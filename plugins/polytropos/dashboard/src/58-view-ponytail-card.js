// --- p2-ponytail: the ponytail card of the Ponytail view [44] [49] [50]: the install against its pin, the default
// level with its switch, what each level adds to a turn, the local turns the router kept its rules from, the platforms
// it reached, its six commands, its published benchmark, and the doctor's ponytail findings with their fixes.
// GET /ponytail/card; the switch is the action ponytail.set_level, ponytail_local a router setting (PUT /settings/router).

const PtLevelNames = ["off", "lite", "full", "ultra"];
const PtHow = {
  polytropos: "Polytropos, and recorded: uninstall removes it",
  hermes: "Hermes's plugin installer",
  unrecorded: "neither Polytropos nor Hermes recorded it",
};
const PtStatusWord = { ok: "OK", info: "Note", warn: "Warning", fail: "Problem" };
const PtStatusTone = { ok: "ok", info: "plain", warn: "warn", fail: "bad" };

function PtShort(commit) { return commit ? String(commit).slice(0, 7) : "unknown"; }

/** [44] ponytail on or off in this profile. Hermes's own plugin switch (its SDK's api.enableAgentPlugin and
    disableAgentPlugin) writes the profile the dashboard was started with, so the button shows only when that is the
    profile on screen (install.switch); otherwise, or on a Hermes without the switch, the command for this profile. */
function PtOnOff(props) {
  const i = props.install;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const hermes = SDK.api || {}, name = i.enabled ? "disableAgentPlugin" : "enableAgentPlugin";
  const can = i.switch === true && typeof hermes[name] === "function";
  function flip() {
    setBusy(true);
    setError(null);
    Promise.resolve().then(function () { return hermes[name]("ponytail"); }).then(function (res) {
      setBusy(false);
      if (res && res.ok === false) { setError(res.error || "Hermes did not change it."); return; }
      const now = i.enabled ? "off" : "on";
      notify("ponytail is turned " + now + (res && res.restart_required ? ". Restart Hermes so its chats " +
        (now === "on" ? "load it." : "stop using it.") : "."));
      props.onDone();
    }, function (e) { setBusy(false); setError(problem(e)); });
  }
  return h("div", { className: "poly-pt-onoff" },
    h("p", { className: "poly-pt-onoff-state" }, h(Badge, { tone: i.enabled ? "ok" : "warn" }, i.enabled ? "On" : "Off"), " ",
      i.enabled ? "Hermes loads ponytail in this profile." : "Hermes does not load ponytail in this profile: its config.yaml does not turn it on."),
    can ? h(Button, { variant: i.enabled ? "ghost" : undefined, disabled: busy, "aria-busy": busy, onClick: flip },
      busy ? (i.enabled ? "Turning off…" : "Turning on…") : i.enabled ? "Turn off" : "Turn on")
      : i.command ? h("div", null,
        h("p", { className: "poly-muted poly-small" }, (i.switch === false
          ? "Hermes's plugin switch changes the profile this dashboard was started with, not the one shown. "
          : "This Hermes has no plugin switch for the dashboard. ") + "Turn it " + (i.enabled ? "off" : "on") + " for this profile with:"),
        h(CopyCommand, { command: i.command })) : null,
    error ? h("p", { className: "poly-problem", role: "alert" }, error) : null);
}

function PtInstall(props) {
  const i = props.install;
  if (!i.installed) {
    return h(EmptyState, { action: h(Fix, { fix: props.fix, byId: props.byId, actions: props.actions, onDone: props.onDone }) },
      "ponytail is not installed in this profile. Polytropos pins " + (i.pin.tag || "a release") + ".");
  }
  const pin = i.at_pin === true ? h(Badge, { tone: "ok" }, "at the pin") : i.at_pin === false ? h(Badge, { tone: "warn" }, "not at the pin")
    : h(Badge, { tone: "plain" }, "unknown");
  return h("div", null,
    h(KeyValue, { items: [
      ["Installed", (i.version ? "ponytail " + i.version : "ponytail") + ", commit " + PtShort(i.commit)],
      ["Pinned", (i.pin.tag || "no pin") + (i.pin.commit ? ", commit " + PtShort(i.pin.commit) : "")],
      ["Against the pin", pin],
      ["Installed by", PtHow[i.how] || "unknown"],
    ] }),
    h(PtOnOff, { install: i, onDone: props.onDone }));
}

/** The default level and its switch. Only the server's entry of ponytail.set_level runs it. Without the entry the
    buttons pick the level to set by hand, as /ponytail <level> in a chat. A level from PONYTAIL_DEFAULT_MODE wins, so
    the switch is off then. */
function PtLevelSwitch(props) {
  const lv = props.level, entry = props.entry, actions = props.actions;
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [want, setWant] = useState(null);
  const env = lv.source === "env";
  const loading = !actions.data && !actions.error;
  const can = !env && !!entry && entry.available === true;
  const manual = !env && !entry && !loading;
  function pick(mode) {
    if (manual) { setWant(mode); return; }
    if (!can || busy || mode === lv.mode) return;
    setBusy(mode);
    setError(null);
    post("/actions/" + encodeURIComponent(entry.id), { args: { level: mode } }).then(function () {
      setBusy(null);
      notify("ponytail's default level is now " + mode);
      props.onDone();
    }, function (e) { setBusy(null); setError(problem(e)); });
  }
  const shown = manual && want ? want : lv.mode;
  const off = env || (!can && !manual);
  const file = lv.file || {};
  const source = env ? null : lv.source === "file" ? "Set in " + file.path + "." : "ponytail's own default: " + file.path + (file.exists ? " sets no level." : " does not exist yet.");
  return h("div", { className: "poly-pt-level" },
    h("div", { className: "poly-chips poly-pt-levelset", role: "group", "aria-label": "ponytail's default level" }, PtLevelNames.map(function (m) {
      const on = m === shown;
      return h("button", { key: m, type: "button", className: "poly-chip poly-pt-level-btn" + (on ? " poly-chip-on" : ""), "aria-pressed": on,
        disabled: off || !!busy, onClick: function () { pick(m); } }, busy === m ? m + "…" : m);
    })),
    env ? h("p", { className: "poly-pt-override", role: "status" }, h("strong", null, "Overridden by environment. "),
      "PONYTAIL_DEFAULT_MODE=" + lv.env.mode + " in " + lv.env.where + " sets the level for this profile's chats, and it wins over config.json. " +
      "Remove it there to choose the level here.") : null,
    source ? h("p", { className: "poly-muted poly-small" }, source) : null,
    file.problem ? h("p", { className: "poly-pt-warn poly-small" }, file.path + ": " + file.problem + ".") : null,
    !env && entry && entry.available !== true ? h("p", { className: "poly-muted poly-small" }, entry.why || "The switch cannot run now.") : null,
    !env && loading ? h("p", { className: "poly-muted poly-small" }, noEntry(actions)) : null,
    manual ? h("div", { className: "poly-pt-manual" },
      h("p", { className: "poly-muted poly-small" }, noEntry(actions) + " Set the default by hand: put \"defaultMode\": \"" + shown + "\" in " + file.path +
        ". Or type this in a chat; that Hermes process keeps the level for all its chats until it restarts:"),
      h(CopyCommand, { command: "/ponytail " + shown })) : null,
    error ? h("p", { className: "poly-problem", role: "alert" }, error) : null,
    h("p", { className: "poly-muted poly-small" }, lv.scope + " " + lv.applies));
}

function PtInjected(props) {
  return h("div", null,
    h(Table, { columns: ["Level", "What it does", "Added to each turn"], caption: "What each level of ponytail adds to a turn" }, props.levels.map(function (l) {
      return h("tr", { key: l.id },
        h("td", null, h("strong", null, l.id), l.id === props.mode ? h("span", { className: "poly-muted" }, " (default now)") : null),
        h("td", null, l.meaning),
        h("td", { className: "poly-mono" }, !l.injected ? "unknown" : l.injected.tokens ? "about " + PtCount(l.injected.tokens) + " tokens" : "nothing"));
    })),
    h("p", { className: "poly-muted poly-small" }, "Measured on the installed SKILL.md, as ponytail filters it per level, at about four characters a token. " +
      "Unknown when that file cannot be read."));
}

/** [49] The turns today whose request to a local model went without ponytail's rules, and the router's setting. */
function PtLocal(props) {
  const l = props.local;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  if (!l.router) return h("p", { className: "poly-muted" }, "The Polytropos router is not installed in this profile, so ponytail's rules go along to every model.");
  function save(value) {
    setBusy(true);
    setError(null);
    send("PUT", "/settings/router", { ponytail_local: value }).then(function () {
      setBusy(false);
      notify(value === "keep" ? "Local models now get ponytail's rules" : "Local models now go without ponytail's rules");
      props.onDone();
    }, function (e) { setBusy(false); setError(problem(e)); });
  }
  const count = !l.traces ? null : l.stripped_today;
  return h("div", { className: "poly-pt-local" },
    h("p", { className: "poly-pt-local-count" }, "Left out on ", h("strong", null, count == null ? "an unknown number of" : PtCount(count)),
      " local " + (count === 1 ? "turn" : "turns") + " today."),
    !l.traces ? h("p", { className: "poly-muted poly-small" }, "The router counts this only while its routing log is on (save_traces).") : null,
    h("div", { className: "poly-inline" },
      h(Label, { htmlFor: "poly-pt-local" }, "ponytail's rules for local models"),
      h(Select, { id: "poly-pt-local", value: l.setting || "strip", disabled: busy,
        options: [["strip", "Leave them out (default)"], ["keep", "Send them along"]], onChange: save })),
    h("p", { className: "poly-muted poly-small" }, "On a small local model the published benchmark found no stable gain, and turns about 10 to 15% slower. ",
      h("a", { className: "poly-link", href: props.url, target: "_blank", rel: "noopener noreferrer" }, "The benchmark")),
    error ? h("p", { className: "poly-problem", role: "alert" }, error) : null);
}

function PtPlatforms(props) {
  const p = props.platforms;
  if (p.problem) return h(Problem, { text: p.problem });
  if (!p.rows.length) return h(Empty, null, "No chats in the last " + p.days + " days.");
  return h("ul", { className: "poly-reasons" }, p.rows.map(function (r) {
    return h("li", { key: r.source },
      h("div", { className: "poly-reason-head" }, h("span", null, r.source), h("strong", null, PtCount(r.with_rules) + " of " + plural(r.chats, "chat"))),
      h(Bar, { value: pct(r.with_rules, r.chats), tone: "ok" }));
  }));
}

function PtBenchmark(props) {
  const b = props.benchmark;
  return h(Section, { title: b.label, className: "poly-pt-bench" },
    h("p", { className: "poly-muted poly-small" }, b.method + ": ponytail against the same agent without it. A benchmark, not a measurement of your chats."),
    h("ul", { className: "poly-reasons" }, b.rows.map(function (r) {
      return h("li", { key: r.measure },
        h("div", { className: "poly-reason-head" }, h("span", null, r.measure), h("strong", null, r.share + "% of the agent without it")),
        h(Bar, { value: r.share }));
    })),
    h(KeyValue, { items: b.checks.map(function (c) { return [c.measure, c.with + "% with ponytail, " + c.without + "% without"]; }) }),
    h("p", { className: "poly-muted poly-small" }, b.local + " ",
      h("a", { className: "poly-link", href: b.url, target: "_blank", rel: "noopener noreferrer" }, "ponytail's numbers")));
}

function PtFindings(props) {
  if (!props.findings.length) return h(Empty, null, "The doctor has nothing to say about ponytail.");
  return h("ul", { className: "poly-pt-findings" }, props.findings.map(function (f, i) {
    return h("li", { key: f.id + i },
      h("div", null, h(Badge, { tone: PtStatusTone[f.status] || "plain" }, PtStatusWord[f.status] || f.status), " ", f.label),
      f.detail ? h("p", { className: "poly-muted poly-small" }, f.detail) : null,
      h(Fix, { fix: f.fix, byId: props.byId, actions: props.actions, onDone: props.onDone }));
  }));
}

function PtCard() {
  const c = usePoll("/ponytail/card", 30000);
  const actions = usePoll("/actions", 30000);
  if (c.missing) {
    return h(Card, { title: "ponytail" }, h(EmptyState, null, "This dashboard runs a Polytropos without the ponytail card. Restart hermes dashboard to finish the update."));
  }
  if (!c.data) {
    return c.error ? h(ErrorState, { error: c.error, title: "Could not read ponytail's state", onRetry: c.reload })
      : h(Card, { title: "ponytail" }, h(Skeleton, { lines: 5, label: "Loading ponytail's state" }));
  }
  const d = c.data, i = d.install, byId = {};
  ((actions.data && actions.data.actions) || []).forEach(function (a) { byId[a.id] = a; });
  function done() { refresh("/ponytail/card", true); actions.reload(); }
  const own = d.findings.filter(function (f) { return f.id === "plugins.ponytail"; })[0];
  const findings = i.installed ? d.findings : d.findings.filter(function (f) { return f !== own; });
  return h(Card, { title: "ponytail", className: "poly-pt-card", label: "ponytail",
    extra: i.installed ? h(Badge, { tone: i.at_pin === false ? "warn" : "ok" }, i.version ? "v" + i.version : "installed") : h(Badge, { tone: "warn" }, "not installed") },
    c.error ? h(Problem, { text: "Could not refresh: " + c.error }) : null,
    h(Section, { title: "Install" }, h(PtInstall, { install: i, fix: own ? own.fix : null, byId: byId, actions: actions, onDone: done })),
    i.installed ? h(Section, { title: "Default level" },
      h(PtLevelSwitch, { level: d.level, entry: byId["ponytail.set_level"] || null, actions: actions, onDone: done })) : null,
    h(Section, { title: "What each level adds to a turn" }, h(PtInjected, { levels: d.levels, mode: d.level.mode })),
    h(Section, { title: "Local models" }, h(PtLocal, { local: d.local, url: d.benchmark.url, onDone: done })),
    h(Section, { title: "Platforms it reached, last 30 days" }, h(PtPlatforms, { platforms: d.platforms })),
    h(Section, { title: "Commands" }, h("ul", { className: "poly-pt-commands" }, d.commands.map(function (cmd) {
      return h("li", { key: cmd.name }, h("code", { className: "poly-mono" }, "/" + cmd.name + " " + cmd.args), h("span", { className: "poly-muted" }, cmd.description));
    }))),
    h(PtBenchmark, { benchmark: d.benchmark }),
    h(Section, { title: "Doctor" }, h(PtFindings, { findings: findings, byId: byId, actions: actions, onDone: done })));
}
