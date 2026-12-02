/* Polymetis's settings on the settings page [91], through the same settings API as the web dashboard: the polymetis
   section of GET /settings, saved with PUT /settings/polymetis, which checks each value as Polymetis does. Its switches
   and numbers change here; its lists (skills to pin or block, the tools for local models, the level per platform)
   show here and change in the web dashboard. Shown while Polymetis is installed in this profile, as the dashboard
   does. Polymetis has no settings schema of its own that the Desktop or the TUI could show. */

// [the word in `apply`, title, description], as the web dashboard says them
const DkApplyDefs = [
  ["tips", "Give strong models a tip",
   "One or two relevant skills, named in the turn. Off is shadow mode: deciding and logging only."],
  ["local_tools", "Smaller requests for local models",
   "Local models behind the router get only the tools listed below and the chosen skills."],
];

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
    h("p", { style: STYLE.note }, "Changes apply mostly from the next session."),
    DkApplyDefs.map(([word, label, description]) => h(DkSwitch, { key: word, id: "polymetis-" + word, label: label,
      description: description, checked: apply.indexOf(word) >= 0, disabled: !!busy,
      onChange: (on) => save("apply", apply.filter((x) => x !== word).concat(on ? [word] : [])) })),
    h(DkSwitch, { id: "polymetis-log", label: "Log Polymetis's choices", description: "The Polymetis view of the web dashboard reads them.",
                  checked: values.log === true, disabled: !!busy, onChange: (on) => save("log", on) }),
    h(DkNumberRow, { title: "Least match for a tip", description: "Below this score a turn gets no skill at all. From 0 to 1000.",
                     value: values.min_score, min: 0, max: 1000, step: 0.5, disabled: !!busy, onSave: (n) => save("min_score", n) }),
    h(DkNumberRow, { title: "Skills per tip", description: "From 0 to 5.", value: values.max_tips, min: 0, max: 5, step: 1,
                     disabled: !!busy, onSave: (n) => save("max_tips", n) }),
    busy ? h("p", { role: "status", style: STYLE.note }, "Saving...") : null,
    error ? h("p", { role: "alert", style: STYLE.note }, "Not saved: " + error) : null,
    h(SDK.ListRow, { title: "Always offer", description: "Pinned skills come first: " + DkNames(values.pin, "none") + "." }),
    h(SDK.ListRow, { title: "Never offer", description: "Blocked skills leave the index: " + DkNames(values.block, "none") + "." }),
    h(SDK.ListRow, { title: "Tools for local models", description: DkNames(values.local_tools, "None") + "." }),
    h(SDK.ListRow, { title: "Level per platform", description: (Object.keys(levels).length
      ? Object.keys(levels).map((p) => p + ": " + levels[p]).join(", ") : "None set")
      + ". none gives a platform no skills, lean a short list, full Hermes's own." }));
}
