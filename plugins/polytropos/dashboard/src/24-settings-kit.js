// --- the settings kit: fields, editable lists, and the card that keeps a draft and saves one section

/** A setting: its label names the control with the same id, and its help and error describe it. */
function Field(props) {
  const help = props.id + "-help", error = props.id + "-error";
  const describedBy = [props.help ? help : null, props.error ? error : null].filter(Boolean).join(" ") || undefined;
  return h("div", { className: "poly-field" },
    h("div", { className: "poly-field-text" },
      h("label", { className: "poly-field-label", htmlFor: props.id }, props.label),
      props.help ? h("div", { id: help, className: "poly-field-help" }, props.help) : null,
      props.error ? h("div", { id: error, className: "poly-field-error", role: "alert" }, props.error) : null),
    h("div", { className: "poly-field-control" }, React.Children.map(props.children, function (child) {
      return React.isValidElement(child) ? React.cloneElement(child, { "aria-describedby": describedBy }) : child;
    })));
}

function NumberInput(props) {
  return h("input", { id: props.id, type: "number", className: "poly-input poly-input-num", value: props.value == null ? "" : props.value,
    min: props.min, max: props.max, step: props.step || 1, disabled: props.disabled, "aria-label": props.label,
    "aria-describedby": props["aria-describedby"],
    onChange: function (e) { const v = e.target.value; props.onChange(v === "" ? null : Number(v)); } });
}

/** A list whose rows slide to their new place when the order changes (FLIP). JS measures and sets where a row came
    from (--poly-flip and a class); the CSS transition takes it home, and reduced motion turns that off. */
function useFlip(keys) {
  const refs = useRef({}), last = useRef({});
  useLayoutEffect(function () {
    const now = {};
    Object.keys(refs.current).forEach(function (k) { const el = refs.current[k]; if (el) now[k] = el.getBoundingClientRect().top; });
    Object.keys(now).forEach(function (k) {
      const el = refs.current[k], before = last.current[k];
      if (before != null && before !== now[k]) {
        el.style.setProperty("--poly-flip", before - now[k] + "px");
        el.classList.add("poly-flip-from");
        void el.offsetHeight;  // the browser takes the old place first, so the slide has a start
        el.classList.remove("poly-flip-from");
      }
    });
    last.current = now;
  }, [keys.join("|")]);
  return function (k) { return function (el) { refs.current[k] = el; }; };
}

/** Whether a slot ("upstream/model") runs on this machine: its upstream is local, and it is not one of Ollama's cloud
    models. `upstreams` is GET /settings's router.upstreams. */
function slotIsLocal(upstreams, slot) {
  const up = (upstreams || []).filter(function (u) { return u.name === upstreamOf(slot); })[0];
  return !!(up && up.local) && !/(^|[:-])cloud$/.test(modelOf(slot));
}

function RouteList(props) {
  const slots = props.slots, local = props.isLocal;
  const ref = useFlip(slots);
  const [adding, setAdding] = useState("");
  const free = props.options.filter(function (o) { return slots.indexOf(o) < 0; });
  function move(i, by) {
    const next = slots.slice(), j = i + by;
    if (j < 0 || j >= next.length) return;
    const t = next[i]; next[i] = next[j]; next[j] = t;
    props.onChange(next);
  }
  return h("div", { className: "poly-route" },
    h("div", { className: "poly-route-head" }, h("strong", null, props.name), h("span", { className: "poly-muted" }, props.name === "simple" ? " then the models of complex" : "")),
    h("ol", { className: "poly-route-list" }, slots.map(function (s, i) {
      return h("li", { key: s, ref: ref(s), className: "poly-route-item" },
        h("span", { className: "poly-route-n" }, i + 1),
        h(Where, { local: local(s) }),
        h("span", { className: "poly-mono poly-route-slot" }, s),
        h("span", { className: "poly-route-buttons" },
          h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Move " + s + " up", disabled: i === 0, onClick: function () { move(i, -1); } }, "↑"),
          h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Move " + s + " down", disabled: i === slots.length - 1, onClick: function () { move(i, 1); } }, "↓"),
          h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Remove " + s, disabled: slots.length === 1, onClick: function () { props.onChange(slots.filter(function (x) { return x !== s; })); } }, "×")));
    })),
    free.length ? h("div", { className: "poly-route-add" },
      h(Select, { value: adding, label: "Model to add to " + props.name, placeholder: "Add a model…", options: free, onChange: setAdding }),
      h(Button, { disabled: !adding, onClick: function () { props.onChange(slots.concat([adding])); setAdding(""); } }, "Add")) : null);
}

function Chips(props) {
  const [text, setText] = useState("");
  const id = "poly-chips-" + props.name;
  function add() { const v = text.trim(); if (v && props.value.indexOf(v) < 0) props.onChange(props.value.concat([v])); setText(""); }
  return h("div", { className: "poly-chipedit" },
    h("ul", { className: "poly-chiplist" }, props.value.map(function (v) {
      return h("li", { key: v }, h("span", { className: "poly-chipedit-item" }, v,
        h("button", { type: "button", "aria-label": "Remove " + v, onClick: function () { props.onChange(props.value.filter(function (x) { return x !== v; })); } }, "×")));
    })),
    h("div", { className: "poly-route-add" },
      h("input", { id: props.id, className: "poly-input", list: id, value: text, placeholder: props.placeholder || "Add…",
        "aria-label": props.label, "aria-describedby": props["aria-describedby"],
        onChange: function (e) { setText(e.target.value); }, onKeyDown: function (e) { if (e.key === "Enter") { e.preventDefault(); add(); } } }),
      props.suggestions ? h("datalist", { id: id }, props.suggestions.map(function (s) { return h("option", { key: s, value: s }); })) : null,
      h(Button, { disabled: !text.trim(), onClick: add }, "Add")));
}

/** A route or a level per platform: a select per platform, each named by Hermes's label, and a select to add one.
    platforms: [{name, label}] (a plain name is its own label); the keys stay the raw names. */
function Hints(props) {
  const entries = Object.entries(props.value || {}), labels = {};
  const [platform, setPlatform] = useState("");
  const known = (props.platforms || []).map(function (p) { return typeof p === "string" ? { name: p, label: p } : p; });
  known.forEach(function (p) { labels[p.name] = p.label || p.name; });
  const free = known.filter(function (p) { return !(p.name in (props.value || {})); });
  function name(k) { return labels[k] || k; }
  function update(k, v) { const n = Object.assign({}, props.value); if (v == null) delete n[k]; else n[k] = v; props.onChange(n); }
  return h("div", { className: "poly-hints" },
    entries.map(function (e) {
      return h("div", { key: e[0], className: "poly-hint" },
        h("span", null, name(e[0]), name(e[0]) !== e[0] ? h("span", { className: "poly-muted poly-mono" }, " " + e[0]) : null),
        h(Select, { value: e[1], options: props.routes, label: props.itemLabel + " for " + name(e[0]), onChange: function (v) { update(e[0], v); } }),
        h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Remove " + name(e[0]), onClick: function () { update(e[0], null); } }, "×"));
    }),
    h("div", { className: "poly-route-add" },
      h(Select, { id: props.id, value: platform, label: "Platform to add", placeholder: "Add a platform…",
        options: free.map(function (p) { return [p.name, name(p.name) !== p.name ? name(p.name) + " (" + p.name + ")" : p.name]; }),
        "aria-describedby": props["aria-describedby"], onChange: setPlatform }),
      h(Button, { disabled: !platform, onClick: function () { update(platform, props.routes[0]); setPlatform(""); } }, "Add")));
}

/** JSON with its keys sorted, so two values compare equal whatever order the server sent their keys in. */
function stable(value) {
  return JSON.stringify(value, function (k, v) {
    return v && typeof v === "object" && !Array.isArray(v) ? Object.keys(v).sort().reduce(function (o, key) { o[key] = v[key]; return o; }, {}) : v;
  });
}

// Drafts: a settings card keeps its unsaved edits here, per profile, so they survive a switch of view. A reload or a
// closed tab would lose them, so the browser asks first while there are any. Hermes runs the bundle again on every
// switch of profile, so the store lives on window: a new run finds the drafts and the one leave guard of the last.
const drafts = window.__polytroposDrafts || (window.__polytroposDrafts = { map: {}, subs: new Set(), guarded: false });

function draftKey(id) { return (new URLSearchParams(location.search).get("profile") || "") + "\n" + id; }

/** Keep `entry` ({ draft, base, label }) as the card's draft, or drop it (null). */
function keepDraft(id, entry) {
  const key = draftKey(id), had = key in drafts.map;
  if (entry) drafts.map[key] = entry; else delete drafts.map[key];
  if (!drafts.guarded) {
    drafts.guarded = true;
    window.addEventListener("beforeunload", function (e) {
      if (Object.keys(drafts.map).length) { e.preventDefault(); e.returnValue = ""; }
    });
  }
  if (had !== !!entry) drafts.subs.forEach(function (f) { f(); });
}

/** The titles of the cards with unsaved edits in this profile; the component renders again when they change. */
function useDrafts() {
  const [, bump] = useState(0);
  useEffect(function () {
    function changed() { bump(function (n) { return n + 1; }); }
    drafts.subs.add(changed);
    return function () { drafts.subs.delete(changed); };
  }, []);
  const prefix = draftKey("");
  return Object.keys(drafts.map).filter(function (k) { return k.indexOf(prefix) === 0; }).map(function (k) { return drafts.map[k].label; });
}

/** One settings card. It keeps its draft across views (by `id`), saves only the keys that changed to `section`, and
    says saving and saved. `render(draft, set, badField)` draws the fields. */
function SettingsCard(props) {
  const kept = useMemo(function () { return drafts.map[draftKey(props.id)] || null; }, []);
  const [draft, setDraft] = useState(kept ? kept.draft : props.values);
  const [state, setState] = useState({ phase: "idle", error: null, field: null });
  const base = useRef(kept ? kept.base : stable(props.values));
  const saved = useRef({});
  const values = stable(props.values);
  useEffect(function () {  // new values from the server: take them, except the keys edited here and not saved yet
    const before = JSON.parse(base.current), justSaved = saved.current;
    setDraft(function (d) {
      const next = Object.assign({}, props.values);
      Object.keys(d).forEach(function (k) { if (!(k in justSaved) && stable(d[k]) !== stable(before[k])) next[k] = d[k]; });
      return next;
    });
    base.current = values;
    saved.current = {};
  }, [values]);
  const dirty = stable(draft) !== base.current;
  useEffect(function () { keepDraft(props.id, dirty ? { draft: draft, base: base.current, label: props.title } : null); }, [draft, dirty]);
  function set(key, value) {
    setDraft(function (d) { const n = Object.assign({}, d); n[key] = value; return n; });
    if (state.phase === "saved") setState({ phase: "idle", error: null, field: null });
  }
  function save() {
    const before = JSON.parse(base.current), changed = {};
    Object.keys(draft).forEach(function (k) { if (stable(draft[k]) !== stable(before[k])) changed[k] = draft[k]; });
    setState({ phase: "saving", error: null, field: null });
    send("PUT", "/settings/" + props.section, changed).then(function (res) {
      saved.current = changed;  // these take the server's form, which may differ from what was typed
      setState({ phase: "saved", error: null, field: null });
      notify(props.title + ": saved", "success");
      props.onSaved(res.view);
    }, function (e) {
      const body = errorBody(e), detail = body && typeof body.detail === "object" ? body.detail : null;
      setState({ phase: "idle", error: problem(e), field: detail && detail.field });
    });
  }
  return h(Card, { title: props.title, className: "poly-settings-card" + (dirty ? " poly-dirty" : ""),
    extra: h("span", { className: "poly-applies" }, dirty ? h("strong", { className: "poly-unsaved" }, "Not saved · ") : null, props.applies) },
    props.render(draft, set, state.field),
    h(Problem, { text: state.error }),
    h("div", { className: "poly-save-row" },
      h(Button, { variant: "primary", className: "poly-save" + (state.phase === "saved" ? " poly-save-done" : ""), disabled: !dirty || state.phase === "saving", onClick: save, "aria-live": "polite" },
        state.phase === "saving" ? "Saving…" : state.phase === "saved" && !dirty ? h("span", { className: "poly-check" }, "✓ Saved") : "Save"),
      h(Button, { variant: "ghost", disabled: !dirty || state.phase === "saving", onClick: function () { setDraft(JSON.parse(base.current)); setState({ phase: "idle", error: null, field: null }); } }, "Revert")));
}
