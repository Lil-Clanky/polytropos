// --- settings section: the routes, the default route, the classifier and the channel hints. The lists offer only the
// models that can answer now: a local one that fits this machine, and a cloud one FreeLLMAPI calls ready [32] [74].

const LmPseudo = ["auto", "auto:fast", "auto:smart"];  // FreeLLMAPI takes all three, and lists only auto

function LmRoutesSettings(props) {
  const r = props.data.router || {}, rv = r.values;
  const local = usePoll(rv ? "/local-models" : null, 30000);
  const cloud = usePoll(rv ? "/cloud-models?all=true" : null, 60000);  // all: a route's model that cannot answer says why
  if (!rv) return null;
  const usable = LmUsable(r, local, cloud);
  function isLocal(slot) { return slotIsLocal(r.upstreams, slot); }
  const routeNames = Object.keys(rv.routes || {});
  return h(SettingsCard, { id: "routes", section: "router", title: "Routes", applies: "From the next turn", onSaved: props.onSaved,
    values: { routes: rv.routes, default_route: rv.default_route, channel_hints: rv.channel_hints, classifier: rv.classifier },
    render: function (d, set, bad) {
      const model = d.classifier ? d.classifier.model : "";
      return h("div", { className: "poly-form" },
        usable.note ? h("p", { className: "poly-muted poly-lm-note", role: "status" }, usable.note) : null,
        h("div", { className: "poly-routes" }, Object.keys(d.routes).map(function (name) {
          return h(LmRouteList, { key: name, name: name, slots: d.routes[name], usable: usable, isLocal: isLocal,
            onChange: function (next) { const routes = Object.assign({}, d.routes); routes[name] = next; set("routes", routes); } });
        })),
        h(LmPseudoHelp),
        h(Field, { id: "poly-default-route", label: "Default route", help: "When the classifier is off or gives no answer.", error: bad === "default_route" ? "Pick a route that exists" : null },
          h(Select, { id: "poly-default-route", value: d.default_route, options: routeNames, onChange: function (v) { set("default_route", v); } })),
        h(Field, { id: "poly-classifier", label: "Classifier", help: "Picks simple or complex per turn. A cloud classifier sees up to 2,000 characters of the message, never its recalled memory." },
          h("div", { className: "poly-inline" },
            h(LmSlotSelect, { id: "poly-classifier", value: model, first: "Off: always the default route", groups: LmWith(usable.groups, model),
              onChange: function (v) { set("classifier", v ? { model: v, max_tokens: d.classifier ? d.classifier.max_tokens : 16, timeout_s: d.classifier ? d.classifier.timeout_s : 8 } : null); } }),
            usable.info[model] ? h(Badge, { tone: "warn" }, usable.info[model]) : null,
            d.classifier ? h("label", { className: "poly-inline-label" }, "timeout s ", h(NumberInput, { value: d.classifier.timeout_s, min: 1, max: 60, step: 0.5, onChange: function (v) { set("classifier", Object.assign({}, d.classifier, { timeout_s: v })); } })) : null)),
        h(Field, { id: "poly-hints", label: "Channel hints", help: "Turns from these platforms take this route and skip the classifier." },
          h(Hints, { id: "poly-hints", value: d.channel_hints, platforms: r.platforms, routes: routeNames, itemLabel: "Route", onChange: function (v) { set("channel_hints", v); } })));
    } });
}

/** What a route can use now, grouped for a select ([[label, [[slot, text]]]]), and why each other known model cannot
    answer (info: slot -> words). Until both boards answer, every model the router knows, with a note that says so. */
function LmUsable(r, local, cloud) {
  const ld = local.data, cd = cloud.data, here = [], away = [], others = [], info = {};
  if (!ld || !cd) {
    (r.slots || []).forEach(function (s) { (slotIsLocal(r.upstreams, s) ? here : away).push([s, s]); });
    const failed = local.error || cloud.error, all = ", so the lists hold every model the router knows.";
    return { groups: [["On this machine", here], ["Cloud models", away]], info: info,
      note: local.missing || cloud.missing ? "This server cannot tell which models can answer" + all
        : failed ? "Could not check which models can answer (" + failed + ")" + all : "Checking which models can answer now…" };
  }
  (ld.models || []).forEach(function (m) {
    if (!m.slot) return;
    const why = m.embedding ? "embeddings only" : m.fits === false ? "too big for this machine" : null;
    if (why) info[m.slot] = why;
    else (m.cloud ? away : here).push([m.slot, m.slot + (m.tools === "fail" ? ", failed the tool check" : "")]);
  });
  (cd.models || []).forEach(function (c) {
    if (!c.ready) info[c.slot] = (LmStatus[c.status] || [null, "cannot answer now"])[1];
    else if (c.kind === "model") away.push([c.slot, c.slot + (c.small ? ", window under 64k" : "") + (c.tools === false ? ", no tool calls" : "")]);
    else if (c.kind === "router" && LmPseudo.indexOf(c.id) < 0) others.push([c.slot, c.slot]);
  });
  const fl = (r.upstreams || []).some(function (u) { return u.name === "freellmapi"; });
  const routers = (fl ? LmPseudo.map(function (id) { const s = "freellmapi/" + id; return [s, s + (info[s] ? ", " + info[s] : "")]; }) : []).concat(others);
  // an upstream neither board covers, such as one written by hand: its models stay offered, unjudged
  const covered = { freellmapi: true }, rest = [];
  (ld.runtimes || []).forEach(function (rt) { if (rt.upstream) covered[rt.upstream] = true; });
  (r.slots || []).forEach(function (s) { if (!covered[upstreamOf(s)]) rest.push([s, s]); });
  return { groups: [["On this machine", here], ["FreeLLMAPI's routers", routers], ["Cloud models", away], ["Other upstreams", rest]], info: info,
    note: cd.available ? null : "FreeLLMAPI does not answer (" + cd.reason + "), so only its routers are offered from it." };
}

/** The groups with `value` added when none holds it, so a select still shows a saved model that cannot answer now. */
function LmWith(groups, value) {
  const known = !value || groups.some(function (g) { return g[1].some(function (o) { return o[0] === value; }); });
  return known ? groups : groups.concat([["Cannot answer now", [[value, value]]]]);
}

/** A native select of models in groups. `first` is an option with the value "". */
function LmSlotSelect(props) {
  return h("select", { id: props.id, ref: props.inputRef, className: "poly-input poly-select", value: props.value, "aria-label": props.label,
    "aria-describedby": props["aria-describedby"], onChange: function (e) { props.onChange(e.target.value); } },
    props.first ? h("option", { value: "" }, props.first) : null,
    props.groups.map(function (g) {
      return g[1].length ? h("optgroup", { key: g[0], label: g[0] }, g[1].map(function (o) { return h("option", { key: o[0], value: o[0] }, o[1]); })) : null;
    }));
}

/** One route: its models in the order the router tries them, each with up, down and remove buttons, and a select to
    add one that can answer. A moved model slides to its new place (FLIP; reduced motion turns it off), the focus stays
    on the button that moved it, and screen readers hear where it went. */
function LmRouteList(props) {
  const slots = props.slots, usable = props.usable;
  const flip = useFlip(slots);
  const controls = useRef({}), refocus = useRef(null);
  const [adding, setAdding] = useState("");
  const [said, setSaid] = useState("");
  useEffect(function () {  // React may move the focused row in the page, or turn its button off: focus comes back here
    const key = refocus.current, el = key && controls.current[key];
    refocus.current = null;
    if (el && el.focus) el.focus();
  });
  function control(key) { return function (el) { controls.current[key] = el; }; }
  function change(next, focus, words) { refocus.current = focus; setSaid(words); props.onChange(next); }
  function move(i, by) {
    const j = i + by, next = slots.slice();
    if (j < 0 || j >= slots.length) return;
    next[i] = slots[j];
    next[j] = slots[i];
    const same = by < 0 ? j > 0 : j < next.length - 1;  // the same button still works there, else the other one
    change(next, slots[i] + ((by < 0) === same ? "|up" : "|down"), slots[i] + " moved to place " + (j + 1) + " of " + next.length + " on " + props.name);
  }
  function remove(i) {
    const next = slots.filter(function (s, k) { return k !== i; });
    change(next, next.length > 1 ? next[Math.min(i, next.length - 1)] + "|remove" : "add", slots[i] + " removed from " + props.name);
  }
  function add() {
    if (!adding) return;
    change(slots.concat([adding]), "add", adding + " added to " + props.name + " in place " + (slots.length + 1));
    setAdding("");
  }
  const taken = {};
  slots.forEach(function (s) { taken[s] = true; });
  const groups = usable.groups.map(function (g) { return [g[0], g[1].filter(function (o) { return !taken[o[0]]; })]; });
  return h("div", { className: "poly-route" },
    h("div", { className: "poly-route-head" }, h("strong", null, props.name), h("span", { className: "poly-muted" }, props.name === "simple" ? " then the models of complex" : "")),
    h("ol", { className: "poly-route-list", "aria-label": "Models of " + props.name + ", tried in this order" }, slots.map(function (s, i) {
      const why = usable.info[s];
      return h("li", { key: s, ref: flip(s), className: "poly-route-item" + (why ? " poly-lm-unready" : "") },
        h("span", { className: "poly-route-n" }, i + 1),
        h(Where, { local: props.isLocal(s) }),
        h("span", { className: "poly-mono poly-route-slot" }, s),
        why ? h(Badge, { tone: "warn" }, why) : null,
        h("span", { className: "poly-route-buttons" },
          h("button", { type: "button", ref: control(s + "|up"), className: "poly-icon-btn", "aria-label": "Move " + s + " up", disabled: i === 0, onClick: function () { move(i, -1); } }, "↑"),
          h("button", { type: "button", ref: control(s + "|down"), className: "poly-icon-btn", "aria-label": "Move " + s + " down", disabled: i === slots.length - 1, onClick: function () { move(i, 1); } }, "↓"),
          h("button", { type: "button", ref: control(s + "|remove"), className: "poly-icon-btn", "aria-label": "Remove " + s + " from " + props.name, disabled: slots.length === 1, onClick: function () { remove(i); } }, "×")));
    })),
    groups.some(function (g) { return g[1].length; }) ? h("div", { className: "poly-route-add" },
      h(LmSlotSelect, { inputRef: control("add"), value: adding, label: "Model to add to " + props.name, first: "Add a model…", groups: groups, onChange: setAdding }),
      h(Button, { disabled: !adding, onClick: add, "aria-label": "Add the model to " + props.name }, "Add")) : null,
    h("span", { className: "poly-sr", "aria-live": "polite" }, said));
}

function LmPseudoHelp() {
  return h("details", { className: "poly-lm-pseudo" },
    h("summary", null, "What auto, auto:fast and auto:smart are"),
    h("dl", null, LmPseudo.concat(["fusion"]).map(function (id) {
      return h("div", { key: id }, h("dt", { className: "poly-mono" }, "freellmapi/" + id), h("dd", null, LmRouterText[id]));
    })),
    h("p", { className: "poly-muted" }, "They are not models: FreeLLMAPI picks a ready model for each request, so a route that ends with one keeps working while single models run out of quota. The lists offer only models that can answer now: a local one that fits this machine, and a cloud one FreeLLMAPI calls ready."));
}

POLY.settingsSections.push({ id: "routes", label: "Routes", order: 10, Component: LmRoutesSettings });
POLY.help.push({ view: "settings", term: "auto, auto:fast, auto:smart", text: "FreeLLMAPI's routers, not models: for each request FreeLLMAPI picks a ready model, from its fallback chain (auto), the fastest (auto:fast) or the most capable (auto:smart)." });
POLY.help.push({ view: "settings", term: "Cannot answer now", text: "A model on a route that would not answer today: a cloud model without a key or with its quota used up, or a local model too big for this machine. The router passes it over." });
