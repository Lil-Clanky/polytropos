/* Polymetis's settings on the settings page [91], through the same settings API as the web dashboard: the polymetis
   section of GET /settings, saved with PUT /settings/polymetis, which checks each value as Polymetis does. Its switches
   and numbers change here; its lists (skills to pin or block, the tools for local models, the level per platform)
   show here and change in the web dashboard. Shown while Polymetis is installed in this profile, as the dashboard
   does, with whether Hermes loads it and its mode [85] [88] from GET /polymetis/state, and Hermes's own enable or
   disable through the actions polymetis.enable and polymetis.disable. The help texts are the web dashboard's [86]. */

// [the word in `apply`, title, description], as the web dashboard's Settings, Polymetis says them
const DkApplyDefs = [
  ["tips", "Tips",
   "A hint in the user's message that names up to max_tips skills scoring at least min_score. Every model gets it, "
   + "cloud and local; only a local request that smaller local requests shape drops it."],
  ["local_tools", "Smaller local requests",
   "A request the Polytropos router sends to a local model keeps only the tools listed below, skill_view and the "
   + "session's own skills, or no skill index at the level none. Cloud models get Hermes's request as it is."],
];

// The mode the saved switches give while Hermes loads Polymetis
const DkPmMode = {
  off: "Hermes does not load Polymetis, so it decides, logs and changes nothing. These settings still save, for when it is on.",
  watch: "Mode: watch. It decides and logs each turn, and changes nothing a model gets.",
  tips: "Mode: tips. Every model gets a hint that names the best skills.",
  local: "Mode: smaller local requests. Local models behind the router get smaller requests.",
  both: "Mode: tips and smaller local requests.",
};

/** On or off in this profile, the mode and any experiment, with Hermes's own enable or disable as a fix. `apply` is the
    page's saved apply, so the mode follows a save here at once. */
function DkPolymetisState(props) {
  const st = DkUseRest("/polymetis/state", 30000), acts = DkUseRest("/actions", 15000);
  const s = st.data;
  if (!s) {
    return st.error ? h("p", { role: "alert", style: STYLE.note }, "Could not read whether Polymetis is on: " + st.error.text)
      : h("p", { role: "status", style: STYLE.note }, "Checking...");
  }
  const tips = props.apply.indexOf("tips") >= 0, local = props.apply.indexOf("local_tools") >= 0;
  const mode = !s.enabled ? "off" : tips && local ? "both" : tips ? "tips" : local ? "local" : "watch";
  const ab = s.ablation || {}, install = s.install || {};
  return h(SDK.ListRow, { title: s.enabled ? "On in this profile" : "Off in this profile",
    description: DkPmMode[mode] + (ab.configured && ab.state !== "ended" ? " Experiment: " + ab.state + "." : ""),
    action: h(DkFix, { key: s.enabled ? "off" : "on", acts: acts, onDone: () => { st.reload(); acts.reload(); },
      fix: s.enabled ? { action: "polymetis.disable", label: "Turn off Polymetis", command: install.disable }
        : { action: "polymetis.enable", label: "Turn on Polymetis", command: install.enable } }) });
}

/** A number that is saved when the field is left or Enter is pressed, not at each key. */
function DkNumberRow(props) {
  const [typed, setTyped] = useState(null);  // null while the field shows the saved value
  const commit = () => {
    if (typed === null) return;
    const n = Number(typed);
    setTyped(null);
    if (typed.trim() !== "" && Number.isFinite(n) && n !== props.value) props.onSave(n);
  };
  return h(SDK.ListRow, { title: props.title, description: props.description,
    action: h(SDK.Input || "input", { type: "number", className: "poly-dk-number", "aria-label": props.title,
      min: props.min, max: props.max, step: props.step, disabled: props.disabled,
      value: typed === null ? String(props.value == null ? "" : props.value) : typed,
      onChange: (e) => setTyped(e.target.value), onBlur: commit,
      onKeyDown: (e) => { if (e.key === "Enter") commit(); } }) });
}

function DkNames(list, none) {
  return Array.isArray(list) && list.length ? list.join(", ") : none;
}

function DkPolymetisSettings(props) {
  const r = props.r, pm = r.data && r.data.polymetis;
  const [saved, setSaved] = useState(null);  // Polymetis's values as the last save answered
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  if (!pm || !pm.installed) return null;  // the router's section shows the page's loading and error states
  const values = saved || pm.values || {};
  const apply = Array.isArray(values.apply) ? values.apply : [];
  const levels = values.platform_levels && typeof values.platform_levels === "object" ? values.platform_levels : {};
  const save = async (key, value) => {
    setBusy(key);
    setError("");
    try {
      const answer = await live.rest("/settings/polymetis", { method: "PUT", body: { [key]: value } });
      setSaved((answer && answer.view && answer.view.polymetis && answer.view.polymetis.values)
        || Object.assign({}, values, { [key]: value }));
    } catch (e) {
      setError(problemOf(e).text);
    }
    setBusy("");
  };
  return h(Section, { title: "Polymetis", side: h(DkOpenDashboard, { view: "settings", label: "Edit in dashboard" }) },
    h(DkPolymetisState, { apply: apply }),
    h("p", { style: STYLE.note }, "Both switches off is watch mode: Polymetis decides and logs each turn, and changes "
      + "nothing a model gets. The switches, the numbers, the tools and the log count from the next turn; pins and levels "
      + "per platform from the next session. The experiment is set in the web dashboard's Polymetis view."),
    DkApplyDefs.map(([word, label, description]) => h(DkSwitch, { key: word, id: "polymetis-" + word, label: label,
      description: description, checked: apply.indexOf(word) >= 0, disabled: !!busy,
      onChange: (on) => save("apply", apply.filter((x) => x !== word).concat(on ? [word] : [])) })),
    h(DkSwitch, { id: "polymetis-log", label: "Log the decisions", description: "Each turn's decision, in Polymetis's log "
      + "on this machine: the web dashboard's Polymetis view and hermes polymetis report read it. Off keeps what was logged.",
                  checked: values.log === true, disabled: !!busy, onChange: (on) => save("log", on) }),
    h(DkNumberRow, { title: "Least match for a tip", description: "Below it a turn gets no tip, and a new session starts at "
      + "the level none, so its local requests carry no skills. Cloud models keep Hermes's whole index. From 0 to 1000.",
                     value: values.min_score, min: 0, max: 1000, step: 0.5, disabled: !!busy, onSave: (n) => save("min_score", n) }),
    h(DkNumberRow, { title: "Skills per tip", description: "From 0 to 5. 0 sends no tip, even with Tips on.", value: values.max_tips,
                     min: 0, max: 5, step: 1, disabled: !!busy, onSave: (n) => save("max_tips", n) }),
    busy ? h("p", { role: "status", style: STYLE.note }, "Saving...") : null,
    error ? h("p", { role: "alert", style: STYLE.note }, "Not saved: " + error) : null,
    h(SDK.ListRow, { title: "Pinned", description: "Ranked first and kept in a lean local request. No tip below the least "
      + "match, and nothing changes for cloud models: " + DkNames(values.pin, "none") + "." }),
    h(SDK.ListRow, { title: "Blocked", description: "Never ranked or tipped, and left out of lean local requests. Hermes still "
      + "lists them to cloud models; to drop one there, turn it off on Hermes's Skills page: " + DkNames(values.block, "none") + "." }),
    h(SDK.ListRow, { title: "Tools for local models", description: "Kept by a smaller local request, besides skill_view: "
      + DkNames(values.local_tools, "none") + "." }),
    h(SDK.ListRow, { title: "Level per platform", description: (Object.keys(levels).length
      ? Object.keys(levels).map((p) => p + ": " + levels[p]).join(", ") : "None set")
      + ". none: no skills and no tips; lean: the session's own skills; full: Hermes's whole index. It changes requests "
      + "only while smaller local requests are on. From the next session." }));
}
