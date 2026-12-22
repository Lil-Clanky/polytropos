// --- the Doctor view: every check of the last run, grouped by part, each fix as a button or a command to copy [50],
// a part checked again on its own, and the run's output with its exit code, open when the run failed [10].
// GET /parts/doctor is GET /doctor with the last run as a report (docs/dev/parts.md).

const PartsDoctorRank = { fail: 0, warn: 1, info: 2, ok: 3 };
// status -> [badge tone, dot, word, counted noun]
const PartsDoctorLook = { fail: ["bad", "bad", "Problem", "problem"], warn: ["warn", "warn", "Warning", "warning"],
  info: ["plain", "off", "Note", "note"], ok: ["ok", "ok", "OK", null] };

function PartsDoctorLookOf(status) { return PartsDoctorLook[status] || ["plain", "off", String(status || "unknown")]; }
/** A badge's words for `n` checks of status `k`: "2 problems", "9 OK". The Overview's doctor card says the same. */
function PartsDoctorCount(k, n) { const look = PartsDoctorLookOf(k); return look[3] ? plural(n, look[3]) : num(n) + " OK"; }
function PartsDoctorRankOf(status) { return status in PartsDoctorRank ? PartsDoctorRank[status] : 4; }

/** Run the whole doctor: the server's doctor.run, followed through GET /parts/doctor, whose output shows below. */
function PartsDoctorRun(props) {
  const entry = props.byId["doctor.run"];
  const [state, setState] = useState({ busy: false, error: null });
  if (entry && entry.confirm) return h(ActionButton, { action: entry, onDone: props.onStarted });  // it asks first
  const why = !entry ? noEntry(props.actions) : entry.available === true ? null : entry.why || "It cannot run now.";
  const busy = state.busy || props.running;
  function run() {
    if (busy || why) return;
    setState({ busy: true, error: null });
    post("/actions/doctor.run", { args: {} }).then(function () {
      setState({ busy: false, error: null });
      props.onStarted();
    }, function (e) { setState({ busy: false, error: problem(e) }); });
  }
  return h("div", { className: "poly-action" },
    h(Button, { variant: "primary", disabled: busy || !!why, "aria-busy": busy, onClick: run },
      busy ? h("span", { className: "poly-spinner", "aria-hidden": "true" }) : h(Icon, { name: "stethoscope" }), busy ? "Running the doctor…" : "Run the doctor"),
    why ? h("span", { className: "poly-muted poly-action-why" }, why) : null,
    state.error ? h("p", { className: "poly-action-error", role: "alert" }, state.error) : null);
}

/** [10] What the last run printed, and its exit code: folded while it went well, open when it stopped early. */
function PartsDoctorOutput(props) {
  const d = props.doc, lines = d.lines || [];
  if (!lines.length && d.exit_code == null && !d.error) return null;
  return h("div", { className: "poly-parts-output" },
    d.error ? h("p", { className: "poly-problem", role: "alert" }, d.error) : null,
    h("details", { className: "poly-job-log", open: !!d.error || d.running },
      h("summary", null, (d.running ? "Output so far" : "Output of the last run") + (d.exit_code != null ? ", exit code " + d.exit_code : "") + ", " + plural(lines.length, "line")),
      lines.length ? h("pre", null, lines.join("\n")) : h("p", { className: "poly-muted" }, "It printed nothing.")));
}

function PartsDoctorPart(props) {
  const rows = props.results.slice().sort(function (a, b) { return PartsDoctorRankOf(a.status) - PartsDoctorRankOf(b.status); });
  const worst = PartsDoctorLookOf(rows[0].status), seen = {};
  return h(Card, { className: "poly-parts-doctor-part",
    title: h("span", { className: "poly-parts-name" }, h(StatusDot, { state: worst[1] }), props.name),
    extra: h("span", { className: "poly-muted" }, plural(rows.length, "result")) },
    h("ul", { className: "poly-parts-checks" }, rows.map(function (x) {
      const look = PartsDoctorLookOf(x.status), n = seen[x.id] = (seen[x.id] || 0) + 1;  // a check may report twice under one id
      return h("li", { key: x.id + "#" + n, className: "poly-parts-check-row poly-parts-status-" + x.status },
        h("span", null, h(Badge, { tone: look[0] }, look[2])),
        h("div", { className: "poly-parts-check-body" },
          h("strong", null, x.label), x.detail ? h("p", { className: "poly-muted" }, x.detail) : null,
          h(Fix, { fix: x.fix, byId: props.byId, actions: props.actions, onDone: props.onDone })));
    })),
    props.again || props.rechecked ? h("div", { className: "poly-parts-again" },
      props.again ? h(PartsAction, { id: "doctor.part", label: "Check " + props.name + " again", args: { part: props.part },
        byId: props.byId, actions: props.actions, onDone: props.onDone }) : null,
      props.rechecked ? h("span", { className: "poly-muted" }, "Checked again " + ago(props.rechecked)) : null) : null);
}

function PartsDoctorView() {
  const [fast, setFast] = useState(false);
  const doc = usePoll("/parts/doctor", fast ? 2000 : 30000);
  const list = usePoll("/parts", 60000);
  const actions = usePoll("/actions", 60000);
  const d = doc.data, running = !!(d && d.running), was = useRef(false);
  useEffect(function () {  // also on a new job: a run that ended before a poll saw it running still slows the polls
    if (was.current && !running) notify(d && d.error ? "The doctor stopped early" : "Doctor finished", d && d.error ? "error" : "success");
    was.current = running;
    setFast(running);
  }, [running, d && d.job]);
  const byId = PartsById(actions);
  function reload() { doc.reload(); actions.reload(); list.reload(); }
  if (!d) {
    if (doc.missing) return h(Card, { title: "Doctor" }, h(EmptyState, null, PartsOldServer));
    if (doc.error) return h(ErrorState, { error: doc.error, title: "Could not read the doctor's last run", onRetry: doc.reload });
    return h(Card, { title: "Doctor" }, h(Skeleton, { lines: 5, label: "Loading the doctor's last run" }));
  }
  const r = d.report, names = {}, order = [];
  ((list.data && list.data.parts) || []).forEach(function (p) { names[p.id] = p.name; order.push(p.id); });
  const groups = {};
  ((r && r.results) || []).forEach(function (x) { (groups[x.part] = groups[x.part] || []).push(x); });
  function place(id) { const i = order.indexOf(id); return i < 0 ? order.length : i; }
  const shown = Object.keys(groups).sort(function (a, b) { return place(a) - place(b) || a.localeCompare(b); });
  const counts = (r && r.counts) || {}, rerun = (r && r.rerun) || [], again = (r && r.rechecked) || {};
  return h("div", { className: "poly-stack poly-parts-doctor" },
    h(Card, { title: "Doctor" },
      h("p", { className: "poly-muted" }, "Every check of the last run, grouped by part, with its fix: a button where Polytropos runs it here, else a command to copy. The doctor checks the parts, the router settings and this machine. It starts no services."),
      h("div", { className: "poly-inline" },  // no live region: the relative time changes on every poll, and notify says when a run ends
        h(PartsDoctorRun, { byId: byId, actions: actions, running: running, onStarted: function () { setFast(true); reload(); } }),
        r ? h("span", null, "Last run " + ago(r.time)) : null,
        ["fail", "warn", "info", "ok"].filter(function (k) { return counts[k]; }).map(function (k) {
          return h(Badge, { key: k, tone: PartsDoctorLookOf(k)[0] }, PartsDoctorCount(k, counts[k]));
        })),
      h(PartsDoctorOutput, { doc: d })),
    !r ? h(Card, null, h(EmptyState, null, running ? "The doctor runs for the first time in this profile. Its results show here when it ends."
      : "The doctor has not run in this profile yet. Run it to see every check here."))
      : !shown.length ? h(Card, null, h(EmptyState, null, "The last run has no results."))
      : shown.map(function (part) {
        return h(PartsDoctorPart, { key: part, part: part, name: names[part] || part, results: groups[part], again: rerun.indexOf(part) >= 0,
          rechecked: again[part], byId: byId, actions: actions, onDone: reload });
      }));
}

POLY.views.push({ id: "doctor", label: "Doctor", order: 87, Component: PartsDoctorView });
POLY.help.push(
  { view: "doctor", term: "Check again", text: "Runs the checks that report on that part, and puts their results in place of the old ones. The time of the whole run stays." },
  { view: "doctor", term: "Fix", text: "A button runs an action Polytropos can take here, after its question when it changes something. A command is one to copy into a terminal." },
  { view: "doctor", term: "Exit code", text: "What the doctor process ended with: 0 when no check failed, 1 when one failed. When it stopped before it saved results, the page says so and its output says why." });
