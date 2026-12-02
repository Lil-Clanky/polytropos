"use strict";
/* p2-live-ui: the live views (docs/dev/live-ui.md). The Overview's Now card, the routing log per turn with running
   turns on top, the route map (live and replayed, a request at a time, FreeLLMAPI's hops, thinking and answering),
   the header dot while a turn runs, and the strips on Hermes's Chat and Sessions pages, each also while it loads,
   fails, finds nothing or talks to a server without the route. */

function step(t, kind, slot, local, why, detail) {
  return { t_ms: t, kind: kind, slot: slot || null, local: local == null ? null : local, why: why || null, detail: detail || null };
}

/** A turn on the complex route: the local model too small, FreeLLMAPI's auto behind which a model was rate limited,
    and the model behind it thinking now. */
function thinking(NOW) {
  return { turn: "t-41", session: "20261202_101500_ab12", platform: "desktop", profile: "/home/x/.hermes", started: NOW - 4, updated: NOW - 2.5,
    phase: "thinking", running: true, tier: "complex", reason: "classifier", model: "auto", slot: "freellmapi/auto", local: false,
    via: "cerebras/qwen-3-235b", usage: null, duration_ms: null, ttft_ms: null, thinking_ms: null, steps: [
      step(0, "started"),
      step(1, "classifying", "freellmapi/router-classifier", false),
      step(412, "decided", null, null, null, { tier: "complex", reason: "classifier", classifier_ms: 411 }),
      step(415, "skip", "ollama/qwen3:8b", true, "window", { need: 19210, window: 8192 }),
      step(416, "trying", "freellmapi/auto", false, null, { memory: "stripped" }),
      step(980, "routed", "freellmapi/auto", false, null, { via: "cerebras/qwen-3-235b", hops_total: 3,
        hops: [{ model: "groq/llama-3.3-70b", key: "key1", why: "rate_limited", t: 12, ms: 140 }] }),
      step(1503, "thinking", "freellmapi/auto", false)] };
}

/** A tool loop on this machine: its first request done, the second answering now. */
function toolLoop(NOW) {
  return { turn: "t-7", session: "20261202_093000_cd34", platform: "cli", profile: "/home/x/.hermes", started: NOW - 30, updated: NOW - 27,
    phase: "answering", running: true, tier: "simple", reason: "hint:cli", model: "auto", slot: "ollama/qwen3:8b", local: true, via: null,
    usage: { in: 1200, out: 80 }, duration_ms: 2400, ttft_ms: 900, thinking_ms: null, steps: [
      step(0, "started"),
      step(2, "decided", null, null, null, { tier: "simple", reason: "hint:cli" }),
      step(3, "trying", "ollama/qwen3:8b", true, null, { ponytail: "stripped" }),
      step(900, "answering", "ollama/qwen3:8b", true),
      step(2400, "done", "ollama/qwen3:8b", true, null, { end: true, duration_ms: 2400, usage: { in: 1200, out: 80 }, ttft_ms: 900 }),
      step(2500, "started"),
      step(2502, "trying", "ollama/qwen3:8b", true),
      step(3100, "answering", "ollama/qwen3:8b", true)] };
}

/** The base log's newest request (ROWS[0] of the harness) as /live still keeps it: done, so the log shows its line. */
function finished(NOW) {
  return { turn: "t1", session: "abc123456", platform: "cli", profile: "/home/x/.hermes", started: NOW - 32.3, updated: NOW - 30,
    phase: "done", running: false, tier: "simple", reason: "classifier", model: "auto", slot: "ollama/qwen3:8b", local: true, via: null,
    usage: { in: 1200, out: 80 }, duration_ms: 2300, ttft_ms: 900, thinking_ms: null, steps: [
      step(0, "started"),
      step(1, "classifying", "ollama/qwen3:8b", true),
      step(300, "decided", null, null, null, { tier: "simple", reason: "classifier", classifier_ms: 300 }),
      step(301, "trying", "ollama/qwen3:8b", true, null, { memory: "dropped" }),
      step(900, "answering", "ollama/qwen3:8b", true),
      step(2300, "done", "ollama/qwen3:8b", true, null, { end: true, duration_ms: 2300, usage: { in: 1200, out: 80 }, ttft_ms: 900 })] };
}

/** Every model refused the connection, twice, with the wait between. */
function refused(NOW) {
  return { turn: "t-9", session: null, platform: "telegram", profile: "/home/x/.hermes", started: NOW - 50, updated: NOW - 48,
    phase: "failed", running: false, tier: "simple", reason: "hint:telegram", model: "auto", slot: null, local: null, via: null,
    usage: null, duration_ms: 2017, ttft_ms: null, thinking_ms: null, steps: [
      step(0, "started"),
      step(2, "decided", null, null, null, { tier: "simple", reason: "hint:telegram" }),
      step(3, "trying", "ollama/qwen3:8b", true),
      step(5, "failed", "ollama/qwen3:8b", true, "connection refused", { will_retry: true, ms: 2 }),
      step(6, "trying", "freellmapi/auto", false),
      step(9, "failed", "freellmapi/auto", false, "connection refused", { will_retry: true, ms: 3 }),
      step(10, "waiting", null, null, "connection refused", { seconds: 2 }),
      step(2011, "trying", "ollama/qwen3:8b", true),
      step(2013, "failed", "ollama/qwen3:8b", true, "connection refused", { will_retry: false, ms: 2 }),
      step(2017, "failed", null, null, "UpstreamDown", { end: true, duration_ms: 2017 })] };
}

/** Two requests of one turn in the traces, newest first: the first fell back from FreeLLMAPI to the local model, the
    second went through FreeLLMAPI's auto, behind which one model timed out, and thought before it answered. */
function toolLoopLines(NOW) {
  return [
    { time: NOW - 10, turn: "t-50", session: "s-50", platform: "telegram", profile: "/home/x/.hermes", tier: "complex", reason: "classifier",
      slot: "freellmapi/auto", local: false, served_by: "groq/llama-3.3-70b", hops: [{ model: "cerebras/qwen-3-235b", key: "key2", why: "timeout", t: 5, ms: 3000 }],
      hops_total: 1, usage: { in: 2000, out: 300 }, duration_ms: 5200, ttft_ms: 4100, thinking_ms: 1200, ended: "done", memory: "stripped" },
    { time: NOW - 16, turn: "t-50", session: "s-50", platform: "telegram", profile: "/home/x/.hermes", tier: "complex", reason: "classifier", classifier_ms: 380,
      slot: "ollama/qwen3:8b", local: true, failed: [{ slot: "freellmapi/auto", why: "HTTP 429", t: 400, ms: 230 }], skipped: [],
      usage: { in: 1500, out: 40 }, duration_ms: 1900, ended: "done" }];
}

const TITLES = { "20261202_101500_ab12": "Plan the trip", abc123456: "Fix the build" };

function titles(rest) {
  const ids = (new URLSearchParams(rest.split("?")[1]).get("ids") || "").split(",");
  const out = {};
  ids.forEach(function (id) { if (TITLES[id]) out[id] = TITLES[id]; });
  return { titles: out };
}

async function show(H, options, slots) {
  const env = H.load(options);
  const root = env.root();
  const roots = slots ? slots.map(function (s) { return env.h(env.registered.slots[s]); })
    : [env.h(env.registered.page), env.h(env.registered.slots["header-right"])];
  const tree = await root.settle(roots);
  return { env: env, root: root, roots: roots, tree: tree };
}

function has(H, tree, texts, what) {
  const text = H.textOf(tree);
  texts.forEach(function (t) { H.assert(text.indexOf(t) >= 0, what + ": shows " + JSON.stringify(t) + " in " + JSON.stringify(text.slice(0, 2000))); });
}

function map(H, tree, i) {
  const maps = H.findAll(tree, function (n) { return n.props["aria-label"] === "Route of this turn"; });
  return i == null ? maps : maps[i];
}

async function nowCard(H) {
  const NOW = H.NOW, running = { "GET /live": { turns: [thinking(NOW), toolLoop(NOW)], now: NOW } };
  let v = await show(H, { routes: running });
  H.clean(v.root, v.tree, "live-ui running");
  has(H, v.tree, ["2 turns running", "Thinking on cerebras/qwen-3-235b in the cloud", "Answering on qwen3:8b locally", "Plan the trip", "20261202_093000_cd34", "desktop"], "the Now card");
  H.assert.strictEqual(map(H, v.tree).length, 2, "a route map per running turn");
  has(H, map(H, v.tree, 0), ["Route: complex route", "classifier · 0.4 s", "Passed over: qwen3:8b", "too big for its window: needs 19k, window 8.2k",
    "Tried: auto", "stored memory stayed on this machine", "FreeLLMAPI tried: llama-3.3-70b", "groq, rate limited after 0.1 s", "2 more models",
    "Answering: qwen-3-235b", "cerebras · through FreeLLMAPI", "Now: Thinking"], "the live route map");
  H.assert(H.findAll(map(H, v.tree, 0), function (n) { return n.props["aria-current"] === "step"; }).length === 1, "the stop that runs now is marked");
  H.assert(H.findAll(map(H, v.tree, 0), H.hasClass("poly-live-flow")).length === 1, "the way into it flows");
  H.assert(H.findAll(map(H, v.tree, 0), H.hasClass("poly-live-mark-lit")).length === 1, "the answering model lights up");
  H.assert.strictEqual(H.findAll(map(H, v.tree, 0), H.hasClass("poly-live-spur")).length, 3, "the model passed over and FreeLLMAPI's two hops bend away");
  H.assert.strictEqual(v.env.asked("/live"), 1, "the card and the header dot share one poller");
  const asked = v.env.calls.filter(function (c) { return c.url.indexOf(H.API + "/sessions/titles?") === 0; });
  H.assert.deepStrictEqual(asked.map(function (c) { return decodeURIComponent(c.url.split("ids=")[1]); }), ["20261202_093000_cd34,20261202_101500_ab12"], "the titles in one ask");
  const pill = H.findOne(v.tree, H.hasClass("poly-header-pill"), "the header pill");
  H.assert(H.hasClass("poly-live-header-running")(pill), "the header dot beats while a turn runs");
  H.assert.strictEqual(pill.props["aria-label"], "Polytropos: FreeLLMAPI is not running, and 3 more items; 2 turns run, the newest: thinking on cerebras/qwen-3-235b in the cloud");
  // a tool loop: the newest request, and the earlier one a click away
  const loop = map(H, v.tree, 1);
  has(H, loop, ["Request 2 of 2, running", "channel hint: cli", "Now: Answering"], "the tool loop");
  H.click(H.findOne(loop, function (n) { return n.tag === "button" && n.props["aria-label"] === "Earlier request"; }, "Earlier request"));
  v.tree = await v.root.settle(v.roots);
  H.clean(v.root, v.tree, "live-ui earlier request");
  has(H, map(H, v.tree, 1), ["Request 1 of 2", "Answered: qwen3:8b", "ponytail's rules left out", "Answering", "1.5 s", "End: Done", "2.4 s · 1.2k in · 80 out"], "the earlier request");
  // the chat's link opens it in Hermes, with the profile
  v = await show(H, { url: "/polytropos?profile=work", routes: running });
  const link = H.findOne(v.tree, function (n) { return n.tag === "a" && H.textOf(n) === "Plan the trip"; }, "the chat link");
  H.assert.strictEqual(link.props.href, "/chat?resume=20261202_101500_ab12&profile=work");
  const e = H.click(link);
  H.assert(e.defaultPrevented && v.env.location.pathname === "/chat" && v.env.location.search === "?resume=20261202_101500_ab12&profile=work", "a plain click opens the chat in the app");
  H.ok("live-ui: the Now card, live route maps, the header dot, one poller, titles, chat links");

  // nothing runs: the last turn in one line, its route a click away (here a turn no model took)
  v = await show(H, { routes: { "GET /live": { turns: [refused(NOW)], now: NOW } } });
  H.clean(v.root, v.tree, "live-ui idle");
  has(H, v.tree, ["Nothing runs now. The last turn, just now: ", "simple route · 3 failed · no model took it: UpstreamDown", "no chat id", "telegram"], "the idle Now card");
  H.assert(H.textOf(v.tree).indexOf("turns running") < 0, "no turn runs");
  H.assert(!H.hasClass("poly-live-header-running")(H.findOne(v.tree, H.hasClass("poly-header-pill"), "the pill")), "the dot rests");
  H.click(H.findOne(v.tree, H.button("Show its route"), "Show its route"));
  v.tree = await v.root.settle(v.roots);
  H.clean(v.root, v.tree, "live-ui idle route");
  has(H, map(H, v.tree, 0), ["Route: simple route", "channel hint: telegram", "Failed: qwen3:8b", "not running (connection refused) after 0.0 s",
    "Waited: Waiting", "every model refused the connection; tries again after 2 s", "End: No model took it", "UpstreamDown"], "a replayed turn no model took");
  H.assert(H.findAll(map(H, v.tree, 0), H.hasClass("poly-live-mark-lit")).length === 0, "no model lights up");

  // loading, failing, no route on the server, traces off, nothing at all
  const cases = [
    ["pending", null, "Looking for running turns"], [500, null, "Could not read the running turns: The server failed (500)"],
    [{ turns: [], now: NOW }, false, "the router writes them down only while it saves its traces"],
    [{ turns: [], now: NOW }, true, "Nothing runs now. A turn shows here, with its route, as soon as it starts."]];
  for (const c of cases) {
    const status = function () { const s = H.fixtures()["GET /status"](); if (c[1] === false) s.router.traces = false; return s; };
    v = await show(H, { routes: { "GET /live": c[0], "GET /status": status } });
    H.clean(v.root, v.tree, "live-ui Now " + JSON.stringify(c[0]));
    if (c[0] === "pending") H.findOne(v.tree, function (n) { return n.props["aria-label"] === c[2]; }, "the Now card's loading lines");
    else has(H, v.tree, [c[2]], "the Now card, /live " + JSON.stringify(c[0]));
  }
  v = await show(H, { routes: { "GET /live": 404 } });
  H.clean(v.root, v.tree, "live-ui no /live");
  H.assert(!H.findAll(v.tree, H.hasClass("poly-live-now")).length, "a server without /live: no Now card");
  H.assert.strictEqual(v.env.asked("/live"), 1, "a server without /live is asked once");
  H.ok("live-ui: the Now card idle, replayed, loading, failing, missing, with traces off and empty");
}

async function routingLog(H) {
  const NOW = H.NOW, running = { "GET /live": { turns: [thinking(NOW), toolLoop(NOW), finished(NOW)], now: NOW } };
  let v = await show(H, { url: "/polytropos?view=log", routes: running });
  H.clean(v.root, v.tree, "live-ui log");
  let rows = H.findAll(v.tree, function (n) { return n.tag === "tr" && n.props.tabIndex === 0; });
  H.assert(H.hasClass("poly-live-row-running")(rows[0]) && H.hasClass("poly-live-row-running")(rows[1]) && !H.hasClass("poly-live-row-running")(rows[2]), "running turns on top");
  has(H, rows[0], ["running", "Plan the trip", "desktop", "complex", "Thinking on cerebras/qwen-3-235b in the cloud", "1 passed over", "none yet"], "the running row");
  has(H, rows[1], ["2 requests", "1.2k / 80", "Answering on qwen3:8b locally"], "a running tool loop");
  has(H, rows[2], ["Fix the build", "cli", "qwen3:8b", "recalled memory left out to fit"], "a finished turn named by its chat's title");
  has(H, rows[3], ["no chat id", "gemini-2.5-flash", "1 passed over", "2 failed"], "a turn without a chat id");
  H.assert.strictEqual(H.findAll(v.tree, function (n) { return n.tag === "a" && H.textOf(n) === "Fix the build"; }).length, 1, "a turn in /live and in the traces is one row");
  H.assert.strictEqual(H.findAll(v.tree, function (n) { return n.tag === "th"; }).map(H.textOf).join("|"), "Time|Chat|Where|Route|Answered by|Tried|Tokens in / out|Took");
  // a key on the chat link inside a row is the link's
  const inner = { key: "Enter", preventDefault: function () { inner.stopped = true; }, target: "link", currentTarget: "row" };
  rows[2].props.onKeyDown(inner);
  H.assert(!inner.stopped, "Enter on the chat link does not open the row");
  rows[0].props.onKeyDown({ key: "Enter", preventDefault: function () {} });
  v.tree = await v.root.settle(v.roots);
  H.clean(v.root, v.tree, "live-ui log open running row");
  H.assert.strictEqual(map(H, v.tree).length, 1, "Enter opens the running turn's map");
  has(H, map(H, v.tree, 0), ["Now: Thinking", "Answering: qwen-3-235b"], "the open running turn");
  H.ok("live-ui: the routing log per turn, running turns on top, chats named, one row per turn");

  // a turn of two requests from the traces, replayed: FreeLLMAPI's hop, thinking and answering, the earlier request
  const lines = toolLoopLines(NOW);
  v = await show(H, { url: "/polytropos?view=log", routes: { "GET /live": { turns: [], now: NOW }, "GET /traces": { rows: lines, more: false } } });
  rows = H.findAll(v.tree, function (n) { return n.tag === "tr" && n.props.tabIndex === 0; });
  H.assert.strictEqual(rows.length, 1, "two requests of one turn are one row");
  has(H, rows[0], ["s-50", "telegram", "local", "cloud", "llama-3.3-70b", "1 failed", "3.5k / 340", "7.9 s", "2 requests"], "the turn's row");
  H.click(rows[0]);
  v.tree = await v.root.settle(v.roots);
  H.clean(v.root, v.tree, "live-ui replay");
  has(H, map(H, v.tree, 0), ["Request 2 of 2", "classifier · 0.4 s", "Tried: auto", "FreeLLMAPI tried: qwen-3-235b", "cerebras, timed out after 3.0 s",
    "Answered: llama-3.3-70b", "groq · through FreeLLMAPI", "Thinking1.2 s", "Answering1.1 s", "End: Done", "5.2 s · 2.0k in · 300 out", "stored memory stayed on this machine"], "the replayed newest request");
  H.click(H.findOne(map(H, v.tree, 0), function (n) { return n.tag === "button" && n.props["aria-label"] === "Earlier request"; }, "Earlier request"));
  v.tree = await v.root.settle(v.roots);
  has(H, map(H, v.tree, 0), ["Request 1 of 2", "Failed: auto", "HTTP 429 after 0.2 s", "Answered: qwen3:8b", "ollama · local", "1.9 s · 1.5k in · 40 out"], "the replayed earlier request");
  H.assert(H.findAll(map(H, v.tree, 0), H.hasClass("poly-live-flow")).length === 0, "nothing flows in a finished turn");
  H.ok("live-ui: a finished turn of two requests, replayed from its trace lines");

  // titles from a server without the route: the ids, asked once
  v = await show(H, { url: "/polytropos?view=log", routes: Object.assign({ "GET /sessions/titles": 404 }, running) });
  H.clean(v.root, v.tree, "live-ui no titles");
  has(H, v.tree, ["20261202_101500_ab12", "abc123456"], "ids without titles");
  v.tree = await v.root.settle(v.roots);
  H.assert.strictEqual(v.env.calls.filter(function (c) { return c.url.indexOf(H.API + "/sessions/titles") === 0; }).length, 1, "a server without titles is asked once");
  H.ok("live-ui: chats by id where the server has no titles");
}

/** Hermes stopped a turn while FreeLLMAPI waited on a model it names without its provider: nobody answered. */
async function stoppedTurn(H) {
  const NOW = H.NOW;
  const stopped = { turn: "t-60", session: "s-60", platform: "discord", profile: "/home/x/.hermes", started: NOW - 8, updated: NOW - 5,
    phase: "stopped", running: false, tier: "complex", reason: "hint:discord", model: "auto", slot: "freellmapi/auto", local: false, via: "mistral-small",
    usage: null, duration_ms: 3000, ttft_ms: null, thinking_ms: null, steps: [
      step(0, "started"),
      step(1, "decided", null, null, null, { tier: "complex", reason: "hint:discord" }),
      step(2, "trying", "freellmapi/auto", false),
      step(900, "routed", "freellmapi/auto", false, null, { via: "mistral-small", hops_total: 1, hops: [{ model: "llama-3.3-70b", key: "key1", why: "rate_limited", ms: 120 }] }),
      step(3000, "stopped", "freellmapi/auto", false, null, { end: true, duration_ms: 3000 })] };
  const v = await show(H, { url: "/polytropos?view=log", routes: { "GET /live": { turns: [stopped], now: NOW }, "GET /traces": { rows: [], more: false } } });
  H.clean(v.root, v.tree, "live-ui stopped turn");
  const rows = H.findAll(v.tree, function (n) { return n.tag === "tr" && n.props.tabIndex === 0; });
  H.assert.strictEqual(rows.length, 1, "a finished turn of /live whose trace lines are not in yet is a row");
  has(H, rows[0], ["s-60", "discord", "complex", "channel hint: discord", "Stopped by Hermes", "none", "3.0 s"], "a stopped turn");
  H.click(rows[0]);
  v.tree = await v.root.settle(v.roots);
  H.clean(v.root, v.tree, "live-ui stopped turn open");
  const route = map(H, v.tree, 0);
  has(H, route, ["Tried: auto", "FreeLLMAPI tried: llama-3.3-70b", "rate limited after 0.1 s", "Tried: mistral-small", "through FreeLLMAPI", "End: Stopped", "Hermes stopped the turn · 3.0 s"], "the stopped turn's route");
  H.assert(H.textOf(route).indexOf("llama-3.3-70,") < 0, "a model without its provider keeps its whole name");
  H.assert.strictEqual(H.findAll(route, H.hasClass("poly-live-mark-lit")).length, 0, "stopped before a word: no model lights up");
  H.ok("live-ui: a turn Hermes stopped before a word, and FreeLLMAPI's models without a provider");
}

async function strips(H) {
  const NOW = H.NOW, chat = ["chat:top"], sessions = ["sessions:top"];
  // a running turn: the small map, what it does, its chat, the tooltip's reason
  let v = await show(H, { url: "/chat", routes: { "GET /live": { turns: [thinking(NOW), toolLoop(NOW)], now: NOW } } }, chat);
  H.clean(v.root, v.tree, "live-ui chat strip");
  const strip = H.findOne(v.tree, H.hasClass("poly-live-strip"), "the chat strip");
  has(H, strip, ["Polytropos", "Thinking on cerebras/qwen-3-235b in the cloud", "chat", "Plan the trip", "Routing log"], "the chat strip");
  H.assert(strip.props.title.indexOf("newest turn of this profile") >= 0 && strip.props.title.indexOf("which chat is on screen") >= 0, "its tooltip says whose turn it is");
  H.assert(H.textOf(strip).indexOf("Hermes does not tell plugins which chat is on screen") >= 0, "and so does its text for screen readers");
  H.assert(H.findAll(strip, H.hasClass("poly-live-mini")).length === 1 && H.findAll(strip, function (n) { return n.props["aria-label"] === "Route of this turn"; }).length === 0, "a small map, its words beside it");
  H.assert.strictEqual(H.findOne(strip, function (n) { return n.tag === "a" && H.textOf(n) === "Routing log"; }, "the tab link").props.href, "/polytropos?view=log");
  // idle: the last turn /live keeps, else the newest trace line, in one line
  v = await show(H, { url: "/chat", routes: { "GET /live": { turns: [finished(NOW)], now: NOW } } }, chat);
  H.clean(v.root, v.tree, "live-ui chat strip idle");
  has(H, v.tree, ["Last route: simple route · answered by qwen3:8b locally · 2.3 s", "just now", "Fix the build"], "the idle chat strip");
  H.assert.strictEqual(v.env.asked("/traces?limit=1&kind=all"), 0, "no trace line needed while /live has the turn");
  v = await show(H, { url: "/chat", routes: { "GET /live": { turns: [], now: NOW } } }, chat);
  H.clean(v.root, v.tree, "live-ui chat strip from the traces");
  has(H, v.tree, ["Last route: simple route · answered by qwen3:8b locally · 2.3 s", "Fix the build"], "the chat strip from the newest trace line");
  // nothing to say, loading, no /live: nothing on Hermes's page; a failure: one line and Try again
  for (const c of [[{ turns: [], now: NOW }, { rows: [], more: false }], ["pending", null], [404, null]]) {
    const routes = { "GET /live": c[0] };
    if (c[1]) routes["GET /traces"] = c[1];
    v = await show(H, { url: "/chat", routes: routes }, chat);
    H.clean(v.root, v.tree, "live-ui chat strip " + JSON.stringify(c[0]));
    H.assert.strictEqual(H.textOf(v.tree), "", "the chat strip stays away: " + JSON.stringify(c[0]));
  }
  v = await show(H, { url: "/chat", routes: { "GET /live": 500 } }, chat);
  H.clean(v.root, v.tree, "live-ui chat strip failing");
  has(H, v.tree, ["Could not read the running turns: The server failed (500)", "Try again"], "the failing chat strip");
  H.ok("live-ui: the chat strip running, idle, from the traces, empty, loading, missing and failing");

  // the Sessions page: today's turns, the local share, failures, the most used models, the tab
  v = await show(H, { url: "/sessions" }, sessions);
  H.clean(v.root, v.tree, "live-ui sessions strip");
  has(H, v.tree, ["Polytropos today", "40 turns", "65% local", "1 request failed", "most answers: qwen3:8b (800), gemini-2.5-flash (434)", "Open Polytropos"], "the sessions strip");
  H.assert.strictEqual(H.findOne(v.tree, function (n) { return n.tag === "a" && H.textOf(n) === "Open Polytropos"; }, "the tab link").props.href, "/polytropos");
  const quiet = function (rest) { const s = H.fixtures()["GET /summary"](rest); s.requests = 0; s.turns = 0; s.local = 0; s.cloud = 0; s.failed = 0; s.served_by = []; return s; };
  v = await show(H, { url: "/sessions", routes: { "GET /summary": quiet } }, sessions);
  H.clean(v.root, v.tree, "live-ui sessions strip, no turns");
  has(H, v.tree, ["Polytropos today", "No turns yet today."], "the sessions strip without turns");
  v = await show(H, { url: "/sessions", routes: { "GET /summary": 500 } }, sessions);
  H.clean(v.root, v.tree, "live-ui sessions strip failing");
  has(H, v.tree, ["Could not count today's turns: The server failed (500)", "Try again"], "the failing sessions strip");
  for (const c of ["pending", 404]) {
    v = await show(H, { url: "/sessions", routes: { "GET /summary": c } }, sessions);
    H.assert.strictEqual(H.textOf(v.tree), "", "the sessions strip stays away: " + c);
  }
  H.ok("live-ui: the sessions strip, with no turns, failing, loading and missing");
}

async function everywhere(H) {
  const NOW = H.NOW, running = { "GET /live": { turns: [thinking(NOW), toolLoop(NOW), refused(NOW)], now: NOW } };
  for (const components of [true, false]) {
    const env = H.load({ components: components, url: "/polytropos", routes: running });
    const root = env.root(), roots = [env.h(env.registered.page), env.h(env.registered.slots["header-right"])];
    await H.everyView(env, root, roots, "live-ui running, " + (components ? "SDK components" : "no SDK components"));
    const pages = env.root();
    const tree = await pages.settle([env.h(env.registered.slots["chat:top"]), env.h(env.registered.slots["sessions:top"])]);
    H.clean(pages, tree, "live-ui strips, " + (components ? "SDK components" : "no SDK components"));
  }
  const env = H.load({ asideWidth: 56, routes: running });
  const root = env.root();
  const tree = await root.settle([env.h(env.registered.slots["header-right"])]);
  H.clean(root, tree, "live-ui collapsed sidebar");
  const dot = H.findOne(tree, H.hasClass("poly-header-pill"), "the header pill");
  H.assert(H.hasClass("poly-header-compact")(dot) && H.hasClass("poly-live-header-running")(dot) && H.textOf(dot) === "", "a collapsed sidebar: the dot and its ring, named by its label");
  H.ok("live-ui: every view and both strips while turns run, with and without the SDK's components");
}

module.exports = {
  slots: ["chat:top", "sessions:top"],
  fixtures: function (o, NOW) {
    return { "GET /live": { turns: [finished(NOW)], now: NOW }, "GET /sessions/titles": titles };
  },
  checks: async function (H) {
    await nowCard(H);
    await routingLog(H);
    await stoppedTurn(H);
    await strips(H);
    await everywhere(H);
  },
};
