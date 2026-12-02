// --- Polymetis: the skills, a part of the Polymetis view (54-view-skills.js), and the skills no turn loaded, which
// the report and the card under Hermes's Skills page (73) show. Per skill: how often it was a candidate, tipped and
// loaded, its scores, Pin and Block, checked against the skill index Polymetis saved [101].
// p2-polymetis-ui

const PM_SORTS = [["loaded", "Loaded most"], ["candidate", "Candidate most"], ["tipped", "Tipped most"], ["least", "Loaded least"], ["name", "Name"]];

function PmSorted(skills, by) {
  const list = skills.slice();
  function n(k, key) { return Number(k[key]) || 0; }
  list.sort(function (a, b) {
    if (by === "name") return a.name.localeCompare(b.name);
    const diff = by === "least" ? n(a, "loaded") - n(b, "loaded") || n(a, "candidate") - n(b, "candidate")
      : n(b, by) - n(a, by) || n(b, "candidate") - n(a, "candidate");
    return diff || a.name.localeCompare(b.name);
  });
  return list;
}

/** What is off about a skill, as badges in words: pinned, blocked, a pin without effect, a name the index lacks, and
    off in Hermes. */
function PmSkillMarks(k) {
  const off = PmList(k.disabled_in_hermes);
  return [
    k.pinned ? h(Badge, { key: "pin", tone: "local" }, "pinned") : null,
    k.blocked ? h(Badge, { key: "block", tone: "bad" }, "blocked") : null,
    k.pin_without_effect ? h(Badge, { key: "nopin", tone: "warn", title: k.blocked ? "It is blocked too, and a block wins over a pin." : "Polymetis keeps only pins its skill index has." }, "pin has no effect") : null,
    k.in_index === false ? h(Badge, { key: "index", tone: "warn", title: "Polymetis ignores a pin or block of a name its skill index lacks. Check the name." }, "not in the skill index") : null,
    off.length ? h(Badge, { key: "hermes", tone: "plain" }, off.indexOf("*") >= 0 ? "off in Hermes" : "off in Hermes on " + off.join(", ")) : null,
  ];
}

function PmSkillTable(props) {
  const s = props.state, set = s.settings || {};
  const sk = usePoll("/polymetis/skills?days=" + props.days, 60000);
  const [find, setFind] = useState("");
  const [sort, setSort] = useState("loaded");
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(null);
  const d = sk.data;
  function change(key, name, on) {
    const list = PmNames(set[key]);
    setBusy(key + ":" + name);
    PmSave({ [key]: on ? list.concat([name]) : list.filter(function (n) { return n !== name; }) }).then(function () { setBusy(null); sk.reload(); });
  }
  let body;
  if (!d) {
    body = sk.error ? h(ErrorState, { error: sk.error, title: "Could not read the skills", onRetry: sk.reload }) : h(Skeleton, { lines: 4, label: "Reading the skills" });
  } else if (!PmList(d.skills).length) {
    body = h(EmptyState, null, "No skill index saved yet. Polymetis saves the skills Hermes lists at a turn's first request, while log is on; the table fills from there.");
  } else {
    const text = find.trim().toLowerCase();
    const found = PmSorted(PmList(d.skills).filter(function (k) {
      return !text || (k.name + " " + (k.category || "") + " " + (k.description || "")).toLowerCase().indexOf(text) >= 0;
    }), sort);
    const rows = all || text ? found : found.slice(0, 25);
    body = h(React.Fragment, null,
      sk.error ? h(Problem, { text: "Could not read the skills again (" + sk.error + "). This shows the last answer." }) : null,
      found.length ? h(Table, { caption: "Skills, last " + PmCount(d.days, "day"), className: "poly-pm-skills",
        columns: ["Skill", "Candidate", "Tip sent", "Would tip", "Loaded", "Scores", "Last loaded", "Actions"] },
        rows.map(function (k) {
          const scores = PmList(k.scores);
          return h("tr", { key: k.name },
            h("th", { scope: "row", className: "poly-pm-skill" },
              h("div", { className: "poly-inline" }, h("span", { className: "poly-mono" }, k.name), PmSkillMarks(k)),
              k.description || k.category ? h("div", { className: "poly-muted poly-small poly-pm-desc" }, [k.category, k.description].filter(Boolean).join(" · ")) : null),
            h("td", null, PmNum(k.candidate, 0)), h("td", null, PmNum(k.tipped, 0)), h("td", null, PmNum(k.would_tip, 0)), h("td", null, PmNum(k.loaded, 0)),
            h("td", null, scores.length > 1 ? h(Sparkline, { values: scores, label: "Scores of " + k.name }) : scores.length ? PmNum(scores[0]) : h("span", { className: "poly-muted" }, "none")),
            h("td", null, k.last_loaded ? PmTime(k.last_loaded) : "never"),
            h("td", null, h("div", { className: "poly-pm-skill-actions" },
              h(Button, { variant: "ghost", disabled: !!busy, "aria-label": (k.pinned ? "Unpin " : "Pin ") + k.name, onClick: function () { change("pin", k.name, !k.pinned); } }, k.pinned ? "Unpin" : "Pin"),
              h(Button, { variant: "ghost", disabled: !!busy, "aria-label": (k.blocked ? "Unblock " : "Block ") + k.name, onClick: function () { change("block", k.name, !k.blocked); } }, k.blocked ? "Unblock" : "Block"),
              h(Button, { variant: "ghost", "aria-label": "Show the decisions with " + k.name, onClick: function () { props.onDecisions(k.name); } }, "Decisions"))));
        })) : h(EmptyState, null, "No skill matches “" + find.trim() + "”."),
      found.length > rows.length ? h("div", { className: "poly-more" }, h(Button, { onClick: function () { setAll(true); } }, "Show all " + PmCount(found.length, "skill"))) : null);
  }
  return h(Card, { title: "Skills", className: "poly-pm-skills-card" },
    h("p", { className: "poly-muted" }, "Each skill of the index Polymetis saved, with the last " + PmCount(props.days, "day") + " of decisions. A pin ranks first and stays in a lean local request, " +
      "but gets no tip below min_score; a block stops ranking, tips and lean local requests, and wins over a pin. Hermes still lists both to cloud models."),
    d && PmList(d.skills).length ? h("div", { className: "poly-pm-filters" },
      h("input", { id: "poly-pm-skill-find", type: "search", className: "poly-input", value: find, placeholder: "Find a skill", "aria-label": "Find a skill",
        onChange: function (e) { setFind(e.target.value); } }),
      h(Select, { id: "poly-pm-skill-sort", label: "Sort the skills", value: sort, options: PM_SORTS, onChange: setSort })) : null,
    body);
}

/** [87] The skills no turn loaded, by the rule of hermes polymetis report: once the log covers 14 days, the index's
    skills that no turn of the window loaded. Turning one off in Hermes takes it out of the skill index that Hermes
    sends; a block in Polymetis only stops Polymetis ranking and tipping it. */
function PmUnused(props) {
  const u = props.unused, set = (props.state && props.state.settings) || {};
  const [marks, setMarks] = useState({});  // name -> "busy", "off", "kept" or "failed"
  const [all, setAll] = useState(false);
  const hermes = !!(SDK.api && typeof SDK.api.toggleSkill === "function");
  if (u == null) return h("p", { className: "poly-muted" }, "Polymetis has no skill index yet, so it cannot tell which skills no turn loaded.");
  if (u.skills == null) {
    return h("p", { className: "poly-muted" }, "Polymetis's log covers " + PmCount(Math.floor(u.log_days || 0), "day") + "; this list needs " + PmNum(u.needs_days || 14, 0) +
      ", so a skill that is used now and then is not named too soon.");
  }
  if (!u.skills.length) return h("p", { className: "poly-muted" }, "Every skill in the index was loaded at least once in the last " + PmCount(props.days, "day") + ".");
  function mark(name, value) { setMarks(function (m) { return Object.assign({}, m, { [name]: value }); }); }
  function turn(name, on) {
    mark(name, "busy");
    SDK.api.toggleSkill(name, on).then(function () {
      return on || typeof SDK.api.getSkills !== "function" ? null : SDK.api.getSkills();
    }).then(function (skills) {
      const kept = !on && PmList(skills).some(function (k) { return k.name === name && k.enabled; });
      mark(name, on ? undefined : kept ? "kept" : "off");
      notify(kept ? "Hermes keeps " + name + " on: it is one of its essential skills" : name + (on ? ": on again in Hermes" : ": off in Hermes"), kept ? "error" : "success");
    }, function (e) {
      mark(name, on ? "off" : "failed");
      notify("Hermes could not turn " + name + (on ? " on: " : " off: ") + problem(e), "error");
    });
  }
  const blocked = PmNames(set.block), names = all ? u.skills : u.skills.slice(0, 30);
  return h("div", { className: "poly-stack poly-pm-unused" },
    h("p", null, "No turn loaded " + (u.skills.length === 1 ? "this skill" : "these " + PmNum(u.skills.length, 0) + " skills") + " in the last " + PmCount(props.days, "day") +
      ". Hermes still lists each one, with its description, in every request that carries its skill index. Turning one off in Hermes takes it out of that index; " +
      "a block in Polymetis only stops Polymetis ranking and tipping it."),
    hermes ? null : h(CopyCommand, { command: "hermes config edit", note: "list them under skills: disabled:, then start new chats" }),
    h("ul", { className: "poly-pm-unused-list" }, names.map(function (name) {
      const m = marks[name], isBlocked = blocked.indexOf(name) >= 0;
      return h("li", { key: name, className: "poly-pm-unused-item" },
        h("span", { className: "poly-mono" }, name),
        hermes && m === "off" ? h(React.Fragment, null, h(Badge, { tone: "plain" }, "off in Hermes"),
          h(Button, { variant: "ghost", "aria-label": "Turn " + name + " on again in Hermes", onClick: function () { turn(name, true); } }, "Undo")) : null,
        m === "kept" ? h("span", { className: "poly-muted poly-small" }, "Hermes keeps it on: an essential skill") : null,
        hermes && m !== "off" && m !== "kept" ? h(Button, { variant: "outline", disabled: m === "busy", "aria-busy": m === "busy", "aria-label": "Turn " + name + " off in Hermes",
          onClick: function () { turn(name, false); } }, m === "busy" ? "Turning off…" : m === "failed" ? "Try again" : "Turn off in Hermes") : null,
        isBlocked ? h(Badge, { tone: "bad" }, "blocked in Polymetis")
          : h(PmSaveButton, { variant: "ghost", label: "Block in Polymetis", name: "Block " + name + " in Polymetis", changes: { block: blocked.concat([name]) } }));
    })),
    names.length < u.skills.length ? h(Button, { onClick: function () { setAll(true); } }, "Show all " + PmCount(u.skills.length, "skill")) : null);
}
