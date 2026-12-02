// --- settings section: the router's steps, its log and the context windows

function LmRouterSettings(props) {
  const r = props.data.router || {}, rv = r.values;
  if (!rv) return null;
  // Without an upstreams section in config.yaml the router runs on its default upstreams, and there is no place to
  // keep a window: the server refuses one, so the field says where it changes instead.
  const fixed = !r.custom_upstreams;
  return h(SettingsCard, { id: "router", section: "router", title: "Router", applies: "From the next turn", onSaved: props.onSaved,
    values: { show_steps: rv.show_steps, save_traces: rv.save_traces, cloud_window_default: rv.cloud_window_default, context_windows: rv.context_windows },
    render: function (d, set) {
      return h("div", { className: "poly-form" },
        h(Field, { id: "poly-steps", label: "Show the router's steps", help: "As the reasoning of each reply: how the turn got its route and which model answered." },
          h(Switch, { id: "poly-steps", label: "Show the router's steps", on: d.show_steps, onChange: function (v) { set("show_steps", v); } })),
        h(Field, { id: "poly-traces", label: "Routing log", help: "One line per request, without message text, for this tab. At most about 10 MB." },
          h(Switch, { id: "poly-traces", label: "Routing log", on: d.save_traces, onChange: function (v) { set("save_traces", v); } })),
        (r.upstreams || []).map(function (u) {
          // the window-0 trap [2]: a local upstream on a route gets nothing while its window is 0
          const zero = u.local && !d.context_windows[u.name] && LmOnRoute(rv.routes, u.name);
          return h(Field, { key: u.name, id: "poly-window-" + u.name, label: "Context window of " + u.name,
            help: (u.local ? "Local" : "Cloud") + " · " + u.base_url + (u.api_key_env ? " · key " + u.api_key_env : "") +
              (fixed ? ". It comes from the router's defaults; to change it, add an upstreams section to config.yaml." : u.local ? ". 0 sends it nothing." : ". 0 means the default below."),
            error: zero ? "The router sends " + u.name + " nothing while this is 0, and a route uses it. " + num(32768) + " tokens is a good start." : null },
            h(NumberInput, { id: "poly-window-" + u.name, value: d.context_windows[u.name], min: 0, max: 10000000, step: 1024, disabled: fixed,
              onChange: function (v) { const w = Object.assign({}, d.context_windows); w[u.name] = v || 0; set("context_windows", w); } }));
        }),
        h(Field, { id: "poly-cloud-window", label: "Window of a cloud model without one", help: "Hermes needs at least 64,000 tokens." },
          h(NumberInput, { id: "poly-cloud-window", value: d.cloud_window_default, min: 64000, max: 10000000, step: 1000, onChange: function (v) { set("cloud_window_default", v); } })),
        h("p", { className: "poly-muted poly-small" }, "Where an upstream is and which key it uses change only in config.yaml: from here a save could send a key elsewhere."));
    } });
}

/** Whether a route of `routes` (name -> ["upstream/model"]) uses the upstream `name`. */
function LmOnRoute(routes, name) {
  return Object.keys(routes || {}).some(function (k) { return routes[k].some(function (s) { return upstreamOf(s) === name; }); });
}

POLY.settingsSections.push({ id: "router", label: "Router", order: 20, Component: LmRouterSettings });
