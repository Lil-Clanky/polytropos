// --- the UI kit, part 2: Polytropos's own pieces. Their motion is all CSS (99-motion.css turns it off for reduced
// motion); JS at most sets a class or a custom property.

const ICONS = {
  activity: "M22 12h-4l-3 9L9 3l-3 9H2",
  cloud: "M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z",
  cpu: "M9 2v2M15 2v2M9 20v2M15 20v2M2 9h2M2 15h2M20 9h2M20 15h2M6 4h12a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM9 9h6v6H9z",
  shield: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z",
  brain: "M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Zm0 0a3 3 0 1 1 5.997.125 4 4 0 0 1 2.526 5.77 4 4 0 0 1-.556 6.588A4 4 0 1 1 12 18Z",
  stethoscope: "M11 2v2M5 2v2M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1M8 15a6 6 0 0 0 12 0v-3M20 10a2 2 0 1 0 0 0",
  arrow: "M5 12h14M13 6l6 6-6 6",
  external: "M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6",
  key: "M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z",
  spark: "M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z",
};

/** A line icon from ICONS, hidden from screen readers: the text next to it says what it means. */
function Icon(props) {
  return h("svg", { className: "poly-icon " + (props.className || ""), viewBox: "0 0 24 24", "aria-hidden": "true" },
    h("path", { d: ICONS[props.name] || ICONS.activity }));
}

/** A status mark. ok is a circle that breathes, warn a triangle, bad a diamond and off a ring, so the state never
    rests on colour alone. With `label` it is an image of that name; without, the text beside it must say the state. */
function StatusDot(props) {
  return h("span", { className: "poly-dot poly-dot-" + (props.state || "off"), role: props.label ? "img" : undefined,
    "aria-label": props.label, "aria-hidden": props.label ? undefined : "true" });
}
const Dot = StatusDot;  // the older name

/** Local or cloud, as a badge. */
function Where(props) {
  return props.local ? h(Badge, { tone: "local" }, "local") : h(Badge, { tone: "cloud" }, "cloud");
}

/** Plain muted text for an empty list (the older form; EmptyState also names the fix). */
function Empty(props) { return h("p", { className: "poly-empty" }, props.children); }

/** An error line (the older form; ErrorState also offers to try again). */
function Problem(props) { return props.text ? h("p", { className: "poly-problem", role: "alert" }, props.text) : null; }

/** Nothing to show: says what is true (`children`) and the one thing that changes it (`action`: a CopyCommand, a
    Button or a ViewLink). */
function EmptyState(props) {
  return h("div", { className: "poly-empty-state" + (props.className ? " " + props.className : "") },
    h("p", { className: "poly-empty" }, props.children),
    props.action ? h("div", { className: "poly-empty-action" }, props.action) : null);
}

/** A load that failed: `title`, the server's reason (`error`) and Try again (`onRetry`). Nothing without an error. */
function ErrorState(props) {
  if (!props.error) return null;
  return h("div", { className: "poly-problem poly-error-state", role: "alert" },
    h("p", null, h("strong", null, props.title || "Could not load this"), ": " + props.error),
    props.onRetry ? h(Button, { onClick: function () { props.onRetry(); } }, "Try again") : null);
}

// @property came with CSS.registerProperty; without it the counter in CSS would show zeros, so the number is text.
const COUNTS = !!(window.CSS && typeof window.CSS.registerProperty === "function");

/** A whole number that counts up from zero in CSS: an animated --poly-n drawn by counters, thousands grouped. Screen
    readers and copying get the number as text. */
function Count(props) {
  const n = props.value;
  if (!COUNTS || n !== Math.round(n) || n < 0 || n >= 1e9) return h("span", { className: "poly-count-text" }, num(n));
  return h("span", { className: "poly-count" },
    h("span", { className: "poly-count-run poly-count-" + (n >= 1e6 ? 3 : n >= 1e3 ? 2 : 1), style: { "--poly-to": n, "--poly-sep": JSON.stringify(groupSep()) }, "aria-hidden": "true" }),
    h("span", { className: "poly-sr" }, num(n)));
}

/** A number and what it counts. `value`: a number counts up, anything else shows as it is. `unit` follows the value;
    `trend` (numbers, oldest first) adds a Sparkline named by `trendLabel`. Put the period in the label or the card. */
function Stat(props) {
  const v = props.value;
  return h("div", { className: "poly-stat" },
    h("div", { className: "poly-stat-value" },
      typeof v === "number" ? h(Count, { value: v }) : v,
      props.unit ? h("span", { className: "poly-stat-unit" }, props.unit) : null,
      props.trend ? h(Sparkline, { values: props.trend, label: props.trendLabel }) : null),
    h("div", { className: "poly-stat-label" }, props.label));
}

/** A bar that grows from zero to `value` percent. tone: ok, warn or bad (or a poly-bar-* class); `label` names it for
    screen readers when no text beside it says the value. */
function Bar(props) {
  const v = Math.max(0, Math.min(100, Number(props.value) || 0));
  return h("span", { className: "poly-bar" + (props.tone ? " poly-bar-" + props.tone : "") + (props.className ? " " + props.className : ""),
    title: props.title, role: props.label ? "img" : undefined, "aria-label": props.label },
    h("span", { className: "poly-bar-fill", style: { width: v + "%" } }));
}

/** A small line of `values` (oldest first), drawn in, as an image whose name gives the first, last and highest. */
function Sparkline(props) {
  const values = (props.values || []).map(Number).filter(function (v) { return isFinite(v); });
  if (values.length < 2) return null;
  const top = Math.max.apply(null, values), scale = top || 1, w = 64, ht = 18;
  const points = values.map(function (v, i) {
    return ((i * w) / (values.length - 1)).toFixed(1) + "," + (ht - 1 - (v / scale) * (ht - 2)).toFixed(1);
  }).join(" ");
  const label = (props.label || "Trend") + ": " + num(values[0]) + " first, " + num(values[values.length - 1]) + " last, " + num(top) + " at most";
  return h("svg", { className: "poly-spark", viewBox: "0 0 " + w + " " + ht, role: "img", "aria-label": label },
    h("polyline", { points: points, pathLength: 1 }));
}

/** A command to paste into a terminal, as code with a Copy button. Without a clipboard (a page on plain http) it
    selects the command, for Ctrl+C or Cmd+C. `note` follows in plain words. */
function CopyCommand(props) {
  const [copied, setCopied] = useState(null);  // null, "yes" or "selected"
  const code = useRef(null), timer = useRef(null);
  useEffect(function () { return function () { clearTimeout(timer.current); }; }, []);
  function show(state) {
    setCopied(state);
    clearTimeout(timer.current);
    timer.current = setTimeout(function () { setCopied(null); }, 2500);
  }
  function select() {
    const selection = window.getSelection && window.getSelection();
    if (selection && code.current) {
      const range = document.createRange();
      range.selectNodeContents(code.current);
      selection.removeAllRanges();
      selection.addRange(range);
    }
    show("selected");
  }
  function copy() {
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(props.command).then(function () { show("yes"); }, select);
    else select();
  }
  return h("div", { className: "poly-cmd" },
    h("code", { ref: code, className: "poly-cmd-text" }, props.command),
    h(Button, { onClick: copy, "aria-label": "Copy the command " + props.command }, copied === "yes" ? "Copied" : copied === "selected" ? "Selected" : "Copy"),
    props.note ? h("span", { className: "poly-muted poly-cmd-note" }, props.note) : null,
    h("span", { className: "poly-sr", "aria-live": "polite" },
      copied === "yes" ? "Copied." : copied === "selected" ? "Selected. Copy it with Ctrl+C or Cmd+C." : ""));
}

/** Restart the gateway through Hermes's own API, after Hermes's own question, followed the way Hermes's pages follow
    it; then `onDone`. Without that API (an older Hermes), `command` (hermes gateway restart) to run where the gateway
    runs. `variant`: the Button's. */
function RestartGateway(props) {
  const hermes = SDK.api;  // Hermes's API client: its restart is the profile's own gateway
  const [run, setRun] = useState({ phase: "idle", asking: false, error: null });
  const timer = useRef(null), alive = useRef(true), polls = useRef(0);
  useEffect(function () { alive.current = true; return function () { alive.current = false; clearTimeout(timer.current); }; }, []);
  if (!hermes || typeof hermes.restartGateway !== "function") {
    return h(CopyCommand, { command: props.command || "hermes gateway restart", note: "Run it where the gateway runs. It interrupts the chats that are running." });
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
      finish(code == null || code === 0 ? null : "The restart ended with exit code " + code + ((s.lines || []).length ? ": " + s.lines[s.lines.length - 1] : "."));
    }, function () { if (alive.current) timer.current = setTimeout(follow, 1500); });
  }
  function start() {
    polls.current = 0;
    setRun({ phase: "busy", asking: false, error: null });
    Promise.resolve().then(function () { return hermes.restartGateway(); }).then(follow, function (e) { finish(problem(e)); });
  }
  const busy = run.phase === "busy";
  return h("div", { className: "poly-action" },
    h(Button, { variant: props.variant, disabled: busy, "aria-busy": busy,
      onClick: function () { if (!busy) setRun(function (r) { return Object.assign({}, r, { asking: true }); }); } },
      busy ? h("span", { className: "poly-spinner", "aria-hidden": "true" }) : null, busy ? "Restarting gateway…" : "Restart gateway"),
    run.phase === "done" ? h("span", { className: "poly-action-done", role: "status" }, "Restarted") : null,
    run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null,
    h(ConfirmDialog, { open: run.asking, title: "Restart gateway?", destructive: true, confirmLabel: "Restart gateway", cancelLabel: "Cancel",
      description: "This restarts the Hermes gateway process. Connected channels and active sessions will reconnect afterward. Chats that are running stop.",
      onConfirm: start, onCancel: function () { setRun(function (r) { return Object.assign({}, r, { asking: false }); }); } }));
}

/** An on/off control: role switch, toggled by a click, Enter or Space, named by `label` or by a label element. */
function Switch(props) {
  return h("button", { id: props.id, type: "button", role: "switch", "aria-checked": !!props.on, "aria-label": props.label,
    "aria-describedby": props["aria-describedby"], disabled: props.disabled,
    className: "poly-switch" + (props.on ? " poly-switch-on" : ""), onClick: function () { props.onChange(!props.on); } },
    h("span", { className: "poly-switch-knob" }));
}

/** Shimmering grey lines while something loads; screen readers hear `label` (Loading). */
function Skeleton(props) {
  const lines = props.lines || 3, out = [];
  for (let i = 0; i < lines; i++) out.push(h("span", { key: i, className: "poly-skeleton-line", style: { width: i === lines - 1 && lines > 1 ? "60%" : "100%" } }));
  return h("div", { className: "poly-skeleton", role: "status", "aria-label": props.label || "Loading" }, out);
}

/** Runs a server action, POST /actions/<id>: busy while it runs, then a check or the error, and the job's live log
    folded under it. `action` is an entry of GET /actions ({ id, label, confirm, available, why }); `confirm` asks
    first. It runs only an entry whose `available` is true: without an entry, or with another value, the button stays
    off and says why (the entry's `why`, else the `why` prop). `args` goes along; `onDone(result, error)` follows. */
function ActionButton(props) {
  const a = props.action || {};
  const label = props.label || a.label || a.id;
  const [run, setRun] = useState({ phase: "idle", lines: [], error: null, asking: false });
  const timer = useRef(null), alive = useRef(true);
  useEffect(function () { alive.current = true; return function () { alive.current = false; clearTimeout(timer.current); }; }, []);
  function end(error, lines, result) {
    if (!alive.current) return;
    setRun({ phase: error ? "failed" : "done", lines: lines || [], error: error, asking: false });
    notify(error ? label + " failed" : label + ": done", error ? "error" : "success");
    if (props.onDone) props.onDone(result, error);
  }
  function watch(job) {
    api("/jobs/" + encodeURIComponent(job)).then(function (j) {
      if (!alive.current) return;
      if (j.state === "running") {
        setRun(function (r) { return Object.assign({}, r, { lines: j.lines || [] }); });
        timer.current = setTimeout(function () { watch(job); }, 1000);
        return;
      }
      end(j.state === "done" ? null : j.error || "The action failed.", j.lines, j.result);
    }, function (e) { end(problem(e), null, null); });
  }
  function start() {
    setRun({ phase: "busy", lines: [], error: null, asking: false });
    post("/actions/" + encodeURIComponent(a.id), { args: props.args || {} }).then(function (res) {
      if (res && res.job) watch(res.job);
      else end(null, null, res && res.result);
    }, function (e) { end(problem(e), null, null); });
  }
  function cancel() { setRun(function (r) { return Object.assign({}, r, { asking: false }); }); }
  const busy = run.phase === "busy", off = a.available !== true;
  const why = off ? a.why || props.why || "It cannot run now." : null;
  return h("div", { className: "poly-action" },
    h(Button, { variant: props.variant || "primary", disabled: busy || off, "aria-busy": busy,
      onClick: function () {
        if (busy || off) return;  // the button is off too; this holds whatever a button component does with disabled
        if (a.confirm) setRun(function (r) { return Object.assign({}, r, { asking: true }); }); else start();
      } },
      busy ? h("span", { className: "poly-spinner", "aria-hidden": "true" }) : null,
      run.phase === "done" ? h("span", { className: "poly-check", "aria-hidden": "true" }, "✓") : null,
      busy ? label + "…" : label),
    why ? h("span", { className: "poly-muted poly-action-why" }, why) : null,
    run.phase === "done" ? h("span", { className: "poly-action-done", role: "status" }, "Done") : null,
    run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null,
    run.lines.length ? h("details", { className: "poly-job-log", open: run.phase === "failed" },
      h("summary", null, "Log, " + plural(run.lines.length, "line")), h("pre", null, run.lines.join("\n"))) : null,
    h(ConfirmDialog, { open: run.asking, title: label + "?", description: a.confirm || "", confirmLabel: label, cancelLabel: "Cancel",
      onConfirm: off ? cancel : start, onCancel: cancel }));  // the entry can go off while the dialog is open
}

/** A titled part of a card or the page, without a frame of its own. */
function Section(props) {
  return h("section", { className: "poly-section" + (props.className ? " " + props.className : ""), "aria-label": props.title },
    props.title || props.extra ? h("div", { className: "poly-section-head" },
      props.title ? h("h4", { className: "poly-section-title" }, props.title) : null, props.extra || null) : null,
    props.children);
}

/** Names and their values, as a description list. items: [name, value] pairs; an empty value is left out. */
function KeyValue(props) {
  return h("dl", { className: "poly-kv" }, props.items.filter(function (i) { return i[1] != null && i[1] !== ""; }).map(function (i) {
    return h("div", { key: i[0], className: "poly-kv-row" }, h("dt", null, i[0]), h("dd", null, i[1]));
  }));
}

/** A table that scrolls sideways on a narrow screen. `columns`: the header texts; `children`: the rows; `caption`
    names it for screen readers. */
function Table(props) {
  return h("div", { className: "poly-table-wrap" },
    h("table", { className: "poly-table" + (props.className ? " " + props.className : "") },
      props.caption ? h("caption", { className: "poly-sr" }, props.caption) : null,
      h("thead", null, h("tr", null, props.columns.map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
      h("tbody", null, props.children)));
}
