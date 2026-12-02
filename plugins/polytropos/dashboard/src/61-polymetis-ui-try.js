// --- Polymetis: Try a message, a part of the Polymetis view (54-view-skills.js). Polymetis's own explain() ranks the
// skills for a message as a turn would, with the level and the tip it would give and the score scale [95], through
// POST /polymetis/explain. The message goes to this dashboard's server only, and it keeps nothing.
// p2-polymetis-ui

const PM_WHY = { tip: "in the tip", level_none: "no tip at the level none", below_min_score: "below min_score",
  below_half_of_best: "below half of the best", over_max_tips: "over max_tips" };

function PmTry(props) {
  const s = props.state, set = s.settings || {}, idx = s.index || {};
  const [text, setText] = useState("");
  const [platform, setPlatform] = useState("");
  const [min, setMin] = useState(null);
  const [max, setMax] = useState(null);
  const [run, setRun] = useState({ busy: false, result: null, error: null });
  const can = s.importable !== false;
  function rank() {
    const body = { message: text.trim() };
    if (platform) body.platform = platform;
    if (min != null) body.min_score = min;
    if (max != null) body.max_tips = max;
    setRun({ busy: true, result: run.result, error: null });
    post("/polymetis/explain", body).then(function (res) { setRun({ busy: false, result: res, error: null }); },
      function (e) { setRun({ busy: false, result: null, error: problem(e) }); });
  }
  const minBad = min != null && !(min >= 0 && min <= 1000) ? "From 0 to 1000" : null;
  const maxBad = max != null && !(max >= 0 && max <= 5 && max === Math.round(max)) ? "A whole number from 0 to 5" : null;
  return h(Card, { title: "Try a message", className: "poly-pm-try" },
    h("p", { className: "poly-muted" }, "Polymetis ranks the skills for a message as it would at a turn: the scores, the level a new session would get, and the tip. " +
      "The message goes to this dashboard's server only, which ranks it with Polymetis's code and keeps nothing; no model sees it."),
    !can ? h(EmptyState, { action: h(CopyCommand, { command: PmReinstall(s) }) }, "Polytropos cannot read Polymetis's code in this profile, so it cannot rank a message. Reinstall it:") : h(React.Fragment, null,
      h("div", { className: "poly-form" },
        h(Field, { id: "poly-pm-try-text", label: "Message", help: "As a user would write it, up to 4000 characters." },
          h("textarea", { id: "poly-pm-try-text", className: "poly-input poly-pm-textarea", rows: 3, maxLength: 4000, value: text,
            onChange: function (e) { setText(e.target.value); },
            onKeyDown: function (e) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && text.trim() && !run.busy) { e.preventDefault(); rank(); } } })),
        h(Field, { id: "poly-pm-try-platform", label: "Skill index", help: PmList(idx.platforms).length ? "The skills Hermes listed on one platform, or on all of them." : "No skill index saved yet: Polymetis saves one at a turn's first request, while log is on." },
          h(Select, { id: "poly-pm-try-platform", value: platform, placeholder: "Every platform", options: PmList(idx.platforms), onChange: setPlatform })),
        h(Field, { id: "poly-pm-try-min", label: "min_score", help: "Empty: the saved " + PmNum(set.min_score) + ".", error: minBad },
          h(NumberInput, { id: "poly-pm-try-min", value: min, min: 0, max: 1000, step: 0.5, onChange: setMin })),
        h(Field, { id: "poly-pm-try-max", label: "max_tips", help: "Empty: the saved " + PmNum(set.max_tips, 0) + ".", error: maxBad },
          h(NumberInput, { id: "poly-pm-try-max", value: max, min: 0, max: 5, onChange: setMax }))),
      h("div", { className: "poly-save-row" },
        h(Button, { variant: "primary", disabled: !text.trim() || run.busy || !!minBad || !!maxBad, "aria-busy": run.busy, onClick: rank }, run.busy ? "Ranking…" : "Rank the skills"),
        h("span", { className: "poly-muted poly-small" }, "Ctrl+Enter in the message ranks it too.")),
      h(ErrorState, { error: run.error, title: "Could not rank the skills", onRetry: text.trim() ? rank : null }),
      run.result ? h(PmExplained, { result: run.result }) : null));
}

/** explain()'s answer: the level and why, the tip, the ranked skills against min_score, the scale, and what a real
    turn may do differently. */
function PmExplained(props) {
  const r = props.result, skills = PmList(r.skills), tip = PmNames(r.tip);
  const best = skills.reduce(function (m, k) { return Math.max(m, Number(k.score) || 0); }, 0);
  const sc = r.scale;
  return h("div", { className: "poly-stack poly-pm-explained", role: "region", "aria-label": "The ranking", "aria-live": "polite" },
    h("p", null, h("strong", null, "Level "), h(Badge, { tone: "level-" + r.level }, r.level || "?"), " " + (r.level_why || "")),
    h("p", null, h("strong", null, "Tip "), tip.length ? "it would name " + PmWords(tip) + (r.tip_given ? ", and send it." : ", and not send it: tips are off in this profile.")
      : "none: " + (r.level === "none" ? "the level none gives none." : "no skill scores min_score (" + PmNum(r.min_score) + ").")),
    skills.length ? h("ol", { className: "poly-pm-cands" }, skills.map(function (k) {
      return h("li", { key: k.name, className: "poly-pm-cand" },
        h("span", { className: "poly-mono poly-pm-cand-name" }, k.name, k.pinned ? h(Badge, { tone: "plain", className: "poly-pm-tag" }, "pinned") : null),
        h(PmScore, { score: k.score, top: best, min: r.min_score, tone: k.why === "tip" ? "ok" : null }),
        h("span", { className: "poly-pm-cand-score" }, PmNum(k.score) + " · " + (PM_WHY[k.why] || PmWord(k.why))));
    })) : h("p", { className: "poly-muted" }, r.index_skills ? "No skill shares a word with this message." : "There is no skill index to rank: Polymetis saves one at a turn's first request, while log is on."),
    sc ? h("p", { className: "poly-small poly-pm-scale" }, "The scale, with " + PmCount(sc.skills, "skill") + " in the index: a word of the message that few skill names have adds about " +
      PmNum(sc.rare_name_word) + " to a skill whose name has it, such a word in a description about " + PmNum(sc.rare_description_word) + ", and a common word about " +
      PmNum(sc.common_word) + ". min_score " + PmNum(r.min_score) + (sc.rare_name_word > 0 ? " takes about " + PmCount(Math.max(1, Math.ceil(r.min_score / sc.rare_name_word)), "rare name word") : "") + ".") : null,
    h("p", { className: "poly-muted poly-small" }, "Ranked against " + (r.index === "all" || !r.index ? "the skills of every platform" : "the skills Hermes listed on " + r.index) +
      (r.index_skills != null ? ", " + PmCount(r.index_skills, "skill") : "") + ", with max_tips " + PmNum(r.max_tips, 0) + "." +
      (r.can_explain === false ? " This Polymetis has no explain of its own, so Polytropos ranked by the same rules; a newer Polymetis says it in its own words." : "")),
    PmList(r.problems).length ? h("div", { className: "poly-notes" }, PmList(r.problems).map(function (p, i) { return h("p", { key: i, className: "poly-note" }, p); })) : null,
    h("p", { className: "poly-muted poly-small" }, "A real turn can differ: a later turn keeps its session's level, a session in the experiment's group without skills gets none, " +
      "a message with images gets no tip, and a session whose requests carry no skill index gets none."));
}
