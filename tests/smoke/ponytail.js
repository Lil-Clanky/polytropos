"use strict";
/* p2-ponytail: the Ponytail view in the dashboard smoke test (docs/dev/dashboard.md, Smoke tests; docs/dev/ponytail.md).
   Realistic answers of GET /ponytail/board, /ponytail/card and /ponytail/projects, and checks of the view's states:
   loaded, loading, failed, missing (an older server), empty, the level switch with and without the server's entry and
   under PONYTAIL_DEFAULT_MODE, the router's ponytail_local, the marker word, the period, a project and the search, on
   and off through Hermes's plugin switch, the charts as tables, the ledger's prompts and chat link, and the share card. */

const ROOT = "/home/x/code/polytropos";
const PIN = "7801d061243d7b753bad0e0b3c057cd250b11755";
const SET_LEVEL = { id: "ponytail.set_level", label: "Set ponytail's default level", part: "ponytail", confirm: null, available: true, why: null };

function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
function day(n) { const d = new Date(); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() - n); return iso(d); }

function board(rest, NOW) {
  const days = Number(new URLSearchParams(rest.split("?")[1] || "").get("days")) || 30;
  const daily = [0, 1, 3, 9, 40, 70].map(function (n, i) {
    return { day: day(n), project: ROOT, chats: 1 + (i % 2), busy_s: 1800 + i * 600, turns: 4 + i, tokens_in: 12000 + i * 1000,
      tokens_out: 900 + i * 50, cost: i % 2 ? 0.12 : 0, unpriced: i === 3 ? 1 : 0, estimated: i === 1 ? 1 : 0 };
  }).concat([{ day: day(2), project: "*none", chats: 1, busy_s: 300, turns: 2, tokens_in: 4000, tokens_out: 200, cost: 0, unpriced: 0, estimated: 0 }])
    .sort(function (a, b) { return a.day < b.day ? -1 : 1; });
  const facts = { chats: 2, busiest_day: { day: day(3), busy_s: 3600 }, longest: { id: "s3", title: "Fix the quota card", busy_s: 3600 },
    avg_busy_s: 3000, avg_cost: 0.06, priced: 2 };
  return {
    days: days, today: day(0), since: day(Math.max(2 * days, 84) - 1), period_since: day(days - 1), found: true, problem: null,
    projects: [{ id: ROOT, label: "polytropos", busy_s: 20000, chats: 8 }, { id: "*none", label: "No folder", busy_s: 300, chats: 1 }],
    daily: daily,
    sessions: [
      { id: "s1", title: "Route long prompts to the cloud", project: ROOT, started: NOW - 3600, last: NOW - 600, busy_s: 2400, turns: 6,
        tokens_in: 15000, tokens_out: 1200, cost: 0, cost_kind: "free", model: "qwen3:8b", source: "cli", level: "full",
        tests: { state: "pass", passed: 42, failed: 0, time: NOW - 700 }, reuse: 60, reused: 3, created: 2, open: 2 },
      { id: "s2", title: "", project: "*none", started: NOW - 2 * 86400, last: NOW - 2 * 86400 + 300, busy_s: 300, turns: 2,
        tokens_in: 4000, tokens_out: 200, cost: null, cost_kind: "unknown", model: null, source: "telegram", level: "none",
        tests: null, reuse: null, reused: 0, created: 0 },
      { id: "s3", title: "Fix the quota card", project: ROOT, started: NOW - 3 * 86400, last: NOW - 3 * 86400 + 4000, busy_s: 3600, turns: 7,
        tokens_in: 15000, tokens_out: 1050, cost: 0.12, cost_kind: "estimated", model: "gemini-2.5-flash", source: "cli", level: "lite",
        tests: { state: "stale", passed: 10, failed: 0, time: NOW - 3 * 86400 }, reuse: null, reused: 1, created: 1 },
    ],
    more: 0,
    facts: { "*all": Object.assign({}, facts, { chats: 3 }), [ROOT]: facts },
    levels: { chats: { full: 1, lite: 1, none: 1 }, turns: { full: 6, lite: 7, none: 2 } },
    cost: { known: 0.12, chats: 3, free: 1, estimated: 1, actual: 0, unpriced: 1 },
    claude_code: { folder: "/home/x/.config/ponytail/band", files: 2, skipped: 1, rows: [
      { day: day(1), time: "10:15", project: "web", name: "Add the share card", cost: 1.25, turns: 9, busy_s: 1500, tokens: 250000,
        tokens_out: 9000, reuse: 40, tests: "12 passed", open: 1, level: "full", model: "claude-opus-5-5" }] },
  };
}

function card() {
  return {
    install: { installed: true, version: "5.3.3", commit: PIN, how: "polytropos", enabled: true, pin: { tag: "v5.3.3", commit: PIN }, at_pin: true,
      switch: true, command: "hermes -p default plugins disable ponytail" },
    level: { mode: "full", source: "file", env: null, default: "full",
      file: { path: "/home/x/.config/ponytail/config.json", exists: true, mode: "full", problem: null },
      scope: "The default level is kept per user of this computer, in ponytail's config.json.",
      applies: "Chats pick it up from their next turn, without a restart." },
    levels: [
      { id: "off", meaning: "No rules.", injected: { chars: 0, tokens: 0 } },
      { id: "lite", meaning: "Builds what was asked.", injected: { chars: 2100, tokens: 525 } },
      { id: "full", meaning: "The smallest complete change.", injected: { chars: 2800, tokens: 700 } },
      { id: "ultra", meaning: "Also questions the request.", injected: null }],
    commands: ["ponytail", "ponytail-review", "ponytail-audit", "ponytail-debt", "ponytail-gain", "ponytail-help"].map(function (name, i) {
      return { name: name, args: i ? "[target or notes]" : "[lite|full|ultra|off]", description: "What /" + name + " does." };
    }),
    benchmark: { label: "Published benchmark, Claude Code + Opus 5.5", method: "39 tasks, 5 runs each",
      rows: [{ measure: "Lines of code", share: 47 }, { measure: "Cost", share: 74 }],
      checks: [{ measure: "Hidden checks passed", with: 97, without: 96 }],
      local: "On a local llama3.2 3B it gave no stable gain.", url: "https://github.com/DietrichGebert/ponytail#numbers" },
    local: { router: true, setting: "strip", traces: true, stripped_today: 3 },
    platforms: { rows: [{ source: "cli", chats: 5, with_rules: 5 }, { source: "telegram", chats: 2, with_rules: 1 }], problem: null, days: 30 },
    findings: [
      { id: "plugins.ponytail", part: "ponytail", status: "warn", label: "ponytail is not at the pinned commit", detail: "It runs 1234abc.",
        fix: { action: "ponytail.install", label: "Install ponytail at the pin" } },
      { id: "ponytail", part: "ponytail", status: "info", label: "ponytail adds about 700 tokens to each turn, at level full", detail: "", fix: null }],
  };
}

function projects(NOW) {
  return {
    marker: "shortcut", default_marker: "shortcut", pattern: "(#|//|/[*]) ?(shortcut|ponytail):", keep_days: 90, problem: null,
    projects: [{ root: ROOT, label: "polytropos", chats: 4, hermes: true,
      debt: { count: 2, no_trigger: 1, truncated: false, error: null, time: NOW, rows: [
        { file: "plugins/a.py", line: 12, text: "one pass over the file, when it passes 1 MB read it in parts", ceiling: "one pass over the file",
          upgrade: "when it passes 1 MB read it in parts", no_trigger: false },
        { file: "web/b.js", line: 3, text: "one at a time", ceiling: "one at a time", upgrade: null, no_trigger: true }] },
      trend: [{ day: day(2), count: 3 }, { day: day(0), count: 2 }],
      review: { time: NOW - 3600, chat: "s1", title: "Route long prompts to the cloud", answered: true, must: 1, should: 2, nice: 0,
        verdict: "Fix 1 first.", lean: null },
      audit: null }],
  };
}

module.exports = {
  views: ["ponytail"],
  marks: { ponytail: "Busy time per day, last 12 weeks" },
  fixtures: function (o, NOW) {
    return {
      "GET /ponytail/board": function (rest) { return board(rest, NOW); },
      "GET /ponytail/card": card,
      "GET /ponytail/projects": function () { return projects(NOW); },
    };
  },
  checks: async function (H) {
    const A = H.assert;
    async function open(options) {
      const env = H.load(Object.assign({ url: "/polytropos?view=ponytail" }, options));
      const root = env.root(), roots = [env.h(env.registered.page)];
      const v = { env: env, root: root, roots: roots, tree: await root.settle(roots) };
      v.again = async function () { v.tree = await root.settle(roots); return v.tree; };
      return v;
    }
    function shows(v, where, parts) {
      const text = H.textOf(v.tree);
      parts.forEach(function (p) { A(text.indexOf(p) >= 0, where + ": shows " + JSON.stringify(p)); });
    }
    function copy(v, command) {
      return H.findOne(v.tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Copy the command " + command; }, "Copy " + command);
    }

    for (const components of [true, false]) {
      const v = await open({ components: components });
      const where = "ponytail " + (components ? "with" : "without") + " the SDK's components";
      H.clean(v.root, v.tree, where);
      shows(v, where, ["Busy time per day, last 12 weeks", "All projects", "Route long prompts to the cloud", "Untitled chat", "42 passed",
        "stale", "not run", "60%", "15k / 1.2k", "no price", "about $0.12", "no marker", "Claude Code (read only, from ponytail's band files)",
        "Add the share card", "Left out on 3 local requests today.", "Published benchmark, Claude Code + Opus 5.5", "at the pin",
        "Polytropos, and recorded: uninstall removes it", "about 700 tokens", "5 of 5 chats", "/ponytail-review [target or notes]",
        "Shortcut debt and reviews", "no trigger", "“Fix 1 first.”", "1 must fix, 2 should fix", "Audit: none in the last year",
        "This server does not offer this action.", "This Hermes has no plugin switch for the dashboard. Turn it off for this profile with:",
        "about $0.24", "1 session estimated, 1 session without a price", "2 callers open", "1 caller open",
        "1 file could not be read as a band file, so its sessions are missing here.", "Project in Hermes · 4 chats",
        "Run it again in a chat in this project:", "In Chat, pick this project's folder as the workspace, then run:"]);
      copy(v, "hermes -p default plugins disable ponytail");
      copy(v, "Fix the shortcut at plugins/a.py:12");
      A.deepStrictEqual(H.posts(v.env), [], where + ": nothing runs on its own");
    }
    H.ok("ponytail: the board, the card and the ledger render with and without the SDK's components");

    // Without the server's entry of ponytail.set_level the buttons pick the level to set by hand, and nothing runs.
    let v = await open({});
    copy(v, "/ponytail full");
    A(H.findOne(v.tree, H.button("Install ponytail at the pin"), "the finding's fix").props.disabled, "a fix without its entry stays off");
    H.click(H.findOne(v.tree, H.button("lite"), "the lite button"));
    await v.again();
    copy(v, "/ponytail lite");
    A.deepStrictEqual(H.posts(v.env), [], "without the server's entry the switch runs nothing");
    // the period, a project, the measure and the search
    H.click(H.findOne(v.tree, H.button("7 days"), "the 7 days period"));
    await v.again();
    A.strictEqual(v.env.asked("/ponytail/board?days=7"), 1, "the period asks for its board");
    shows(v, "7 days", ["in the last 7 days"]);
    H.click(H.findOne(v.tree, function (n) { return n.tag === "button" && n.props["aria-pressed"] === false && H.textOf(n).indexOf("polytropos") === 0; }, "the project"));
    await v.again();
    H.findOne(v.tree, function (n) { return n.tag === "h2" && H.textOf(n) === "polytropos"; }, "the project's title");
    A(H.textOf(v.tree).indexOf("Untitled chat") < 0, "a project shows only its chats");
    H.click(H.findOne(v.tree, H.button("Tokens"), "the Tokens measure"));
    await v.again();
    shows(v, "tokens", ["Tokens per day"]);
    H.findOne(v.tree, function (n) { return n.tag === "input" && n.props.id === "poly-pt-search"; }, "the search").props.onChange({ target: { value: "zzz" } });
    await v.again();
    H.clean(v.root, v.tree, "ponytail searched");
    shows(v, "search", ["No chat matches."]);
    H.ok("ponytail: the level by hand, the period, a project, the measure and the search");

    // With the entry the switch runs the action, and the card is read again.
    const base = H.fixtures()["GET /actions"].actions;
    v = await open({ routes: { "GET /actions": { actions: base.concat([SET_LEVEL]) },
      "POST /actions/ponytail.set_level": function (rest, body) { return { result: { level: body.args.level, previous: "full", path: "/x/config.json" } }; } } });
    const cards = v.env.asked("/ponytail/card");
    H.click(H.findOne(v.tree, H.button("full"), "the level shown"));
    await v.again();
    A.deepStrictEqual(H.posts(v.env), [], "the level already set does not run again");
    H.click(H.findOne(v.tree, H.button("ultra"), "the ultra button"));
    await v.again();
    H.clean(v.root, v.tree, "ponytail level set");
    const sent = v.env.calls.filter(function (c) { return c.method === "POST"; });
    A.deepStrictEqual(sent.map(function (c) { return [c.url, c.body]; }), [[H.API + "/actions/ponytail.set_level", { args: { level: "ultra" } }]],
      "the switch posts the level to the action");
    A(v.env.asked("/ponytail/card") > cards, "the card is read again");
    shows(v, "level set", ["ponytail's default level is now ultra"]);

    // PONYTAIL_DEFAULT_MODE wins: the switch is off and says why.
    const env = card();
    env.level = Object.assign({}, env.level, { mode: "ultra", source: "env", env: { mode: "ultra", where: "the profile's .env" } });
    v = await open({ routes: { "GET /ponytail/card": env, "GET /actions": { actions: base.concat([SET_LEVEL]) } } });
    H.clean(v.root, v.tree, "ponytail env");
    shows(v, "env", ["Overridden by environment.", "PONYTAIL_DEFAULT_MODE=ultra in the profile's .env"]);
    ["off", "lite", "full", "ultra"].forEach(function (l) {
      const b = H.findOne(v.tree, H.button(l), l);
      A(b.props.disabled, "env: " + l + " is off");
      H.click(b);
    });
    await v.again();
    A.deepStrictEqual(H.posts(v.env), [], "env: nothing runs");
    H.ok("ponytail: the level switch through the server's action, and off under PONYTAIL_DEFAULT_MODE");

    // ponytail_local saves through the router's settings, the marker word through its route.
    v = await open({ routes: { "PUT /ponytail/marker": function (rest, body) { return { marker: body.marker || "shortcut" }; } } });
    H.findOne(v.tree, function (n) { return n.tag === "select" && n.props.id === "poly-pt-local"; }, "ponytail_local").props.onChange({ target: { value: "keep" } });
    await v.again();
    const marker = function () { return H.findOne(v.tree, function (n) { return n.tag === "input" && n.props.id === "poly-pt-marker"; }, "the marker"); };
    marker().props.onChange({ target: { value: "two words" } });
    await v.again();
    shows(v, "a bad marker", ["One word of letters, digits, _ or -, starting with a letter."]);
    A(H.findOne(v.tree, H.button("Save"), "Save").props.disabled, "a bad marker cannot be saved");
    marker().props.onChange({ target: { value: "debt" } });
    await v.again();
    H.click(H.findOne(v.tree, H.button("Save"), "Save"));
    await v.again();
    H.clean(v.root, v.tree, "ponytail saved");
    const puts = v.env.calls.filter(function (c) { return c.method === "PUT"; }).map(function (c) { return [c.url, c.body]; });
    A.deepStrictEqual(puts, [[H.API + "/settings/router", { ponytail_local: "keep" }], [H.API + "/ponytail/marker", { marker: "debt" }]],
      "ponytail_local and the marker save, each through its own route");
    H.ok("ponytail: ponytail_local and the marker word save");

    // Loading, failed, an older server without the routes, and empty.
    const routes = ["GET /ponytail/board", "GET /ponytail/card", "GET /ponytail/projects"];
    const states = [
      ["pending", ["Loading the board", "Loading ponytail's state", "Scanning the projects"]],
      [500, ["Could not read the board", "Could not read ponytail's state", "Could not read the shortcut ledger"]],
      [404, ["without the Ponytail board", "without the ponytail card", "without the shortcut ledger"]],
    ];
    for (const s of states) {
      const answers = {};
      routes.forEach(function (r) { answers[r] = s[0]; });
      v = await open({ routes: answers });
      H.clean(v.root, v.tree, "ponytail " + s[0]);
      const text = H.textOf(v.tree) + " " + H.findAll(v.tree, function (n) { return n.props.role === "status"; }).map(function (n) { return n.props["aria-label"] || ""; }).join(" ");
      s[1].forEach(function (p) { A(text.indexOf(p) >= 0, "ponytail " + s[0] + ": shows " + p); });
      if (s[0] === 500) {
        H.click(H.findAll(v.tree, H.button("Try again"))[0]);
        await v.again();
        A(v.env.asked("/ponytail/board?days=30") >= 2, "Try again asks again");
      }
    }
    const bare = card();
    bare.install = { installed: false, version: null, commit: null, how: null, enabled: null, pin: { tag: "v5.3.3", commit: PIN }, at_pin: null };
    bare.findings = [{ id: "plugins.ponytail", part: "ponytail", status: "warn", label: "ponytail is not installed", detail: "",
      fix: { command: "hermes polytropos install --only ponytail" } }];
    bare.local = { router: false, setting: null, traces: false, stripped_today: null };
    v = await open({ routes: {
      "GET /ponytail/board": function (rest) { return Object.assign(board(rest, H.NOW), { found: false, projects: [], daily: [], sessions: [], claude_code: null }); },
      "GET /ponytail/card": bare,
      "GET /ponytail/projects": Object.assign(projects(H.NOW), { projects: [] }) } });
    H.clean(v.root, v.tree, "ponytail empty");
    shows(v, "empty", ["This profile has no session store yet", "ponytail is not installed in this profile", "The Polytropos router is not installed",
      "No git project yet"]);
    copy(v, "hermes polytropos install --only ponytail");
    A(H.textOf(v.tree).indexOf("Claude Code (read only") < 0 && H.textOf(v.tree).indexOf("Default level") < 0, "empty: no lane, no switch");
    v = await open({ routes: { "GET /ponytail/board": function (rest) { return Object.assign(board(rest, H.NOW), { problem: "The session store could not be read (DatabaseError)" }); } } });
    H.clean(v.root, v.tree, "ponytail store problem");
    shows(v, "store problem", ["Could not read Hermes's session store", "The session store could not be read (DatabaseError)"]);
    H.ok("ponytail: loading, failed, missing, empty and a broken session store");

    // On and off through Hermes's own plugin switch while the dashboard runs the profile shown; a refusal says why.
    v = await open({});
    const flips = [];
    let answer = { ok: false, error: "Plugin 'ponytail' is not installed." };
    v.env.window.__HERMES_PLUGIN_SDK__.api = { disableAgentPlugin: function (name) { flips.push(name); return Promise.resolve(answer); } };
    await v.again();
    H.click(H.findOne(v.tree, H.button("Turn off"), "Turn off"));
    await v.again();
    shows(v, "switch refused", ["Plugin 'ponytail' is not installed."]);
    answer = { ok: true, name: "ponytail", enabled: false, restart_required: true };
    const reads = v.env.asked("/ponytail/card");
    H.click(H.findOne(v.tree, H.button("Turn off"), "Turn off again"));
    await v.again();
    H.clean(v.root, v.tree, "ponytail turned off");
    A.deepStrictEqual(flips, ["ponytail", "ponytail"], "Turn off calls Hermes's switch with ponytail's name");
    shows(v, "turned off", ["ponytail is turned off. Restart Hermes so its chats stop using it."]);
    A(v.env.asked("/ponytail/card") > reads, "the card is read again");
    A.deepStrictEqual(H.posts(v.env), [], "the switch posts nothing to Polytropos");
    // The dashboard runs another profile, where ponytail is off: Hermes's switch would change the dashboard's own
    // profile, so only the command shows.
    const elsewhere = card();
    elsewhere.install = Object.assign({}, elsewhere.install, { enabled: false, switch: false, command: "hermes -p work plugins enable ponytail" });
    v = await open({ routes: { "GET /ponytail/card": elsewhere } });
    v.env.window.__HERMES_PLUGIN_SDK__.api = { enableAgentPlugin: function () { throw new Error("must not run"); } };
    await v.again();
    H.clean(v.root, v.tree, "ponytail another profile");
    shows(v, "another profile", ["Hermes does not load ponytail in this profile: its config.yaml does not turn it on.",
      "Hermes's plugin switch changes the profile this dashboard was started with, not the one shown. Turn it on for this profile with:"]);
    copy(v, "hermes -p work plugins enable ponytail");
    A.strictEqual(H.findAll(v.tree, H.button("Turn on")).length, 0, "another profile: no switch");
    H.ok("ponytail: on and off through Hermes's plugin switch, or its command for another profile");

    // Both charts as tables, a prompt per shortcut, the command to run a review again, and the review's chat.
    v = await open({});
    const toggles = H.findAll(v.tree, H.button("Show as a table"));
    A.strictEqual(toggles.length, 2, "the period per day and the activity each show as a table");
    toggles.forEach(function (b) { H.click(b); });
    await v.again();
    H.clean(v.root, v.tree, "ponytail as tables");
    shows(v, "tables", ["Busy time per day, newest first", "Busy time per active day, last 12 weeks, newest first"]);
    A.strictEqual(H.findAll(v.tree, function (n) { return n.tag === "button" && n.props["aria-pressed"] === true && H.textOf(n) === "Show as a table"; }).length,
      2, "the toggles say they are on");
    copy(v, "/ponytail-review");
    copy(v, "/ponytail-audit");
    H.click(H.findOne(v.tree, function (n) { return n.tag === "a" && n.props["aria-label"] === "Open the chat of the last review"; }, "the review's chat"));
    A.strictEqual(v.env.location.pathname + v.env.location.search, "/chat?resume=s1", "the review's chat opens on Hermes's chat page");
    H.ok("ponytail: the charts as tables, a prompt per shortcut, the command to run again and the review's chat");

    // The share card: the scope and period on screen as an image, in the theme's colours, saved as SVG or PNG.
    const SHARE = "data:image/svg+xml;charset=utf-8,";
    function shared() {
      const img = H.findOne(v.tree, function (n) { return n.tag === "img" && (n.props.className || "").indexOf("poly-pt-share-img") >= 0; }, "the share card");
      return { alt: img.props.alt, svg: decodeURIComponent(img.props.src.slice(SHARE.length)) };
    }
    function has(svg, parts, where) { parts.forEach(function (p) { A(svg.indexOf(p) >= 0, where + ": the card has " + p); }); }
    v = await open({});
    const toggle = function () { return H.findOne(v.tree, H.button("Share card"), "Share card"); };
    A.strictEqual(toggle().props["aria-expanded"], false, "the share card starts closed");
    H.click(toggle());
    await v.again();
    H.clean(v.root, v.tree, "ponytail share card");
    let shown = shared();
    A(shown.alt.indexOf("Share card: All projects · last 30 days, busy time ") === 0, "the image says its numbers: " + shown.alt);
    has(shown.svg, ["ponytail in Hermes", "All projects · last 30 days", "about $0.24", "Measured in Hermes by Polytropos", "fill=\"Canvas\""], "no theme");
    shows(v, "no files", ["This browser cannot save a file from the page."]);
    const W = v.env.window, made = [], links = [];
    class FileURL extends URL {}
    FileURL.createObjectURL = function (blob) { made.push(blob); return "blob:card-" + made.length; };
    FileURL.revokeObjectURL = function () {};
    W.URL = FileURL;
    W.Blob = function (parts, o) { this.text = parts.join(""); this.type = o.type; };
    W.document.body = { appendChild: function () {} };
    W.document.createElement = function (tag) {
      if (tag === "canvas") return { getContext: function () { return { drawImage: function () {} }; }, toBlob: function (cb) { cb({ type: "image/png" }); } };
      const a = { click: function () { links.push(a.download); }, remove: function () {} };
      return a;
    };
    const theme = { "var(--poly-text)": "rgb(230, 230, 230)", "var(--poly-muted)": "rgba(230, 230, 230, 0.6)", "var(--poly-local)": "rgb(74, 222, 128)",
      "var(--poly-card)": "rgba(0, 0, 0, 0)" };
    W.getComputedStyle = function (el) {
      return { get color() { return theme[el.style.color] || ""; }, backgroundColor: el.tagName === "ASIDE" ? "rgb(16, 16, 16)" : "rgba(0, 0, 0, 0)" };
    };
    H.click(toggle());  // closed, and open again: the card reads the theme as it opens
    await v.again();
    H.click(toggle());
    await v.again();
    H.clean(v.root, v.tree, "ponytail share card with files");
    shown = shared();
    has(shown.svg, ["fill=\"rgb(16, 16, 16)\"", "fill=\"rgb(230, 230, 230)\"", "fill=\"rgba(230, 230, 230, 0.6)\"", "fill=\"rgb(74, 222, 128)\""],
      "a see-through card on a dark page");
    A.strictEqual(H.findAll(v.tree, H.button("Save PNG")).length, 0, "no PNG without an image to draw");
    H.click(H.findOne(v.tree, H.button("Save SVG"), "Save SVG"));
    A.deepStrictEqual(links, ["ponytail-card.svg"], "Save SVG downloads the card");
    A.deepStrictEqual([made[0].type, made[0].text], ["image/svg+xml", shown.svg], "the file is the card shown");
    W.Image = function () { const img = this; Object.defineProperty(img, "src", { set: function () { img.onload(); } }); };
    await v.again();
    H.click(H.findOne(v.tree, H.button("Save PNG"), "Save PNG"));
    await v.again();
    A.deepStrictEqual(links.slice(1), ["ponytail-card.png"], "Save PNG draws the card and downloads it");
    W.Image = function () { const img = this; Object.defineProperty(img, "src", { set: function () { img.onerror(); } }); };
    H.click(H.findOne(v.tree, H.button("Save PNG"), "Save PNG"));
    await v.again();
    A.deepStrictEqual(links.slice(2), ["ponytail-card.svg"], "a PNG the browser cannot draw is saved as SVG");
    shows(v, "PNG failed", ["Saved as SVG: this browser could not draw the PNG"]);
    // A project's name goes into the image escaped.
    v = await open({ routes: { "GET /ponytail/board": function (rest) {
      const b = board(rest, H.NOW);
      b.projects[0] = Object.assign({}, b.projects[0], { label: "R&D <web>" });
      return b;
    } } });
    H.click(H.findOne(v.tree, function (n) { return n.tag === "button" && n.props["aria-pressed"] === false && H.textOf(n).indexOf("R&D <web>") === 0; }, "the project"));
    await v.again();
    H.click(toggle());
    await v.again();
    shown = shared();
    A(shown.svg.indexOf("R&amp;D &lt;web&gt; · last 30 days") >= 0 && shown.svg.indexOf("<web>") < 0, "a project's name is escaped in the card");
    H.ok("ponytail: the share card, its theme colours, Save SVG and PNG, and a project's name escaped");
  },
};
