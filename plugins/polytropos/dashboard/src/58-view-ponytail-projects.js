// --- p2-ponytail: the shortcut-debt ledger per project [55] and the last ponytail review and audit per project [56].
// GET /ponytail/projects (?fresh=1 scans again), PUT /ponytail/marker. No model reads the code: the server runs
// ponytail's own scan with git grep, and only the text after each marker reaches the page.

const PtMarkerWord = /^[A-Za-z][A-Za-z0-9_-]{0,31}$/;
const PtDebtShown = 8;

/** The word the scan looks for: ponytail's own (shortcut:, and ponytail: of its older versions) or one of yours. */
function PtMarker(props) {
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const value = draft == null ? props.marker : draft;
  const valid = PtMarkerWord.test(value);
  function save(word) {
    setBusy(true);
    setError(null);
    send("PUT", "/ponytail/marker", { marker: word }).then(function (res) {
      setBusy(false);
      setDraft(null);
      notify("The ledger now looks for " + res.marker + ":");
      props.onSaved();
    }, function (e) { setBusy(false); setError(problem(e)); });
  }
  return h("div", { className: "poly-pt-marker" },
    h("div", { className: "poly-inline" },
      h(Label, { htmlFor: "poly-pt-marker" }, "Marker word"),
      h(Input, { id: "poly-pt-marker", className: "poly-pt-marker-input", value: value, maxLength: 32, spellCheck: false, autoComplete: "off",
        "aria-describedby": "poly-pt-marker-note", "aria-invalid": !valid, onChange: function (e) { setDraft(e.target.value); } }),
      h(Button, { disabled: busy || !valid || value === props.marker, onClick: function () { save(value); } }, "Save"),
      props.marker !== props.defaultMarker ? h(Button, { variant: "ghost", disabled: busy, onClick: function () { save(null); } }, "Use ponytail's own") : null),
    h("p", { id: "poly-pt-marker-note", className: "poly-muted poly-small" }, valid
      ? "The scan looks for comments that start with " + (value === props.defaultMarker ? "shortcut: or ponytail:" : value + ":") + ", as ponytail's /ponytail-debt does."
      : "One word of letters, digits, _ or -, starting with a letter."),
    error ? h("p", { className: "poly-problem", role: "alert" }, error) : null);
}

/** Hermes's chat page on a chat of this profile, as its Sessions page opens one: a real link, followed in-app. */
function PtChatLink(props) {
  const now = new URLSearchParams(location.search), query = new URLSearchParams({ resume: props.id });
  if (now.get("profile")) query.set("profile", now.get("profile"));
  const href = basePath() + "/chat?" + query.toString();
  return h("a", { href: href, className: "poly-link", "aria-label": props.label, onClick: function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(href);
  } }, props.children);
}

/** The last review or audit of a project, its chat, and the command to run it again. The dashboard's chat is a
    terminal, so the command is copied, not sent. */
function PtVerdict(props) {
  const v = props.v;
  const again = h("div", { className: "poly-pt-again" },
    h("span", { className: "poly-muted poly-small" }, v ? "Run it again in a chat in this project:" : "In Chat, pick this project's folder as the workspace, then run:"),
    h(CopyCommand, { command: props.command }));
  if (!v) return h("div", { className: "poly-pt-verdict" }, h("div", null, h("strong", null, props.name + ": "), "none in the last year."), again);
  const found = [[v.must, "must fix"], [v.should, "should fix"], [v.nice, "nice to have"]].filter(function (x) { return x[0]; })
    .map(function (x) { return PtCount(x[0]) + " " + x[1]; }).join(", ");
  return h("div", { className: "poly-pt-verdict" },
    h("div", null,
      h("strong", null, props.name + ", " + ago(v.time) + ": "),
      !v.answered ? "no answer yet" : v.verdict ? "“" + v.verdict + "”" : "no verdict line in the answer",
      found ? " (" + found + ")" : "",
      v.title ? h("span", { className: "poly-muted" }, " in " + v.title) : null, " ",
      v.chat ? h(PtChatLink, { id: v.chat, label: "Open the chat of the last " + props.name.toLowerCase() }, "Open the chat") : null),
    again);
}

function PtProject(props) {
  const p = props.p, debt = p.debt || {}, rows = debt.rows || [];
  const [all, setAll] = useState(false);
  const trend = (p.trend || []).map(function (t) { return t.count; });
  return h(Section, { title: p.label, className: "poly-pt-project",
    extra: h("span", { className: "poly-muted" }, (p.hermes ? "Project in Hermes · " : "") + plural(p.chats, "chat")) },
    h("p", { className: "poly-muted poly-mono poly-pt-root", title: p.root }, p.root),
    debt.error ? h(Problem, { text: debt.error }) : h("div", { className: "poly-stats" },
      h(Stat, { value: debt.count, label: "shortcuts in the code", trend: trend.length >= 2 ? trend : null, trendLabel: "Shortcuts per day" }),
      h(Stat, { value: debt.no_trigger, label: "without a trigger to upgrade" })),
    rows.length ? h(Table, { columns: ["Where, as a prompt for a chat", "Limit", "Upgrade"], caption: "Shortcuts in " + p.label },
      (all ? rows : rows.slice(0, PtDebtShown)).map(function (r, i) {
        return h("tr", { key: r.file + ":" + r.line + ":" + i },
          h("td", { className: "poly-pt-where" }, h(CopyCommand, { command: "Fix the shortcut at " + r.file + ":" + r.line })),
          h("td", null, r.ceiling || r.text),
          h("td", null, r.upgrade || (r.no_trigger ? h(Badge, { tone: "warn" }, "no trigger") : "in the comment")));
      })) : debt.error ? null : h(Empty, null, "No shortcut comments."),
    rows.length > PtDebtShown ? h(Button, { variant: "ghost", "aria-expanded": all, onClick: function () { setAll(!all); } },
      all ? "Show the first " + PtDebtShown : "Show all " + PtCount(rows.length)) : null,
    debt.truncated ? h("p", { className: "poly-muted poly-small" }, "The scan found " + PtCount(debt.count) + "; the first " + PtCount(rows.length) + " are listed.") : null,
    h("div", { className: "poly-pt-verdicts" },
      h(PtVerdict, { name: "Review", v: p.review, command: "/ponytail-review" }),
      h(PtVerdict, { name: "Audit", v: p.audit, command: "/ponytail-audit" })));
}

function PtProjects() {
  const p = usePoll("/ponytail/projects", 120000);
  const [scanning, setScanning] = useState(false);
  function again() {
    setScanning(true);
    api("/ponytail/projects?fresh=1").then(function () { return refresh("/ponytail/projects", true); },
      function (e) { notify("Could not scan again: " + problem(e), "error"); })
      .then(function () { setScanning(false); });
  }
  if (p.missing) {
    return h(Card, { title: "Shortcut debt" }, h(EmptyState, null, "This dashboard runs a Polytropos without the shortcut ledger. Restart hermes dashboard to finish the update."));
  }
  if (!p.data) {
    return p.error ? h(ErrorState, { error: p.error, title: "Could not read the shortcut ledger", onRetry: p.reload })
      : h(Card, { title: "Shortcut debt" }, h(Skeleton, { lines: 4, label: "Scanning the projects" }));
  }
  const d = p.data;
  return h(Card, { title: "Shortcut debt and reviews", className: "poly-pt-debt", label: "Shortcut debt and reviews",
    extra: h(Button, { onClick: again, disabled: scanning, "aria-busy": scanning }, scanning ? "Scanning…" : "Scan again") },
    h("p", { className: "poly-muted poly-small" }, "Deliberate shortcuts in the code, as /ponytail-debt lists them, in this profile's projects in Hermes and " +
      "the git projects its chats worked in over the last 90 days. git grep finds them; no model reads the code. Each scan adds its count " +
      "to a trend of " + d.keep_days + " days. Copy a row's prompt into a chat in that project to have it fixed."),
    h(PtMarker, { marker: d.marker, defaultMarker: d.default_marker, onSaved: function () { refresh("/ponytail/projects", true); } }),
    p.error ? h(Problem, { text: "Could not refresh: " + p.error }) : null,
    d.problem ? h(Problem, { text: d.problem }) : null,
    d.projects.length ? h("div", { className: "poly-stack" }, d.projects.map(function (x) { return h(PtProject, { key: x.root, p: x }); }))
      : h(EmptyState, null, "No git project yet. The ledger lists this profile's projects in Hermes and the git projects on this computer " +
        "that its chats worked in over the last 90 days."));
}
