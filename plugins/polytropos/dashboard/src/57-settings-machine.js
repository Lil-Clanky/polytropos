// --- settings section: this machine. The memory guard with its limits on Windows [137], Hermes's own reading of
// memory and its keep-awake setting [186], and whether the machine sleeps while the gateway runs [38].

const LmTone = { normal: "ok", ok: "ok", warning: "warn", elevated: "warn", warn: "warn", critical: "bad", fail: "bad" };

function LmMachineSettings(props) {
  const own = props.data.polytropos, has = !!(own && own.values);
  const machine = usePoll(has ? "/machine" : null, 10000);
  const acts = usePoll(has ? "/actions" : null, 30000);
  if (!has) return null;
  const m = machine.data, win = !!(m && m.platform === "win32");
  const ctx = { acts: acts, byId: LmEntries(acts), reload: function () { machine.reload(); acts.reload(); } };
  return h(SettingsCard, { id: "machine", section: "polytropos", title: "This machine", applies: "From the next turn", onSaved: props.onSaved,
    values: Object.assign({}, own.values, own.limits || {}),
    render: function (d, set, bad) {
      const order = win && d.guard_load_warning_pct >= d.guard_load_critical_pct;
      return h("div", { className: "poly-form" },
        h(LmMachineFacts, { machine: machine, ctx: ctx }),
        h(Field, { id: "poly-guard", label: "Pause local turns under memory pressure", help: "A local model at high memory pressure can freeze this machine." },
          h(Switch, { id: "poly-guard", label: "Pause local turns under memory pressure", on: d.guard_hook, onChange: function (v) { set("guard_hook", v); } })),
        win ? h(Field, { id: "poly-lm-warn", label: "Pause local turns from", help: "Percent of RAM in use, 50 to 99. Windows tells no memory pressure, so the guard counts this.",
          error: order ? "Pick a share below the one that stops a running turn." : bad === "guard_load_warning_pct" ? "A whole number from 50 to 99, below the one under it." : null },
          h(NumberInput, { id: "poly-lm-warn", value: d.guard_load_warning_pct, min: 50, max: 99, step: 1, onChange: function (v) { set("guard_load_warning_pct", v); } })) : null,
        win ? h(Field, { id: "poly-lm-stop", label: "Stop a running local turn from", help: "Percent of RAM in use, 50 to 99, above the one that pauses.",
          error: bad === "guard_load_critical_pct" ? "A whole number from 50 to 99." : null },
          h(NumberInput, { id: "poly-lm-stop", value: d.guard_load_critical_pct, min: 50, max: 99, step: 1, onChange: function (v) { set("guard_load_critical_pct", v); } })) : null,
        h(Field, { id: "poly-awake", label: "Keep the machine awake during a turn", help: LmAwakeHelp(m) },
          h(Switch, { id: "poly-awake", label: "Keep the machine awake during a turn", on: d.awake, onChange: function (v) { set("awake", v); } })));
    } });
}

function LmAwakeHelp(m) {
  const gone = m && m.awake && !m.awake.works ? " " + m.awake.needs + " is not on this machine, so this switch does nothing here." : "";
  return "For two hours at most. Hermes Desktop has its own: Settings, Keep computer awake, While working. With that on, this one can stay off." + gone;
}

/** What this machine tells now: RAM, the guard's verdict next to Hermes's own, and the doctor's sleep check. */
function LmMachineFacts(props) {
  const p = props.machine, m = p.data;
  if (!m) {
    if (p.missing) return h("p", { className: "poly-muted poly-small" }, "This server does not report this machine's memory.");
    return p.error ? h(ErrorState, { error: p.error, title: "Could not read this machine", onRetry: p.reload }) : h(Skeleton, { lines: 3, label: "Reading this machine" });
  }
  const ram = m.ram || {}, g = m.guard || {}, hp = m.hermes;
  return h("div", { className: "poly-lm-machine" },
    p.error ? h(Problem, { text: "Could not refresh this: " + p.error }) : null,
    h(KeyValue, { items: [
      ["RAM", ram.total ? bytes(ram.available) + " free of " + bytes(ram.total) + (m.load_pct != null ? ", " + m.load_pct + "% in use" : "") : "unknown"],
      ["Memory guard", h("span", { className: "poly-lm-loaded" }, h(Badge, { tone: g.allowed ? "ok" : "bad" }, g.allowed ? "local turns run" : "local turns wait"),
        h("span", { className: "poly-muted" }, "pressure " + (g.pressure || "unknown") + (g.reason ? ": " + g.reason : "")))],
      ["Hermes's reading", hp && hp.pressure ? h("span", { className: "poly-lm-loaded" }, h(Badge, { tone: LmTone[hp.pressure] || "plain" }, hp.pressure),
        hp.system_total_mb ? h("span", { className: "poly-muted" }, num(hp.system_available_mb) + " MB free of " + num(hp.system_total_mb) + " MB") : null)
        : h("span", { className: "poly-muted" }, "not reported by this Hermes")],
      ["Sleep", h(LmSleep, { sleep: m.sleep, ctx: props.ctx })],
    ] }));
}

function LmSleep(props) {
  const s = props.sleep;
  return h("div", { className: "poly-lm-sleep" },
    s ? h("span", { className: "poly-lm-loaded" }, h(Badge, { tone: LmTone[s.status] || "plain" }, s.status), s.label)
      : h("span", { className: "poly-muted" }, "No result yet. The doctor checks it while the gateway runs in the background."),
    s && s.detail ? h("span", { className: "poly-muted poly-lm-detail" }, s.detail) : null,
    s && s.fix ? h(CopyCommand, { command: s.fix }) : null,
    h(LmAction, { id: "doctor.run", label: s ? "Check again" : "Run the doctor", variant: "ghost", ctx: props.ctx }));
}

POLY.settingsSections.push({ id: "machine", label: "This machine", order: 40, Component: LmMachineSettings });
POLY.help.push({ view: "settings", term: "Memory guard", text: "Polytropos pauses local turns while memory runs short, so a local model cannot freeze this machine. Hermes's own reading is shown next to it; on Windows the guard counts the share of RAM in use." });
