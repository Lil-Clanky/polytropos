"use strict";
/* The Parts and Doctor views, the Companions card on the Overview and the card on Hermes's Plugins page
   (docs/dev/parts.md), with answers shaped as the server sends them: a plugin switched off after its question, the
   pace settings saved, the gateway restarted through Hermes's own API, the doctor's groups, fixes, a part checked
   again and the run's output, and every view and card while its data loads, fails or meets an older server.
   tests/dashboard_smoke.js loads this file. */

function part(id, name, kind, scope, what, more) {
  return Object.assign({ id: id, name: name, kind: kind, what: what, installed: false, enabled: null, version: null, pinned: null,
    update_available: null, scope: scope, platform_ok: true, where: null, actions: [], notes: [] }, more);
}

function partsList(NOW) {
  return { updates_checked: NOW - 7200, parts: [
    part("polytropos", "Polytropos", "plugin", "profile", "The hermes polytropos command, this tab, the doctor and the memory guard",
      { installed: true, enabled: true, version: "0.4.0", update_available: true, where: "/plugins", actions: ["doctor.run", "updates.check", "update.programs"],
        notes: ["Polytropos v0.4.1 is out. Hermes updates the pack's plugins: run hermes plugins update polytropos and hermes plugins update polytropos-router, or use Update on the Plugins page. Then update the programs here"] }),
    part("polytropos-router", "Polytropos router", "plugin", "profile", "Routes each turn to a local or a free cloud model",
      { installed: true, enabled: true, version: "0.4.0", pinned: "0.4.0", update_available: false, where: "/plugins",
        notes: ["Chats still run router 0.3.9, and 0.4.0 is installed. Restart the gateway to load it, which interrupts the chats that are running: hermes gateway restart"] }),
    part("freellmapi", "FreeLLMAPI", "service", "user", "Pools the free tiers of many model providers behind one API",
      { installed: true, version: "v1.2.0", pinned: "v1.3.0", update_available: true, where: "http://127.0.0.1:3001", actions: ["update.freellmapi", "rollback.freellmapi"] }),
    part("ollama", "Ollama", "service", "machine", "Runs local models on this machine",
      { installed: true, version: "0.9.0", pinned: "0.9.0", where: "/usr/local/bin/ollama" }),
    part("polymetis", "Polymetis", "plugin", "profile", "Decides per session which skills a model gets",
      { installed: true, enabled: true, version: "0.2.1", where: "/plugins" }),
    part("holographic", "Holographic", "plugin", "profile", "Hermes's memory provider, keeping facts in this profile",
      { installed: true, enabled: true, version: "0.3.0", where: "/plugins" }),
    part("embedding-model", "Embedding model", "model", "machine", "Lets Holographic find facts by meaning, in the local Ollama",
      { installed: true, enabled: true, version: "nomic-embed-text", pinned: "nomic-embed-text", update_available: false, where: "http://127.0.0.1:11434" }),
    part("qmd", "qmd", "program", "user", "Local search over notes and documents",
      { installed: true, version: "1.0.4", pinned: "1.0.4", update_available: false, where: "/home/x/.local/bin/qmd" }),
    part("ponytail", "ponytail", "plugin", "profile", "Shorter replies and smaller code changes",
      { installed: true, enabled: true, version: "1.4.0", pinned: "v1.4.0", update_available: false, where: "/plugins",
        notes: ["Level full: it adds about 350 tokens to each turn"] }),
    part("rtk", "rtk", "program", "user", "Compresses command output to save tokens",
      { installed: true, enabled: false, version: "0.21.0", pinned: "0.22.1", update_available: true, where: "/home/x/.local/bin/rtk",
        actions: ["update.programs"], notes: ["0.23.0 is out upstream, and Polytropos pins 0.22.1. A Polytropos release moves the pin"] }),
    part("graphify", "graphify", "program", "user", "Builds a graph of a codebase or a folder of documents",
      { pinned: "0.4.2", actions: ["install.graphify"] }),
    part("ast-grep", "ast-grep", "program", "user", "Structural code search",
      { installed: true, version: "0.38.1", pinned: "0.38.1", update_available: false, where: "/home/x/.local/bin/ast-grep" }),
    part("opencode", "OpenCode", "program", "user", "Coding agent for the terminal, set up to use FreeLLMAPI",
      { installed: true, version: "0.15.0", pinned: "0.15.3", update_available: true, where: "/home/x/.local/bin/opencode",
        notes: ["It was installed outside Polytropos, which leaves it as it is"] }),
    part("context7", "context7", "mcp", "profile", "MCP server with library documentation",
      { installed: true, enabled: true, version: "1.0.13", pinned: "1.0.13", update_available: false, where: "/mcp" }),
    part("stack-canary", "stack-canary", "program", "user", "Tests whether a model's tool calls work",
      { installed: true, version: "a1b2c3d", pinned: "a1b2c3d", update_available: false, where: "/home/x/.local/bin/canary" }),
    part("superpowers", "superpowers", "plugin", "profile", "A set of working skills", { pinned: "v4.3.0" }),
    part("whatsapp-human-pace", "whatsapp-human-pace", "plugin", "profile", "Holds WhatsApp messages for a while and makes the replies read like a person's",
      { installed: true, enabled: true, version: "0.2.0", where: "/plugins" }),
  ] };
}

function pace(NOW) {
  return { pacing: true, pacing_from: "default", min_seconds: 300, max_seconds: 600, delay_from: "default", humanize: true,
    disclosure: true, disclosure_text: "Replies in this chat come from an assistant.", waiting: { chats: 2, messages: 3, next_due: NOW + 240 } };
}

function details(NOW) {
  const checks = ["A1", "A2", "A3", "A4", "A5", "A6"];
  return {
    gateway: { stale: { running: "0.3.9", installed: "0.4.0" }, command: "hermes gateway restart" },
    updates: { checked: NOW - 7200, errors: ["qmd: URLError"], parts: [
      { name: "context7", pinned: "1.0.13", latest: "1.0.14", newer: true, notes_url: "https://www.npmjs.com/package/@upstash/context7-mcp/v/1.0.14" },
      { name: "graphify", pinned: "0.4.2", latest: "0.4.2", newer: false, notes_url: "https://pypi.org/project/graphifyy/0.4.2/" },
      { name: "rtk", pinned: "0.22.1", latest: "v0.23.0", newer: true, notes_url: "https://github.com/rtk-ai/rtk/releases/tag/v0.23.0" }],
      polytropos: { latest: "v0.4.1", current: "0.4.0", newer: true, notes_url: "https://github.com/Lil-Clanky/polytropos/releases/tag/v0.4.1" } },
    canary: { installed: true, commit: "a1b2c3d", ollama: "0.9.0", tested: NOW - 3 * 3600,
      cloud: [{ model: "freellmapi/gemini-2.5-flash", verdict: "pass" }, { model: "freellmapi/llama-3.3-70b", verdict: null }],
      local: [
        { model: "ollama/qwen3:8b", verdict: "fail", passing: ["0.6.8"],
          checks: checks.map(function (c) { return { check: c, status: c === "A2" ? "fail" : c === "A5" ? null : "pass" }; }) },
        { model: "ollama/llama3.2:3b", verdict: "pass", passing: [], checks: checks.map(function (c) { return { check: c, status: "pass" }; }) }],
      elsewhere: [{ model: "freellmapi/mistral-small", verdict: "fail" }],
      matrix: { fetched: NOW - 86400, cells: 412, failed: null }, checks: checks },
    pace: pace(NOW),
    programs: {
      graphify: { note: "Install copies graphify's skill into this profile, so the agent knows how to use it.", added: [] },
      "ast-grep": { note: "Install adds Hermes's ast-grep skill to this profile.", added: ["skills/ast-grep"] },
      qmd: { note: "qmd runs three local models through node-llama-cpp. It downloads them on first use and keeps them loaded while it runs; the query expansion model alone is about 1.1 GB.",
        added: ["skills/qmd"], models_dir: "/home/x/.cache/qmd/models", models_bytes: 2.3e9 },
      opencode: { note: "FreeLLMAPI's setup-opencode added the freellmapi provider to OpenCode's config, made a FreeLLMAPI model OpenCode's default, and gave OpenCode its own copy of FreeLLMAPI's key.",
        added: ["skills/opencode"], auth_file: "/home/x/.local/share/opencode/auth.json",
        setup_command: "FREELLMAPI_URL=http://127.0.0.1:3001 npx -y freellmapi@0.9.0 setup-opencode" },
      context7: { note: "Install adds the MCP server context7 to this profile's config.yaml. It answers without an API key, with lower rate limits.",
        added: ["config.yaml: mcp_servers.context7"], mcp_entry: true, key: false } },
    toggles: { polymetis: "polymetis", ponytail: "ponytail", "whatsapp-human-pace": "whatsapp-human-pace" },
    hermes: "0.23.3", time: NOW,
  };
}

function report(NOW) {
  return { time: NOW - 600, counts: { fail: 1, warn: 2, info: 1, ok: 3 }, results: [
    { id: "freellmapi", part: "freellmapi", status: "fail", label: "FreeLLMAPI is not running", detail: "Cloud models do not answer.", fix: { action: "freellmapi.start", label: "Start FreeLLMAPI" } },
    { id: "gateway_code", part: "polytropos-router", status: "warn", label: "Chats still run router 0.3.9", detail: "0.4.0 is installed.", fix: { command: "hermes gateway restart" } },
    { id: "router.default", part: "polytropos-router", status: "ok", label: "The router is the default model", detail: "", fix: null },
    { id: "plugins.ponytail", part: "ponytail", status: "warn", label: "ponytail adds about 350 tokens to each turn", detail: "Level full.", fix: { action: "ponytail.set_level", label: "Set ponytail's level" } },
    { id: "programs.rtk", part: "rtk", status: "info", label: "rtk 0.21.0 is behind its pin 0.22.1", detail: "", fix: { action: "update.programs", label: "Update the programs" } },
    { id: "ollama", part: "ollama", status: "ok", label: "Ollama answers", detail: "0.9.0 on 127.0.0.1:11434", fix: null },
    { id: "memory", part: "holographic", status: "ok", label: "Holographic is the memory provider", detail: "", fix: null }],
    rechecked: { rtk: NOW - 120 }, rerun: ["freellmapi", "holographic", "ollama", "polytropos-router", "ponytail", "rtk"] };
}

function doctorView(NOW) {
  return { running: false, exit_code: 1, job: "jd0", error: null, report: report(NOW),
    lines: ["fail  FreeLLMAPI is not running", "warn  Chats still run router 0.3.9", "warn  ponytail adds about 350 tokens to each turn",
      "info  rtk 0.21.0 is behind its pin 0.22.1", "1 problem, 2 warnings"] };
}

/** A profile right after the pack install: only Polytropos and its router, nothing checked or tested yet. */
function fresh(NOW) {
  const list = partsList(NOW);
  list.updates_checked = null;
  list.parts = list.parts.map(function (p) {
    if (p.id === "polytropos") return Object.assign({}, p, { update_available: null, notes: [] });
    if (p.id === "polytropos-router") return Object.assign({}, p, { notes: [] });
    return part(p.id, p.name, p.kind, p.scope, p.what, { pinned: p.pinned });
  });
  const d = details(NOW);
  Object.assign(d, { gateway: { stale: null, command: "hermes gateway restart" }, updates: null, pace: null, toggles: {}, hermes: null,
    canary: { installed: false, commit: null, ollama: null, tested: null, cloud: [], local: [], elsewhere: [], matrix: { fetched: null, cells: 0, failed: null }, checks: d.canary.checks } });
  return { "GET /parts": list, "GET /parts/details": d };
}

function job(NOW, id, action, lines, result) {
  return { id: id, action: action, state: "done", started: NOW, ended: NOW, lines: lines, result: result, error: null };
}

function fixtures(o, NOW) {
  return {
    "GET /parts": partsList(NOW),
    "GET /parts/details": details(NOW),
    "GET /parts/doctor": doctorView(NOW),
    "PUT /parts/pace": function (rest, body) {
      return Object.assign(pace(NOW), body, "pacing" in body ? { pacing_from: "settings" } : {}, "min_seconds" in body ? { delay_from: "settings" } : {});
    },
    "POST /actions/parts.disable": { job: "jp1" },
    "GET /jobs/jp1": job(NOW, "jp1", "parts.disable", ["Switching ponytail off in this profile",
      "ponytail is off in this profile. A running gateway keeps it until it restarts: hermes gateway restart"],
      { part: "ponytail", plugin: "ponytail", on: false, unchanged: false, restart_required: true, gateway_reloaded: false,
        message: "ponytail is off in this profile. A running gateway keeps it until it restarts: hermes gateway restart" }),
    "POST /actions/doctor.part": { job: "jd2" },
    "GET /jobs/jd2": job(NOW, "jd2", "doctor.part", ["Checking again: programs", "info  rtk 0.21.0 is behind its pin 0.22.1"], { time: NOW, counts: { info: 1 }, results: [] }),
    "POST /actions/doctor.run": { job: "jd1" },
  };
}

// GET /actions with this package's entries, as the server lists them
const ACTIONS = [
  { id: "parts.enable", label: "Turn on", part: "polytropos", confirm: null, available: true, why: null },
  { id: "parts.disable", label: "Turn off", part: "polytropos", confirm: "This turns the plugin off in this profile. A running gateway keeps using it until it restarts.", available: true, why: null },
  { id: "doctor.run", label: "Run the doctor", part: "polytropos", confirm: null, available: true, why: null },
  { id: "doctor.part", label: "Check again", part: "polytropos", confirm: null, available: true, why: null },
  { id: "updates.check", label: "Check for updates", part: "polytropos", confirm: null, available: true, why: null },
  { id: "update.programs", label: "Update the programs", part: "polytropos", confirm: "This moves the programs that Polytropos installed to the versions it pins. Other programs stay as they are.", available: true, why: null },
  { id: "update.freellmapi", label: "Update FreeLLMAPI", part: "freellmapi", confirm: "This backs up FreeLLMAPI's database and keys, then moves it to the pinned release.", available: true, why: null },
  { id: "rollback.freellmapi", label: "Restore FreeLLMAPI's backup", part: "freellmapi", confirm: "FreeLLMAPI's database and keys go back to the backup from its last update.", available: true, why: null },
  { id: "canary.run", label: "Test the cloud models", part: "stack-canary", confirm: "This sends a few test requests to each cloud model in the routes, which uses some of their free quota.", available: true, why: null },
  { id: "canary.refresh", label: "Download the newest verdicts", part: "stack-canary", confirm: null, available: true, why: null },
  { id: "install.graphify", label: "Install graphify", part: "graphify", confirm: null, available: true, why: null },
];

async function checks(H) {
  const assert = H.assert, API = H.API, NOW = H.NOW;
  const withMine = { actions: H.fixtures()["GET /actions"].actions.concat(ACTIONS) };
  const routes = function (more) { return Object.assign({ "GET /actions": withMine }, more); };
  const named = function (name) { return function (n) { return H.hasClass("poly-parts-name")(n) && H.textOf(n) === name; }; };
  function cardOf(tree, cls, name) {
    const found = H.findAll(tree, H.hasClass(cls)).filter(function (c) { return H.findAll(c, named(name)).length; });
    assert.strictEqual(found.length, 1, "one card of " + name);
    return found[0];
  }
  function link(tree, text) { return H.findOne(tree, function (n) { return n.tag === "a" && H.textOf(n).indexOf(text) === 0; }, "the link " + text); }
  function section(tree, title) { return H.findOne(tree, function (n) { return n.tag === "section" && n.props["aria-label"] === title; }, "the section " + title); }
  function input(tree, id) { return H.findOne(tree, function (n) { return n.props.id === id && n.tag !== "label"; }, id); }
  async function page(url, more, label) {
    const env = H.load({ url: url, routes: routes(more) });
    const root = env.root(), roots = [env.h(env.registered.page)];
    const tree = await root.settle(roots);
    H.clean(root, tree, label);
    return { env: env, root: root, roots: roots, tree: tree };
  }

  // --- the Parts view: every part by kind, its state, versions, scope and place, what is new, the verdicts, the programs
  let off = false;  // ponytail, once its switch turned it off: /parts says so from then on
  const switching = {
    "POST /actions/parts.disable": function () { off = true; return { job: "jp1" }; },
    "GET /parts": function () {
      const list = partsList(NOW);
      list.parts.forEach(function (x) { if (x.id === "ponytail" && off) x.enabled = false; });
      return list;
    } };
  let p = await page("/polytropos?view=parts&profile=work", switching, "parts");
  let tree = p.tree, text = H.textOf(tree);
  assert.deepStrictEqual(H.findAll(tree, function (n) { return n.tag === "section" && /^(Plugins|Services|Models|Programs|MCP servers|Other parts)$/.test(n.props["aria-label"]); })
    .map(function (n) { return n.props["aria-label"]; }), ["Plugins", "Services", "Models", "Programs", "MCP servers"], "the parts by kind");
  assert.strictEqual(H.findAll(tree, H.hasClass("poly-parts-card")).length, 17, "a card per part");
  const card = function (name) { return H.textOf(cardOf(tree, "poly-parts-card", name)); };
  assert(card("Polytropos").indexOf("Newer release out") >= 0 && card("rtk").indexOf("Behind its pin") >= 0, "a part behind says so");
  assert(card("superpowers").indexOf("Not installed") >= 0 && card("Ollama").indexOf("This machine") >= 0, "state and scope in words");
  assert.strictEqual(link(cardOf(tree, "poly-parts-card", "Polytropos"), "Hermes's Plugins page").props.href, "/plugins?profile=work", "a plugin lives on Hermes's Plugins page");
  assert.strictEqual(link(cardOf(tree, "poly-parts-card", "context7"), "Hermes's MCP page").props.href, "/mcp?profile=work");
  const out = link(cardOf(tree, "poly-parts-card", "FreeLLMAPI"), "http://127.0.0.1:3001");
  assert(out.props.target === "_blank" && out.props.rel === "noopener noreferrer" && H.textOf(out).indexOf("(opens in a new tab)") > 0, "a page outside opens in a new tab and says so");
  assert.strictEqual(link(cardOf(tree, "poly-parts-card", "FreeLLMAPI"), "FreeLLMAPI").props.href, "/polytropos?profile=work&view=freellmapi", "a part links to its view");
  assert(text.indexOf("Chats still run router 0.3.9, and 0.4.0 is installed") >= 0, "the gateway with older router code");
  H.findOne(tree, function (n) { return n.props["aria-label"] === "Copy the command hermes gateway restart"; }, "the restart command, without Hermes's API");
  assert(text.indexOf("Polytropos v0.4.1 is out. This profile runs 0.4.0.") >= 0 && text.indexOf("Not checked: qmd: URLError.") >= 0, "what is new");
  assert(H.textOf(H.findOne(tree, H.hasClass("poly-parts-pack"), "the pack's lines")).indexOf("Hermes 0.23.3 runs this dashboard.") >= 0, "Hermes's version beside the pack's");
  assert.strictEqual(link(tree, "Release notes").props.href, "https://github.com/Lil-Clanky/polytropos/releases/tag/v0.4.1");
  const behind = section(tree, "Behind their pin");
  assert.deepStrictEqual(H.findAll(behind, function (n) { return n.tag === "li"; }).map(function (n) { return H.findOne(n, function (x) { return x.tag === "strong"; }, "name").children[0]; }),
    ["FreeLLMAPI", "rtk", "OpenCode"], "the parts behind their pin");
  assert(H.textOf(behind).indexOf("It was installed outside Polytropos") >= 0, "a part without an update says why");
  assert.deepStrictEqual(H.findAll(behind, function (n) { return n.tag === "button"; }).map(H.textOf), ["Update FreeLLMAPI", "Update the programs"], "the updates, no rollback");
  assert.deepStrictEqual(H.findAll(section(tree, "Newer upstream"), function (n) { return n.tag === "tr"; }).slice(1).map(function (r) { return H.textOf(r.children[0]); }),
    ["context7", "rtk"], "upstream releases newer than the pins");
  const canary = H.textOf(cardOf(tree, "poly-parts-card", "stack-canary"));
  ["freellmapi/gemini-2.5-flashpasses", "freellmapi/llama-3.3-70bnot tested", "Tested here 3 h ago", "Passes on Ollama 0.6.8", "Matrix downloaded 1 d ago, 412 verdicts.",
    "Tested earlier, in no route now: 1 model"].forEach(function (s) { assert(canary.indexOf(s) >= 0, "stack-canary shows " + s); });
  const cells = H.findAll(tree, H.hasClass("poly-parts-check"));
  assert.deepStrictEqual([cells[1], cells[4]].map(function (c) { return [H.textOf(c), c.props.className.split(" ").pop()]; }),
    [["fail", "poly-parts-check-fail"], ["not tested", "poly-parts-check-none"]], "each check in words");
  const pacing = H.textOf(cardOf(tree, "poly-parts-card", "whatsapp-human-pace"));
  assert(pacing.indexOf("2 chats, 3 messages. The next answer goes out in 4 min") >= 0 && pacing.indexOf("/pace now") >= 0, "waiting chats as counts, and how to answer them now");
  assert(card("qmd").indexOf("Its models take 2.3 GB in /home/x/.cache/qmd/models") >= 0, "qmd's models");
  assert(card("context7").indexOf("No API key, so it answers with lower rate limits") >= 0, "context7 without a key");
  H.findOne(cardOf(tree, "poly-parts-card", "OpenCode"), function (n) { return n.props["aria-label"] === "Copy the command FREELLMAPI_URL=http://127.0.0.1:3001 npx -y freellmapi@0.9.0 setup-opencode"; }, "OpenCode's setup");
  assert(card("OpenCode").indexOf("Polytropos never reads that file.") >= 0 && card("ast-grep").indexOf("skills/ast-grep") >= 0, "what install changed");
  assert(card("graphify").indexOf("Install graphify") >= 0 && H.findAll(tree, H.button("Turn on rtk")).length === 0, "a missing plugin has no switch");
  H.ok("parts: every part by kind, its state, versions, place and actions, what is new, verdicts, pace and programs");

  // a plugin switched off, after its question
  H.click(H.findOne(tree, H.button("Turn off ponytail"), "Turn off ponytail"));
  tree = await p.root.settle(p.roots);
  const ask = H.findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the question");
  assert(H.textOf(ask).indexOf("A running gateway keeps using it until it restarts.") >= 0 && H.posts(p.env).length === 0, "it asks first");
  H.click(H.findOne(ask, H.button("Turn off ponytail"), "the confirmation"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "parts switched");
  const sent = p.env.calls.filter(function (c) { return c.method === "POST"; });
  assert.deepStrictEqual(sent.map(function (c) { return [c.url, c.body]; }), [[API + "/actions/parts.disable", { args: { part: "ponytail" } }]], "the switch names its part");
  assert(H.textOf(tree).indexOf("Turn off ponytail: done") >= 0, "and says it is done");
  // the switch is now the other action: a new button, without the check mark, Done or log of the one that ran
  const pony = cardOf(tree, "poly-parts-card", "ponytail");
  H.findOne(pony, H.button("Turn on ponytail"), "the switch, swapped");
  assert(H.textOf(pony).indexOf("Done") < 0 && !H.findAll(pony, H.hasClass("poly-check")).length && !H.findAll(pony, H.hasClass("poly-job-log")).length,
    "the other action shows nothing of the one that ran");
  assert(H.textOf(H.findOne(pony, H.hasClass("poly-parts-switched"), "what the switch said")) === "ponytail is off in this profile. A running gateway keeps it until it restarts: hermes gateway restart"
    && H.textOf(H.findOne(pony, H.hasClass("poly-badge"), "the state")) === "Off", "the card keeps what the switch said, and its state is Off");

  // the pace settings: a range the plugin cannot take does not save; a save sends what changed, the range together
  input(tree, "poly-parts-pace-min").props.onChange({ target: { value: "60" } });
  tree = await p.root.settle(p.roots);
  input(tree, "poly-parts-pace-max").props.onChange({ target: { value: "30" } });
  tree = await p.root.settle(p.roots);
  const save = function () { return H.findOne(tree, H.button("Save"), "Save"); };
  assert(H.textOf(tree).indexOf("The shortest delay is longer than the longest.") >= 0 && save().props.disabled, "a bad range does not save");
  input(tree, "poly-parts-pace-max").props.onChange({ target: { value: "180" } });
  tree = await p.root.settle(p.roots);
  H.click(input(tree, "poly-parts-pace-human"));
  tree = await p.root.settle(p.roots);
  H.click(save());
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "pace saved");
  const puts = p.env.calls.filter(function (c) { return c.method === "PUT"; });
  assert.deepStrictEqual(puts.map(function (c) { return [c.url, c.body]; }), [[API + "/parts/pace", { humanize: false, min_seconds: 60, max_seconds: 180 }]]);
  assert(H.textOf(tree).indexOf("Saved") >= 0 && H.textOf(tree).indexOf("whatsapp-human-pace saved") >= 0, "the card says saved");
  H.ok("parts: a plugin switched off after its question, pace settings checked and saved");

  // chats that a gateway held before it stopped, and OpenCode's command left out when the router's address hides a key
  const held = details(NOW);
  held.pace.waiting = { chats: 2, messages: 3, next_due: NOW - 3600 };
  held.programs.opencode = Object.assign({}, held.programs.opencode, { setup_command: null,
    setup_note: "Run npx -y freellmapi@0.9.0 setup-opencode with FREELLMAPI_URL set to the base_url of the router's freellmapi upstream in config.yaml. This page does not show that address, because it holds a user name, password or query." });
  const v = await page("/polytropos?view=parts", { "GET /parts/details": held }, "parts, held over");
  const paced = H.textOf(cardOf(v.tree, "poly-parts-card", "whatsapp-human-pace"));
  assert(paced.indexOf("2 chats, 3 messages, held from before the gateway last stopped. Each chat's texts go along with its next message") >= 0
    && paced.indexOf("goes out") < 0 && paced.indexOf("/pace now") < 0, "texts a stopped gateway held go along with each chat's next message, not now");
  const opencode = cardOf(v.tree, "poly-parts-card", "OpenCode");
  assert(H.textOf(opencode).indexOf("This page does not show that address, because it holds a user name, password or query. Polytropos never reads that file.") >= 0
    && !H.findAll(opencode, function (n) { return /^Copy the command/.test(n.props["aria-label"] || ""); }).length, "no command to copy without its address");
  H.ok("parts: chats held before the gateway stopped, and a setup command whose address stays on the server");

  // the gateway restarted through Hermes's own API and question, and what it says when the restart fails
  for (const end of [{ code: 0, says: "Restarted" }, { code: 1, says: "The restart ended with exit code 1: Gateway failed to start" }]) {
    const env = H.load({ url: "/polytropos?view=parts", routes: routes({}) });
    const asked = [];
    env.window.__HERMES_PLUGIN_SDK__.api = {
      restartGateway: function () { asked.push("restart"); return Promise.resolve({ name: "gateway-restart", pid: 4242 }); },
      getActionStatus: function (name, lines) {
        asked.push(name + " " + lines);
        return Promise.resolve({ name: name, running: false, exit_code: end.code, pid: 4242, lines: [end.code ? "Gateway failed to start" : "Gateway restarted"] });
      } };
    const root = env.root(), roots = [env.h(env.registered.page)];
    let t = await root.settle(roots);
    H.click(H.findOne(t, H.button("Restart gateway"), "Restart gateway"));
    t = await root.settle(roots);
    const dialog = H.findOne(t, function (n) { return n.props.role === "alertdialog" && n.props["aria-label"] === "Restart gateway?"; }, "Hermes's question");
    assert.deepStrictEqual(asked, [], "nothing restarts before the answer");
    H.click(H.findOne(dialog, H.button("Restart gateway"), "the confirmation"));
    t = await root.settle(roots);
    H.clean(root, t, "gateway restart " + end.code);
    assert.deepStrictEqual(asked, ["restart", "gateway-restart 5"], "Hermes restarts it, and says how it went");
    assert(H.textOf(t).indexOf(end.says) >= 0, "says " + end.says);
  }
  H.ok("parts: the gateway restarts through Hermes's API, after Hermes's own question");

  // --- the Doctor view: grouped by part in the parts' order, worst first, each fix, a part checked again, the output
  p = await page("/polytropos?view=doctor", {}, "doctor");
  tree = p.tree;
  const groups = H.findAll(tree, H.hasClass("poly-parts-doctor-part"));
  assert.deepStrictEqual(groups.map(function (g) { return H.textOf(H.findOne(g, H.hasClass("poly-parts-name"), "a name")); }),
    ["Polytropos router", "FreeLLMAPI", "Ollama", "Holographic", "ponytail", "rtk"], "grouped by part, in the order of the parts");
  assert.deepStrictEqual(H.findAll(groups[0], H.hasClass("poly-parts-check-row")).map(function (r) { return r.props.className.split(" ").pop(); }),
    ["poly-parts-status-warn", "poly-parts-status-ok"], "the worst result first");
  H.findOne(groups[0], function (n) { return n.props["aria-label"] === "Copy the command hermes gateway restart"; }, "a fix to copy");
  assert(!H.findOne(groups[1], H.button("Start FreeLLMAPI"), "a fix to run").props.disabled, "a fix the server offers runs");
  assert(H.findOne(groups[4], H.button("Set ponytail's level"), "another package's fix").props.disabled
    && H.textOf(groups[4]).indexOf("This server does not offer this action.") >= 0, "a fix the server lacks says so");
  assert(H.textOf(groups[5]).indexOf("Checked again 2 min ago") >= 0, "when a part was checked again");
  text = H.textOf(tree);
  assert(["1 problem", "2 warnings", "1 note", "3 OK", "Last run 10 min ago"].every(function (s) { return text.indexOf(s) >= 0; }), "the run's counts and time");
  const log = H.findOne(tree, H.hasClass("poly-job-log"), "the output");
  assert(H.textOf(log).indexOf("Output of the last run, exit code 1, 5 lines") === 0 && !log.props.open, "the output, folded after a run that ended");
  H.click(H.findOne(groups[5], H.button("Check rtk again"), "Check rtk again"));
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, H.button("Run the doctor"), "Run the doctor"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "doctor ran");
  assert.deepStrictEqual(p.env.calls.filter(function (c) { return c.method === "POST"; }).map(function (c) { return [c.url, c.body]; }),
    [[API + "/actions/doctor.part", { args: { part: "rtk" } }], [API + "/actions/doctor.run", { args: {} }]], "a part checked again, then the whole run");
  H.ok("doctor: grouped by part, worst first, fixes as buttons or commands, a part checked again, the run and its output");

  // a run that stopped early shows why, open; a run going shows its output so far; no run, and a run without results
  const states = [
    [{ running: false, exit_code: 2, job: "jd3", error: "The doctor stopped before it saved results (exit code 2)", report: report(NOW),
      lines: ["Traceback (most recent call last):", "ModuleNotFoundError: No module named 'yaml'"] },
      ["The doctor stopped before it saved results (exit code 2)", "Output of the last run, exit code 2, 2 lines", "ModuleNotFoundError"], true],
    [{ running: true, exit_code: null, job: "jd4", error: null, report: null, lines: ["Checking FreeLLMAPI"] },
      ["The doctor runs for the first time in this profile.", "Output so far, 1 line", "Running the doctor…"], true],
    [{ running: false, exit_code: null, job: null, error: null, report: null, lines: [] }, ["The doctor has not run in this profile yet."], null],
    [{ running: false, exit_code: 0, job: "jd5", error: null, report: { time: NOW - 60, counts: {}, results: [], rechecked: {}, rerun: [] }, lines: [] },
      ["The last run has no results.", "exit code 0, 0 lines", "It printed nothing."], false],
  ];
  for (const s of states) {
    const d = await page("/polytropos?view=doctor", { "GET /parts/doctor": s[0] }, "doctor " + s[1][0]);
    const t = H.textOf(d.tree);
    s[1].forEach(function (want) { assert(t.indexOf(want) >= 0, "doctor shows " + want); });
    const logs = H.findAll(d.tree, H.hasClass("poly-job-log"));
    assert.strictEqual(logs.length ? !!logs[0].props.open : null, s[2], s[1][0] + ": the output is " + (s[2] ? "open" : "folded"));
  }
  H.ok("doctor: a run that stopped early, one going, none yet, and one without results");

  // --- every view and card while its data loads, fails, or meets a server without the route
  const views = [
    ["parts", "/parts", ["Loading the parts", "Could not list the parts: The server failed (500)", "older Polytropos server side"]],
    ["parts", "/parts/details", ["Loading more about stack-canary", "Could not read more about the parts: The server failed (500)", "older Polytropos server side"]],
    ["doctor", "/parts/doctor", ["Loading the doctor's last run", "Could not read the doctor's last run: The server failed (500)", "older Polytropos server side"]],
    ["overview", "/parts", ["Loading the companions", "Could not list the companions: The server failed (500)", null]],
  ];
  for (const v of views) {
    for (const [i, answer] of ["pending", 500, 404].entries()) {
      const more = {};
      more["GET " + v[1]] = answer;
      const d = await page("/polytropos?view=" + v[0], more, v[0] + " with " + v[1] + " " + answer);
      const t = H.textOf(d.tree), want = v[2][i];
      if (want) assert(t.indexOf(want) >= 0 || H.findAll(d.tree, function (n) { return n.props["aria-label"] === want; }).length, v[0] + ", " + v[1] + " " + answer + ": " + want);
      else assert(t.indexOf("Companions") < 0, "an older server: the Overview stays as it was");
    }
  }
  H.ok("parts, doctor and companions: loading, failing and an older server");

  // --- right after the pack install: nothing behind, checked, tested or installed beside the plugins
  const empty = fresh(NOW);
  let t = H.textOf((await page("/polytropos?view=parts", empty, "parts, fresh")).tree);
  ["Not checked in the last day.", "Every installed part is at its pin.", "No route has a cloud model on this machine.", "Not tested on this machine yet.",
    "Ollama is not installed, so the published verdicts do not apply.", "No route has a local Ollama model.", "The matrix has not been downloaded yet."]
    .forEach(function (s) { assert(t.indexOf(s) >= 0, "a fresh profile: " + s); });
  assert(t.indexOf("Chats still run") < 0 && t.indexOf("Newer upstream") < 0 && t.indexOf("runs this dashboard") < 0, "a fresh profile: nothing stale, nothing newer, no Hermes version it cannot read");
  t = H.textOf((await page("/polytropos", empty, "companions, fresh")).tree);
  assert(t.indexOf("No companion is installed in this profile.") >= 0, "a fresh profile: no companion");
  const slot = H.load({ url: "/plugins", routes: routes(empty) }), slotRoot = slot.root();
  const slotTree = await slotRoot.settle([slot.h(slot.registered.slots["plugins:top"])]);
  H.clean(slotRoot, slotTree, "plugins:top, fresh");
  assert(H.textOf(slotTree).indexOf("Polytropos has installed nothing beside the plugins yet.") >= 0, "a fresh profile: the Plugins page card says so");
  H.ok("parts, companions and plugins:top right after the pack install");

  // --- the Companions on the Overview
  p = await page("/polytropos", {}, "companions");
  const companions = H.findOne(p.tree, function (n) { return H.hasClass("poly-card")(n) && H.textOf(n).indexOf("Companions") === 0; }, "the Companions card");
  const rows = H.findAll(companions, function (n) { return n.tag === "li"; }).map(H.textOf);
  assert.strictEqual(rows.length, 9, "every installed companion");
  assert(rows.indexOf("rtk0.21.0, pin 0.22.1Behind its pin") >= 0 && rows.indexOf("ponytail1.4.0On") >= 0, "its version, pin and state");
  assert(H.textOf(companions).indexOf("Not installed: graphify, superpowers.") >= 0, "and what is not installed");
  assert.strictEqual(link(companions, "All parts").props.href, "/polytropos?view=parts");
  H.ok("overview: the companions, their versions against the pins");

  // --- the card on Hermes's Plugins page, with and without the SDK's components, and nothing when it cannot say
  for (const components of [true, false]) {
    const label = "plugins:top " + (components ? "with" : "without") + " components";
    const env = H.load({ url: "/plugins", components: components, sdkVersion: components ? "1.1.0" : null, routes: routes({}) });
    const root = env.root(), roots = [env.h(env.registered.slots["plugins:top"])];
    const t = await root.settle(roots);
    H.clean(root, t, label);
    const body = H.findOne(t, function (n) { return n.tag === "tbody"; }, "the table");
    assert.deepStrictEqual(body.children.map(function (r) { return H.textOf(r.children[0]) + " " + H.textOf(r.children[3]); }),
      ["FreeLLMAPI behind", "Ollama not compared", "Embedding model at its pin", "qmd at its pin", "rtk behind", "ast-grep at its pin",
        "OpenCode behind", "context7 at its pin", "stack-canary at its pin"], label + ": what Polytropos moves, against its pins");
    assert.deepStrictEqual(H.findAll(t, function (n) { return n.tag === "button"; }).map(H.textOf).filter(function (s) { return /^Update /.test(s); }),
      ["Update FreeLLMAPI", "Update the programs"], label + ": the updates");
    assert(H.textOf(t).indexOf("Polytropos parts") >= 0 && H.textOf(t).indexOf("Chats still run router 0.3.9") >= 0, label + ": the card and the gateway");
    assert.strictEqual(link(t, "All parts").props.href, "/polytropos?view=parts");
  }
  for (const answer of ["pending", 404, 500]) {
    const env = H.load({ url: "/plugins", routes: routes({ "GET /parts": answer }) });
    const root = env.root(), t = await root.settle([env.h(env.registered.slots["plugins:top"])]);
    H.clean(root, t, "plugins:top " + answer);
    assert.strictEqual(H.textOf(t), "", "plugins:top shows nothing while /parts is " + answer);
  }
  H.ok("plugins:top: the parts against their pins with their updates, with and without components, and nothing when it cannot say");
}

module.exports = { views: ["parts", "doctor"], slots: ["plugins:top"],
  marks: { parts: "Hermes updates the pack's plugins itself", doctor: "grouped by part" }, fixtures: fixtures, checks: checks };
