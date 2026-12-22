// --- FreeLLMAPI: the view that replaced Quota (freellmapi-ui work package). Health with one fix per state, the
// getting-started steps and the service are here; the providers and the key helper are in 59, quota and usage in 60.
// Everything goes through plugin_api.py: the browser never talks to FreeLLMAPI and never holds a key.
// docs/dev/freellmapi-ui.md is the contract.
/* The getting-started steps (here), the provider checklist (59), the quota outlook (60) and the quota notice (74)
   reuse the wording and the logic of FreeLLMAPI (client/src/components/getting-started.tsx,
   keys/provider-checklist-section.tsx, keys/quota-outlook-section.tsx, keys/quota-balance.ts and
   server/src/services/quota-forecast.ts), not its markup. FreeLLMAPI's license:

   MIT License

   Copyright (c) 2026 Tashfeen Ahmed

   Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
   documentation files (the "Software"), to deal in the Software without restriction, including without limitation
   the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
   permit persons to whom the Software is furnished to do so, subject to the following conditions:

   The above copyright notice and this permission notice shall be included in all copies or substantial portions of
   the Software.

   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO
   THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
   AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
   TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
   SOFTWARE. */

const FlLoopbackHost = /^(localhost|127(\.\d{1,3}){3}|\[::1\]|::1|[a-z0-9.-]+\.localhost)$/i;

/** The dashboard's locale, which Hermes sets on <html lang>; undefined lets the browser choose. */
function FlLocale() { return (document.documentElement && document.documentElement.lang) || undefined; }

/** A number in the dashboard's locale. A value the server did not send is "unknown", never 0 or a dash. */
function FlNum(n) {
  if (typeof n !== "number") return "unknown";
  try { return n.toLocaleString(FlLocale()); } catch (e) { return n.toLocaleString("en-US"); }
}

/** A date and time in the dashboard's locale. */
function FlWhen(iso) {
  const t = Date.parse(iso);
  if (!isFinite(t)) return "unknown";
  const how = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
  try { return new Date(t).toLocaleString(FlLocale(), how); } catch (e) { return new Date(t).toLocaleString("en-US", how); }
}

/** A change through plugin_api.py. A 401 from these routes is FreeLLMAPI's own sign-in, not the dashboard's:
    allowUnauthorized keeps Hermes's fetchJSON from reloading the page for it. */
function FlSend(method, path, body) {
  return SDK.fetchJSON(API + path, { method: method, headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body == null ? {} : body) }, { allowUnauthorized: true });
}

/** What went wrong, in the server's words: the FreeLLMAPI routes answer {"error": "..."}. */
function FlProblem(error) {
  const body = errorBody(error);
  return body && typeof body.error === "string" && body.error ? body.error : problem(error);
}

/** Links into FreeLLMAPI's own dashboard, or { away: true } when they would not open on this device: it answers only
    on the computer that runs it [81]. null without links. */
function FlLinks(health) {
  const links = health && health.links;
  if (!links) return null;
  const host = location.hostname;
  return links.loopback_only && host && !FlLoopbackHost.test(host) ? { away: true } : links;
}

/** An external link that opens in a new tab, with the icon that says so. */
function FlOut(props) {
  return h("a", { className: "poly-link poly-fl-out", href: props.href, target: "_blank", rel: "noopener noreferrer",
    "aria-label": props.label }, props.children, " ", h(Icon, { name: "external" }));
}

function FlAway() {
  return h("p", { className: "poly-muted poly-fl-note" }, "FreeLLMAPI's dashboard opens on the computer that runs it, not on this device.");
}

/** GET /actions, the poll the Overview's fixes share, with its entries by id. `skip` asks nothing. */
function FlUseActions(skip) {
  const a = usePoll(skip ? null : "/actions", 60000);
  const byId = {};
  ((a.data && a.data.actions) || []).forEach(function (x) { byId[x.id] = x; });
  return Object.assign({}, a, { byId: byId });
}

// The manual way of an action, for a server that does not offer it: [command, note].
const FlManual = {
  "freellmapi.connect": ["hermes config set FREELLMAPI_API_KEY <key>", "with the unified key from FreeLLMAPI's dashboard, under Keys"],
  "freellmapi.start": ["hermes polytropos service start"],
  "freellmapi.restart": ["hermes polytropos service restart"],
  "freellmapi.install_store": ["winget install --id 9PBN6G8K2B7F --source msstore --exact", "or install FreeLLMAPI from the Microsoft Store"],
  "router.make_default": ["hermes polytropos default"],
  "update.freellmapi": ["hermes polytropos update freellmapi"],
};

/** A server action by id, through the kit's ActionButton and the server's own entry. Without an entry, once
    GET /actions has answered or failed, it shows the manual way as a command to copy, when there is one. */
function FlAction(props) {
  const acts = props.actions, entry = acts.byId[props.id], manual = FlManual[props.id];
  if (!entry && manual && (acts.data || acts.error)) return h(CopyCommand, { command: manual[0], note: manual[1] });
  return h(ActionButton, { action: entry, label: props.label, variant: props.variant, why: entry ? null : noEntry(acts),
    onDone: FlReload });
}

/** A change in FreeLLMAPI shows at once: every FreeLLMAPI poll on the page asks again (the server forgot its cache).
    The promise settles when all have answered. */
function FlReload() {
  return Promise.all(["/status", "/attention", "/actions", "/freellmapi/providers", "/freellmapi/quota",
    "/freellmapi/usage", "/freellmapi/service", "/freellmapi/logs"].map(function (path) {
    return polls[path] && !polls[path].state.missing ? refresh(path, true) : null;
  }));
}

/** A value this browser keeps per profile (Hermes keeps ?profile= in every address), in localStorage or
    sessionStorage: read it with no value, write a value, clear it with null. Without that storage (a locked-down
    browser) nothing is kept, and a dismissal lasts until the page reloads. */
function FlKept(store, name, value) {
  const key = name + ":" + (new URLSearchParams(location.search).get("profile") || "");
  try {
    const s = window[store];
    if (!s) return null;
    if (value === undefined) return s.getItem(key);
    if (value === null) s.removeItem(key); else s.setItem(key, value);
  } catch (e) { /* storage refused */ }
  return null;
}

/** The health state, or what /status still says when the check failed (health: null) or the server is older. */
function FlHealthOf(fl) {
  if (fl.health) return fl.health;
  const base = { links: null, unified_key: null, ready_upstreams: typeof fl.ready === "number" ? fl.ready : null };
  if (fl.running === false) {
    return Object.assign(base, { state: "not_running", level: "fail", title: "FreeLLMAPI is not running",
      detail: "Cloud turns fail until it runs.", fix: { action: "freellmapi.start", label: "Start FreeLLMAPI" } });
  }
  if (!fl.key) {
    return Object.assign(base, { state: "no_key", level: "fail", title: "Connect FreeLLMAPI to this profile",
      detail: "This profile has no FREELLMAPI_API_KEY, so cloud turns fail.", fix: { action: "freellmapi.connect", label: "Connect" } });
  }
  if (fl.healthy === false) {
    return Object.assign(base, { state: "unhealthy", level: "warn", title: "FreeLLMAPI is not ready",
      detail: fl.reason || "It answers, but cannot serve turns yet.", fix: null });
  }
  return Object.assign(base, { state: "unchecked", level: "info", title: "FreeLLMAPI answers",
    detail: (base.ready_upstreams != null ? plural(base.ready_upstreams, "provider") + " ready. " : "") +
      "Polytropos could not check its key and providers in full.", fix: null });
}

const FlTone = { ok: "ok", warn: "warn", fail: "bad", info: "plain" };
const FlWord = { ok: "Healthy", warn: "Warning", fail: "Problem", info: "Note" };
const FlDot = { ok: "ok", warn: "warn", fail: "bad", info: "off" };
const FlNames = { kilo: "Kilo", aihorde: "AI Horde", ovh: "OVH" };

/** A provider's display name from the key helper's list, else the few the health names. */
function FlNameOf(platform, providers) {
  const row = ((providers && providers.providers) || []).filter(function (p) { return p.platform === platform; })[0];
  return row ? row.name : FlNames[platform] || platform;
}

/** The facts next to the state that ask for something: start at login, LAN access, the router, privacy, an update. */
function FlHealthItems(props) {
  const hl = props.health, login = hl.login_start, items = [];
  if (login && login.enabled === false) {
    items.push({ key: "login", level: "warn", title: "FreeLLMAPI does not start when you sign in",
      detail: "After a restart, cloud turns fail until you open FreeLLMAPI." + (login.fix ? " Add it to your Startup folder." : login.how ? " " + login.how : ""),
      action: login.fix ? { id: login.fix, label: "Start at login" } : null });
  }
  if (hl.lan_access) {
    items.push({ key: "lan", level: "warn", title: "FreeLLMAPI listens on your network",
      detail: "Its LAN access setting is on, so other devices can reach its API, guarded only by the unified key. Turn LAN access off in FreeLLMAPI's settings unless you need it." });
  }
  if (hl.router_replaced) {
    items.push({ key: "router", level: "warn", title: "FreeLLMAPI's Connect Hermes replaced the router",
      detail: "Hermes's default model now goes straight to FreeLLMAPI, so turns skip the router and its local models.",
      action: { id: "router.make_default", label: "Put the router back" } });
  }
  const logging = hl.logging_providers || [];
  if (logging.length) {
    items.push({ key: "privacy", level: "info", title: "Providers that log prompts are on",
      detail: logging.map(function (p) { return FlNameOf(p, props.providers); }).join(", ") + " log or may share your prompts. Polytropos keeps them off unless you choose them.",
      action: { id: "freellmapi.privacy_default", label: "Turn them off" } });
  }
  if (hl.update) {
    items.push({ key: "update", level: "info", title: "FreeLLMAPI " + hl.update.pinned + " is available",
      detail: hl.update.tag + " runs now. A failed update rolls back by itself.", action: { id: "update.freellmapi", label: "Update FreeLLMAPI" } });
  }
  if (!items.length) return null;
  return h("ul", { className: "poly-fl-items" }, items.map(function (i) {
    return h("li", { key: i.key, className: "poly-fl-item" },
      h(StatusDot, { state: FlDot[i.level] }),
      h("div", { className: "poly-fl-item-body" },
        h("p", { className: "poly-fl-item-title" }, h("span", { className: "poly-sr" }, FlWord[i.level] + ": "), i.title),
        h("p", { className: "poly-muted poly-fl-item-detail" }, i.detail),
        i.action ? h(FlAction, { id: i.action.id, label: i.action.label, variant: "outline", actions: props.actions }) : null));
  }));
}

/** The keys that fail now: enabled, and invalid, in error or never checked. */
function FlFailing(providers) {
  const out = [];
  ((providers && providers.available && providers.providers) || []).forEach(function (x) {
    (x.keys || []).forEach(function (k) {
      if (k.enabled !== false && x.enabled !== false && ["healthy", "rate_limited"].indexOf(k.status) < 0) out.push(k);
    });
  });
  return out;
}

/** Tests the failing keys, as each key's Test button does, then says the verdicts in one toast. */
function FlTestKeys(props) {
  const [busy, setBusy] = useState(false);
  function run() {
    setBusy(true);
    Promise.all(props.keys.map(function (k) {
      return FlSend("POST", "/freellmapi/keys/" + encodeURIComponent(k.id) + "/test")
        .then(function (res) { return (res && res.status) || "error"; }, function () { return null; });
    })).then(function (verdicts) {
      const counts = {}, words = [];
      verdicts.forEach(function (v) { counts[v] = (counts[v] || 0) + 1; });
      Object.keys(counts).forEach(function (v) {
        words.push(FlNum(counts[v]) + " " + (v === "null" ? "could not be tested" : FlKeyWord[v] || v));
      });
      setBusy(false);
      notify("Tested " + plural(verdicts.length, "key") + ": " + words.join(", "), counts.healthy ? "success" : "error");
      FlReload();
    });
  }
  return h("div", { className: "poly-action" }, h(Button, { variant: "primary", onClick: run, disabled: busy, "aria-busy": busy },
    busy ? "Testing…" : "Test the keys"));
}

function FlHealth(props) {
  const hl = props.health, fix = hl.fix, links = FlLinks(hl);
  const failing = hl.state === "providers_failing" ? FlFailing(props.providers) : [];
  // without the key list (no dashboard session) the button opens the providers, where the sign-in is
  const keys = hl.state === "no_providers" ? "Add a provider key" : hl.state === "providers_failing" && !failing.length ? "Show the providers" : null;
  return h(Card, { title: "Health", className: "poly-fl-health poly-fl-level-" + hl.level, label: "FreeLLMAPI health",
    extra: h("span", { className: "poly-inline" },
      props.version ? h(Badge, { tone: "plain" }, "FreeLLMAPI " + props.version) : null,
      h(Badge, { tone: FlTone[hl.level] }, FlWord[hl.level])) },
    h("div", { className: "poly-fl-state", role: "status" },
      h(StatusDot, { state: FlDot[hl.level] }),
      h("div", { className: "poly-fl-state-text" },
        h("p", { className: "poly-fl-state-title" }, hl.title),
        hl.detail ? h("p", { className: "poly-muted poly-fl-state-detail" }, hl.detail) : null)),
    fix && fix.action ? h(FlAction, { id: fix.action, label: fix.label, actions: props.actions }) : null,
    fix && fix.command ? h(CopyCommand, { command: fix.command }) : null,
    failing.length ? h(FlTestKeys, { keys: failing }) : null,
    keys ? h("div", { className: "poly-action" }, h(Button, { variant: "primary", onClick: props.onKeys }, keys)) : null,
    h(FlHealthItems, { health: hl, actions: props.actions, providers: props.providers }),
    links ? (links.away ? h(FlAway) : h("p", { className: "poly-fl-links" },
      h(FlOut, { href: links.dashboard, label: "Open FreeLLMAPI's dashboard (opens in a new tab)" }, "Open FreeLLMAPI's dashboard"))) : null);
}

/** One step of the getting-started list: a number, or a check when done. A done step folds to its title, unless it
    stays worth reading (the no-key step 1). */
function FlStep(props) {
  const folded = props.done && !props.keepOpen;
  return h("li", { className: "poly-fl-step" + (props.done ? " poly-fl-step-done" : "") },
    h("span", { className: "poly-fl-step-mark", "aria-hidden": "true" }, props.done ? "✓" : String(props.index)),
    h("div", { className: "poly-fl-step-text" },
      h("p", { className: "poly-fl-step-title" }, h("span", { className: "poly-sr" }, props.done ? "Done: " : "To do: "), props.title),
      folded ? null : h("p", { className: "poly-muted poly-fl-step-desc" }, props.description)),
    folded || !props.action ? null : h("div", { className: "poly-fl-step-action" }, props.action));
}

const FlStepsKey = "polytropos.fl-steps";  // "done" once set up or dismissed, per profile, as FreeLLMAPI's own flag

/** FreeLLMAPI's three steps to a first request (key, test, connect), with Polytropos's own Connect. As FreeLLMAPI's
    own checklist: it waits for real answers, so a set-up install never flashes it, and it is gone for good once
    there are keys and FreeLLMAPI has served a request (in 30 days, by its own count, else this month's), or once
    dismissed. While the request count is unknown it shows nothing. */
function FlSteps(props) {
  const [hidden, setHidden] = useState(function () { return FlKept("localStorage", FlStepsKey) === "done"; });
  const s = usePoll(hidden ? null : "/freellmapi/setup", 60000);
  const p = props.providers.data, u = props.usage.data, hl = props.health;
  const answered = !!(p || props.providers.error) && !!(u || props.usage.error) && !!(s.data || s.error);
  const requests = s.data && s.data.available ? s.data.requests : u && u.available ? u.requests : null;
  const keys = [];
  ((p && p.available && p.providers) || []).forEach(function (x) { (x.keys || []).forEach(function (k) { keys.push(k); }); });
  const hasKeys = p && p.available ? p.providers.some(function (x) { return x.configured; })
    : hl.ready_upstreams > 0 || hl.ready_reason === "all_upstreams_rate_limited" || hl.ready_reason === "all_upstreams_unhealthy";
  const complete = answered && hasKeys && requests > 0;
  useEffect(function () { if (complete) { FlKept("localStorage", FlStepsKey, "done"); setHidden(true); } }, [complete]);
  if (hidden || complete || !answered || typeof requests !== "number") return null;
  const onlyNoKey = keys.length > 0 && keys.every(function (k) { return k.keyless === true; });
  const hasRequest = requests > 0, connected = hl.unified_key === true;
  const done = [hasKeys, hasRequest, connected].filter(Boolean).length;
  const links = FlLinks(hl), playground = links && !links.away ? links.dashboard + "/playground" : null;
  const connectAbove = hl.fix && hl.fix.action === "freellmapi.connect";
  function dismiss() { FlKept("localStorage", FlStepsKey, "done"); setHidden(true); }
  return h(Card, { title: "Getting started", className: "poly-fl-steps", label: "Getting started",
    extra: h("span", { className: "poly-inline" },
      h("span", { className: "poly-muted poly-fl-progress" }, FlNum(done) + " of " + FlNum(3)),
      h("button", { type: "button", className: "poly-fl-close", "aria-label": "Dismiss", title: "Dismiss", onClick: dismiss },
        h("span", { "aria-hidden": "true" }, "×"))) },
    h("p", { className: "poly-muted poly-fl-sub" }, "Three steps to route your first request."),
    h("ol", { className: "poly-fl-step-list" },
      h(FlStep, { index: 1, done: hasKeys, keepOpen: onlyNoKey,
        title: onlyNoKey ? "No-key providers are on" : "Add a provider key",
        description: onlyNoKey ? "Free models are ready, no sign-up needed. Add your own keys for more and faster models."
          : "Connect at least one provider account. Free keys work.",
        action: h(Button, { onClick: props.onKeys }, "Add keys") }),
      h(FlStep, { index: 2, done: hasRequest, title: "Send a test request",
        description: playground ? "Pick any model in the Playground and say hello, or ask Hermes something in a chat."
          : "Ask Hermes something in a chat: the router sends cloud turns through FreeLLMAPI.",
        action: playground ? h(FlOut, { href: playground, label: "Open Playground in FreeLLMAPI's dashboard (opens in a new tab)" }, "Open Playground") : null }),
      h(FlStep, { index: 3, done: connected, title: "Connect your app",
        description: connectAbove ? "Use your unified API key in this Hermes profile: Connect under Health, above, fetches and saves it. No copy and paste."
          : "Use your unified API key in this Hermes profile. Connect fetches and saves it, no copy and paste.",
        action: connectAbove ? null : h(FlAction, { id: "freellmapi.connect", label: "Connect", variant: "outline", actions: props.actions }) })));
}

const FlModes = { managed: "The service Polytropos runs", desktop: "FreeLLMAPI's desktop app", external: "One Polytropos found running" };
const FlApps = { store: "The Microsoft Store app", exe: "FreeLLMAPI.exe" };

/** The last log lines, newest at the bottom, scrolled there. */
function FlLog(props) {
  const pre = useRef(null), lines = props.lines;
  useEffect(function () { if (pre.current) pre.current.scrollTop = pre.current.scrollHeight || 0; }, [lines.length, lines[lines.length - 1]]);
  return h("pre", { ref: pre, className: "poly-fl-log", tabIndex: 0, "aria-label": "FreeLLMAPI's last " + plural(lines.length, "log line") }, lines.join("\n"));
}

/** How FreeLLMAPI runs, its last log lines, and Start or Restart. `standalone` (outside the view: the Overview and
    Hermes's Logs page) adds the state and a link to the view; `fixShown: false` says that no Health card or attention
    list on the page offers the state's fix, so this card does. */
function FlService(props) {
  const s = usePoll("/freellmapi/service", 30000), logs = usePoll("/freellmapi/logs", 30000);
  const hl = props.health, d = s.data, title = props.standalone ? "FreeLLMAPI service" : "Service";
  if (!d) {
    return h(Card, { title: title }, s.error ? h(ErrorState, { error: s.error, title: "Could not read the service", onRetry: s.reload })
      : h(Skeleton, { lines: 3, label: "Reading the service" }));
  }
  const m = d.managed, w = d.windows, down = ["not_running", "not_installed", "port_moved"].indexOf(hl.state) >= 0;
  // Polytropos starts the service it runs and the desktop app; one it only found runs the way it was installed
  const want = hl.state === "not_running" && (d.kind === "managed" || d.kind === "desktop") ? "freellmapi.start"
    : !down && d.kind === "managed" ? "freellmapi.restart" : null;
  const shown = props.fixShown === false ? null : hl.fix && hl.fix.action;  // one button per action on the page
  const login = w && w.login_start;
  const release = m ? (m.tag || "unknown") + (m.pinned ? ", pinned " + m.pinned : "") + (m.update ? ". Update it under Health." : "")
    : props.version || "unknown";
  const rows = [
    // no mode recorded: a FreeLLMAPI that answers (api_version) or moved is still one, just not set up by Polytropos
    ["Runs as", FlModes[d.kind] || (hl.state === "port_moved" || !down && hl.api_version ? "One Polytropos did not set up" : "No FreeLLMAPI on this machine")],
    ["Release", release],
    ["Address", hl.url || null],
    w ? ["Windows app", FlApps[w.app] || "Not installed"] : null,
    login ? ["Starts at sign-in", login.enabled === true ? "Yes" : login.enabled === false ? "No" : "unknown"] : null,
    d.desktop ? ["LAN access", d.desktop.lan_access ? "On: other devices can reach its API" : "Off"] : null,
    m && m.account ? ["Dashboard account", m.account.email + ", password in " + m.account.password_file] : null,
  ].filter(Boolean);
  const l = logs.data;
  return h(Card, { title: title, className: "poly-fl-service", label: "FreeLLMAPI service",
    extra: props.standalone ? h(ViewLink, { view: "freellmapi" }, "Open FreeLLMAPI in Polytropos ", h(Icon, { name: "arrow" })) : null },
    props.standalone ? h("div", { className: "poly-fl-state", role: "status" }, h(StatusDot, { state: FlDot[hl.level] }),
      h("div", { className: "poly-fl-state-text" }, h("p", { className: "poly-fl-state-title" }, hl.title))) : null,
    h(KeyValue, { items: rows }),
    want && want !== shown ? h(FlAction, { id: want, label: want === "freellmapi.start" ? "Start FreeLLMAPI" : "Restart FreeLLMAPI",
      variant: "outline", actions: props.actions }) : null,
    w && !w.app && w.store_url ? h("p", { className: "poly-fl-links" }, h(FlOut, { href: w.store_url, label: "FreeLLMAPI in the Microsoft Store (opens in a new tab)" }, "FreeLLMAPI in the Microsoft Store")) : null,
    w && w.smart_app_control && w.app !== "store" ? h("p", { className: "poly-muted poly-fl-note" }, w.smart_app_control) : null,
    h(Section, { title: "Last log lines" },
      !l ? (logs.error ? h(ErrorState, { error: logs.error, title: "Could not read the log", onRetry: logs.reload }) : h(Skeleton, { lines: 2, label: "Reading the log" }))
        : l.available && (l.lines || []).length ? h(FlLog, { lines: l.lines })
        : h("p", { className: "poly-muted poly-fl-note" }, l.available ? "The log is empty." : l.reason || "There is no log to show."),
      l && l.where ? h(CopyCommand, { note: "shows more of the log in a terminal",  // a journal command, or the log file on macOS
        command: /^journalctl /.test(l.where) ? l.where : "tail -n 200 '" + l.where.replace(/'/g, "'\\''") + "'" }) : null,
      m && m.account && m.account.reset_code ? h("p", { className: "poly-muted poly-fl-note" },
        "A password reset code for FreeLLMAPI's dashboard shows in this log, as \"Password-reset code\".") : null));
}

function FlView(props) {
  const st = usePoll("/status", 15000);  // the page's own poll, shared: no extra request
  const actions = FlUseActions();
  const providers = usePoll("/freellmapi/providers", 30000);
  const usage = usePoll("/freellmapi/usage", 60000);
  const [open, setOpen] = useState(null);  // the provider whose key helper is open
  const [expanded, setExpanded] = useState(false);  // the chips of the providers without a key
  const status = st.data || props.status, fl = status && status.freellmapi;
  if (!status) {
    return st.error ? h(ErrorState, { error: st.error, title: "Could not read FreeLLMAPI's health", onRetry: st.reload })
      : h(Card, { title: "Health" }, h(Skeleton, { lines: 3, label: "Checking FreeLLMAPI" }));
  }
  if (!fl) return h(Card, { title: "Health" }, h(EmptyState, null, "This server sends no FreeLLMAPI card. Restart hermes dashboard after an update."));
  const health = FlHealthOf(fl);
  function showKeys() {
    setExpanded(true);
    const box = document.getElementById && document.getElementById("poly-fl-providers");
    if (box && box.scrollIntoView) { box.scrollIntoView({ block: "start" }); if (box.focus) box.focus(); }
  }
  return h("div", { className: "poly-stack poly-fl" },
    h(FlHealth, { health: health, version: fl.version, actions: actions, providers: providers.data, onKeys: showKeys }),
    h(FlSteps, { health: health, providers: providers, usage: usage, actions: actions, onKeys: showKeys }),
    h(FlProviders, { providers: providers, health: health, open: open, onOpen: setOpen, expanded: expanded, onExpand: setExpanded }),
    h("div", { className: "poly-grid poly-grid-2" },
      h(FlQuota),
      h(FlUsage, { usage: usage })),
    h(FlService, { health: health, version: fl.version, actions: actions }));
}

POLY.views.push({ id: "freellmapi", label: "FreeLLMAPI", order: 40, Component: FlView });
POLY.help.push(
  { view: "freellmapi", term: "Unified key", text: "FreeLLMAPI's own API key, FREELLMAPI_API_KEY in this profile. The router sends cloud turns to FreeLLMAPI with it. Connect fetches it from FreeLLMAPI and saves it here." },
  { view: "freellmapi", term: "Client key", text: "A key FreeLLMAPI makes for one app (sk-cp-...). Turns work with it, but quota and usage need the unified key." },
  { view: "freellmapi", term: "Provider key", text: "Your key at a provider such as Groq or Google AI Studio. It goes to FreeLLMAPI only, and this page never shows it again." },
  { view: "freellmapi", term: "No-key provider", text: "A provider FreeLLMAPI can use without your key, at an anonymous free tier limited per IP address." },
  { view: "freellmapi", term: "Logs, trains, human review", text: "What a provider says it may do with your prompts: keep them, train models on them, or let people read them." },
  { view: "freellmapi", term: "Pool", text: "A provider's free allowance as FreeLLMAPI counts it, in requests, tokens, credits or Neurons, with the window in which it refills." },
  { view: "freellmapi", term: "Dashboard session", text: "Polytropos's sign-in to FreeLLMAPI's dashboard, which the key helper and Connect need. FreeLLMAPI's desktop app hands one out; otherwise sign in once on this page." });
