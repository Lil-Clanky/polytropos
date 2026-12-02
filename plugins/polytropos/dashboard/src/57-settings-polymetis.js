// --- Settings, Polymetis: its settings as Polymetis reads them, with help texts that say what each one changes, for
// which models and from when [86]; pins and blocks checked against the skill index [101]; levels for the platforms
// Hermes knows [96]. The experiment is set in the Polymetis view. Without Polymetis, the way to install it [102].
// p2-polymetis-ui

const PM_SETTING_KEYS = ["apply", "log", "min_score", "max_tips", "pin", "block", "local_tools", "platform_levels"];

/** The names of the tools Hermes has in this profile, through Hermes's own client; null while unknown. */
function PmUseTools() {
  const [tools, setTools] = useState(null);
  useEffect(function () {
    if (!SDK.api || typeof SDK.api.getToolsets !== "function") return undefined;
    let alive = true;
    SDK.api.getToolsets().then(function (sets) {
      const names = new Set();
      PmList(sets).forEach(function (t) { PmList(t && t.tools).forEach(function (n) { if (typeof n === "string") names.add(n); }); });
      if (alive && names.size) setTools(Array.from(names).sort());
    }, function () {});
    return function () { alive = false; };
  }, []);
  return tools;
}

/** The platforms for a level: those Hermes knows, with its labels, from the state; else the settings' own list. */
function PmPlatforms(state, fallback) {
  const known = state && PmList(state.platforms).length ? state.platforms : PmList(fallback).map(function (p) { return typeof p === "string" ? { name: p, label: p } : p; });
  return known.filter(function (p) { return p && typeof p.name === "string"; });
}

/** A level per platform: a select for each platform set, named by Hermes's label, and a select to add one. */
function PmLevels(props) {
  const value = PmMapping(props.value), labels = {};
  const [adding, setAdding] = useState("");
  props.platforms.forEach(function (p) { labels[p.name] = p.label || p.name; });
  const free = props.platforms.filter(function (p) { return !(p.name in value); });
  function update(k, v) { const n = Object.assign({}, value); if (v == null) delete n[k]; else n[k] = v; props.onChange(n); }
  function name(k) { return labels[k] || k; }
  return h("div", { className: "poly-hints" },
    Object.keys(value).map(function (k) {
      return h("div", { key: k, className: "poly-hint" }, h("span", null, name(k), name(k) !== k ? h("span", { className: "poly-muted poly-mono" }, " " + k) : null),
        h(Select, { value: value[k], options: props.levels, label: "Level for " + name(k), disabled: props.disabled, onChange: function (v) { update(k, v); } }),
        h("button", { type: "button", className: "poly-icon-btn", "aria-label": "Remove the level for " + name(k), disabled: props.disabled, onClick: function () { update(k, null); } }, "×"));
    }),
    h("div", { className: "poly-route-add" },
      h(Select, { id: props.id, value: adding, label: "Platform to add", placeholder: "Add a platform…", disabled: props.disabled, "aria-describedby": props["aria-describedby"],
        options: free.map(function (p) { return [p.name, labels[p.name] !== p.name ? labels[p.name] + " (" + p.name + ")" : p.name]; }), onChange: setAdding }),
      h(Button, { disabled: !adding || props.disabled, onClick: function () { update(adding, props.levels[0]); setAdding(""); } }, "Add")));
}

/** [101] Names Polymetis would ignore: not in its skill index, off in Hermes, or pinned and blocked at once. `known`:
    the names Polymetis can rank (PmKnownSkills); `hermes`: Hermes's own list, or null while unknown. */
function PmNameNotes(props) {
  const known = PmList(props.known), names = PmNames(props.names), hermes = PmList(props.hermes);
  const off = names.filter(function (n) { return known.indexOf(n) < 0 && hermes.some(function (k) { return k.name === n; }); });
  const unknown = known.length ? names.filter(function (n) { return known.indexOf(n) < 0 && off.indexOf(n) < 0; }) : [];
  const both = props.blocked ? names.filter(function (n) { return PmNames(props.blocked).indexOf(n) >= 0; }) : [];
  if (!unknown.length && !off.length && !both.length) return null;
  return h("div", { className: "poly-pm-name-notes" },
    unknown.length ? h("p", { className: "poly-pm-warn" }, "Not in the skill index, so Polymetis ignores " + (unknown.length === 1 ? "it" : "them") + ": " + unknown.join(", ") + ". Check the name.") : null,
    off.length ? h("p", { className: "poly-pm-warn" }, "Off in Hermes, so no request lists " + (off.length === 1 ? "it" : "them") + " and Polymetis ignores " + (off.length === 1 ? "it" : "them") + ": " + off.join(", ") + ".") : null,
    both.length ? h("p", { className: "poly-pm-warn" }, "Blocked too, and a block wins, so the pin has no effect: " + both.join(", ") + ".") : null);
}

function PmSettings(props) {
  const pm = props.data.polymetis;
  const installed = !!(pm && pm.installed);
  const st = usePoll(installed ? "/polymetis/state" : null, 60000), s = st.data;
  const tools = PmUseTools();
  const hermes = PmUseHermesSkills(installed).list, known = PmKnownSkills(pm && pm.skills, hermes);
  if (!installed) {
    return h(Card, { title: "Polymetis" },
      h(EmptyState, { action: h(ViewLink, { view: "skills" }, "Install it in the Polymetis view ", h(Icon, { name: "arrow" })) },
        "Polymetis is not installed in this profile, so it has no settings here. It chooses the skills for each turn: tips for every model, and smaller requests for local ones."));
  }
  const values = {};
  PM_SETTING_KEYS.forEach(function (k) { values[k] = pm.values[k]; });
  const platforms = PmPlatforms(s, pm.platforms), problems = PmList(s && s.problems).filter(function (p) { return p.source === "settings"; });
  const router = (s && s.router) || {}, defaults = (s && s.defaults) || {};
  return h(SettingsCard, { id: "polymetis", section: "polymetis", title: "Polymetis", applies: "From the next turn; pins and levels per platform from the next session",
    onSaved: props.onSaved, values: values,
    render: function (d, set, bad) {
      const apply = PmList(d.apply), localOn = apply.indexOf("local_tools") >= 0, tools0 = PmNames(d.local_tools);
      const typos = tools ? tools0.filter(function (n) { return tools.indexOf(n) < 0; }) : [];
      return h("div", { className: "poly-form" },
        problems.length ? h("div", { className: "poly-notes" }, problems.map(function (p, i) {
          return h("p", { key: i, className: "poly-note" }, h("strong", { className: "poly-mono" }, p.key), ": " + p.message);
        })) : null,
        h("p", { className: "poly-muted poly-small" }, "Both switches off is watch mode: Polymetis decides and logs each turn, and changes nothing a model gets. The experiment is set in the ",
          h(ViewLink, { view: "skills" }, "Polymetis view"), "."),
        h(Field, { id: "poly-apply-tips", label: "Tips", help: "A hint in the user's message that names up to max_tips skills scoring at least min_score. Every model gets it, cloud and local; only a local request that smaller local requests shape drops it." },
          h(Switch, { id: "poly-apply-tips", label: "Tips", on: apply.indexOf("tips") >= 0, onChange: function (v) { set("apply", PmApply(apply, "tips", v)); } })),
        h(Field, { id: "poly-apply-local", label: "Smaller requests for local models", help: "A request the Polytropos router sends to a local model keeps only the tools below, skill_view and the session's own skills, or no skill index at the level none. Cloud models get Hermes's request as it is." },
          h(Switch, { id: "poly-apply-local", label: "Smaller requests for local models", on: localOn, onChange: function (v) { set("apply", PmApply(apply, "local_tools", v)); } }),
          localOn && (router.installed === false || router.default === false) ? h("p", { className: "poly-pm-warn" }, router.installed === false
            ? "The Polytropos router is not installed in this profile, so this changes no request."
            : "The router is not this profile's default model, so no request goes through it and this changes nothing yet. The Polymetis view can make it the default.") : null),
        h(Field, { id: "poly-min-score", label: "min_score: the least score for a tip", error: bad === "min_score" ? "From 0 to 1000" : null,
          help: "Below it a turn gets no tip, and a new session starts at the level none, so its local requests carry no skills. Cloud models keep Hermes's whole index. Try a message in the Polymetis view to see the scale. Tips from the next turn, levels from the next session." },
          h(NumberInput, { id: "poly-min-score", value: d.min_score, min: 0, max: 1000, step: 0.5, onChange: function (v) { set("min_score", v); } })),
        h(Field, { id: "poly-max-tips", label: "max_tips: skills per tip", error: bad === "max_tips" ? "A whole number from 0 to 5" : null, help: "0 sends no tip, even with Tips on." },
          h(NumberInput, { id: "poly-max-tips", value: d.max_tips, min: 0, max: 5, onChange: function (v) { set("max_tips", v); } })),
        h(Field, { id: "poly-pin", label: "Pin", help: "A pinned skill ranks first and stays in a lean local request. It gets no tip below min_score, and changes nothing for cloud models. Ranking from the next turn, the local request from the next session." },
          h(Chips, { id: "poly-pin", name: "pin", label: "Skill to pin", value: PmNames(d.pin), suggestions: known, onChange: function (v) { set("pin", v); } }),
          h(PmNameNotes, { names: d.pin, known: known, hermes: hermes, blocked: d.block })),
        h(Field, { id: "poly-block", label: "Block", help: "A blocked skill is never ranked or tipped, and leaves lean local requests. Hermes still lists it to cloud models and in full requests; to drop it there, turn it off on Hermes's Skills page." },
          h(Chips, { id: "poly-block", name: "block", label: "Skill to block", value: PmNames(d.block), suggestions: known, onChange: function (v) { set("block", v); } }),
          h(PmNameNotes, { names: d.block, known: known, hermes: hermes })),
        h(Field, { id: "poly-local-tools", label: "Tools for local models", error: !tools0.length ? "Keep at least one tool: without one, a local model at lean or none can only answer in text." : bad === "local_tools" ? "Check these tool names" : null,
          help: "The tools a smaller local request keeps, besides skill_view. Only while smaller local requests are on." },
          h(Chips, { id: "poly-local-tools", name: "local_tools", label: "Tool", value: tools0, suggestions: tools, onChange: function (v) { set("local_tools", v); } }),
          typos.length ? h("p", { className: "poly-pm-warn" }, "Hermes has no tool by " + (typos.length === 1 ? "this name" : "these names") + " in this profile: " + typos.join(", ") + ". A local request leaves " + (typos.length === 1 ? "it" : "them") + " out.") : null,
          PmList(defaults.local_tools).length && stable(PmNames(defaults.local_tools)) !== stable(tools0) ? h(Button, { variant: "ghost", onClick: function () { set("local_tools", PmNames(defaults.local_tools)); } }, "Use the defaults") : null),
        h(Field, { id: "poly-levels", label: "Level per platform", help: "A level for every session on a platform, instead of the one its first turn earns: none, no skills and no tips; lean, the session's own skills; full, Hermes's whole index. It changes requests only while smaller local requests are on. From the next session." },
          h(PmLevels, { id: "poly-levels", value: d.platform_levels, platforms: platforms, levels: PmList(pm.levels), onChange: function (v) { set("platform_levels", v); } })),
        h(Field, { id: "poly-log", label: "Log the decisions", help: "Each turn's decision, in Polymetis's log on this machine: the Polymetis view and hermes polymetis report read it, and the skill index is saved with it. Off keeps what was logged." },
          h(Switch, { id: "poly-log", label: "Log the decisions", on: !!d.log, onChange: function (v) { set("log", v); } })));
    } });
}

POLY.settingsSections.push({ id: "polymetis", label: "Polymetis", order: 50, Component: PmSettings });
