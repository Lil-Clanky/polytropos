// --- settings section: this machine (the memory guard and staying awake)

function MachineSettings(props) {
  const own = props.data.polytropos;
  if (!own || !own.values) return null;
  return h(SettingsCard, { id: "machine", section: "polytropos", title: "This machine", applies: "From the next turn", onSaved: props.onSaved, values: own.values,
    render: function (d, set) {
      return h("div", { className: "poly-form" },
        h(Field, { id: "poly-guard", label: "Pause local turns under memory pressure", help: "A local model at high memory pressure can freeze this machine." },
          h(Switch, { id: "poly-guard", label: "Pause local turns under memory pressure", on: d.guard_hook, onChange: function (v) { set("guard_hook", v); } })),
        h(Field, { id: "poly-awake", label: "Keep the machine awake during a turn", help: "For two hours at most." },
          h(Switch, { id: "poly-awake", label: "Keep the machine awake during a turn", on: d.awake, onChange: function (v) { set("awake", v); } })));
    } });
}

POLY.settingsSections.push({ id: "machine", label: "This machine", order: 40, Component: MachineSettings });
