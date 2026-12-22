/* The page's views beside the overview, and the parts they share: a GET that follows the profile, a fix button that runs
   an action as a job, a command to copy, and "Open in dashboard". */

/** GET `path` while the component shows, again every `every` ms while the window is visible. { data, error (a
    problemOf), loading, reload }. An answer for another profile or connection is dropped. */
function DkUseRest(path, every) {
  const scope = scopeKey();
  const [state, setState] = useState({ scope: scope, data: null, error: null, loading: true });
  const [round, setRound] = useState(0);
  useEffect(() => {
    let gone = false, timer = null;
    const ask = async () => {
      const ctx = live;
      if (!ctx || gone) return;
      if (!document.hidden) {
        try {
          const data = await ctx.rest(path);
          if (!gone && scopeKey() === scope) setState({ scope: scope, data: data == null ? null : data, error: null, loading: false });
        } catch (error) {
          if (!gone && scopeKey() === scope) setState((old) => ({ scope: scope, data: old.scope === scope ? old.data : null,
                                                                  error: problemOf(error), loading: false }));
        }
      }
      if (!gone && every) timer = setTimeout(ask, every);
    };
    ask();
    return () => { gone = true; if (timer) clearTimeout(timer); };
  }, [path, every, round, scope]);
  const mine = state.scope === scope ? state : { data: null, error: null, loading: true };
  return Object.assign({}, mine, { reload: () => setRound((n) => n + 1) });
}

/** A line for a GET's loading, error or empty state, or null when there is data to show. */
function DkState(r, empty) {
  if (r.error && !r.data) return h("p", { role: "alert", style: STYLE.note }, "Could not be read: " + r.error.text);
  if (r.loading && !r.data) return h("p", { role: "status", style: STYLE.note }, "Checking...");
  return empty ? h("p", { style: STYLE.note }, empty) : null;
}

async function DkCopy(text) {
  try {
    if (live && live.os && typeof live.os.writeClipboard === "function") { await live.os.writeClipboard(text); return true; }
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    return false;
  }
}

/** A command to run by hand, with a copy button: the manual way when the Desktop cannot do it. */
function DkCommand(props) {
  const [said, setSaid] = useState("");
  return h("span", { className: "poly-dk-code" }, h("code", null, props.command),
    h(SDK.Button, { variant: "ghost", size: "sm", "aria-label": "Copy the command " + props.command,
      onClick: async () => setSaid((await DkCopy(props.command)) ? "Copied" : "Select it to copy") }, said || "Copy"));
}

/** Open the web dashboard's Polytropos tab at a view, on the `hermes dashboard` this Hermes runs, asked at the click:
    Hermes's openExternal says true for a port where nothing listens. With no dashboard, on a connection to another
    machine (its dashboard's address is that machine's loopback), or when the browser does not open: the way by hand. */
function DkOpenDashboard(props) {
  const [failed, setFailed] = useState(null);  // null, or { url } of the last try; url null: no dashboard found
  const open = async () => {
    const ctx = live, conn = SDK.host.state.connectionId.get();
    let url = null, ok = false;
    try {
      const at = ctx && (!conn || conn === "local") ? await ctx.rest("/desktop/dashboard") : null;
      url = at && typeof at.url === "string" ? DkDashboardUrl(at.url, props.view) : null;
      ok = !!(url && ctx.os && ctx.os.openExternal) && (await ctx.os.openExternal(url)) !== false;
    } catch (e) { ok = false; }
    setFailed(ok ? null : { url: url });
  };
  const byHand = !failed ? null : failed.url
    ? h("span", { role: "alert", style: STYLE.note }, "Open " + failed.url + " in your browser.")
    : h("span", { role: "alert", style: STYLE.note }, "Start the web dashboard with ",
        h(DkCommand, { command: "hermes dashboard" }), " on the machine that runs Hermes, then try again.");
  return h("span", { style: { display: "inline-grid", gap: 4, justifyItems: "end" } },
    h(SDK.Button, { variant: "ghost", size: "sm", onClick: open }, props.label || "Open in dashboard"), byHand);
}

/** Run an action of GET /actions; a slow one runs as a job, polled until it ends. Its result, or an Error to show. The
    polling stops when the plugin stops or the Desktop shows another profile or connection: ctx.rest asks the one shown,
    which has no such job. */
async function DkRunAction(id, args) {
  const ctx = live;
  if (!ctx) throw new Error("Polytropos is off");
  const scope = scopeKey(), name = profileName();
  const stillOurs = () => {
    if (live !== ctx || scopeKey() !== scope) {
      throw new Error("Stopped watching: the Desktop switched profile or Polytropos was turned off. The job runs on in "
        + "profile " + name + "; the web dashboard's job list shows how it ends.");
    }
  };
  const started = await ctx.rest("/actions/" + encodeURIComponent(id), { method: "POST", body: { args: args || {} } });
  if (!started || !started.job) return started && started.result;
  for (let i = 0; i < 1200; i++) {  // shortcut: stops watching after 30 minutes; the job runs on
    stillOurs();
    await new Promise((done) => setTimeout(done, 1500));  // not ctx.setTimeout: its dispose would leave this pending
    stillOurs();
    const job = await ctx.rest("/jobs/" + started.job);
    if (job && job.state === "failed") throw new Error(job.error || "The action failed");
    if (!job || job.state !== "running") return job && job.result;
  }
  throw new Error("Still running: the web dashboard's job list shows how it ends");
}

/** A fix: an action's button (asking first when the action says so), or the command to run by hand. An action this
    Polytropos does not have, from a package that is not here, shows its command or the dashboard instead; so does
    every action while GET /actions (`props.acts`, polled) cannot be read. */
function DkFix(props) {
  const fix = props.fix, acts = props.acts || {}, [state, setState] = useState({ phase: "idle", text: "" });
  if (!fix) return null;
  const list = acts.data && Array.isArray(acts.data.actions) ? acts.data.actions : null;
  const act = fix.action && list ? list.find((a) => a.id === fix.action) : null;
  const byHand = fix.command ? h(DkCommand, { command: fix.command })
    : fix.action ? h(DkOpenDashboard, { view: "overview", label: "Fix in dashboard" }) : null;
  if (!fix.action || (list && !act)) return byHand;
  if (!list && acts.error) {
    return h("span", { style: { display: "inline-grid", gap: 4, justifyItems: "end" } },
      h("span", { role: "alert", style: STYLE.note }, "Could not load the fixes: " + acts.error.text), byHand);
  }
  if (!list) return h("span", { role: "status", style: STYLE.note }, "Checking...");
  if (act && act.available === false) return h("span", { style: STYLE.note }, act.why || "Cannot run here now");
  const run = async () => {
    setState({ phase: "running", text: "" });
    try {
      await DkRunAction(fix.action, fix.args);
      setState({ phase: "done", text: "" });
      if (props.onDone) props.onDone();
    } catch (error) {
      setState({ phase: "failed", text: problemOf(error).code ? problemOf(error).text : String(error.message || error) });
    }
  };
  const label = fix.label || (act && act.label) || "Fix";
  if (state.phase === "confirm") {
    return h("span", { role: "group", "aria-label": label, style: { display: "inline-flex", flexWrap: "wrap", gap: 6, alignItems: "center" } },
      h("span", { style: STYLE.note }, act.confirm),
      h(SDK.Button, { size: "sm", onClick: run }, label),
      h(SDK.Button, { variant: "ghost", size: "sm", onClick: () => setState({ phase: "idle", text: "" }) }, "Cancel"));
  }
  if (state.phase === "running") return h("span", { role: "status", style: STYLE.note }, label + ": running...");
  if (state.phase === "done") return h("span", { role: "status", style: STYLE.note }, label + ": done");
  return h("span", { style: { display: "inline-grid", gap: 4, justifyItems: "end" } },
    h(SDK.Button, { variant: "outline", size: "sm",
      onClick: () => (act && act.confirm ? setState({ phase: "confirm", text: "" }) : run()) }, label),
    state.phase === "failed" ? h("span", { role: "alert", style: STYLE.note }, state.text) : null);
}

const DkLevelWord = { fail: "bad", warn: "warn", info: "muted" };

function DkAttention() {
  const r = DkUseRest("/attention", 15000), acts = DkUseRest("/actions", 15000);
  const items = r.data && Array.isArray(r.data.items) ? r.data.items : null;
  return h(Section, { title: "Needs attention" },
    items ? (items.length ? items.map((it) => h(SDK.ListRow, { key: it.id, title: it.title, description: it.detail,
      hint: h(ToneWord, { tone: DkLevelWord[it.level] || "muted" }),
      action: h(DkFix, { fix: it.fix, acts: acts, onDone: r.reload }) }))
      : h("p", { style: STYLE.note }, "Nothing needs attention."))
      : DkState(r));
}

function DkNowView() {
  const lv = SDK.useValue(DkLive);
  return h(Section, { title: "Now" },
    lv.turns.length ? lv.turns.slice(0, 12).map((t) => h("div", { key: DkKey(t), style: { padding: "6px 0" } },
      h("p", { style: STYLE.note }, [t.platform || "chat", t.session ? "chat " + String(t.session).slice(-6) : null,
        t.running === true ? DkPhaseText(t) : DkSummary(t).text,
        t.started ? "started " + ago(t.started - lv.skew) : null].filter(Boolean).join(" · ")),
      h(DkNodeList, { nodes: DkTurnNodes(t), live: t.running === true, label: "Route of this turn" })))
      : h("p", { style: STYLE.note }, "No turn right now. Each turn shows here while it runs and for 10 minutes after. "
        + "Turns of other apps, such as the TUI or a messaging channel, show while the router saves its routing log."));
}

const DkPageSize = 30;

function DkLogView() {
  const [skip, setSkip] = useState(0);
  const [open, setOpen] = useState("");
  const r = DkUseRest("/traces?limit=" + DkPageSize + "&skip=" + skip, skip ? 0 : 10000);
  const rows = r.data && Array.isArray(r.data.rows) ? r.data.rows : null;
  const key = (row, i) => (row.time || 0) + ":" + i;
  return h(Section, { title: "Routing log", side: h(DkOpenDashboard, { view: "log", label: "Filters and details in dashboard" }) },
    rows && rows.length ? h("div", { role: "list" }, rows.map((row, i) => h("div", { key: key(row, i), role: "listitem" },
      h("button", { type: "button", className: "poly-dk-row", "aria-expanded": open === key(row, i) ? "true" : "false",
          onClick: () => setOpen(open === key(row, i) ? "" : key(row, i)) },
        h("span", { className: "poly-dk-muted" }, clock(row.time)),
        h("span", null, row.slot ? h("span", { className: "poly-dk-dot " + (row.local ? "poly-dk-local" : "poly-dk-cloud"),
          "aria-hidden": "true", style: { marginRight: 6 } }) : null,
          row.slot ? modelOf(row.served_by && row.served_by.indexOf("/") > 0 ? row.served_by : row.slot)
            + (row.local ? ", local" : ", cloud") : "No model took it"),
        h("span", { className: "poly-dk-muted" }, (row.tier || "?") + " · " + DkReason(row))),
      open === key(row, i) ? h(DkNodeList, { nodes: DkRowNodes(row), label: "Route of this request" }) : null)))
      : DkState(r, rows ? "No requests in the routing log yet. With the routing log off, nothing is kept." : null),
    rows && (skip || r.data.more) ? h("div", { style: STYLE.actions },
      skip ? h(SDK.Button, { variant: "ghost", size: "sm", onClick: () => setSkip(Math.max(0, skip - DkPageSize)) }, "Newer") : null,
      r.data.more ? h(SDK.Button, { variant: "ghost", size: "sm", onClick: () => setSkip(skip + DkPageSize) }, "Older") : null) : null);
}

function DkModelsView() {
  const r = DkUseRest("/models", 60000), marks = SDK.useValue(DkMarks);
  const local = r.data && Array.isArray(r.data.local) ? r.data.local : null;
  const fl = (r.data && r.data.cloud) || {}, cloud = Array.isArray(fl.models) ? fl.models : [];
  const names = Object.keys(marks);
  return h(React.Fragment, null,
    h(Section, { title: "The router's models", side: h(DkOpenDashboard, { view: "models" }) },
      names.length ? names.map((name) => h(SDK.ListRow, { key: name, title: name, description: DkMarkLong[marks[name]] || marks[name] }))
        : h("p", { style: STYLE.note }, "Checking. Without the router in this profile this stays empty.")),
    h(Section, { title: "On this machine" },
      local ? (local.length ? local.map((m) => h(SDK.ListRow, { key: (m.upstream || "") + "/" + (m.name || m.model),
        title: m.name || m.model, description: [m.upstream, m.params, m.quantization, m.size ? bytes(m.size) : null,
          m.cloud ? "runs in Ollama's cloud" : null, m.loaded ? "loaded" : null,
          m.fits === false ? "does not fit next to what is loaded" : null, m.tools ? "tool check: " + m.tools : null,
          Array.isArray(m.routes) ? (m.routes.length ? "in " + m.routes.join(", ") : "in no route") : null]
          .filter(Boolean).join(" · ") }))
        : h("p", { style: STYLE.note }, "No local model found, or Ollama is not running. Add one from the web dashboard's Models view."))
        : DkState(r)),
    h(Section, { title: "In the cloud" },
      r.data ? h("p", { style: STYLE.note }, fl.available === false ? fl.reason || "FreeLLMAPI lists no models now."
        : cloud.length ? plural(cloud.length, "model") + " through FreeLLMAPI, such as "
          + cloud.slice(0, 6).map((m) => m.id).filter(Boolean).join(", ") + "." : "FreeLLMAPI lists no models now.") : DkState(r)));
}

function DkFreeView(props) {
  const fl = (props.status && props.status.freellmapi) || {}, hl = fl.health;
  const q = DkUseRest("/freellmapi/quota", 30000), acts = DkUseRest("/actions", 15000);
  const resets = (p) => { const u = p.reset_at && until(p.reset_at, Date.now()); return !u ? "" : u === "now" ? ", resets now" : ", resets in " + u; };
  const pools = q.data && Array.isArray(q.data.pools) ? q.data.pools.filter((p) => typeof p.remaining_pct === "number")
    .sort((a, b) => a.remaining_pct - b.remaining_pct) : null;
  const fixRow = checks(props.status || {})[1];
  return h(React.Fragment, null,
    h(Section, { title: "FreeLLMAPI", side: hl && hl.links && hl.links.dashboard ? h(SDK.Button, { variant: "ghost", size: "sm",
        onClick: () => live && live.os && live.os.openExternal && live.os.openExternal(hl.links.dashboard) }, "Open FreeLLMAPI") : null },
      hl ? h(SDK.ListRow, { title: hl.title || "Health", description: hl.detail,
        hint: h(ToneWord, { tone: hl.state === "healthy" ? "good" : DkLevelWord[hl.level] || "warn" }),
        action: hl.fix ? h(DkFix, { fix: hl.fix, acts: acts }) : null })
        : props.status ? h(SDK.ListRow, { title: "Health", description: fixRow.line, action: h(ToneWord, { tone: fixRow.tone }) })
          : h("p", { role: "status", style: STYLE.note }, "Checking...")),
    h(Section, { title: "Free quota", side: h(DkOpenDashboard, { view: "freellmapi" }) },
      q.data && q.data.available === false ? h("p", { style: STYLE.note }, q.data.reason || "FreeLLMAPI does not say its quota now.")
        : pools ? (pools.length ? pools.slice(0, 12).map((p) => h(SDK.ListRow, { key: p.pool || p.name,
            title: p.name || p.platform, description: DkPoolText(p) + resets(p),
            hint: p.low_balance || p.runs_out_soon ? h(ToneWord, { tone: "warn" }) : null,
            below: h("div", { className: "poly-dk-bar" + (p.low_balance || p.runs_out_soon ? " poly-dk-bar-low" : ""),
              role: "meter", "aria-label": (p.name || p.platform) + " quota left", "aria-valuemin": 0, "aria-valuemax": 100,
              "aria-valuenow": Math.round(p.remaining_pct) }, h("span", { style: { width: Math.max(0, Math.min(100, p.remaining_pct)) + "%" } })) }))
          : h("p", { style: STYLE.note }, "FreeLLMAPI reports no pools with a known balance."))
          : DkState(q)));
}
