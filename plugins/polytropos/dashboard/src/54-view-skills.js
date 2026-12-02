// --- Skills: Polymetis's skill choices

function Skills() {
  const s = usePoll("/skills", 30000);
  const d = s.data || {};
  if (s.error) return h(Problem, { text: s.error });
  if (!s.data) return h(Card, { title: "Skill choices" }, h(Empty, null, "Loading…"));
  if (!d.installed) return h(Card, { title: "Skill choices" }, h(Empty, null, "Polymetis is not installed in this profile. It comes with the pack: `hermes plugins pack install`."));
  const apply = d.apply || [], levels = Object.entries(d.levels || {}), total = levels.reduce(function (n, e) { return n + e[1]; }, 0);
  const tips = d.tips || { turns: 0, hits: 0 };
  return h("div", { className: "poly-stack" },
    h("div", { className: "poly-notes poly-notes-calm" }, h("p", null,
      apply.length ? "Polymetis applies " + apply.join(" and ") + "." : "Polymetis runs in shadow mode: it decides and logs, but changes no request. Turn on tips or local tools in its settings.")),
    h("div", { className: "poly-grid poly-grid-3" },
      h(Card, { title: "Levels per chat" },
        total ? h("div", null,
          h("div", { className: "poly-levels" }, levels.map(function (e) { return h("span", { key: e[0], className: "poly-level poly-level-" + e[0], style: { flexGrow: e[1] }, title: e[0] + ": " + e[1] }); })),
          h("ul", { className: "poly-legend" }, levels.map(function (e) { return h("li", { key: e[0] }, h("i", { className: "poly-key poly-level-" + e[0] }), e[0] + " " + pct(e[1], total) + "%"); })))
          : h(Empty, null, "No decisions yet.")),
      h(Card, { title: "Tips that were used" },
        h(Stat, { value: tips.turns ? pct(tips.hits, tips.turns) + "%" : "no tips", label: tips.hits + " of " + tips.turns + " turns with a tip loaded that skill" })),
      h(Card, { title: "Offered and used" },
        h(Stat, { value: d.used || 0, label: "skills loaded, of " + num(d.offered) + " offered in " + num(d.records) + " turns" }))),
    h("div", { className: "poly-grid poly-grid-2" },
      h(Card, { title: "Most used skills" },
        (d.top_used || []).length ? h("ul", { className: "poly-reasons" }, d.top_used.map(function (u) {
          return h("li", { key: u.name }, h("div", { className: "poly-reason-head" }, h("span", null, u.name), h("strong", null, u.count)),
            h(Bar, { value: (100 * u.count) / d.top_used[0].count }));
        })) : h(Empty, null, "No skill was loaded yet.")),
      h(Card, { title: "Never offered or used" },
        (d.unused || []).length ? h("div", null, h("p", { className: "poly-muted" }, "In " + d.span_days + " days these skills were never a candidate and never loaded. Blocking them keeps the skill index short."),
          h("ul", { className: "poly-unused" }, d.unused.map(function (n) { return h("li", { key: n }, h(Pill, { tone: "plain" }, n)); })))
          : h(Empty, null, d.span_days >= 14 ? "Every skill in the index was a candidate at least once." : "Polymetis suggests skills to block after 14 days of decisions."))),
    h(Card, { title: "Recent decisions" },
      (d.recent || []).length ? h("div", { className: "poly-table-wrap" }, h("table", { className: "poly-table" },
        h("thead", null, h("tr", null, ["Time", "Platform", "Level", "Candidates", "Tip", "Used"].map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
        h("tbody", null, d.recent.map(function (r, i) {
          return h("tr", { key: i },
            h("td", { className: "poly-mono" }, clock(r.time)),
            h("td", null, r.platform),
            h("td", null, h(Pill, { tone: "level-" + r.level }, r.level), h("span", { className: "poly-muted" }, " " + (r.level_reason || ""))),
            h("td", { className: "poly-muted" }, (r.candidates || []).slice(0, 3).map(function (c) { return c[0] + " " + c[1]; }).join(", ")),
            h("td", null, (r.tip || []).join(", ") || "none"),
            h("td", null, (r.used_skills || []).join(", ") || "none"));
        })))) : h(Empty, null, "No decisions in the last 30 days.")));
}

POLY.views.push({ id: "skills", label: "Skills", order: 50, Component: Skills });
