"use strict";
/* p2-achievements: the Achievements view, the Polytropos section on Hermes's Achievements page (pre-main) and the
   moment of an unlock, with answers shaped like GET /achievements (docs/dev/achievements.md). The answers are built
   here as the server builds them; tests/test_p2_achievements_ui.py checks that their shape is the server's. */

const TIERS = ["Copper", "Silver", "Gold", "Diamond", "Olympian"];
const TOKENS = [10000, 100000, 1000000, 10000000, 100000000];
const STEPS = [1, 25, 250, 2500, 25000];
// id, name, category, icon, description, counts, one, many, tiers, source: the server's catalogue
const CATALOG = [
  ["open_weights_pilgrim", "Open Weights Pilgrim", "Model Lore", "terminal", "Chat with a model that runs on this machine.",
    "chats in which a model on this machine answered", "chat", "chats", [1, 3, 10, 30, 100], "trace"],
  ["five_model_flight", "Five-Model Flight", "Model Lore", "prism", "Get answers from five different models instead of marrying the first one.",
    "different models that answered", "model", "models", [5, 10, 20, 40, 80], "tally"],
  ["multi_model_mage", "Multi-Model Mage", "Model Lore", "prism", "Get answers from a real spread of different models.",
    "different models that answered", "model", "models", [10, 20, 40, 80, 160], "tally"],
  ["provider_polyglot", "Provider Polyglot", "Model Lore", "swap", "Get answers from the models of several providers.",
    "providers whose models answered", "provider", "providers", [2, 3, 5, 8, 12], "tally"],
  ["quota_saver", "Quota Saver", "On This Machine", "cpu", "Let a model on this machine answer, so the request spends no cloud quota. Copper is the first local turn.",
    "requests a model on this machine answered", "request", "requests", [1, 100, 1000, 10000, 100000], "tally"],
  ["home_grown", "Home-Grown Tokens", "On This Machine", "sprout", "Tokens that models on this machine read and wrote.",
    "tokens that models on this machine counted themselves; estimates do not count", "token", "tokens", TOKENS, "tally"],
  ["unbroken_hearth", "Unbroken Hearth", "On This Machine", "flame", "Requests in a row that models on this machine answered, without a cloud answer between them.",
    "the longest run of requests in a row that models on this machine answered", "request", "requests", [10, 50, 250, 1000, 5000], "tally"],
  ["home_majority", "Home Majority", "On This Machine", "calendar", "Days in a row on which models on this machine answered at least half of the requests.",
    "the longest run of days in a row on which models on this machine answered at least half of the requests; a day without requests ends a run", "day", "days", [2, 7, 30, 90, 365], "tally"],
  ["free_lunch", "Free Lunch", "Routing", "cloud", "Tokens that FreeLLMAPI's free cloud providers read and wrote.",
    "tokens that FreeLLMAPI's providers counted for the requests they answered; estimates do not count", "token", "tokens", TOKENS, "trace"],
  ["many_ways", "Many Ways", "Routing", "compass", "Ask for local, cloud or a route by its name, instead of auto.",
    "requests for the model local, cloud or a route's name", "request", "requests", STEPS, "tally"],
  ["fallback_survivor", "Fallback Survivor", "Routing", "buoy", "A model answered after another one failed: the router, or FreeLLMAPI, went on to the next.",
    "requests that a model answered after another model failed", "request", "requests", STEPS, "trace"],
  ["long_voyage", "Long Voyage", "Routing", "ship", "Days on which the router answered requests.",
    "days on which a model answered at least one request through the router", "day", "days", [1, 7, 30, 100, 365], "tally"],
  ["privacy_keeper", "Privacy Keeper", "Privacy and Thrift", "shield", "Stored memories stayed out of requests to cloud models.",
    "requests to a cloud model that left stored memories out", "request", "requests", [1, 50, 500, 5000, 50000], "tally"],
  ["lean_ponytail", "Lean Ponytail", "Privacy and Thrift", "feather", "Ponytail's rules stayed out of requests to local models, to keep their prompts short.",
    "requests to a local model that left ponytail's rules out", "request", "requests", [1, 100, 1000, 10000, 100000], "tally"],
  ["output_trimmer", "Output Trimmer", "Privacy and Thrift", "zap", "Tokens that rtk kept out of the agent's context by trimming command output.",
    "tokens that rtk's ledger says it saved", "token", "tokens", TOKENS, "rtk"],
];
const RANKS = ["Deckhand", "Oarsman", "Lookout", "Rigger", "Helmsman", "Boatswain", "Wayfarer", "Pathfinder", "Navigator"];
const RULES = [{ xp: 3, what: "each request a model on this machine answered" }, { xp: 1, what: "each request a cloud model answered" },
  { xp: 1, what: "each request to a cloud model that left stored memories out" }];
// A profile with six weeks of routing: what each badge counts (null: rtk is not installed)
const COUNTS = { open_weights_pilgrim: 12, five_model_flight: 6, multi_model_mage: 6, provider_polyglot: 4, quota_saver: 1460,
  home_grown: 2480000, unbroken_hearth: 64, home_majority: 9, free_lunch: 812000, many_ways: 0, fallback_survivor: 3,
  long_voyage: 41, privacy_keeper: 388, lean_ponytail: 1460, output_trimmer: null };

function xpFor(level) { return Math.round(50 * Math.pow(level - 1, 2.5)); }

function levelOf(xp) {
  let level = 1;
  while (xpFor(level + 1) <= xp) level++;
  const floor = xpFor(level), top = xpFor(level + 1);
  return { level: level, rank: RANKS[level - 1], xp: xp, floor: floor, next: top, to_next: top - xp, next_rank: RANKS[level],
    pct: Math.min(99, Math.floor(((xp - floor) * 100) / (top - floor))), rules: RULES };
}

/** GET /achievements for `counts` and `xp`, as achievements.py answers it. Each tier reached was unlocked some hours
    after the one below it, the levels in between (`levelLast`: after them all); the newest `fresh` unlocks were not
    shown yet (news). */
function answer(NOW, options) {
  const o = Object.assign({ counts: COUNTS, xp: 5071, router: true, recording: true, fresh: 0, since: NOW - 41 * 86400, levelLast: false }, options);
  const iso = function (t) { return new Date(t * 1000).toISOString().replace(/\.\d+Z$/, "+00:00"); };
  const unlocks = [];
  const items = CATALOG.map(function (row, b) {
    const value = o.counts[row[0]] === undefined ? 0 : o.counts[row[0]], tiers = row[8];
    let index = -1;
    tiers.forEach(function (t, i) { if (value != null && value >= t) index = i; });
    const top = index === TIERS.length - 1, low = index >= 0 ? tiers[index] : 0;
    const rows = tiers.map(function (t, i) {
      const at = i <= index ? iso(o.since + (b + i * 7) * 3600) : null;
      if (at) unlocks.push({ kind: "badge", id: row[0], name: row[1], icon: row[3], tier: TIERS[i], at: at });
      return { name: TIERS[i], threshold: t, unlocked: i <= index, at: at };
    });
    const rtk = row[9] === "rtk";
    return { id: row[0], name: row[1], category: row[2], icon: row[3], description: row[4], counts: row[5], one: row[6], unit: row[7],
      source: row[9], available: rtk ? value != null : o.recording,
      note: rtk ? (value == null ? "rtk is not installed." : "From rtk's ledger for this profile.")
        : o.recording ? null : o.router ? "Traces are off in this profile, so the router counts nothing new."
        : "The Polytropos router is not installed, so nothing new counts.",
      value: value, tier: index >= 0 ? TIERS[index] : null, next_tier: top ? null : TIERS[index + 1],
      next_threshold: top ? null : tiers[index + 1],
      pct: top ? 100 : Math.min(99, Math.max(0, Math.floor((((value || 0) - low) * 100) / (tiers[index + 1] - low)))), tiers: rows };
  });
  const level = levelOf(o.xp);
  for (let lv = 2; lv <= level.level; lv++) {
    unlocks.push({ kind: "level", level: lv, rank: RANKS[lv - 1], at: iso(o.since + (o.levelLast ? 100 + lv : lv * 3) * 3600) });
  }
  unlocks.sort(function (a, b) { return Date.parse(a.at) - Date.parse(b.at); });
  unlocks.forEach(function (u, i) { u.n = i + 1; });
  const seen = unlocks.length - o.fresh;
  return { v: 1, profile: "/home/x/.hermes", router: o.router, recording: o.recording, since: unlocks.length ? iso(o.since) : null,
    checked_at: iso(NOW), level: level, tiers: TIERS, categories: ["Model Lore", "On This Machine", "Routing", "Privacy and Thrift"],
    achievements: items, unlocked: items.reduce(function (n, a) { return n + (a.tier ? TIERS.indexOf(a.tier) + 1 : 0); }, 0),
    total: CATALOG.length * TIERS.length, recent: unlocks.slice().reverse().slice(0, 10),
    news: unlocks.filter(function (u) { return u.n > seen; }).slice(-10), seen: seen, newest: unlocks.length };
}

const NONE = {};
CATALOG.forEach(function (row) { NONE[row[0]] = row[9] === "rtk" ? null : 0; });

async function checks(H) {
  const assert = H.assert, NOW = H.NOW;
  const text = H.textOf;
  const byClass = function (tree, name) { return H.findAll(tree, H.hasClass(name)); };
  const view = function (routes, extra) {
    return H.load(Object.assign({ url: "/polytropos?view=achievements", routes: routes || {} }, extra));
  };
  async function page(env) {
    const root = env.root(), roots = [env.h(env.registered.page)];
    const tree = await root.settle(roots);
    return { root: root, roots: roots, tree: tree };
  }

  // the view: the level, the recent unlocks, every badge by category, a locked badge with its target, rtk's own note
  let env = view();
  env.window.document.documentElement = { lang: "de" };
  let p = await page(env);
  H.clean(p.root, p.tree, "achievements view");
  let t = text(p.tree);
  ["Level 7", "Wayfarer", "XP more for level 8, Pathfinder", "badge tiers unlocked", "Recent unlocks", "Model Lore", "On This Machine",
    "Routing", "Privacy and Thrift", "How XP is earned", "+3 XP for each request a model on this machine answered."].forEach(function (s) {
    assert(t.indexOf(s) >= 0, "the view shows " + s);
  });
  assert(t.indexOf("5.071 XP") >= 0 && t.indexOf("2.480.000 / 10.000.000") >= 0, "numbers in the dashboard's language (de)");
  assert.strictEqual(byClass(p.tree, "poly-ach-badge").length, CATALOG.length, "every badge has its card");
  const many = byClass(p.tree, "poly-ach-badge").filter(function (n) { return text(n).indexOf("Many Ways") >= 0; })[0];
  assert(H.hasClass("poly-ach-locked")(many) && text(many).indexOf("Target Copper") >= 0 && text(many).indexOf("Next: Copper at 1 request.") >= 0,
    "a locked badge shows the tier it aims at and its count");
  const pilgrim = byClass(p.tree, "poly-ach-badge").filter(function (n) { return text(n).indexOf("Open Weights Pilgrim") >= 0; })[0];
  assert(text(pilgrim).indexOf("Unlocked") >= 0 && text(pilgrim).indexOf("Gold") >= 0 && text(pilgrim).indexOf("12 / 30") >= 0,
    "an unlocked badge shows its tier and the way to the next");
  const bar = H.findOne(pilgrim, function (n) { return n.props.role === "img"; }, "the badge's bar");
  assert.strictEqual(bar.props["aria-label"], "Open Weights Pilgrim: 12 of 30 chats for Diamond", "the bar says its progress in words");
  const trimmer = byClass(p.tree, "poly-ach-badge").filter(function (n) { return text(n).indexOf("Output Trimmer") >= 0; })[0];
  assert(text(trimmer).indexOf("rtk is not installed.") >= 0 && text(trimmer).indexOf("unknown") >= 0, "a badge whose source is missing says why");
  assert.strictEqual(byClass(p.tree, "poly-ach-chip").length, 10, "the ten newest unlocks");
  assert.deepStrictEqual(H.posts(env), [], "the view itself posts nothing");
  assert.strictEqual(env.asked("/achievements"), 1);
  H.ok("achievements: the view, its level, badges by category, a locked badge and rtk's note");

  // a new profile: nothing yet, honestly
  env = view({ "GET /achievements": answer(NOW, { counts: NONE, xp: 0 }) });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, nothing yet");
  t = text(p.tree);
  assert(t.indexOf("Nothing unlocked yet. The first request the router answers unlocks Long Voyage, Copper.") >= 0, "the empty state says what unlocks first");
  assert(t.indexOf("Deckhand") >= 0 && t.indexOf("none yet") >= 0 && t.indexOf("no request yet") >= 0, "level 1, no tier, no first request");
  assert.strictEqual(byClass(p.tree, "poly-ach-locked").length, CATALOG.length, "every badge is locked");
  H.ok("achievements: an empty profile");

  // nothing new counts: the routing log is off, or there is no router; the unlocks so far stay
  env = view({ "GET /achievements": answer(NOW, { recording: false }) });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, traces off");
  t = text(p.tree);
  assert(t.indexOf("The routing log is off in this profile (save_traces: false)") >= 0, "says the routing log is off");
  assert.strictEqual(H.findOne(p.tree, function (n) { return n.tag === "a" && text(n) === "Turn it on under Settings, Router"; }, "the link").props.href,
    "/polytropos?view=settings");
  assert(t.split("Traces are off in this profile").length === 1 + CATALOG.length - 1, "the shared reason stays under What counts");
  env = view({ "GET /achievements": answer(NOW, { recording: false, router: false }) });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, no router");
  assert(text(p.tree).indexOf("The Polytropos router is not installed in this profile") >= 0, "says the router is missing");
  H.ok("achievements: the routing log off, no router");

  // loading, failing, and a dashboard that still runs an older server
  env = view({ "GET /achievements": "pending" });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, loading");
  H.findOne(p.tree, function (n) { return n.props.role === "status" && n.props["aria-label"] === "Counting the achievements"; }, "the skeleton");
  env = view({ "GET /achievements": 500 });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, failing");
  assert(text(p.tree).indexOf("Could not count the achievements: The server failed (500)") >= 0, "the error in words");
  H.click(H.findOne(p.tree, H.button("Try again"), "Try again"));
  await p.root.settle(p.roots);
  assert.strictEqual(env.asked("/achievements"), 2, "Try again asks again");
  env = view({ "GET /achievements": 404 });
  p = await page(env);
  H.clean(p.root, p.tree, "achievements, older server");
  assert(text(p.tree).indexOf("Restart hermes dashboard to finish the update.") >= 0, "an older server: restart");
  H.ok("achievements: loading, an error with Try again, an older server");

  // Hermes's Achievements page: Polytropos's section with the four model badges Hermes cannot unlock
  async function preMain(env) {
    const root = env.root(), roots = [env.h(env.registered.slots["pre-main"])];
    return { root: root, roots: roots, tree: await root.settle(roots) };
  }
  for (const base of ["", "/hermes"]) {
    env = H.load({ url: base + "/achievements", basePath: base });
    p = await preMain(env);
    H.clean(p.root, p.tree, "pre-main on " + base + "/achievements");
    const section = H.findOne(p.tree, H.hasClass("poly-ach-section"), "the section");
    assert(H.hasClass("poly")(section), "the section carries the tokens");
    t = text(section);
    assert(t.indexOf("The models that really answered") >= 0 && t.indexOf("Level 7, Wayfarer") >= 0, base + ": the section and the level");
    assert.deepStrictEqual(byClass(section, "poly-ach-badge").map(function (n) { return text(H.findOne(n, function (x) { return x.tag === "h3"; }, "name")); }),
      ["Open Weights Pilgrim", "Five-Model Flight", "Multi-Model Mage", "Provider Polyglot"], base + ": Hermes's four model badges");
    assert.strictEqual(H.findOne(section, function (n) { return n.tag === "a"; }, "the link").props.href, base + "/polytropos?view=achievements");
  }
  H.ok("achievements: the section on Hermes's Achievements page, under a base path too");

  // elsewhere only the moment listens; a move to the Achievements page shows the section
  env = H.load({ url: "/sessions" });
  p = await preMain(env);
  H.clean(p.root, p.tree, "pre-main on /sessions");
  assert.strictEqual(byClass(p.tree, "poly-ach-section").length, 0, "no section on another page");
  assert.strictEqual(env.asked("/achievements"), 1, "one request, at the view's pace");
  env.go("/achievements");
  p.tree = await p.root.settle(p.roots);
  assert.strictEqual(byClass(p.tree, "poly-ach-section").length, 1, "the section follows the address");
  H.ok("achievements: the section only on Hermes's Achievements page");

  // the section's own states: loading, failing, an older server, and a profile without the router
  for (const c of [["pending", "Counting Polytropos's achievements"], [500, "Could not count Polytropos's achievements"],
    [404, "Restart hermes dashboard to finish the update of Polytropos"]]) {
    env = H.load({ url: "/achievements", routes: { "GET /achievements": c[0] } });
    p = await preMain(env);
    H.clean(p.root, p.tree, "pre-main, " + c[0]);
    t = text(p.tree) + H.findAll(p.tree, function (n) { return n.props["aria-label"]; }).map(function (n) { return n.props["aria-label"]; }).join(" ");
    assert(t.indexOf(c[1]) >= 0, "the section says " + c[1]);
  }
  env = H.load({ url: "/achievements", routes: { "GET /achievements": answer(NOW, { counts: NONE, xp: 0, router: false, recording: false }) } });
  p = await preMain(env);
  assert.deepStrictEqual(p.tree, [], "no router and nothing unlocked: nothing on Hermes's page");
  H.ok("achievements: the section loading, failing, on an older server, and without the router");

  // the moment: a toast through Hermes's Toast and the badge in its tier, once, and the server is told
  env = H.load({ url: "/sessions", routes: { "GET /achievements": answer(NOW, { fresh: 2 }) } });
  p = await preMain(env);
  H.clean(p.root, p.tree, "the moment");
  const toast = H.findOne(p.tree, function (n) { return n.props["data-sdk"] === "Toast"; }, "Hermes's toast");
  const last = answer(NOW, { fresh: 2 }).news[1];
  assert.strictEqual(text(toast), "Unlocked: " + last.name + ", " + last.tier + ", and 1 more unlock", "the toast names the newest unlock");
  const moment = H.findOne(p.tree, H.hasClass("poly-ach-moment"), "the moment");
  assert(H.hasClass("poly")(moment) && moment.props["aria-hidden"] === "true", "the moment is decoration: the toast says it");
  assert(H.hasClass("poly-ach-tier-" + last.tier.toLowerCase())(moment) && text(moment) === last.tier + " unlocked" + last.name, "the badge in its tier");
  let seen = env.calls.filter(function (c) { return c.method === "POST"; });
  assert.deepStrictEqual(seen.map(function (c) { return [c.url, c.body]; }), [[H.API + "/achievements/seen", { n: last.n }]], "the server is told");
  p.tree = await p.root.settle(p.roots);
  assert.strictEqual(env.calls.filter(function (c) { return c.method === "POST"; }).length, 1, "a render without a new answer tells nothing");
  await p.root.settle([]);
  const again = env.root();
  const tree = await again.settle([env.h(env.registered.slots["pre-main"])]);
  assert.strictEqual(H.findAll(tree, function (n) { return n.props["data-sdk"] === "Toast" || H.hasClass("poly-ach-moment")(n); }).length, 0,
    "a news the page showed is not shown again");
  assert.strictEqual(env.calls.filter(function (c) { return c.method === "POST"; }).length, 2, "while the server lists it, the page tells it again");
  H.ok("achievements: the moment, once, and the server is told");

  // a level, reduced motion, and a Hermes without the SDK's toast
  const levelUp = answer(NOW, { xp: 6500, fresh: 1, levelLast: true });
  env = H.load({ url: "/config", routes: { "GET /achievements": levelUp } });
  env.window.matchMedia = function (q) { return { matches: q === "(prefers-reduced-motion: reduce)" }; };
  p = await preMain(env);
  H.clean(p.root, p.tree, "the moment, reduced motion");
  assert.strictEqual(text(H.findOne(p.tree, function (n) { return n.props["data-sdk"] === "Toast"; }, "the toast")), "Level 8 reached: Pathfinder");
  assert.strictEqual(byClass(p.tree, "poly-ach-moment").length, 0, "reduced motion: the toast alone");
  env = H.load({ url: "/config", components: false, routes: { "GET /achievements": levelUp } });
  p = await preMain(env);
  H.clean(p.root, p.tree, "the moment without SDK components");
  const own = H.findOne(p.tree, H.hasClass("poly-toast"), "the page's own toast");
  assert(own.props.role === "status" && text(own) === "Level 8 reached: Pathfinder" && H.hasClass("poly")(own), "the page's own toast, with the tokens");
  assert.strictEqual(text(H.findOne(p.tree, H.hasClass("poly-ach-moment"), "the moment")), "Level upLevel 8, Pathfinder");
  H.ok("achievements: a level, reduced motion, a Hermes without the toast");
}

module.exports = {
  views: ["achievements"],
  slots: ["pre-main"],
  marks: { achievements: "Recent unlocks" },
  fixtures: function (o, NOW) {
    return {
      "GET /achievements": function () { return answer(NOW); },
      "POST /achievements/seen": function (rest, body) { return { seen: body && body.n }; },
    };
  },
  checks: checks,
  answer: answer,
};
