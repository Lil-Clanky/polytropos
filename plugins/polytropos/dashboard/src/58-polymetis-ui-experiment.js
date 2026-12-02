// --- Polymetis: the experiment, a part of the Polymetis view (54-view-skills.js). A share of new sessions runs
// without skills until a day, and the report compares both groups. It is Polymetis's setting ablation, saved through
// PUT /settings/polymetis; a process starts it at its next load of the plugin, which Start now asks of the gateway.
// p2-polymetis-ui

function PmExperimentState(ab, gatewayRunning) {
  const last = ab.until ? " Its last day is " + PmDay(ab.until) + "." : " It runs until you stop it.";
  if (ab.state === "running") return "Running in the gateway: each new session joins a group as it starts." + last;
  if (ab.state === "waiting") return "Set, and waiting: the gateway loaded Polymetis before it was set, so it starts at the gateway's next load of the plugin." + last;
  if (ab.state === "set") return (gatewayRunning ? "Set." : "Set. No gateway runs now, so it starts when one starts, and in each chat started in a terminal.") + last;
  if (ab.state === "ended") return "Ended on " + PmDay(ab.until) + ": no new session joins a group. The report below still compares the sessions that ran.";
  if (ab.state === "refused") return "Set, but Polymetis refuses it, so none runs: " + (ab.problem || "its settings have a problem") + ". Save a share and a last day below, or stop it.";
  return "No experiment is set. Every session gets its skills as Polymetis decides.";
}

function PmShareOf(ab) { return ab.configured && ab.state !== "ended" ? Math.round(ab.share * 1000) / 10 : 25; }
function PmUntilOf(ab) { return ab.configured && ab.state !== "ended" ? ab.until || "" : PmToday(7); }

function PmExperiment(props) {
  const s = props.state, ab = s.ablation || {}, g = s.gateway || {}, acts = props.acts;
  const rep = props.report.data, summary = (rep && rep.summary) || {};
  const [share, setShare] = useState(PmShareOf(ab));
  const [until, setUntil] = useState(PmUntilOf(ab));
  const [busy, setBusy] = useState(false);
  useEffect(function () { setShare(PmShareOf(ab)); setUntil(PmUntilOf(ab)); }, [ab.configured, ab.state === "ended", ab.share, ab.until]);
  const live = ab.configured && ab.state !== "ended";
  const shareBad = !(typeof share === "number" && share > 0 && share <= 100) ? "A share from 1 to 100 percent" : null;
  const untilBad = until && until < PmToday(0) ? "A day from today on, or empty to run until you stop it" : null;
  // a refused one saves as it is too: the save writes share and until alone, which drops a key Polymetis does not read
  const changed = !live || ab.state === "refused" || share !== PmShareOf(ab) || (until || "") !== (ab.until || "");
  function save(value) {
    setBusy(true);
    PmSave({ ablation: value }).then(function () { setBusy(false); });
  }
  const proposal = summary.ablation_proposal;
  return h(Card, { title: "Experiment", className: "poly-pm-experiment", extra: h(Badge, { tone: ab.state === "running" ? "ok" : ab.state === "waiting" ? "warn" : ab.state === "refused" ? "bad" : "plain" }, PM_ABLATION_WORD[ab.state] || "off") },
    h("p", { className: "poly-muted" }, "Does this profile do better with its skills? A share of new sessions runs without them: no tip, and the level none, for every model. " +
      "The report then compares both groups on tool errors, corrections, repeats, failed turns and tokens. A session keeps its group to its end."),
    h("p", { className: "poly-pm-state", role: "status" }, PmExperimentState(ab, g.running)),
    ab.state === "waiting" ? h("div", { className: "poly-pm-start" },
      h(PmAction, { acts: acts, id: "polymetis.reload", label: "Start now" }),
      h("p", { className: "poly-muted poly-small" }, "Start now asks the gateway to load its plugins again; running sessions keep going, without a group. " +
        "Chats open in a terminal (CLI or TUI) start it at their next start.")) : null,
    (!ab.configured || ab.state === "ended") && ab.ready ? h("div", { className: "poly-notes poly-notes-calm" },
      h("p", null, "The gateway still copies each request, as the experiment needed, until it loads Polymetis again. A restart ends that."),
      h(CopyCommand, { command: "hermes gateway restart", note: "interrupts the chats that run in the gateway" })) : null,
    h("div", { className: "poly-form poly-pm-experiment-form" },
      h(Field, { id: "poly-pm-share", label: "Share of new sessions without skills, in percent", error: shareBad },
        h(NumberInput, { id: "poly-pm-share", value: share, min: 1, max: 100, step: 1, onChange: setShare })),
      h(Field, { id: "poly-pm-until", label: "Last day", help: "Empty: it runs until you stop it.", error: untilBad },
        h("input", { id: "poly-pm-until", type: "date", className: "poly-input", value: until, min: PmToday(0),
          onChange: function (e) { setUntil(e.target.value); } }))),
    h("div", { className: "poly-save-row" },
      h(Button, { variant: live ? "outline" : "primary", disabled: busy || !!shareBad || !!untilBad || !changed,
        onClick: function () { save({ share: Math.round(share * 10) / 1000, until: until || null }); } },
        live ? "Save the experiment" : "Start the experiment"),
      live ? h(Button, { variant: "danger", disabled: busy, onClick: function () { save({ share: 0, until: null }); } }, "Stop the experiment") : null,
      h("span", { className: "poly-muted poly-small" }, live ? "A new share or day counts from the gateway's next load of the plugin; a stop from the next turn."
        : "It starts at the gateway's next load of the plugin; this view then offers Start now.")),
    proposal ? h(PmProposal, { proposal: proposal, onUse: function () { setShare(Math.round(proposal.share * 100)); setUntil(proposal.until || PmToday(7)); } }) : null,
    h(PmArms, { state: s, report: props.report, days: props.days }));
}

/** [35] The report's proposal: an experiment week after a new model, as a form to fill or a command. */
function PmProposal(props) {
  const p = props.proposal, models = PmList(p.new_models);
  return h("div", { className: "poly-notes poly-notes-calm poly-pm-proposal" },
    h("p", null, models.length ? "The report proposes an experiment: this profile uses a new model since the last one (" + PmWords(models) + ")."
      : "The report proposes an experiment: none ran in the last 90 days."),
    h("p", null, PmPercent(p.share) + " of new sessions, through " + PmDay(p.until) + "."),
    h("div", { className: "poly-inline" },
      h(Button, { onClick: props.onUse }, "Use this proposal"),
      p.command ? h(CopyCommand, { command: p.command }) : null));
}

const PM_PER_TURN = [["tool_errors", "Tool errors"], ["corrections", "Corrections"], ["repeats", "Repeats"], ["failed", "Failed"], ["tokens", "Tokens"]];

/** Sessions per group, open now and in the report's window, and the report's comparison per group. */
function PmArms(props) {
  const s = props.state, open = PmMapping((s.open_sessions || {}).arms), rep = props.report;
  const summary = rep.data && rep.data.summary, cmp = summary && summary.comparison;
  const now = ["normal", "ablation"].filter(function (k) { return open[k]; }).map(function (k) { return PmNum(open[k], 0) + " " + PM_ARM_WORD[k]; });
  let body;
  if (!rep.data) body = rep.error ? h(ErrorState, { error: rep.error, title: "Could not read the report", onRetry: rep.reload }) : h(Skeleton, { lines: 2, label: "Reading the report" });
  else if (rep.data.source === "polytropos") body = h(React.Fragment, null, h("p", { className: "poly-muted" }, "This Polymetis is older and keeps no groups, so there is nothing to compare. Update it:"), h(PmUpdate, { state: s }));
  else if (!cmp) body = h("p", { className: "poly-muted" }, "No experiment ran in the last " + PmCount(props.days, "day") + ", so there is nothing to compare yet.");
  else {
    const sub = cmp.subagents;
    body = h(React.Fragment, null,
      h(Table, { caption: "Both groups of the experiment, per turn", columns: ["Group", "Sessions", "Turns"].concat(PM_PER_TURN.map(function (c) { return c[1] + " per turn"; })) },
        ["normal", "ablation"].map(function (k) {
          const g = PmMapping(cmp.groups && cmp.groups[k]), per = PmMapping(g.per_turn);
          return h("tr", { key: k }, h("th", { scope: "row" }, PmCapital(PM_ARM_WORD[k])), h("td", null, PmNum(g.sessions, 0)), h("td", null, PmNum(g.turns, 0)),
            PM_PER_TURN.map(function (c) { return h("td", { key: c[0] }, c[0] === "tokens" ? PmNum(per[c[0]], 0) : PmNum(per[c[0]], 2)); }));
        })),
      sub ? h("p", { className: "poly-muted poly-small" }, "Subagents: " + ["normal", "ablation"].map(function (k) {
        const x = PmMapping(sub[k]);
        return PM_ARM_WORD[k] + " " + PmNum(x.subagents, 0) + ", " + PmNum(x.tokens_each, 0) + " tokens each";
      }).join("; ") + ".") : null,
      cmp.left_out ? h("p", { className: "poly-muted poly-small" }, PmCount(cmp.left_out, "turn") + " left out: Polymetis saw no request of theirs.") : null,
      h("p", { className: "poly-muted poly-small" }, "Fewer per turn is better. A difference over a few sessions is chance: let it run a week or more."));
  }
  return h(Section, { title: "Groups" },
    h("p", null, "Open now: " + (now.length ? now.join(", ") : "no session in a group") + "."),
    body);
}
