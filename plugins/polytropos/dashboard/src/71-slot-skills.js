// --- the card on Hermes's Skills page [116]: Polymetis on or off, its modes and the level per platform, each saved
// at once through PUT /settings/polymetis, and the numbers of its report. Nothing without Polymetis in the profile.
// p2-polymetis-ui

function PmSkillsCard() {
  const st = usePoll("/polymetis/state", 15000), s = st.data, installed = !!(s && s.installed);
  const rep = usePoll(installed ? "/polymetis/report?days=30" : null, 60000);
  const acts = PmUseActions();
  const [pending, setPending] = useState(null);  // what is being saved, shown until the state has it
  if (!installed) return null;
  const set = Object.assign({}, s.settings || {}, pending || {}), apply = PmList(set.apply);
  function save(changes) {
    setPending(Object.assign({}, pending || {}, changes));
    PmSave(changes).then(function () { setPending(null); });
  }
  const sm = rep.data && rep.data.summary, tips = (sm && sm.tips) || {}, unused = sm && sm.unused && sm.unused.skills;
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polymetis skill choices", className: "poly-pm-slot",
    extra: h(ViewLink, { view: "skills" }, "Open Polymetis ", h(Icon, { name: "arrow" })) },
    h("div", { className: "poly-pm-onoff" },
      h(StatusDot, { state: s.enabled ? "ok" : "off" }),
      h("div", { className: "poly-pm-onoff-text" }, h("strong", null, s.enabled ? PM_MODE_LINE[s.mode] || "On" : "Off in this profile"),
        h("p", { className: "poly-muted poly-small" }, s.enabled ? "It ranks the skills for each turn by the words of the message." : "Hermes does not load it: it decides, logs and changes nothing.")),
      h(PmAction, { key: s.enabled ? "off" : "on", acts: acts, id: s.enabled ? "polymetis.disable" : "polymetis.enable", label: s.enabled ? "Turn off" : "Turn on", variant: "outline" })),
    h("div", { className: "poly-pm-slot-modes" },
      h("label", { className: "poly-pm-switch-row", htmlFor: "poly-pm-slot-tips" },
        h(Switch, { id: "poly-pm-slot-tips", on: apply.indexOf("tips") >= 0, disabled: !!pending, onChange: function (v) { save({ apply: PmApply(apply, "tips", v) }); } }),
        h("span", null, "Tips", h("span", { className: "poly-muted poly-small" }, " for every model"))),
      h("label", { className: "poly-pm-switch-row", htmlFor: "poly-pm-slot-local" },
        h(Switch, { id: "poly-pm-slot-local", on: apply.indexOf("local_tools") >= 0, disabled: !!pending, onChange: function (v) { save({ apply: PmApply(apply, "local_tools", v) }); } }),
        h("span", null, "Smaller local requests", h("span", { className: "poly-muted poly-small" }, " through the Polytropos router"))),
      h("p", { className: "poly-muted poly-small" }, apply.length ? "Both count from the next turn." : "Both off: Polymetis only watches. Each switch counts from the next turn.")),
    h(Field, { id: "poly-pm-slot-levels", label: "Level per platform", help: "From the next session. It changes requests only while smaller local requests are on; none also means no tips." },
      h(PmLevels, { id: "poly-pm-slot-levels", value: set.platform_levels, platforms: PmPlatforms(s, []), levels: PmList(s.levels), disabled: !!pending,
        onChange: function (v) { save({ platform_levels: v }); } })),
    sm && sm.turns ? h("div", { className: "poly-stats" },
      h(Stat, { value: sm.turns, label: "turns, last 30 days" }),
      h(Stat, { value: tips.sent ? PmPercent(tips.loaded_with_tip / tips.sent) : "no tip sent", label: "of the turns with a tip sent loaded a skill it named" }),
      h(Stat, { value: Array.isArray(unused) ? unused.length : "not yet", label: "skills no turn loaded" })) : null));
}

POLY.slots.push({ slot: "skills:top", Component: PmSkillsCard });
