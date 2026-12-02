// --- settings section: stored memories and cloud models, and Holographic's recall budget

function MemorySettings(props) {
  const mem = props.data.memory;
  if (!mem || !mem.values) return null;
  return h(SettingsCard, { id: "memory", section: "memory", title: "Memory", applies: "From the next turn", onSaved: props.onSaved,
    values: mem.provider === "holographic" ? mem.values : { memory_to_cloud: mem.values.memory_to_cloud },
    render: function (d, set) {
      return h("div", { className: "poly-form" },
        h(Field, { id: "poly-memory-cloud", label: "Stored memories and cloud models", help: d.memory_to_cloud === "strip" ? "Recalled memory and memory tool results stay on this machine; MEMORY.md and USER.md still go along." : "Cloud models get recalled memory and memory tool results." },
          h(Select, { id: "poly-memory-cloud", value: d.memory_to_cloud, options: [["strip", "Keep them on this machine"], ["allow", "Send them along"]], onChange: function (v) { set("memory_to_cloud", v); } })),
        "prefetch_max_tokens" in d ? h(Field, { id: "poly-recall", label: "Recall per turn, in tokens", help: "Holographic's budget. 0 means no limit; local models may then have to leave recall out." },
          h(NumberInput, { id: "poly-recall", value: d.prefetch_max_tokens, min: 0, max: 20000, step: 100, onChange: function (v) { set("prefetch_max_tokens", v || 0); } })) : null,
        // p2-memory-ui: Holographic's graph_expansion (docs/dev/memory.md, Settings)
        "graph_expansion" in d ? h(Field, { id: "poly-memory-expansion", label: "Recall along shared names",
          help: "Off by default. On, recall also brings facts about names that share a fact with the names a question mentions: one step, never through a hub. It counts once Hermes, and a running gateway, start again." },
          h(Switch, { id: "poly-memory-expansion", on: !!d.graph_expansion, onChange: function (v) { set("graph_expansion", v); } })) : null);
    } });
}

POLY.settingsSections.push({ id: "memory", label: "Memory", order: 30, Component: MemorySettings });
