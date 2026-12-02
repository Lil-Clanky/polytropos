// --- settings section: the routes, the default route, the classifier and the channel hints

function RoutesSettings(props) {
  const r = props.data.router || {}, rv = r.values;
  if (!rv) return null;
  const localUp = {};
  (r.upstreams || []).forEach(function (u) { localUp[u.name] = u.local; });
  function isLocal(slot) { const up = slot.slice(0, slot.indexOf("/")), m = slot.slice(slot.indexOf("/") + 1); return !!localUp[up] && !/(^|[:-])cloud$/.test(m); }
  const routeNames = Object.keys(rv.routes || {});
  return h(SettingsCard, { id: "routes", section: "router", title: "Routes", applies: "From the next turn", onSaved: props.onSaved,
    values: { routes: rv.routes, default_route: rv.default_route, channel_hints: rv.channel_hints, classifier: rv.classifier },
    render: function (d, set, bad) {
      return h("div", { className: "poly-form" },
        h("div", { className: "poly-routes" }, Object.keys(d.routes).map(function (name) {
          return h(RouteList, { key: name, name: name, slots: d.routes[name], options: r.slots, isLocal: isLocal,
            onChange: function (next) { const routes = Object.assign({}, d.routes); routes[name] = next; set("routes", routes); } });
        })),
        h(Field, { id: "poly-default-route", label: "Default route", help: "When the classifier is off or gives no answer.", error: bad === "default_route" ? "Pick a route that exists" : null },
          h(Select, { id: "poly-default-route", value: d.default_route, options: routeNames, onChange: function (v) { set("default_route", v); } })),
        h(Field, { id: "poly-classifier", label: "Classifier", help: "Picks simple or complex per turn. A cloud classifier sees up to 2,000 characters of the message, never its recalled memory." },
          h("div", { className: "poly-inline" },
            h(Select, { id: "poly-classifier", value: d.classifier ? d.classifier.model : "", options: [["", "Off: always the default route"]].concat(r.slots.map(function (s) { return [s, s]; })),
              onChange: function (v) { set("classifier", v ? { model: v, max_tokens: d.classifier ? d.classifier.max_tokens : 16, timeout_s: d.classifier ? d.classifier.timeout_s : 8 } : null); } }),
            d.classifier ? h("label", { className: "poly-inline-label" }, "timeout s ", h(NumberInput, { value: d.classifier.timeout_s, min: 1, max: 60, step: 0.5, onChange: function (v) { set("classifier", Object.assign({}, d.classifier, { timeout_s: v })); } })) : null)),
        h(Field, { id: "poly-hints", label: "Channel hints", help: "Turns from these platforms take this route and skip the classifier." },
          h(Hints, { id: "poly-hints", value: d.channel_hints, platforms: r.platforms, routes: routeNames, itemLabel: "Route", onChange: function (v) { set("channel_hints", v); } })));
    } });
}

POLY.settingsSections.push({ id: "routes", label: "Routes", order: 10, Component: RoutesSettings });
