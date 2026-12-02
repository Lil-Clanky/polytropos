// p2-polymetis-ui: the Polymetis view (id "skills"), its Overview card, its settings and its cards on Hermes's Skills
// page, against fixtures shaped as polymetis_panel.py answers (docs/dev/polymetis-ui.md).

function day(NOW, n) { return new Date((NOW + n * 86400) * 1000).toISOString().slice(0, 10); }

function state(NOW, over) {
  const settings = { apply: ["tips"], log: true, min_score: 2, max_tips: 2, pin: ["git"], block: [], local_tools: ["terminal"],
    platform_levels: { telegram: "lean" }, ablation: { share: 0.25, until: day(NOW, 7) } };
  return Object.assign({
    time: NOW, installed: true,
    install: { command: "hermes plugins install Lil-Clanky/polymetis --enable", enable: "hermes plugins enable polymetis", disable: "hermes plugins disable polymetis",
      reinstall: "hermes plugins install Lil-Clanky/polymetis --force", update: { command: "hermes plugins update polymetis", note: "" } },
    platforms: [{ name: "cli", label: "CLI" }, { name: "telegram", label: "Telegram" }, { name: "subagent", label: "subagent" }, { name: "desktop", label: "Desktop" }],
    levels: ["none", "lean", "full"],
    defaults: { apply: [], log: true, min_score: 1, max_tips: 1, pin: [], block: [], local_tools: ["terminal", "read_file", "write_file"], platform_levels: {}, ablation: { share: 0, until: null } },
    enabled: true, version: "0.3.0", importable: true,
    features: { explain: true, summary: true, parse_mapping: true, scale: true, turn_id: true, rank: true },
    settings: settings, effective: settings, mode: "tips",
    problems: [{ key: "max_tips", message: "must be a whole number from 0 to 5", source: "gateway", fix: { view: "settings" } }],
    ablation: { share: 0.25, until: day(NOW, 7), configured: true, unquoted: false, state: "waiting", gateway: "waiting", ready: false },
    gateway: { running: true, loaded: true, version: "0.3.0", loaded_at: NOW - 3600, serving: true, log: true, stale: false },
    status_file: "/home/u/.hermes/plugin-data/agent-plugin-polymetis-1717164d/status.json", processes: 2,
    log: { on: true, folder: "/home/u/.hermes/plugin-data/agent-plugin-polymetis-1717164d", last: NOW - 90, bytes: 48213 },
    open_sessions: { total: 3, busy: 1, arms: { normal: 2, ablation: 1 }, levels: { lean: 2, none: 1 } },
    router: { installed: true, default: true }, index: { platforms: ["cli", "telegram"], skills: 3 },
    errors: ["2026-12-02 10:00:01 WARNING polymetis: could not write status.json"],
  }, over || {});
}

function decisionRows(NOW) {
  const rows = [{ time: NOW - 5, session: "s0", chat: "c0", turn: 4, turn_id: "a1b2", platform: "telegram", model: "polytropos-router", level: "lean",
    level_reason: "match", arm: "normal", apply: ["tips"], min_score: 2, max_tips: 2, pin: ["git"], candidates: [["git", 6.1], ["docs", 2.4]],
    tip: ["git"], tip_given: true, live: true, key: "live-a1b2", answered_by: [], requests: [], route: { phase: "answering", running: true, tier: "simple", slot: "ollama/qwen3:8b", local: true, via: null, updated: NOW - 1 } }];
  for (let i = 1; i < 60; i++) {
    const level = i % 3 ? "lean" : "none";
    rows.push({ time: NOW - i * 600, session: "s" + i, chat: "c" + i, turn: 1, turn_id: "t" + i, platform: i % 2 ? "cli" : "telegram", provider: "polytropos",
      model: "polytropos-router", answered_by: i === 1 ? ["ollama/qwen3:8b", "freellmapi/gemini-2.5-flash"] : [i % 2 ? "ollama/qwen3:8b" : "freellmapi/gemini-2.5-flash"],
      level: level, level_reason: level === "lean" ? "match" : "no_match",
      arm: i % 5 ? "normal" : "ablation", apply: ["tips"], min_score: 2, max_tips: 2, pin: ["git"], candidates: level === "lean" ? [["git", 5.5], ["docs", 2.1], ["old-skill", 0.4]] : [["docs", 1.2]],
      tip: level === "lean" ? ["git"] : null, tip_given: level === "lean" && i % 5 !== 0, local: i % 2 ? "lean" : null, chosen: ["git"], used_skills: i % 4 ? ["git"] : [],
      used_tools: ["terminal"], tool_errors: i === 7 ? 1 : 0, api_calls: 3, tokens_in: 9000 + i, tokens_out: 400, duration_ms: 4200, outcome: i === 9 ? "failed" : "completed",
      correction: i === 11, repeat: false, live: false, key: "k" + i,
      requests: i === 2 ? null : [{ time: NOW - i * 600, turn: "turn-" + i, platform: i % 2 ? "cli" : "telegram", session: "s" + i, tier: "simple", reason: "classifier",
        classifier_ms: 180, skipped: [], failed: [], slot: i % 2 ? "ollama/qwen3:8b" : "freellmapi/gemini-2.5-flash", duration_ms: 3900, local: i % 2 === 1,
        on_first_page: i < 40 }] });
  }
  return rows;
}

function report(NOW, days, over) {
  const per = [];
  for (let i = days - 1; i >= 0; i--) per.push({ day: day(NOW, -i), turns: i % 4, tips: i % 2, loaded: i % 3 ? 1 : 0 });
  return Object.assign({ days: days, source: "polymetis", log_lines: 412, summary: {
    days: days, sessions: 24, turns: 120, levels: { lean: 15, none: 7, full: 2 }, platforms: { cli: 70, telegram: 50 },
    tips: { matched: 60, sent: 48, loaded_with_tip: 30, not_sent: 12, loaded_without_tip: 4 }, loaded: { turns: 52, without_matching_tip: 9 },
    most_loaded: { git: 30, docs: 12 }, local: { lean: 40, none: 10 }, local_misses: 3, outcomes: { completed: 110, failed: 6, interrupted: 4 },
    tool_errors: 9, corrections: 5, repeats: 2, unused: { log_days: 21.5, needs_days: 14, skills: ["old-skill", "pdf-tools"] },
    comparison: { groups: { normal: { sessions: 18, turns: 90, per_turn: { tool_errors: 0.08, corrections: 0.04, repeats: 0.01, failed: 0.05, tokens: 9100 } },
      ablation: { sessions: 6, turns: 30, per_turn: { tool_errors: 0.1, corrections: 0.06, repeats: 0.03, failed: 0.07, tokens: 8800 } } },
      subagents: { normal: { subagents: 4, tokens_each: 12000 }, ablation: { subagents: 2, tokens_each: 11000 } }, left_out: 3 },
    ablation_proposal: { new_models: ["qwen3:8b"], share: 0.25, until: day(NOW, 7), command: "hermes config set plugins.entries.polymetis.settings.ablation.share 0.25" } },
    extras: { level_reasons: { match: 15, no_match: 7, "platform:desktop": 2 }, tokens_by_level: { lean: { turns: 80, tokens: 8800 }, none: { turns: 30, tokens: 7100 } },
      tokens_by_variant: { lean: { turns: 40, tokens: 6100 } }, per_day: per,
      best_scores: { width: 1, bins: [{ from: 0, to: 1, turns: 12 }, { from: 1, to: 2, turns: 20 }, { from: 2, to: 3, turns: 30 }, { from: 3, to: null, turns: 58 }] } } }, over || {});
}

function fixtures(o, NOW) {
  return {
    "GET /polymetis/state": state(NOW),
    "GET /polymetis/decisions": function (rest) {
      const q = new URLSearchParams(rest.split("?")[1]);
      const skip = Number(q.get("skip")) || 0, limit = Number(q.get("limit")) || 50;
      const all = decisionRows(NOW).filter(function (r) { return !q.get("level") || r.level === q.get("level"); });
      return { rows: all.slice(skip, skip + limit), more: all.length > skip + limit, total: all.length, running: 1, days: Number(q.get("days")) || 7,
        facets: { platforms: ["cli", "telegram"], outcomes: ["completed", "failed"], arms: ["ablation", "normal"] } };
    },
    "GET /polymetis/report": function (rest) { return report(NOW, Number(new URLSearchParams(rest.split("?")[1]).get("days")) || 30); },
    "GET /polymetis/skills": { days: 30, installed: true, index_files: ["index-cli.json", "index-telegram.json"], features: { explain: true },
      skills: [
        { name: "git", category: "dev", description: "Git workflows", platforms: ["cli", "telegram"], in_index: true, pinned: true, blocked: false, pin_without_effect: false,
          disabled_in_hermes: [], candidate: 50, tipped: 40, would_tip: 6, loaded: 30, last_loaded: NOW - 3000, scores: [5.5, 6.1, 4.9, 5.2] },
        { name: "docs", category: "writing", description: "Write documents", platforms: ["cli"], in_index: true, pinned: false, blocked: false, pin_without_effect: false,
          disabled_in_hermes: ["telegram"], candidate: 30, tipped: 2, would_tip: 1, loaded: 12, last_loaded: NOW - 90000, scores: [2.4] },
        { name: "gti", in_index: false, pinned: false, blocked: true, pin_without_effect: false, disabled_in_hermes: [], candidate: 0, tipped: 0, would_tip: 0, loaded: 0, last_loaded: null, scores: [] }] },
    "GET /polymetis/files": { folder: "/home/u/.hermes/plugin-data/agent-plugin-polymetis-1717164d", files: [
      { name: "decisions.jsonl", bytes: 48213, modified: NOW - 90, kind: "log" }, { name: "index-cli.json", bytes: 2048, modified: NOW - 4000, kind: "index" },
      { name: "status.json", bytes: 900, modified: NOW - 60, kind: "status" }] },
    "POST /polymetis/explain": function (rest, body) {
      return { skills: [{ name: "git", score: 6.2, pinned: true, why: "tip" }, { name: "docs", score: 1.1, pinned: false, why: "below_min_score" }],
        level: "lean", level_reason: "match", level_why: "The best skill scores 6.2, at least min_score 2, so the session is lean.", tip: ["git"], tip_given: true,
        min_score: body.min_score != null ? body.min_score : 2, max_tips: 2, scale: { skills: 3, rare_name_word: 1.91, rare_description_word: 1.39, common_word: 0.69 },
        index: body.platform || "all", index_skills: 3, problems: [], can_explain: true };
    },
    "PUT /settings/polymetis": function (rest, body) { return { ok: true, view: { polymetis: body } }; },
  };
}

function actions(H, extra) {
  const a = H.fixtures()["GET /actions"];
  return { actions: a.actions.concat(extra) };
}

function entry(id, label, confirm) { return { id: id, label: label, part: "polymetis", confirm: confirm, available: true, why: null }; }

/** The view; `api` stands in for Hermes's own client, SDK.api, which the harness's SDK lacks. */
async function view(H, routes, url, api) {
  const env = H.load({ url: url || "/polytropos?view=skills", routes: routes || {} });
  if (api) env.window.__HERMES_PLUGIN_SDK__.api = api;
  const root = env.root(), roots = [env.h(env.registered.page)];
  const tree = await root.settle(roots);
  return { env: env, root: root, roots: roots, tree: tree };
}

/** Hermes's client for this profile's skills: git (essential, so Hermes keeps it on), docs, pdf-tools (off) and
    old-skill, which no turn ranked. `calls` gets each call; `over` replaces a method. */
function hermesApi(calls, over) {
  const skills = [{ name: "git", category: "dev", description: "Git workflows", enabled: true },
    { name: "docs", category: "writing", description: "Write documents", enabled: true },
    { name: "pdf-tools", category: "docs", description: "Read and fill PDF files", enabled: false },
    { name: "old-skill", category: "misc", description: "Notes in an old format", enabled: true }];
  return Object.assign({
    getSkills: function () { calls.push("getSkills"); return Promise.resolve(skills.map(function (k) { return Object.assign({}, k); })); },
    toggleSkill: function (name, enabled) {
      calls.push("toggleSkill " + name + " " + enabled);
      skills.forEach(function (k) { if (k.name === name && name !== "git") k.enabled = enabled; });
      return Promise.resolve({ ok: true, name: name, enabled: enabled });
    },
    getSkillContent: function (name) {
      calls.push("getSkillContent " + name);
      return Promise.resolve({ name: name, path: "/home/u/.hermes/skills/" + name + "/SKILL.md", content: "---\nname: " + name + "\n---\n# " + name + "\n\nUse it for " + name + " work." });
    },
  }, over || {});
}

function label(text) { return function (n) { return n.props["aria-label"] === text; }; }

function byId(H, tree, id) { return H.findOne(tree, function (n) { return n.props.id === id; }, "#" + id); }
function puts(env) { return env.calls.filter(function (c) { return c.method === "PUT"; }).map(function (c) { return c.body; }); }
function has(H, tree, text, what) { H.assert(H.textOf(tree).indexOf(text) >= 0, what + ": shows " + text); }

module.exports = {
  slots: ["skills:bottom"],
  marks: { skills: "Try a message" },
  fixtures: fixtures,
  checks: async function (H) {
    const NOW = H.NOW;

    // installed: every part, then the Tips switch saves at once
    let v = await view(H);
    H.clean(v.root, v.tree, "polymetis view");
    ["Watch", "Smaller local requests", "Experiment", "Set, and waiting", "Decisions", "Skills", "Report", "Polymetis's files", "Showing 50 of 60 decisions",
      "With a tip sent: 30 of 48 turns", "Would tip, not sent: 4 of 12 turns", "old-skill", "not in the skill index", "Change it under Settings, Polymetis"]
      .forEach(function (t) { has(H, v.tree, t, "polymetis view"); });
    H.click(byId(H, v.tree, "poly-pm-tips"));
    await v.root.settle(v.roots);
    H.assert.deepStrictEqual(puts(v.env), [{ apply: [] }], "Tips off saves apply without tips");
    H.ok("polymetis: the view renders every part, and a mode saves at once");

    // a decision opens with its why and its requests; older ones page in; a filter asks the server
    v = await view(H);
    has(H, v.tree, "ollama/qwen3:8b, freellmapi/gemini-2.5-flash", "a turn two models answered");
    has(H, v.tree, "not yet", "a running turn");
    H.click(H.findOne(v.tree, function (n) { return n.tag === "button" && /^Decision at .* show the details$/.test(n.props["aria-label"] || ""); }, "a decision"));
    let tree = await v.root.settle(v.roots);
    has(H, tree, "Requests in the routing log", "an open decision");
    has(H, tree, "named in the tip", "an open decision");
    H.click(H.findOne(tree, H.button("Show the route"), "Show the route"));
    tree = await v.root.settle(v.roots);
    H.findOne(tree, function (n) { return n.props["aria-label"] === "Route of this request"; }, "the route map");
    H.click(H.findOne(tree, H.button("Show older decisions"), "Show older decisions"));
    tree = await v.root.settle(v.roots);
    H.assert(v.env.calls.some(function (c) { return /\/polymetis\/decisions\?.*skip=50/.test(c.url); }), "older decisions skip the first page");
    has(H, tree, "Showing 60 of 60 decisions", "after Show older");
    byId(H, tree, "poly-pm-f-level").props.onChange({ target: { value: "none" } });
    tree = await v.root.settle(v.roots);
    H.assert(v.env.calls.some(function (c) { return /\/polymetis\/decisions\?.*level=none/.test(c.url); }), "a filter goes to the server");
    has(H, tree, "Showing 19 of 19 decisions", "the level filter");
    H.clean(v.root, tree, "polymetis decisions");
    H.ok("polymetis: decisions open, page and filter");

    // a request on the routing log's first page opens there; an older one says how to reach it
    v = await view(H);
    function decisionButtons(t) { return H.findAll(t, function (n) { return n.tag === "button" && /^Decision at .* show the details$/.test(n.props["aria-label"] || ""); }); }
    H.click(decisionButtons(v.tree)[44]);  // 45 turns back: its request is older than the routing log's first page
    tree = await v.root.settle(v.roots);
    has(H, tree, "Older than the routing log's first page of 50 requests", "an old request");
    H.assert(!H.findAll(tree, H.button("Open in the routing log")).length, "an old request does not offer to open in the routing log");
    H.click(decisionButtons(tree)[0]);
    tree = await v.root.settle(v.roots);
    H.click(H.findOne(tree, H.button("Open in the routing log"), "Open in the routing log"));
    tree = await v.root.settle(v.roots);
    H.assert.strictEqual(H.current(tree), "log", "Open in the routing log goes to the routing log");
    H.ok("polymetis: a request opens in the routing log from its first page only");

    // Try a message: the ranking, then a 409
    v = await view(H);
    byId(H, v.tree, "poly-pm-try-text").props.onChange({ target: { value: "open a pull request" } });
    tree = await v.root.settle(v.roots);
    H.click(H.findOne(tree, H.button("Rank the skills"), "Rank the skills"));
    tree = await v.root.settle(v.roots);
    const asked = v.env.calls.filter(function (c) { return c.method === "POST" && c.url === H.API + "/polymetis/explain"; });
    H.assert.deepStrictEqual(asked.map(function (c) { return c.body; }), [{ message: "open a pull request" }], "the message goes to explain, and nothing else");
    has(H, tree, "takes about 2 rare name words", "the scale");
    has(H, tree, "below min_score", "the ranking");
    H.clean(v.root, tree, "polymetis explain");
    v = await view(H, { "POST /polymetis/explain": 409 });
    byId(H, v.tree, "poly-pm-try-text").props.onChange({ target: { value: "hello" } });
    tree = await v.root.settle(v.roots);
    H.click(H.findOne(tree, H.button("Rank the skills"), "Rank the skills"));
    tree = await v.root.settle(v.roots);
    has(H, tree, "Could not rank the skills", "explain failing");
    H.ok("polymetis: Try a message ranks, and says when it cannot");

    // the experiment: Start now after its confirmation, Stop, and Start from off
    v = await view(H, { "GET /actions": actions(H, [entry("polymetis.reload", "Start now", "The gateway loads its plugins again.")]), "POST /actions/polymetis.reload": { result: { reloaded: true } } });
    H.click(H.findOne(v.tree, H.button("Start now"), "Start now"));
    tree = await v.root.settle(v.roots);
    H.assert.deepStrictEqual(H.posts(v.env), [], "Start now asks first");
    H.click(H.findOne(H.findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the confirmation"), H.button("Start now"), "confirm"));
    tree = await v.root.settle(v.roots);
    H.assert.deepStrictEqual(H.posts(v.env), [H.API + "/actions/polymetis.reload"], "the confirmation reloads the gateway");
    H.click(H.findOne(tree, H.button("Stop the experiment"), "Stop the experiment"));
    await v.root.settle(v.roots);
    H.assert.deepStrictEqual(puts(v.env), [{ ablation: { share: 0, until: null } }], "Stop sets the share to 0");
    v = await view(H, { "GET /polymetis/state": state(NOW, { ablation: { share: 0, until: null, configured: false, unquoted: false, state: "off", gateway: "off", ready: false } }) });
    H.click(H.findOne(v.tree, H.button("Start the experiment"), "Start the experiment"));
    await v.root.settle(v.roots);
    H.assert.deepStrictEqual(puts(v.env), [{ ablation: { share: 0.25, until: H.findOne(v.tree, function (n) { return n.props.id === "poly-pm-until"; }, "the day").props.value } }], "Start saves the share and the day");
    H.ok("polymetis: the experiment starts, starts now and stops");

    // a gateway on older code and a gateway that still copies requests: Restart gateway through Hermes's API, else the command
    const restarts = { "GET /polymetis/state": state(NOW, { gateway: Object.assign({}, state(NOW).gateway, { stale: true }),
      ablation: { share: 0, until: null, configured: false, unquoted: false, state: "off", gateway: "off", ready: true } }) };
    v = await view(H, restarts, null, { restartGateway: function () { return Promise.resolve({}); } });
    H.clean(v.root, v.tree, "polymetis, a restart offered");
    H.assert.strictEqual(H.findAll(v.tree, H.button("Restart gateway")).length, 2, "both offer Restart gateway");
    v = await view(H, restarts);
    H.assert.strictEqual(H.findAll(v.tree, function (n) { return n.props["aria-label"] === "Copy the command hermes gateway restart"; }).length, 2,
      "without Hermes's API, the command");
    H.ok("polymetis: Restart gateway for a gateway on older code and one that still copies requests");

    // an experiment Polymetis refuses: the state says why, the problem's fix leads to it, and it saves as it is
    const wrong = 'ablation: expected share and until under it, as in {share: 0.25, until: "2026-12-31"}; no ablation runs';
    v = await view(H, { "GET /polymetis/state": state(NOW, {
      ablation: { share: 0.25, until: day(NOW, 7), configured: true, unquoted: false, state: "refused", problem: wrong, gateway: "running", ready: false },
      problems: [{ key: "ablation", message: wrong.slice("ablation: ".length), source: "settings", fix: { place: "experiment" } }] }) });
    H.clean(v.root, v.tree, "polymetis refused experiment");
    has(H, v.tree, "Set, but Polymetis refuses it, so none runs: " + wrong, "a refused experiment");
    H.click(H.findOne(v.tree, H.button("Change it under Experiment"), "the problem's fix"));
    const saveAgain = H.findOne(v.tree, H.button("Save the experiment"), "Save the experiment");
    H.assert(!saveAgain.props.disabled, "a refused experiment can be saved unchanged");
    H.click(saveAgain);
    await v.root.settle(v.roots);
    H.assert.deepStrictEqual(puts(v.env), [{ ablation: { share: 0.25, until: day(NOW, 7) } }], "a refused experiment saves its share and day alone");
    H.ok("polymetis: an experiment Polymetis refuses says why, and saves again unchanged");

    // [94] the skill table joins Hermes's own list: every skill gets a row, Turn off and on in Hermes, its SKILL.md
    let calls = [];
    v = await view(H, {}, null, hermesApi(calls));
    H.clean(v.root, v.tree, "polymetis skills with Hermes's list");
    has(H, v.tree, "Every skill Hermes has in this profile", "the skill table");
    H.findOne(v.tree, label("Turn on pdf-tools in Hermes"), "a skill Hermes has off");
    H.findOne(v.tree, label("Turn off old-skill in Hermes"), "a skill no turn ranked");
    has(H, v.tree, "no such skill in Hermes", "a block of a name Hermes lacks");
    H.click(H.findOne(v.tree, label("Turn off docs in Hermes"), "Turn off docs"));
    tree = await v.root.settle(v.roots);
    const at = calls.indexOf("toggleSkill docs false");
    H.assert(at > 0 && calls[at + 1] === "getSkills", "Turn off goes to Hermes, then checks what it kept: " + calls.join(", "));
    H.findOne(tree, label("Turn on docs in Hermes"), "docs, off in Hermes now");
    H.click(H.findOne(tree, label("Turn off git in Hermes"), "Turn off git"));
    tree = await v.root.settle(v.roots);
    has(H, tree, "Hermes keeps it on: an essential skill", "an essential skill");
    H.click(H.findOne(tree, label("Show SKILL.md of git"), "Show SKILL.md"));
    tree = await v.root.settle(v.roots);
    H.assert(calls.indexOf("getSkillContent git") >= 0, "SKILL.md comes through Hermes's client");
    const md = H.findOne(tree, label("The SKILL.md of git"), "the SKILL.md");
    H.assert(md.tag === "pre" && md.props.tabIndex === 0 && H.textOf(md).indexOf("Use it for git work.") >= 0, "the SKILL.md shows, in a block the keyboard can scroll");
    H.assert.strictEqual(H.findOne(tree, label("Hide SKILL.md of git"), "Hide SKILL.md").props["aria-expanded"], true, "the button says it is open");
    has(H, tree, "/home/u/.hermes/skills/git/SKILL.md", "the SKILL.md's path");
    H.clean(v.root, tree, "polymetis skills after Hermes's changes");
    v = await view(H, {}, null, hermesApi([], { getSkillContent: function () { return Promise.reject(new Error("Skill 'git' not found.")); } }));
    H.click(H.findOne(v.tree, label("Show SKILL.md of git"), "Show SKILL.md"));
    tree = await v.root.settle(v.roots);
    has(H, tree, "Could not read the SKILL.md of git", "a SKILL.md Hermes cannot read");
    H.ok("polymetis: the skill table holds every skill Hermes has, turns one off in Hermes and shows its SKILL.md");

    // Hermes's list failing: Polymetis's own rows and the error; a skill no turn loaded still turns off, and a failed
    // check after the toggle counts it off
    calls = [];
    v = await view(H, {}, null, hermesApi(calls, { getSkills: function () { calls.push("getSkills"); return Promise.reject(new Error("Hermes is restarting")); } }));
    has(H, v.tree, "Could not read Hermes's skills, so only Polymetis's own show", "a failed list");
    has(H, v.tree, "Each skill of the index Polymetis saved", "the server's rows alone");
    has(H, v.tree, "not in the skill index", "a block the saved index lacks");
    H.click(H.findOne(v.tree, label("Turn old-skill off in Hermes"), "Turn off old-skill"));
    tree = await v.root.settle(v.roots);
    H.findOne(tree, label("Turn old-skill on again in Hermes"), "Undo after a toggle whose check failed");
    H.clean(v.root, tree, "polymetis skills without Hermes's list");
    H.ok("polymetis: a failed list of Hermes's skills says so, and a failed check after a toggle still counts it off");

    // not installed: the install action and its command; a failed and a pending state
    v = await view(H, { "GET /polymetis/state": { time: NOW, installed: false, install: state(NOW).install, platforms: [], levels: ["none", "lean", "full"], defaults: {}, enabled: false, mode: "off" },
      "GET /actions": actions(H, [entry("polymetis.install", "Install Polymetis", "This downloads Polymetis from GitHub.")]), "POST /actions/polymetis.install": { job: "j9" },
      "GET /jobs/j9": { id: "j9", state: "done", lines: ["installed"], result: { installed: true }, error: null } });
    H.clean(v.root, v.tree, "polymetis not installed");
    H.findOne(v.tree, function (n) { return n.props["aria-label"] === "Copy the command hermes plugins install Lil-Clanky/polymetis --enable"; }, "the install command");
    H.click(H.findOne(v.tree, H.button("Install Polymetis"), "Install Polymetis"));
    tree = await v.root.settle(v.roots);
    H.click(H.findOne(H.findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the confirmation"), H.button("Install Polymetis"), "confirm"));
    tree = await v.root.settle(v.roots);
    H.assert.deepStrictEqual(H.posts(v.env), [H.API + "/actions/polymetis.install"], "Install runs the server's action");
    v = await view(H, { "GET /polymetis/state": 500 });
    has(H, v.tree, "Could not read Polymetis's state", "a failed state");
    H.findOne(v.tree, H.button("Try again"), "Try again");
    H.clean(v.root, v.tree, "polymetis failed");
    v = await view(H, { "GET /polymetis/state": "pending" });
    H.findOne(v.tree, function (n) { return n.props.role === "status" && n.props["aria-label"] === "Reading Polymetis's state"; }, "the skeleton");
    H.ok("polymetis: not installed, failed and loading");

    // an older Polymetis: the report counted here, and no turn ids
    v = await view(H, { "GET /polymetis/report": function (rest) { return report(NOW, 30, { source: "polytropos" }); } });
    has(H, v.tree, "This Polymetis has no report of its own", "an older Polymetis");
    H.clean(v.root, v.tree, "polymetis older");
    // from a pack install, which pins it: the pack's command, since Hermes's update leaves a pinned plugin as it is
    const pack = { command: "hermes plugins pack install --force hermes-pack.yaml", note: "The pack install pins Polymetis." };
    v = await view(H, { "GET /polymetis/state": state(NOW, { install: Object.assign({}, state(NOW).install, { update: pack }) }),
      "GET /polymetis/report": function (rest) { return report(NOW, 30, { source: "polytropos" }); } });
    has(H, v.tree, pack.command, "a pinned Polymetis's update");
    has(H, v.tree, pack.note, "why the pack's command");
    H.assert(H.textOf(v.tree).indexOf("hermes plugins update polymetis") < 0, "no update that Hermes refuses for a pin");
    H.clean(v.root, v.tree, "polymetis older, pinned");
    H.ok("polymetis: an older Polymetis says what it lacks");

    // settings: not dirty, the help says what each does, an empty tool list is refused with its reason, and Pin and
    // Block suggest Hermes's skills that are on
    v = await view(H, {}, "/polytropos?view=settings", hermesApi([]));
    has(H, v.tree, "Hermes still lists it to cloud models", "the block help");
    H.assert(H.textOf(v.tree).indexOf("Not saved") < 0, "the Polymetis settings start saved");
    const offered = H.findOne(v.tree, function (n) { return n.tag === "datalist" && n.props.id === "poly-chips-pin"; }, "the pin suggestions").children
      .map(function (o) { return o.props.value; });
    H.assert(offered.indexOf("old-skill") >= 0 && offered.indexOf("pdf-tools") < 0, "Pin suggests the skills Hermes has on: " + offered.join(", "));
    H.click(H.findOne(v.tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Remove terminal"; }, "remove the tool"));
    tree = await v.root.settle(v.roots);
    has(H, tree, "Keep at least one tool: without one, a local model at lean or none can only answer in text.", "an empty tool list");
    H.clean(v.root, tree, "polymetis settings");
    H.ok("polymetis: settings start saved, suggest Hermes's skills and refuse an empty tool list");

    // the Overview card, and the cards on Hermes's Skills page
    v = await view(H, {}, "/polytropos");
    has(H, v.tree, "Skill choices", "the Overview card");
    H.findOne(v.tree, function (n) { return n.tag === "a" && H.textOf(n).indexOf("Open Polymetis") === 0; }, "the link to the view");
    const env = H.load({});
    const root = env.root(), roots = [env.h(env.registered.slots["skills:top"]), env.h(env.registered.slots["skills:bottom"])];
    tree = await root.settle(roots);
    H.clean(root, tree, "polymetis slots");
    has(H, tree, "Polymetis skill choices", "skills:top");
    has(H, tree, "Skills no turn loaded", "skills:bottom");
    H.click(H.findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Block old-skill in Polymetis"; }, "Block old-skill"));
    H.click(byId(H, tree, "poly-pm-slot-local"));
    await root.settle(roots);
    H.assert.deepStrictEqual(puts(env), [{ block: ["old-skill"] }, { apply: ["tips", "local_tools"] }], "the cards save at once");
    const failing = H.load({ routes: { "PUT /settings/polymetis": 500 } });
    const froot = failing.root(), froots = [failing.h(failing.registered.slots["skills:top"]), failing.h(failing.registered.slots.overlay)];
    tree = await froot.settle(froots);
    H.click(byId(H, tree, "poly-pm-slot-local"));
    tree = await froot.settle(froots);
    has(H, tree, "Polymetis could not save this: The server failed (500)", "a refused save on Hermes's Skills page says so");
    H.ok("polymetis: the Overview card, and the cards on Hermes's Skills page");
  },
};
