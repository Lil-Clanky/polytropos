// --- Polymetis on the Overview [103]: on or off, its mode, its last decision, the experiment and its problems, with
// the way to its view. It only reads GET /polymetis/state; without Polymetis in this profile it shows nothing.
// p2-polymetis-ui

function PmOverviewCard() {
  const st = usePoll("/polymetis/state", 15000), s = st.data;
  if (!s) {
    return st.error && !st.missing ? h(Card, { title: "Polymetis" }, h(ErrorState, { error: st.error, title: "Could not read Polymetis's state", onRetry: st.reload })) : null;
  }
  if (!s.installed) return null;
  const sum = PmSummary(s);
  return h(Card, { title: "Polymetis", className: "poly-pm-overview", extra: h(ViewLink, { view: "skills" }, "Open Polymetis ", h(Icon, { name: "arrow" })) },
    h(HealthTile, { icon: "brain", state: sum.state, title: "Skill choices", line: sum.text, detail: sum.detail }));
}

POLY.overviewCards.push({ id: "polymetis", order: 25, Component: PmOverviewCard });
