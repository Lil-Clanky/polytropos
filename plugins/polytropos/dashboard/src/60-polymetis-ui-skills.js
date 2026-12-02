// --- Polymetis: the skills, a part of the Polymetis view (54-view-skills.js), and the skills no turn loaded, which
// the report and the card under Hermes's Skills page (73) show. Per skill: how often it was a candidate, tipped and
// loaded, its scores, Pin and Block, checked against the skill index [101]. [94] Every skill Hermes has joins in
// through Hermes's own client (SDK.api), with Turn off in Hermes and its SKILL.md, before Polymetis saved an index.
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

/** Hermes's own list of this profile's skills, [{name, description, category, enabled}], through its client (it adds
    the profile): { can, list, error, reload }. `can` is false without SDK.api.getSkills; `list` is null until it
    answers. Nothing is asked while `on` is false. */
function PmUseHermesSkills(on) {
  const can = !!(SDK.api && typeof SDK.api.getSkills === "function");
  const [got, setGot] = useState({ list: null, error: null });
  const [asked, setAsked] = useState(0);
  useEffect(function () {
    if (!can || !on) return undefined;
    let alive = true;
    SDK.api.getSkills().then(function (list) {
      if (alive) setGot({ list: PmList(list).filter(function (k) { return k && typeof k.name === "string" && k.name; }), error: null });
    }, function (e) { if (alive) setGot(function (g) { return { list: g.list, error: problem(e) }; }); });
    return function () { alive = false; };
  }, [can, on, asked]);
  return { can: can, list: got.list, error: got.error, reload: function () { setAsked(function (n) { return n + 1; }); } };
}

/** The names Polymetis can rank: once Hermes's list is known, the skills Hermes has on, which the index it sends holds;
    before that, the names of the index Polymetis saved. */
function PmKnownSkills(index, hermes) {
  if (!hermes) return PmNames(index);
  return PmList(hermes).filter(function (k) { return k.enabled !== false; }).map(function (k) { return k.name; }).sort();
}

/** Turn a skill on or off in Hermes for this profile, through Hermes's own client. Resolves to "on", "off", or "kept"
    when Hermes keeps one of its essential skills on; rejects when Hermes refused. A recheck that fails skips only the
    check for an essential skill: the skill is off then. */
function PmToggleSkill(name, on) {
  return SDK.api.toggleSkill(name, on).then(function () {
    if (on || typeof SDK.api.getSkills !== "function") return on ? "on" : "off";
    return SDK.api.getSkills().then(function (skills) {
      return PmList(skills).some(function (k) { return k && k.name === name && k.enabled; }) ? "kept" : "off";
    }, function () { return "off"; });
  });
}

/** The server's rows (the saved index, pins and blocks, with the log's counts) joined by name with Hermes's list, so
    every skill Hermes has gets a row. `hermes` on a row: "on" or "off" in Hermes, absent when Hermes does not list it. */
function PmMergeSkills(rows, hermes) {
  const by = {};
  PmList(rows).forEach(function (k) { if (k && typeof k.name === "string") by[k.name] = Object.assign({}, k); });
  PmList(hermes).forEach(function (k) {
    const row = by[k.name] || (by[k.name] = { name: k.name, in_index: false, pinned: false, blocked: false, disabled_in_hermes: [],
      candidate: 0, tipped: 0, would_tip: 0, loaded: 0, last_loaded: null, scores: [] });
    row.category = row.category || (typeof k.category === "string" ? k.category : "");
    row.description = row.description || (typeof k.description === "string" ? k.description : "");
    row.hermes = k.enabled === false ? "off" : "on";
  });
  return Object.keys(by).map(function (n) { return by[n]; });
}

/** What is off about a skill, as badges in words: pinned, blocked, a pin without effect, a name Polymetis cannot rank,
    and off in Hermes. `listed`: Hermes's list is known, so a name it lacks is no skill at all. */
function PmSkillMarks(k, listed) {
  // Hermes's own list is the fresher: the index it sends holds the skills it has on, and a name it lacks is no skill
  const known = listed ? k.hermes === "on" : k.in_index, named = listed ? !!k.hermes : k.in_index;
  const off = k.hermes ? (k.hermes === "off" ? ["*"] : []).concat(PmList(k.disabled_in_hermes).filter(function (p) { return p !== "*"; }))
    : PmList(k.disabled_in_hermes);
  return [
    k.pinned ? h(Badge, { key: "pin", tone: "local" }, "pinned") : null,
    k.blocked ? h(Badge, { key: "block", tone: "bad" }, "blocked") : null,
    k.pinned && (k.blocked || !known) ? h(Badge, { key: "nopin", tone: "warn", title: k.blocked ? "It is blocked too, and a block wins over a pin."
      : k.hermes === "off" ? "Hermes has it off, so no request lists it." : "Polymetis keeps only pins its skill index has." }, "pin has no effect") : null,
    (k.pinned || k.blocked) && !named ? h(Badge, { key: "index", tone: "warn", title: "Polymetis ignores a pin or block of a name its skill index lacks. Check the name." },
      listed ? "no such skill in Hermes" : "not in the skill index") : null,
    off.length ? h(Badge, { key: "hermes", tone: "plain" }, off.indexOf("*") >= 0 ? "off in Hermes" : "off in Hermes on " + off.join(", ")) : null,
  ];
}

/** A skill's SKILL.md, read through Hermes's own client when it opens. */
function PmSkillDoc(props) {
  const [doc, setDoc] = useState({ data: null, error: null });
  const [asked, setAsked] = useState(0);
  useEffect(function () {
    let alive = true;
    setDoc({ data: null, error: null });
    SDK.api.getSkillContent(props.name).then(function (d) { if (alive) setDoc({ data: d || {}, error: null }); },
      function (e) { if (alive) setDoc({ data: null, error: problem(e) }); });
    return function () { alive = false; };
  }, [props.name, asked]);
  if (doc.error) return h(ErrorState, { error: doc.error, title: "Could not read the SKILL.md of " + props.name, onRetry: function () { setAsked(asked + 1); } });
  if (!doc.data) return h(Skeleton, { lines: 4, label: "Reading the SKILL.md of " + props.name });
  const text = typeof doc.data.content === "string" ? doc.data.content : "";
  return h("div", { className: "poly-stack poly-pm-skilldoc" },
    typeof doc.data.path === "string" && doc.data.path ? h("p", { className: "poly-muted poly-small" }, "In ", h("code", { className: "poly-mono" }, doc.data.path)) : null,
    text.trim() ? h("pre", { className: "poly-pm-skillmd", tabIndex: 0, "aria-label": "The SKILL.md of " + props.name }, text)
      : h("p", { className: "poly-muted" }, "This SKILL.md is empty."));
}

function PmSkillTable(props) {
  const s = props.state, set = s.settings || {};
  const sk = usePoll("/polymetis/skills?days=" + props.days, 60000);
  const hermes = PmUseHermesSkills(true);
  const [find, setFind] = useState("");
  const [sort, setSort] = useState("loaded");
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(null);
  const [marks, setMarks] = useState({});  // name -> "busy", "kept" or "failed", while Hermes turns a skill on or off
  const [docs, setDocs] = useState({});  // name -> true while its SKILL.md shows
  const d = sk.data, listed = !!hermes.list;
  const toggles = hermes.can && typeof SDK.api.toggleSkill === "function";
  const reads = !!(SDK.api && typeof SDK.api.getSkillContent === "function");
  function change(key, name, on) {
    const list = PmNames(set[key]);
    setBusy(key + ":" + name);
    PmSave({ [key]: on ? list.concat([name]) : list.filter(function (n) { return n !== name; }) }).then(function () { setBusy(null); sk.reload(); });
  }
  function mark(name, value) { setMarks(function (m) { return Object.assign({}, m, { [name]: value }); }); }
  function turn(name, on) {
    mark(name, "busy");
    PmToggleSkill(name, on).then(function (now) {
      mark(name, now === "kept" ? "kept" : undefined);
      notify(now === "kept" ? "Hermes keeps " + name + " on: it is one of its essential skills" : name + (on ? ": on in Hermes" : ": off in Hermes"), now === "kept" ? "error" : "success");
      hermes.reload();
      sk.reload();
    }, function (e) {
      mark(name, "failed");
      notify("Hermes could not turn " + name + (on ? " on: " : " off: ") + problem(e), "error");
    });
  }
  const skills = d ? PmMergeSkills(d.skills, hermes.list) : [];
  let body;
  if (!d) {
    body = sk.error ? h(ErrorState, { error: sk.error, title: "Could not read the skills", onRetry: sk.reload }) : h(Skeleton, { lines: 4, label: "Reading the skills" });
  } else if (!skills.length && hermes.can && !listed && !hermes.error) {
    body = h(Skeleton, { lines: 4, label: "Reading Hermes's skills" });
  } else if (!skills.length) {
    body = listed ? h(EmptyState, null, "Hermes has no skill in this profile, and no name is pinned or blocked.")
      : h(EmptyState, null, "No skill index saved yet. Polymetis saves the skills Hermes lists at a turn's first request, while log is on; the table fills from there.");
  } else {
    const text = find.trim().toLowerCase();
    const found = PmSorted(skills.filter(function (k) {
      return !text || (k.name + " " + (k.category || "") + " " + (k.description || "")).toLowerCase().indexOf(text) >= 0;
    }), sort);
    const rows = all || text ? found : found.slice(0, 25);
    body = h(React.Fragment, null,
      sk.error ? h(Problem, { text: "Could not read the skills again (" + sk.error + "). This shows the last answer." }) : null,
      found.length ? h(Table, { caption: "Skills, last " + PmCount(d.days, "day"), className: "poly-pm-skills",
        columns: ["Skill", "Candidate", "Tip sent", "Would tip", "Loaded", "Scores", "Last loaded", "Actions"] },
        rows.map(function (k) {
          const scores = PmList(k.scores), m = marks[k.name], open = !!docs[k.name];
          const docId = "poly-pm-doc-" + k.name.replace(/[^A-Za-z0-9_-]/g, "_");
          const on = k.hermes === "on";
          return h(React.Fragment, { key: k.name },
            h("tr", null,
              h("th", { scope: "row", className: "poly-pm-skill" },
                h("div", { className: "poly-inline" }, h("span", { className: "poly-mono" }, k.name), PmSkillMarks(k, listed)),
                k.description || k.category ? h("div", { className: "poly-muted poly-small poly-pm-desc" }, [k.category, k.description].filter(Boolean).join(" · ")) : null),
              h("td", null, PmNum(k.candidate, 0)), h("td", null, PmNum(k.tipped, 0)), h("td", null, PmNum(k.would_tip, 0)), h("td", null, PmNum(k.loaded, 0)),
              h("td", null, scores.length > 1 ? h(Sparkline, { values: scores, label: "Scores of " + k.name }) : scores.length ? PmNum(scores[0]) : h("span", { className: "poly-muted" }, "none")),
              h("td", null, k.last_loaded ? PmTime(k.last_loaded) : "never"),
              h("td", null, h("div", { className: "poly-pm-skill-actions" },
                h(Button, { variant: "ghost", disabled: !!busy, "aria-label": (k.pinned ? "Unpin " : "Pin ") + k.name, onClick: function () { change("pin", k.name, !k.pinned); } }, k.pinned ? "Unpin" : "Pin"),
                h(Button, { variant: "ghost", disabled: !!busy, "aria-label": (k.blocked ? "Unblock " : "Block ") + k.name, onClick: function () { change("block", k.name, !k.blocked); } }, k.blocked ? "Unblock" : "Block"),
                toggles && k.hermes ? m === "kept" ? h("span", { className: "poly-muted poly-small" }, "Hermes keeps it on: an essential skill")
                  : h(Button, { variant: "ghost", disabled: m === "busy", "aria-busy": m === "busy", "aria-label": (on ? "Turn off " : "Turn on ") + k.name + " in Hermes",
                    onClick: function () { turn(k.name, !on); } },
                    m === "busy" ? (on ? "Turning off…" : "Turning on…") : m === "failed" ? "Try again" : on ? "Turn off in Hermes" : "Turn on in Hermes") : null,
                reads && k.hermes ? h(Button, { variant: "ghost", "aria-expanded": open, "aria-controls": open ? docId : undefined,
                  "aria-label": (open ? "Hide" : "Show") + " SKILL.md of " + k.name,
                  onClick: function () { setDocs(Object.assign({}, docs, { [k.name]: !open })); } }, open ? "Hide SKILL.md" : "Show SKILL.md") : null,
                h(Button, { variant: "ghost", "aria-label": "Show the decisions with " + k.name, onClick: function () { props.onDecisions(k.name); } }, "Decisions")))),
            open ? h("tr", { className: "poly-row-map poly-pm-skilldoc-row" }, h("td", { colSpan: 8, id: docId }, h(PmSkillDoc, { name: k.name }))) : null);
        })) : h(EmptyState, null, "No skill matches “" + find.trim() + "”."),
      found.length > rows.length ? h("div", { className: "poly-more" }, h(Button, { onClick: function () { setAll(true); } }, "Show all " + PmCount(found.length, "skill"))) : null);
  }
  return h(Card, { title: "Skills", className: "poly-pm-skills-card" },
    h("p", { className: "poly-muted" }, (listed ? "Every skill Hermes has in this profile" : "Each skill of the index Polymetis saved") + ", and each name pinned or blocked, with the last " +
      PmCount(props.days, "day") + " of decisions. A pin ranks first and stays in a lean local request, but gets no tip below min_score; a block stops ranking, tips and lean " +
      "local requests, and wins over a pin. Hermes still lists both to cloud models; Turn off in Hermes takes a skill out of what Hermes lists to every model."),
    hermes.error ? h(ErrorState, { error: hermes.error, title: "Could not read Hermes's skills, so only Polymetis's own show", onRetry: hermes.reload }) : null,
    d && skills.length ? h("div", { className: "poly-pm-filters" },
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
    PmToggleSkill(name, on).then(function (now) {
      mark(name, now === "on" ? undefined : now);
      notify(now === "kept" ? "Hermes keeps " + name + " on: it is one of its essential skills" : name + (on ? ": on again in Hermes" : ": off in Hermes"), now === "kept" ? "error" : "success");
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
