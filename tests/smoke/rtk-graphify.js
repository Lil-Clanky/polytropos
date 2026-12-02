// p2-rtk-graphify: the Token savers view (rtk and graphify) and the savings card on Hermes's Analytics page, with
// realistic answers and their empty, error and loading states. docs/dev/rtk-graphify.md has the routes.

const MINE = ["install.rtk", "install.graphify", "rtk.ledger.on", "rtk.ledger.off", "rtk.history", "rtk.exclude.add",
  "rtk.exclude.remove", "rtk.telemetry.off", "rtk.repair", "graphify.build", "graphify.hook.on", "graphify.hook.off",
  "graphify.hint.on", "graphify.hint.off", "graphify.log.on", "graphify.log.off", "parts.enable", "parts.disable"];
const CONFIRM = { "rtk.ledger.on": "Polytropos sets RTK_DB_PATH in this profile's .env.", "graphify.hook.on": "graphify adds hooks.",
  "graphify.hint.on": "Polytropos adds a short marked section to AGENTS.md.", "graphify.log.on": "graphify writes each query.", "rtk.repair": "rtk ignores its whole config.toml.",
  "parts.disable": "This turns the plugin off in this profile." };

function day(NOW, back) { return new Date((NOW - back * 86400) * 1000).toISOString().slice(0, 10); }

function rtk(NOW, over) {
  return function (rest) {
    const days = Number((/days=(\d+)/.exec(rest || "") || [])[1] || 30), series = [];
    for (let i = days - 1; i >= 0; i--) series.push({ day: day(NOW, i), saved: i % 3 ? 4200 + 37 * i : 0, commands: i % 3 ? 14 : 0 });
    const saved = series.reduce(function (a, x) { return a + x.saved; }, 0), commands = series.reduce(function (a, x) { return a + x.commands; }, 0);
    return Object.assign({
      installed: true, profile: "default", scope: "machine", error: null,
      ledger: { on: false, path: "/home/me/.hermes/plugin-data/polytropos/rtk-history.db", started: false },
      plugin: { name: "rtk-rewrite", installed: true, enabled: true },
      total: { saved: 1834567, commands: 1402, input: 2401230, time_ms: 654300, avg_ms: 466.7, pct: 76.4 },
      period: { days: days, since: series[0].day, until: series[days - 1].day, saved: saved, commands: commands, input: saved * 4,
        time_ms: commands * 450, pct: 75, series: series },
      live: { state: "ok", rewritable: 12, recorded: 40, text: "rtk recorded 40 commands on the days the agent ran 12 that it rewrites." },
      settings: { tracking: true, history_days: 90, exclude: ["git log"], telemetry: false, consent: false, path: "/home/me/.config/rtk/config.toml",
        problem: null, repair: [], history_choices: [7, 14, 30, 60, 90, 180, 365], telemetry_env_off: false, telemetry_sending: false },
    }, over || {});
  };
}

function series(n) { const out = []; for (let i = 0; i < 30; i++) out.push(i % 4 ? 0 : n); return out; }

function project(NOW, over) {
  return Object.assign({ id: "a1b2c3d4e5f6", name: "polytropos", root: "/home/me/src/polytropos", listed: true, git: true, commits: true,
    repo: "/home/me/src/polytropos", hook: true, hint: true, hint_file: "AGENTS.md",
    graph: { readable: true, nodes: 2170, edges: 4833, communities: 41, commit: "8646b81", version: "0.9.124", extracted: 4710, inferred: 120, ambiguous: 3,
      size: 1574980, built: NOW - 7200, age: 7200, behind: 0, fresh: true, cost: null, report: true, needs_update: false },
    usage: { queries: 17, last: NOW - 600, kinds: { query: 12, explain: 5 },
      per_kind: { query: { count: 12, per_day: 0.4, series: series(1), nodes: 23.5, ms: 840 }, explain: { count: 5, per_day: 0.17, series: series(0), nodes: null, ms: null } } } },
    over || {});
}

function graphify(NOW) {
  return { installed: true, version: { installed: "0.9.124", pinned: "0.9.124" },
    skill: { present: true, version: "0.9.120", uses: 7, last: NOW - 3600 },
    log: { on: true, path: "/home/me/.hermes/plugin-data/polytropos/graphify-queries.jsonl", days: 30 },
    projects: [
      project(NOW),
      project(NOW, { id: "0f0f0f0f0f0f", name: "notes-site", root: "/home/me/src/notes-site/site", repo: "/home/me/src/notes-site", hook: false,
        hint: false, hint_file: "CLAUDE.md", usage: null,
        graph: { readable: true, nodes: 310, edges: 702, communities: 9, commit: "1234567", version: "0.9.120", extracted: 702, inferred: 0, ambiguous: 0,
          size: 210000, built: NOW - 86400 * 3, age: 86400 * 3, behind: 3, fresh: false, cost: { input: 182000, output: 24000, runs: 2 }, report: true,
          needs_update: true } }),
      project(NOW, { id: "abcdefabcdef", name: "scratch", root: "/home/me/scratch", git: false, commits: false, repo: null, hook: null, hint: false,
        hint_file: "AGENTS.md", usage: null, graph: null }),
    ] };
}

const REPORT = { id: "a1b2c3d4e5f6", name: "polytropos", title: "Graph Report - polytropos", built: 0, truncated: false, sections: [
  { title: "God Nodes (most connected - your core abstractions)", items: [{ type: "ol", n: 1, text: "status() - 89 edges" }] },
  { title: "Surprising Connections", items: [{ type: "li", text: "board_status --calls--> core  [INFERRED 0.82]", sub: "board.py → docs" },
    { type: "h3", text: "Community 3 - \"Router\"" }, { type: "p", text: "<script>not html</script>" }], more: 4 }] };

const EXPLAIN = { found: true, project: "a1b2c3d4e5f6", id: "board_status", label: "status()", kind: "code", group: "status", file: "board.py",
  where: "L489", degree: 3, more: 1, connections: [
    { id: "board_config", label: "config()", relation: "calls", confidence: "EXTRACTED", way: "out", file: "board.py" },
    { id: "readme", label: "README.md", relation: "references", confidence: "INFERRED", way: "in", file: "README.md" }] };

const PER_PROJECT = { days: 30, scope: "machine", error: null, more: 0, projects: [
  { root: "/home/me/src/polytropos", name: "polytropos", saved: 98000, commands: 210, pct: 71.5, time_ms: 94000 }] };

const GRAPH = { id: "a1b2c3d4e5f6", name: "polytropos", total_nodes: 4, total_edges: 3, trimmed: false,
  nodes: [{ id: "board_status", label: "status()", kind: "code", group: "status", file: "board.py", where: "L489" },
    { id: "board_config", label: "config()", kind: "code", group: "status", file: "board.py", where: "L120" },
    { id: "readme", label: "README.md", kind: "document", group: "docs", file: "README.md", where: null },
    { id: "why", label: "The health cards", kind: "rationale", group: "status", file: "board.py", where: "L491" }],
  edges: [{ source: "board_status", target: "board_config", kind: "EXTRACTED", weight: 1 },
    { source: "readme", target: "board_status", kind: "INFERRED", weight: 0.6 },
    { source: "why", target: "board_status", kind: "EXTRACTED", weight: 1 }] };

function actions(available) {
  return { actions: MINE.map(function (id) {
    return { id: id, label: id, part: id.indexOf("graphify") >= 0 ? "graphify" : "rtk", confirm: CONFIRM[id] || null,
      available: available, why: available ? null : "Not on this machine." };
  }) };
}

module.exports = {
  views: ["savers"],
  marks: { savers: "rtk: shorter command output" },
  fixtures: function (o, NOW) {
    return { "GET /rtk": rtk(NOW), "GET /graphify": graphify(NOW), "GET /graphify/graph": GRAPH, "GET /rtk/projects": PER_PROJECT,
      "GET /graphify/report": REPORT, "GET /graphify/explain": EXPLAIN };
  },
  checks: async function (H) {
    const NOW = H.NOW, assert = H.assert;
    async function view(routes, where) {
      const env = H.load({ url: "/polytropos?view=savers", routes: routes });
      const root = env.root(), roots = [env.h(env.registered.page)];
      const tree = await root.settle(roots);
      H.clean(root, tree, where);
      return { env: env, root: root, roots: roots, tree: tree, text: H.textOf(tree) };
    }

    // the whole view with every action on offer
    // the graph itself draws on a canvas, which this harness has not: PolyGraph's own tests cover the drawing
    // (tests/js/graph_layout.test.mjs), so the graph card is checked here while it loads and after it failed
    let v = await view({ "GET /actions": actions(true), "POST /actions/rtk.exclude.add": { result: { ok: true } }, "GET /graphify/graph": "pending",
      "POST /actions/graphify.build": { job: "rg1" }, "GET /jobs/rg1": { id: "rg1", action: "graphify.build", state: "done", started: NOW, ended: NOW, lines: ["$ graphify update ."], result: {}, error: null } }, "savers");
    assert(v.text.indexOf("Working: ") >= 0, "rtk says it works");
    assert(v.text.indexOf("estimated tokens saved in 30 days, all agents on this machine") >= 0, "the numbers name their scope, as estimates");
    assert(v.text.indexOf("rtk counts its days in UTC") >= 0 && v.text.indexOf("not the tokens a provider counts or bills") >= 0, "and their days and kind");
    assert(v.text.indexOf("2 min") >= 0 && v.text.indexOf("those commands ran, 0.5 s each on average") >= 0, "the time the commands ran");
    assert(v.text.indexOf("Off, as rtk ships: it sends nothing.") >= 0, "telemetry, off");
    assert(v.text.indexOf("git log") >= 0 && v.text.indexOf("Stop excluding git log") >= 0, "the exclusions, each with its button");
    assert(v.text.indexOf("2,170 nodes, 4,833 links, 41 communities") >= 0, "a graph's size");
    assert(v.text.indexOf("97% found in the source, 2% inferred, 0% uncertain") >= 0, "how sure its links are");
    assert(v.text.indexOf("3 commits behind") >= 0 && v.text.indexOf("up to date") >= 0 && v.text.indexOf("no graph yet") >= 0, "freshness of each project");
    assert(v.text.indexOf("documents changed") >= 0 && v.text.indexOf("run the graphify skill with --update") >= 0, "documents that need a model");
    assert(v.text.indexOf("182k tokens in and 24k out, over 2 builds with a model") >= 0, "a build that used a model says so");
    assert(v.text.indexOf("none: built from the code alone, without a model") >= 0, "a free build says so");
    assert(v.text.indexOf("17 queries in 30 days") >= 0, "the query log's count");
    assert(v.text.indexOf("Questions") >= 0 && v.text.indexOf("Explain a name") >= 0 && v.text.indexOf("23.5") >= 0 && v.text.indexOf("0.8 s") >= 0,
      "the queries per kind, with what they returned and took");
    assert(v.text.indexOf("in AGENTS.md") >= 0 && H.findAll(v.tree, H.button("Add the hint to CLAUDE.md")).length === 1, "the hint's file");
    assert(v.text.indexOf("/home/me/src/notes-site/site") >= 0 && v.text.indexOf("Repository") >= 0, "a project deep in a repository");
    assert(v.text.indexOf("graphify 0.9.124, the version Polytropos pins") >= 0, "graphify's version against the pin");
    assert(v.text.indexOf("from graphify 0.9.120") >= 0 && v.text.indexOf("Hermes loaded it 7 times") >= 0 &&
      H.findAll(v.tree, H.button("Write the skill anew")).length === 1, "an old skill, how often it is used, and the way to renew it");
    assert(v.text.indexOf("$") < 0, "never a dollar");
    // the numbers per project, asked only when opened
    assert(v.env.asked("/rtk/projects?days=30") === 0, "per project costs an rtk run per folder, so not before it is opened");
    H.click(H.findOne(v.tree, H.button("Show the numbers per project"), "per project"));
    let tree = await v.root.settle(v.roots);
    H.clean(v.root, tree, "savers per project");
    assert(v.env.asked("/rtk/projects?days=30") === 1 && H.textOf(tree).indexOf("98,000") >= 0 && H.textOf(tree).indexOf("71.5%") >= 0, "per project");
    // the report, as text
    H.click(H.findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Show the report of polytropos"; }, "Show the report"));
    tree = await v.root.settle(v.roots);
    H.clean(v.root, tree, "savers with a report");
    assert(v.env.asked("/graphify/report?project=a1b2c3d4e5f6&built=" + (NOW - 7200)) === 1, "the report of the build shown");
    assert(H.textOf(tree).indexOf("1. status() - 89 edges") >= 0 && H.textOf(tree).indexOf("4 more lines in GRAPH_REPORT.md.") >= 0, "the report's lines");
    assert(H.findAll(tree, function (n) { return n.tag === "script"; }).length === 0 && H.textOf(tree).indexOf("<script>not html</script>") >= 0, "as text, never HTML");
    // add an exclusion: the field, then its button
    const field = H.findOne(v.tree, function (n) { return n.props["aria-label"] === "A command for rtk to leave alone"; }, "the exclusion field");
    field.props.onChange({ target: { value: "cargo test" } });
    tree = await v.root.settle(v.roots);
    H.click(H.findOne(tree, H.button("Leave cargo test alone"), "the exclude button"));
    tree = await v.root.settle(v.roots);
    H.clean(v.root, tree, "savers after an exclusion");
    const sent = v.env.calls.filter(function (c) { return c.method === "POST" && c.url === H.API + "/actions/rtk.exclude.add"; });
    assert.deepStrictEqual(sent.map(function (c) { return c.body; }), [{ args: { command: "cargo test" } }], "the exclusion goes to the server as typed");
    // build a graph, then open one
    H.click(H.findAll(tree, H.button("Build the graph"))[0]);
    tree = await v.root.settle(v.roots);
    assert(H.posts(v.env).indexOf(H.API + "/actions/graphify.build") >= 0, "the build runs on the server");
    H.click(H.findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Show the graph of polytropos"; }, "Show the graph"));
    tree = await v.root.settle(v.roots);
    H.clean(v.root, tree, "savers with a graph loading");
    assert(H.textOf(tree).indexOf("Graph of polytropos") >= 0, "the graph opens");
    assert(H.findAll(tree, function (n) { return n.props["aria-label"] === "Loading the graph"; }).length === 1, "and loads");
    assert(v.env.asked("/graphify/graph?project=a1b2c3d4e5f6&built=" + (NOW - 7200)) === 1, "for that project's build");
    const failed = await view({ "GET /graphify/graph": 500, "GET /rtk/projects": 500, "GET /graphify/report": 409 }, "savers, graph failed");
    H.click(H.findOne(failed.tree, H.button("Show the numbers per project"), "per project"));
    H.click(H.findOne(failed.tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Show the report of polytropos"; }, "Show the report"));
    tree = await failed.root.settle(failed.roots);
    H.clean(failed.root, tree, "savers, per project and report failed");
    assert(H.textOf(tree).indexOf("Could not load the numbers per project") >= 0 && H.textOf(tree).indexOf("Could not load the report") >= 0, "each says it failed");
    H.click(H.findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Show the graph of polytropos"; }, "Show the graph"));
    tree = await failed.root.settle(failed.roots);
    H.clean(failed.root, tree, "savers, graph failed");
    assert(H.textOf(tree).indexOf("Could not load the graph") >= 0, "a graph that fails to load says so");
    H.click(H.findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Close the graph of polytropos"; }, "Close"));
    tree = await failed.root.settle(failed.roots);
    assert(H.textOf(tree).indexOf("Graph of polytropos") < 0, "Close closes it");
    H.ok("rtk-graphify: the Token savers view, its numbers, an exclusion, a build and a graph card");

    // the plugin switch: the Parts actions, which switch the profile on screen; the command without them
    assert(v.text.indexOf("plugins enable rtk-rewrite") < 0 && H.findAll(v.tree, H.button("Turn off rtk's Hermes plugin")).length === 1,
      "an enabled plugin offers Turn off, not a command");
    const off = { profile: "work", plugin: { name: "rtk-rewrite", installed: true, enabled: false },
      live: { state: "off", text: "rtk's Hermes plugin is not enabled in this profile, so it rewrites nothing here." } };
    v = await view({ "GET /actions": actions(true), "GET /rtk": rtk(NOW, off) }, "savers, plugin off");
    assert(H.findAll(v.tree, H.button("Turn on rtk's Hermes plugin")).length === 1 && v.text.indexOf("plugins enable rtk-rewrite") < 0
      && v.text.indexOf("Off in this profile") >= 0, "a disabled plugin offers Turn on for the profile on screen");
    v = await view({ "GET /actions": actions(false), "GET /rtk": rtk(NOW, off) }, "savers, plugin off, no switch");
    assert(v.text.indexOf("hermes -p work plugins enable rtk-rewrite") >= 0, "without the action, the command for its profile");

    // rtk stopped, a broken config, the ledger on
    v = await view({ "GET /actions": actions(true), "GET /rtk": rtk(NOW, { scope: "profile",
      ledger: { on: true, path: "/home/me/.hermes/plugin-data/polytropos/rtk-history.db", started: true },
      live: { state: "stopped", rewritable: 9, recorded: 0, text: "The agent ran 9 commands in the last 24 hours that rtk rewrites, and rtk recorded none on those days." },
      settings: { tracking: true, history_days: 90, exclude: [], telemetry: true, consent: false, path: "/home/me/.config/rtk/config.toml",
        problem: "rtk's config.toml has a [tracking] table without enabled and history_days", repair: ["tracking.enabled"],
        history_choices: [7, 14, 30, 60, 90, 180, 365], telemetry_env_off: false, telemetry_sending: false } }) }, "savers, rtk stopped");
    const alert = H.findAll(v.tree, function (n) { return n.props.role === "alert" && H.textOf(n).indexOf("Stopped rewriting") >= 0; });
    assert(alert.length === 1, "a stop is an alert");
    assert(v.text.indexOf("this profile's own numbers") >= 0 && v.text.indexOf("tokens saved in 30 days, this profile") >= 0, "the ledger's scope");
    assert(v.text.indexOf("On, sends nothing") >= 0 && v.text.indexOf("rtk sends nothing until you agree") >= 0, "telemetry on without consent sends nothing");
    assert(H.findAll(v.tree, H.button("rtk.repair")).length === 1 && H.findAll(v.tree, H.button("rtk.telemetry.off")).length === 1, "repair and telemetry offered");
    H.click(H.findOne(v.tree, H.button("rtk.repair"), "repair"));
    const asked = await v.root.settle(v.roots);
    assert(H.textOf(asked).indexOf("rtk ignores its whole config.toml.") >= 0, "repair asks first");
    H.ok("rtk-graphify: a stop, a broken config, the ledger, telemetry and the plugin command");

    // an older graphify than the pin, no skill, and nothing per project
    v = await view({ "GET /actions": actions(true), "GET /graphify": Object.assign(graphify(NOW), { version: { installed: "0.9.120", pinned: "0.9.124" },
      skill: { present: false, version: null, uses: null, last: null } }), "GET /rtk/projects": { days: 30, scope: "machine", error: null, more: 0, projects: [] } }, "savers, old graphify");
    assert(v.text.indexOf("graphify 0.9.120") >= 0 && H.findAll(v.tree, H.button("Install graphify 0.9.124")).length === 1, "an older graphify than the pin");
    assert(v.text.indexOf("not in this profile") >= 0 && H.findAll(v.tree, H.button("Add the skill")).length === 1, "no skill");
    H.click(H.findOne(v.tree, H.button("Show the numbers per project"), "per project"));
    tree = await v.root.settle(v.roots);
    H.clean(v.root, tree, "savers, nothing per project");
    assert(H.textOf(tree).indexOf("rtk recorded no commands in the folders Hermes knows in the last 30 days") >= 0, "nothing per project");
    H.ok("rtk-graphify: graphify against its pin, its skill, and the numbers per project");

    // empty, failed and loading
    v = await view({ "GET /rtk": rtk(NOW, { installed: false }), "GET /graphify": { installed: false, version: { installed: null, pinned: "0.9.124" },
      skill: { present: false, version: null, uses: null, last: null }, log: { on: false, path: "", days: 30 }, projects: [] } }, "savers, nothing installed");
    assert(v.text.indexOf("rtk is not installed") >= 0 && v.text.indexOf("graphify is not installed") >= 0, "both say they are not installed");
    assert(v.text.indexOf("Hermes knows no project folders") >= 0, "no projects");
    v = await view({ "GET /rtk": 500, "GET /graphify": 500 }, "savers, failed");
    assert(v.text.indexOf("Could not load rtk's numbers") >= 0 && v.text.indexOf("Could not load the graphs") >= 0, "both say they failed");
    assert(H.findAll(v.tree, H.button("Try again")).length === 2, "each offers to try again");
    v = await view({ "GET /rtk": "pending", "GET /graphify": "pending" }, "savers, loading");
    assert(H.findAll(v.tree, function (n) { return n.props.role === "status" && /^Loading (rtk's numbers|the graphs)$/.test(n.props["aria-label"] || ""); }).length === 2, "both show they load");
    v = await view({ "GET /rtk": rtk(NOW, { error: "rtk gain ended with exit code 2" }) }, "savers, rtk gave no numbers");
    assert(v.text.indexOf("rtk gave no numbers") >= 0 && v.text.indexOf("exit code 2") >= 0, "rtk's own failure");
    H.ok("rtk-graphify: not installed, no projects, failed, loading");

    // the savings card on Hermes's Analytics page
    const env = H.load({ routes: { "GET /tally": { days: [], profile: "/home/me/.hermes", streak: 2, since: day(NOW, 29), until: day(NOW, 0),
      totals: { requests: 80, local: 50, cloud: 30, tokens: { local: { in: 120000, out: 30000, unknown: 2, est_in: 900 }, cloud: { in: 60000, out: 15000, unknown: 0, est_in: 0 } } } } } });
    const page = env.root();
    let slot = await page.settle([env.h(env.registered.slots["analytics:top"])]);
    H.clean(page, slot, "the savings card");
    let text = H.textOf(slot);
    assert(text.indexOf("Polytropos routing") >= 0 && text.indexOf("Tokens, not money") >= 0, "both cards");
    assert(text.indexOf("estimated tokens rtk cut from command output, all agents on this machine") >= 0 && text.indexOf("of that output rtk cut") >= 0, "rtk's estimate and share");
    assert(text.indexOf("150,000") >= 0 && text.indexOf("75,000") >= 0, "local and cloud tokens from the tally");
    assert(text.indexOf("2 requests sent no token counts") >= 0, "requests without counts are named");
    assert(text.indexOf("graphify answered 17 queries of the agent from code graphs in the last 30 days") >= 0, "the graph queries");
    const card = H.textOf(H.findOne(slot, function (n) { return n.props.role === "region" && n.props["aria-label"] === "Polytropos tokens"; }, "the tokens card"));
    assert(card.indexOf("saved") < 0 && card.indexOf("free tier") < 0, "the router's tokens are not called saved, nor free");
    assert(text.indexOf("$") < 0, "never a dollar");
    const quiet = H.load({ routes: { "GET /tally": 404, "GET /rtk": 404 } });
    const none = quiet.root();
    slot = await none.settle([quiet.h(quiet.registered.slots["analytics:top"])]);
    H.clean(none, slot, "no savings to show");
    assert(H.textOf(slot).indexOf("Tokens, not money") < 0, "no card without numbers");
    H.ok("rtk-graphify: the savings card, and none without numbers");
  },
};
