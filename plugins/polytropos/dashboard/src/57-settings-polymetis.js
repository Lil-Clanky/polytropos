// --- settings section: Polymetis, when it is installed in this profile

function PolymetisSettings(props) {
  const pm = props.data.polymetis;
  if (!pm || !pm.installed) return null;
  return h(SettingsCard, { id: "polymetis", section: "polymetis", title: "Polymetis", applies: "Mostly from the next session; an ablation after a gateway restart", onSaved: props.onSaved, values: pm.values,
    render: function (d, set, bad) {
      return h("div", { className: "poly-form" },
        h(Field, { id: "poly-apply-tips", label: "Give strong models a tip", help: "One or two relevant skills, named in the turn. Off is shadow mode: deciding and logging only." },
          h(Switch, { id: "poly-apply-tips", label: "Tips", on: d.apply.indexOf("tips") >= 0, onChange: function (v) { set("apply", v ? d.apply.concat(["tips"]) : d.apply.filter(function (x) { return x !== "tips"; })); } })),
        h(Field, { id: "poly-apply-local", label: "Smaller requests for local models", help: "Local models behind the router get only the tools below and the chosen skills." },
          h(Switch, { id: "poly-apply-local", label: "Local tools", on: d.apply.indexOf("local_tools") >= 0, onChange: function (v) { set("apply", v ? d.apply.concat(["local_tools"]) : d.apply.filter(function (x) { return x !== "local_tools"; })); } })),
        h(Field, { id: "poly-min-score", label: "Least match for a tip", help: "Below this score a turn gets no skill at all.", error: bad === "min_score" ? "From 0 to 1000" : null },
          h(NumberInput, { id: "poly-min-score", value: d.min_score, min: 0, max: 1000, step: 0.5, onChange: function (v) { set("min_score", v); } })),
        h(Field, { id: "poly-max-tips", label: "Skills per tip" },
          h(NumberInput, { id: "poly-max-tips", value: d.max_tips, min: 0, max: 5, onChange: function (v) { set("max_tips", v); } })),
        h(Field, { id: "poly-pin", label: "Always offer", help: "Pinned skills come first." },
          h(Chips, { id: "poly-pin", name: "pin", label: "Skill to pin", value: d.pin, suggestions: pm.skills, onChange: function (v) { set("pin", v); } })),
        h(Field, { id: "poly-block", label: "Never offer", help: "Blocked skills leave the index from the next turn." },
          h(Chips, { id: "poly-block", name: "block", label: "Skill to block", value: d.block, suggestions: pm.skills, onChange: function (v) { set("block", v); } })),
        h(Field, { id: "poly-local-tools", label: "Tools for local models" },
          h(Chips, { id: "poly-local-tools", name: "local_tools", label: "Tool", value: d.local_tools, onChange: function (v) { set("local_tools", v); } })),
        h(Field, { id: "poly-levels", label: "Level per platform", help: "none: no skills; lean: a short list; full: Hermes's own." },
          h(Hints, { id: "poly-levels", value: d.platform_levels, platforms: pm.platforms, routes: pm.levels, itemLabel: "Level", onChange: function (v) { set("platform_levels", v); } })),
        h(Field, { id: "poly-log", label: "Log Polymetis's choices", help: "Needed for the Skills view." },
          h(Switch, { id: "poly-log", label: "Log", on: d.log, onChange: function (v) { set("log", v); } })));
    } });
}

POLY.settingsSections.push({ id: "polymetis", label: "Polymetis", order: 50, Component: PolymetisSettings });
