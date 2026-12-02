// --- the card on Hermes's Skills page: Polymetis's skill choices

function SkillsCard() {
  const s = usePoll("/skills", 60000);
  const d = s.data;
  if (!d || !d.installed) return null;
  const tips = d.tips || { turns: 0, hits: 0 };
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polymetis skill choices",
    extra: h(ViewLink, { view: "skills" }, "Details ", h(Icon, { name: "arrow" })) },
    h("p", { className: "poly-muted" }, (d.apply || []).length ? "Applies " + d.apply.join(" and ") + "." : "Shadow mode: deciding and logging only."),
    h("div", { className: "poly-stats" },
      h(Stat, { value: d.records || 0, label: "decisions, last 30 days" }),
      h(Stat, { value: tips.turns ? pct(tips.hits, tips.turns) + "%" : "no tips", label: "of turns with a tip loaded that skill" }),
      h(Stat, { value: (d.unused || []).length, label: "skills never offered or used" }))));
}

POLY.slots.push({ slot: "skills:top", Component: SkillsCard });
