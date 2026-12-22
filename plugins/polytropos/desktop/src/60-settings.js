/* Settings, Plugins, Polytropos: the router's main switches through the same settings API as the web dashboard (GET
   /settings, PUT /settings/router), the routes to read, Polymetis's settings (62-dk-polymetis.js), and where the
   other settings live. Hermes puts the plugin.yaml settings (the memory guard and keep awake) under this page by
   itself, as Agent settings. */

const WHERE = [
  ["Memory guard and keep awake",
   "Agent settings, under this page, or the web dashboard. Kept under plugins.entries.polytropos.settings."],
  ["FreeLLMAPI key",
   "Settings, Providers, API keys: the Polytropos router's card, which keeps it in the profile's .env. Polytropos "
   + "only shows whether it is set."],
  ["Routes, classifier and context windows",
   "The Settings view of the Polytropos tab in Hermes's web dashboard. Kept in config.yaml under "
   + "plugins.entries.polytropos-router."],
  ["Polymetis's skill lists and levels per platform",
   "The Settings view of the web dashboard's Polytropos tab. Kept under plugins.entries.polymetis.settings."],
  ["Installing, updating and removing", "In a terminal: hermes polytropos install, update, doctor or uninstall."],
];

// [setting, title, description, on (from the value), value (from on)]
const DkSwitchDefs = [
  ["show_steps", "Show the router's steps",
   "Each reply's reasoning starts with the route it took: the model, local or cloud, and why.",
   (v) => v === true, (on) => on],
  ["save_traces", "Keep a routing log",
   "The routing log, the live route of other apps' turns and the marks in the chat list read it. Off: nothing is kept.",
   (v) => v === true, (on) => on],
  ["memory_to_cloud", "Send stored memories to cloud models",
   "Off: memories recalled from this machine stay out of requests to cloud models.",
   (v) => v === "allow", (on) => (on ? "allow" : "strip")],
  ["ponytail_local", "Ponytail's rules for local models",
   "Off: requests to local models go without ponytail's rules, which small models follow poorly.",
   (v) => v === "keep", (on) => (on ? "keep" : "strip")],
];

/** A switch row: the Desktop's ToggleRow, or a labelled checkbox on a Desktop without it. */
function DkSwitch(props) {
  if (SDK.ToggleRow) {
    return h(SDK.ToggleRow, { id: "poly-dk-" + props.id, label: props.label, description: props.description,
                              checked: props.checked, disabled: props.disabled, onChange: props.onChange });
  }
  return h("label", { style: { display: "flex", gap: 10, alignItems: "flex-start", padding: "10px 0" } },
    h("input", { type: "checkbox", checked: props.checked, disabled: props.disabled,
                 onChange: (e) => props.onChange(e.target.checked) }),
    h("span", null, h("span", { style: { display: "block" } }, props.label), h("span", { style: STYLE.note }, props.description)));
}

function DkRouterSettings(props) {
  const r = props.r;  // GET /settings, read once for the page
  const [saved, setSaved] = useState(null);  // the router's values as the last save answered
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const router = r.data && r.data.router;
  const values = saved || (router && router.values);
  if (!values) {
    return router ? h("p", { role: "status", style: STYLE.note }, router.problem || "The Polytropos router is not installed in this profile.")
      : DkState(r);
  }
  const save = async (key, value) => {
    setBusy(key);
    setError("");
    try {
      const answer = await live.rest("/settings/router", { method: "PUT", body: { [key]: value } });
      setSaved((answer && answer.view && answer.view.router && answer.view.router.values) || Object.assign({}, values, { [key]: value }));
    } catch (e) {
      setError(problemOf(e).text);
    }
    setBusy("");
  };
  const routes = values.routes || {};
  return h(React.Fragment, null,
    h(Section, { title: "Router" },
      DkSwitchDefs.filter(([key]) => key in values).map(([key, label, description, on, value]) => h(DkSwitch, {
        key: key, id: key, label: label, description: description, checked: on(values[key]), disabled: !!busy,
        onChange: (checked) => save(key, value(checked)) })),
      busy ? h("p", { role: "status", style: STYLE.note }, "Saving...") : null,
      error ? h("p", { role: "alert", style: STYLE.note }, "Not saved: " + error) : null,
      router && router.problem ? h("p", { role: "alert", style: STYLE.note }, router.problem) : null),
    h(Section, { title: "Routes", side: h(DkOpenDashboard, { view: "settings", label: "Edit in dashboard" }) },
      Object.keys(routes).map((tier) => h(SDK.ListRow, { key: tier, title: tier + (tier === values.default_route ? " (default)" : ""),
        description: (routes[tier] || []).map((slot) => modelOf(slot) + " on " + upstreamOf(slot)).join(", then ") || "No models" }))));
}

function SettingsPage() {
  const r = DkUseRest("/settings");
  return h("div", { style: { display: "grid", gap: 20 } },
    h("p", { style: STYLE.lead }, "Hermes Desktop changes the memory guard, keep awake and the FreeLLMAPI key itself. "
      + "The router's main switches are here; routes and the other settings live in the web dashboard or a terminal."),
    h(DkRouterSettings, { r: r }),
    h(DkPolymetisSettings, { r: r }),
    h(Section, { title: "Elsewhere" }, WHERE.map(([title, where]) => h(SDK.ListRow, { key: title, title: title, description: where }))));
}

POLY.settings.push({ id: "settings", title: "Polytropos", icon: "pulse", render: SettingsPage });
