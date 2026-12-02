// --- under Hermes's Skills page [87] [116]: the skills no turn loaded in 30 days, by the rule of hermes polymetis
// report, each with Turn off in Hermes and Block in Polymetis. Nothing until there are some.
// p2-polymetis-ui

function PmSkillsBottom() {
  const st = usePoll("/polymetis/state", 15000), s = st.data, installed = !!(s && s.installed);
  const rep = usePoll(installed ? "/polymetis/report?days=30" : null, 60000);
  const sm = rep.data && rep.data.summary, unused = sm && sm.unused;
  if (!installed || !unused || !PmList(unused.skills).length) return null;
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Skills no turn loaded", className: "poly-pm-slot",
    extra: h(ViewLink, { view: "skills" }, "Open Polymetis ", h(Icon, { name: "arrow" })) },
    h(PmUnused, { unused: unused, days: rep.data.days, state: s })));
}

POLY.slots.push({ slot: "skills:bottom", Component: PmSkillsBottom });
