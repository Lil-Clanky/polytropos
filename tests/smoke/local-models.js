/* Smoke checks of the local models package (docs/dev/local-models.md): the Models view, the route editor, the
   router's window-0 warning, this machine's settings and the card on Hermes's Models page, each with its data and
   its empty, error and loading states. */

const OLLAMA = "http://127.0.0.1:11434";
const SLEEP_FIX = "gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing'";

function model(name, o) {
  return Object.assign({ runtime: "ollama", upstream: "ollama", slot: "ollama/" + name, name: name, size: null, kv: null, window: 32768,
    loaded: false, fits: null, max_window: null, params: null, quantization: null, family: null, cloud: false, embedding: false,
    tool_calls: true, routes: [], held_by: [], tools: null, tools_source: "not tested", ollama: null }, o);
}

function localModels() {
  return {
    router: true, routes: ["simple", "complex"], platform: "linux", install: "curl -fsSL https://ollama.com/install.sh | sh",
    ram: { total: 32e9, available: 18e9 }, problems: [],
    runtimes: [
      { kind: "ollama", upstream: "ollama", url: OLLAMA, running: true, installed: true, version: "0.12.6", window: 32768, loaded: ["qwen3:8b"] },
      { kind: "llamacpp", upstream: null, url: "http://127.0.0.1:8080", running: true, installed: true, version: null, window: 0, loaded: ["gemma-3-4b-it"] }],
    models: [
      model("qwen3:8b", { size: 5.2e9, kv: 4.6e9, loaded: true, fits: true, routes: ["simple #1"], tools: "pass", tools_source: "here",
        params: "8.2B", quantization: "Q4_K_M", family: "qwen3" }),
      model("gemma3:4b", { size: 3.3e9, kv: 1.1e9, fits: true, tools: "fail", tools_source: "matrix", held_by: ["classifier"] }),
      model("llama3.3:70b", { size: 42.5e9, kv: 10.7e9, fits: false, max_window: 16384, tools_source: "not in matrix" }),
      model("nomic-embed-text:latest", { size: 2.7e8, fits: true, embedding: true, tool_calls: false, held_by: ["memory"] }),
      model("gpt-oss:120b-cloud", { size: 384, cloud: true, tools: "pass", tools_source: "matrix" }),
      model("gemma-3-4b-it", { runtime: "llamacpp", upstream: null, slot: null, window: null, loaded: true, tool_calls: null, state: "loaded" })],
  };
}

function cloud(id, kind, status, o) {
  return Object.assign({ id: id, slot: "freellmapi/" + id, name: id, owner: null, kind: kind, status: status, ready: status === "ready",
    window: null, small: false, tools: null, tested: null, routes: [] }, o);
}

const CLOUD = [
  cloud("auto", "router", "ready"),
  cloud("fusion", "router", "ready"),
  cloud("gemini-2.5-flash", "model", "ready", { name: "Gemini 2.5 Flash", owner: "google", window: 1048576, tools: true, tested: "pass", routes: ["simple #2", "complex #1"] }),
  cloud("qwen-3-32b", "model", "ready", { owner: "cerebras", window: 32768, small: true, tools: false }),
  cloud("llama-3.3-70b", "model", "exhausted", { owner: "groq", window: 131072, tools: true }),
  cloud("mistral-small", "model", "needsKey", { owner: "mistral", window: 128000, tools: true }),
  cloud("mistral-large", "model", "disabled", { owner: "mistral", window: 128000, tools: true }),
  cloud("claude-sonnet-4-5", "alias", "ready"),
];

/** FreeLLMAPI's models: by default the ready ones and those a route holds, with ?all=true every one. */
function cloudModels(rest) {
  const all = /[?&]all=true/.test(rest);
  return { available: true, models: CLOUD.filter(function (m) { return all || m.ready || m.routes.length; }),
    counts: { ready: 2, exhausted: 1, needsKey: 1, disabled: 1 }, total: CLOUD.length };  // counts: the models only, not routers or aliases
}

/** The fit before a download, at the window asked: llama3.3:70b never fits, qwen3:32b only up to 16,384 tokens. */
function advice(rest) {
  const q = new URLSearchParams(rest.split("?")[1] || ""), name = q.get("model"), win = Number(q.get("window"));
  const base = { model: name, window: win, loaded: 5.2e9, max_window: null };
  if (name === "llama3.3:70b") {
    return Object.assign(base, { size: 42.5e9, kv: 10.7e9, verdict: "no", need: 53.2e9,
      text: "It needs about 53.2 GB with its context, and this machine has 32.0 GB in all, of which Polytropos keeps 4.3 GB for the system: it will not fit." });
  }
  if (name === "qwen3:32b" && win > 16384) {
    return Object.assign(base, { size: 20e9, kv: 8.6e9, verdict: "no", need: 28.6e9, max_window: 16384,
      text: "It needs about 28.6 GB with its context, and this machine has 32.0 GB in all: it will not fit. With a window of 16,384 tokens it fits." });
  }
  return Object.assign(base, { size: 9.3e9, kv: 1.1e9, verdict: "fits", need: 10.4e9, text: "It needs about 10.4 GB with its context, and 18.0 GB is free: it fits." });
}

function machine(o) {
  return Object.assign({ platform: "linux", ram: { total: 32e9, available: 18e9 }, load_pct: 44,
    guard: { pressure: "normal", allowed: true, reason: "", limits: null },
    hermes: { pressure: "ok", system_available_mb: 17166, system_total_mb: 30518, sampled_at: "2026-12-02T10:00:00" },
    sleep: { status: "warn", label: "the desktop suspends this machine when it is idle on power", detail: "Messages wait until someone wakes it",
      fix: SLEEP_FIX, id: "sleep", part: "polytropos" },
    awake: { works: false, needs: "systemd-inhibit" } }, o);
}

function tally(rest) {
  const days = Number((/days=(\d+)/.exec(rest) || [0, 30])[1]);
  return { days: [{ day: "2026-12-01" }], profile: "/home/x/.hermes", streak: 3, since: "2026-11-02", until: "2026-12-02", asked_days: days,
    totals: { requests: 50, local: 30, cloud: 18, failed: 2, models: { auto: 46, local: 4 },
      served_by: { "ollama/qwen3:8b": 30, "groq/llama-3.3-70b": 9, "google/gemini-2.5-flash": 5, "cerebras/qwen-3-32b": 2, "mistral/mistral-small": 1, "freellmapi/auto": 1 } } };
}

function actions() {
  function entry(id, label, confirm) { return { id: id, label: label, part: "local-models", confirm: confirm || null, available: true, why: null }; }
  return { actions: [
    entry("canary.run", "Test the cloud models", "This sends one short request with a tool to each model."),
    entry("ollama.pull", "Download a model", "This downloads the model into Ollama, often several GB. It stops first when the model will not fit this machine."),
    entry("ollama.delete", "Delete a model", "This deletes the model from Ollama."),
    entry("ollama.add_local", "Use local Ollama models"),
    entry("llamacpp.add_local", "Use Hermes's llama.cpp"),
    entry("doctor.run", "Run the doctor")] };
}

// ------------------------------------------------------------------ helpers

function named(label) { return function (n) { return n.props["aria-label"] === label; }; }
function withId(id) { return function (n) { return n.props.id === id; }; }
function choose(n, value) { n.props.onChange({ target: { value: value } }); }
function optionsOf(H, n) { return H.findAll(n, function (o) { return o.tag === "option"; }).map(function (o) { return o.props.value; }); }
/** Whether the page says `text`, in its text or as a name (a skeleton's label). */
function says(H, tree, text) { return H.textOf(tree).indexOf(text) >= 0 || H.findAll(tree, named(text)).length > 0; }
function expect(H, tree, texts, where) { texts.forEach(function (t) { H.assert(says(H, tree, t), where + ": shows " + t); }); }
function puts(H, env) { return env.calls.filter(function (c) { return c.method === "PUT"; }).map(function (c) { return [c.url, c.body]; }); }
function enabled(H, tree, text) { return H.findAll(tree, function (n) { return n.tag === "button" && H.textOf(n).trim() === text && !n.props.disabled; }); }

async function open(H, url, routes) {
  const env = H.load({ url: url, routes: routes || {} });
  const root = env.root(), roots = [env.h(env.registered.page)];
  return { env: env, root: root, roots: roots, tree: await root.settle(roots) };
}

// ------------------------------------------------------------------ the Models view

async function modelsView(H) {
  const where = "local models: the Models view";
  const p = await open(H, "/polytropos?view=models", { "GET /actions": actions() });
  let tree = p.tree;
  H.clean(p.root, tree, where);
  expect(H, tree, ["RAM: ", "Hermes's llama.cpp", "The router uses it as ollama, with a window of 32,768 tokens.", "Loaded now: qwen3:8b.",
    "The router does not use it yet.", "too big", "fits with a window of 16,384 tokens", "embeddings only", "runs in the cloud", "tested here",
    "not in the public matrix", "On a route, so it stays.", "The classifier uses it, so it stays.", "Memory recall uses it, so it stays.", "FreeLLMAPI's routers",
    "Aliases", "It is not Claude.", "under 64k", "2 of 5 models ready"], where);
  H.findOne(tree, H.button("Use Hermes's own local model"), "the offer of Hermes's llama.cpp server");
  H.assert.strictEqual(H.findAll(tree, H.button("Delete")).length, 2, "an Ollama model that no route, classifier or memory recall uses can be deleted");
  H.assert.strictEqual(H.findAll(tree, H.button("Test tool calling")).length, 8, "every chat model and ready cloud model can be tested");
  H.assert.strictEqual(H.findAll(tree, function (n) { return n.tag === "select" && /^Route to put /.test(n.props["aria-label"] || ""); }).length, 2,
    "Add to route for a chat model on no route that fits");
  H.assert(!says(H, tree, "mistral-small") && !says(H, tree, "llama-3.3-70b"), "a cloud model that cannot answer is not listed by default");

  // Add to route: the routes as saved, with the model first on the one picked
  choose(H.findOne(tree, named("Route to put ollama/gemma3:4b first on"), "the route select"), "complex");
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, named("Add ollama/gemma3:4b to the route"), "Add to route"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " after Add to route");
  H.assert.deepStrictEqual(puts(H, p.env), [[H.API + "/settings/router", { routes: { simple: ["ollama/qwen3:8b", "freellmapi/gemini-2.5-flash"],
    complex: ["ollama/gemma3:4b", "freellmapi/gemini-2.5-flash"] } }]], "Add to route puts the model first, the other routes as saved");

  // a download: first whether it fits, and a model too big is never downloaded from here
  choose(H.findOne(tree, named("Model to download"), "the download field"), "llama3.3:70b");
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, H.button("Check the fit"), "Check the fit"));
  tree = await p.root.settle(p.roots);
  expect(H, tree, ["will not fit", "it will not fit.", "Polytropos does not download it."], where + " a model too big");
  H.findOne(tree, named("Copy the command ollama pull llama3.3:70b"), "the command to try anyway");
  H.assert.strictEqual(H.findAll(tree, H.button("Download llama3.3:70b")).length, 0, "no download of a model that will not fit");
  H.assert.strictEqual(H.findAll(tree, function (n) { return n.tag === "button" && /^Check at /.test(H.textOf(n)); }).length, 0, "no smaller window when none fits");
  H.assert(p.env.calls.some(function (c) { return c.url === H.API + "/ollama/advice?model=llama3.3%3A70b&window=32768"; }),
    "the fit is asked by name, at the window the router gives Ollama's models");
  choose(H.findOne(tree, named("Model to download"), "the download field"), "qwen3:14b");
  tree = await p.root.settle(p.roots);
  H.assert(!says(H, tree, "will not fit"), "the advice of another name goes");
  H.click(H.findOne(tree, H.button("Check the fit"), "Check the fit"));
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, H.button("Download qwen3:14b"), "the download"));
  tree = await p.root.settle(p.roots);
  const dialog = H.findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the confirm dialog");
  H.assert(H.textOf(dialog).indexOf("It stops first when the model will not fit this machine.") >= 0, "a download asks first, with the size warning");
  H.click(H.findOne(dialog, H.button("Download qwen3:14b"), "the confirm button"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " after a download");
  const pull = p.env.calls.filter(function (c) { return c.method === "POST"; })[0];
  H.assert.deepStrictEqual([pull.url, pull.body], [H.API + "/actions/ollama.pull", { args: { model: "qwen3:14b", url: OLLAMA, window: 32768 } }],
    "the download posts the model, Ollama's address and the window it was checked at");
  expect(H, tree, ["Log, 3 lines"], where + " the download's progress");

  // a model whose context does not fit at the window: the advice names a window that does, and checks it in one click
  choose(H.findOne(tree, named("Model to download"), "the download field"), "qwen3:32b");
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, H.button("Check the fit"), "Check the fit"));
  tree = await p.root.settle(p.roots);
  expect(H, tree, ["With a window of 16,384 tokens it fits."], where + " a window too large");
  H.click(H.findOne(tree, H.button("Check at 16,384 tokens"), "the smaller window"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " at a smaller window");
  H.assert(p.env.calls.some(function (c) { return c.url === H.API + "/ollama/advice?model=qwen3%3A32b&window=16384"; }), "the smaller window is checked");
  const pullWindow = function (t) { return H.findOne(t, named("Context window to check the fit at"), "the window select"); };
  H.assert.strictEqual(pullWindow(tree).props.value, "16384", "the select shows the window checked");
  H.findOne(tree, H.button("Download qwen3:32b"), "the download at that window");
  expect(H, tree, ["The router gives Ollama's models a 32,768-token window. Settings, Router changes it."], where + " another window than the router's");
  choose(pullWindow(tree), "8192");
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " an 8k window");
  expect(H, tree, ["An 8k window serves short requests without tools only."], where + " an 8k window");
  H.assert.strictEqual(pullWindow(tree).props["aria-describedby"], "poly-lm-pull-window-note", "the note describes the window select");
  H.assert.strictEqual(H.findAll(tree, H.button("Download qwen3:32b")).length, 0, "the advice of another window goes");

  // the cloud list: every model on a switch, a filter
  H.click(H.findOne(tree, withId("poly-lm-all"), "the Show all models switch"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " every cloud model");
  H.assert(p.env.calls.some(function (c) { return c.url === H.API + "/cloud-models?all=true"; }), "the switch asks for every model");
  expect(H, tree, ["mistral-small", "needs a key", "llama-3.3-70b", "exhausted", "mistral-large", "turned off in FreeLLMAPI"], where + " every cloud model");
  choose(H.findOne(tree, named("Filter the cloud models"), "the filter"), "groq");
  tree = await p.root.settle(p.roots);
  H.assert(says(H, tree, "llama-3.3-70b") && !says(H, tree, "gemini-2.5-flash"), "the filter keeps the models of that provider");
  choose(H.findOne(tree, named("Filter the cloud models"), "the filter"), "zzz");
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " filtered to nothing");
  expect(H, tree, ["No cloud model matches zzz."], where);
  H.ok("local models: runtimes, models, Add to route, the fit before a download, the cloud list, its switch and filter");
}

/** The window-0 trap: a local upstream on a route that gets nothing, with the fix in place. */
async function windowZero(H) {
  const p = await open(H, "/polytropos?view=models", { "GET /local-models": function () {
    const d = localModels();
    d.problems = [{ upstream: "ollama", slots: ["ollama/qwen3:8b"], window: 32768 }];
    d.runtimes[0].window = 0;
    return d;
  } });
  let tree = p.tree;
  H.clean(p.root, tree, "local models: window 0");
  expect(H, tree, ["The router sends ollama nothing: its context window is 0, and ollama/qwen3:8b is on a route.", "but its window is 0, so it gets no requests."], "window 0");
  H.click(H.findOne(tree, H.button("Set a 32,768-token window"), "the window fix"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: window 0 fixed");
  H.assert.deepStrictEqual(puts(H, p.env), [[H.API + "/settings/router", { context_windows: { ollama: 32768 } }]], "the fix sets that upstream's window");
  H.ok("local models: a local upstream with window 0 on a route, and its fix");
}

async function modelsStates(H) {
  function runtime(o) { return Object.assign({ kind: "ollama", upstream: null, url: OLLAMA, running: false, installed: false, version: null, window: 0, loaded: [] }, o); }
  function board(o, models) { const d = localModels(); d.routes = ["simple", "complex"]; d.runtimes = [runtime(o)]; d.models = models || []; return d; }
  const down = { available: false, reason: "FreeLLMAPI does not answer on port 3001", models: [], counts: {}, total: 0 };
  const cases = [
    ["loading", { "GET /local-models": "pending", "GET /cloud-models": "pending" }, ["Loading the local models", "Loading the cloud models"]],
    ["failed", { "GET /local-models": 500, "GET /cloud-models": 500 }, ["Could not read the local models", "Could not read FreeLLMAPI's models", "The server failed (500)"]],
    ["nothing installed", { "GET /local-models": board({}), "GET /cloud-models": down },
      ["is not installed", "No local runtime answers, so there are no models to list.", "Copy the command curl -fsSL https://ollama.com/install.sh | sh", "FreeLLMAPI does not answer on port 3001."]],
    ["not running", { "GET /local-models": board({ installed: true }) }, ["does not answer", "Copy the command ollama serve"]],
    ["not running on a Mac", { "GET /local-models": function () { const d = board({ installed: true }); d.platform = "darwin"; return d; } }, ["Start Ollama and keep it running"]],
    ["nothing ready", { "GET /local-models": function () { const d = board({ installed: true, running: true }); d.suggest = { model: "llama3.2:3b", tools: null, tools_source: "no matrix" }; return d; },
      "GET /cloud-models": { available: true, models: [], counts: { needsKey: 4 }, total: 4 } },
      ["No model is downloaded yet. Download one below.", "Use local Ollama models", "No cloud model can answer now", "0 of 4 models ready", "Show all models",
        "Ollama holds no chat model yet. llama3.2:3b is a small one. Its tool check is not known yet: no matrix downloaded yet."]],
  ];
  for (const c of cases) {
    const p = await open(H, "/polytropos?view=models", c[1]);
    H.clean(p.root, p.tree, "local models " + c[0]);
    expect(H, p.tree, c[2], "local models " + c[0]);
  }
  // Ollama runs, holds no chat model, and the router does not use it yet: add it with a window, download a small model
  const fresh = function () { const d = board({ installed: true, running: true }); d.suggest = { model: "llama3.2:3b", tools: "pass", tools_source: "matrix" }; return d; };
  const p = await open(H, "/polytropos?view=models", { "GET /actions": actions(), "GET /local-models": fresh });
  expect(H, p.tree, ["Ollama holds no chat model yet. llama3.2:3b is a small one. It passes the tool check of the public matrix on this Ollama version."], "local models: a small model offered");
  const addWindow = function (t) { return H.findOne(t, named("Context window for Ollama's models"), "the window select"); };
  choose(addWindow(p.tree), "8192");
  let tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: an 8k window for Ollama");
  expect(H, tree, ["An 8k window serves short requests without tools only."], "local models: an 8k window for Ollama");
  H.assert.strictEqual(addWindow(tree).props["aria-describedby"], "poly-lm-add-window-note", "the note describes the window select");
  choose(addWindow(tree), "65536");
  tree = await p.root.settle(p.roots);
  H.assert(!says(H, tree, "An 8k window serves short requests without tools only."), "the note goes with the 8k window");
  H.click(H.findOne(tree, H.button("Use local Ollama models"), "the add action"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: Ollama added");
  const add = p.env.calls.filter(function (c) { return c.method === "POST"; })[0];
  H.assert.deepStrictEqual([add.url, add.body], [H.API + "/actions/ollama.add_local", { args: { url: OLLAMA, window: 65536 } }], "Ollama is added with the window picked");
  H.click(H.findOne(tree, H.button("Download llama3.2:3b"), "the small model's download"));
  tree = await p.root.settle(p.roots);
  const dialog = H.findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the confirm dialog");
  H.click(H.findOne(dialog, H.button("Download llama3.2:3b"), "the confirm button"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: the small model downloaded");
  const pull = p.env.calls.filter(function (c) { return c.method === "POST"; })[1];
  H.assert.deepStrictEqual([pull.url, pull.body], [H.API + "/actions/ollama.pull", { args: { model: "llama3.2:3b", url: OLLAMA, window: 32768 } }],
    "the small model downloads in one click, its fit checked first by the action");
  H.ok("local models: loading, failed, nothing installed, not running, nothing ready, Ollama added, a small model offered and downloaded");
}

// ------------------------------------------------------------------ Settings

async function routeEditor(H) {
  const base = H.fixtures()["GET /settings"];
  const settings = function () {
    const d = base();
    d.router.values.routes.complex = ["freellmapi/gemini-2.5-flash", "freellmapi/llama-3.3-70b"];
    d.router.upstreams.push({ name: "lmstudio", local: true, base_url: "http://127.0.0.1:1234/v1" });  // written by hand: no board covers it
    d.router.slots.push("lmstudio/qwen2.5-7b-instruct");
    return d;
  };
  const p = await open(H, "/polytropos?view=settings", { "GET /settings": settings });
  let tree = p.tree;
  const where = "local models: the route editor";
  H.clean(p.root, tree, where);
  const add = H.findOne(tree, named("Model to add to simple"), "the add select of simple");
  const offered = optionsOf(H, add);
  ["freellmapi/auto", "freellmapi/auto:fast", "freellmapi/auto:smart", "freellmapi/fusion", "ollama/gemma3:4b", "freellmapi/qwen-3-32b", "ollama/gpt-oss:120b-cloud",
    "lmstudio/qwen2.5-7b-instruct"]
    .forEach(function (s) { H.assert(offered.indexOf(s) >= 0, where + ": offers " + s); });
  ["freellmapi/mistral-small", "freellmapi/mistral-large", "freellmapi/llama-3.3-70b", "ollama/llama3.3:70b", "ollama/nomic-embed-text:latest", "freellmapi/claude-sonnet-4-5",
    "ollama/qwen3:8b", "freellmapi/gemini-2.5-flash"]
    .forEach(function (s) { H.assert(offered.indexOf(s) < 0, where + ": does not offer " + s); });
  H.assert.deepStrictEqual(H.findAll(add, function (n) { return n.tag === "optgroup"; }).map(function (n) { return n.props.label; }),
    ["On this machine", "FreeLLMAPI's routers", "Cloud models", "Other upstreams"], "the models in groups, an upstream neither board covers last");
  expect(H, add, ["freellmapi/qwen-3-32b, window under 64k, no tool calls", "ollama/gemma3:4b, failed the tool check"], where + " option texts");
  const unready = H.findAll(tree, H.hasClass("poly-lm-unready"));
  H.assert(unready.length === 1 && H.textOf(unready[0]).indexOf("exhausted") >= 0, "a model on a route that cannot answer says why");
  expect(H, tree, ["What auto, auto:fast and auto:smart are", "Ranks every enabled model by measured speed", "a judge model merges their drafts"], where + " the pseudo-models");
  H.assert(optionsOf(H, H.findOne(tree, withId("poly-classifier"), "the classifier")).indexOf("ollama/qwen3:8b") >= 0, "the classifier keeps its model");

  // move, add, remove: the focus stays on the button, screen readers hear it, and the save sends the routes
  const up = H.findAll(tree, function (n) { return named("Move freellmapi/gemini-2.5-flash up")(n) && !n.props.disabled; });
  H.assert.strictEqual(up.length, 1, "only the second place can move up");
  H.click(up[0]);
  tree = await p.root.settle(p.roots);
  const simple = H.findOne(tree, named("Models of simple, tried in this order"), "the simple route");
  const first = H.findAll(simple, function (n) { return n.tag === "li"; })[0];
  H.assert(H.textOf(first).indexOf("freellmapi/gemini-2.5-flash") >= 0, "the model moved to the first place");
  expect(H, tree, ["freellmapi/gemini-2.5-flash moved to place 1 of 2 on simple"], where + " the move");
  H.click(H.findOne(tree, named("Remove freellmapi/llama-3.3-70b from complex"), "remove"));
  tree = await p.root.settle(p.roots);
  expect(H, tree, ["freellmapi/llama-3.3-70b removed from complex"], where + " the remove");
  choose(H.findOne(tree, named("Model to add to complex"), "the add select of complex"), "freellmapi/auto:fast");
  tree = await p.root.settle(p.roots);
  H.click(H.findOne(tree, named("Add the model to complex"), "Add"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " edited");
  expect(H, tree, ["freellmapi/auto:fast added to complex in place 2"], where + " the add");
  const saves = enabled(H, tree, "Save");
  H.assert.strictEqual(saves.length, 1, "only the routes card can save");
  H.click(saves[0]);
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, where + " saved");
  H.assert.deepStrictEqual(puts(H, p.env), [[H.API + "/settings/router", { routes: { simple: ["freellmapi/gemini-2.5-flash", "ollama/qwen3:8b"],
    complex: ["freellmapi/gemini-2.5-flash", "freellmapi/auto:fast"] } }]], "the save sends the routes as edited");
  H.ok("local models: the route editor offers models that can answer, in groups, with auto:fast and auto:smart; move, remove, add and save");
}

async function settingsStates(H) {
  const cases = [["no model boards", 404, "This server cannot tell which models can answer"],
    ["the boards failed", 500, "Could not check which models can answer (The server failed (500))"],
    ["the boards load", "pending", "Checking which models can answer now…"]];
  for (const c of cases) {
    const p = await open(H, "/polytropos?view=settings", { "GET /local-models": c[1] });
    H.clean(p.root, p.tree, "local models: route editor, " + c[0]);
    expect(H, p.tree, [c[2]], "route editor, " + c[0]);
    H.assert(optionsOf(H, H.findOne(p.tree, named("Model to add to simple"), "the add select")).indexOf("freellmapi/llama-3.3-70b") >= 0,
      c[0] + ": every model the router knows");
  }
  const base = H.fixtures()["GET /settings"];
  const zero = function () { const d = base(); d.router.custom_upstreams = true; d.router.values.context_windows.ollama = 0; return d; };
  const p = await open(H, "/polytropos?view=settings", { "GET /settings": zero });
  H.clean(p.root, p.tree, "local models: router window 0");
  expect(H, p.tree, ["The router sends ollama nothing while this is 0, and a route uses it. 32,768 tokens is a good start."], "router window 0");
  H.assert(H.findOne(p.tree, withId("poly-window-ollama"), "the window").props["aria-describedby"].indexOf("poly-window-ollama-error") >= 0, "the warning describes the field");
  H.ok("local models: the route editor without the boards; the router's window-0 warning");
}

async function machineSettings(H) {
  const base = H.fixtures()["GET /settings"];
  const win = function () { const d = base(); d.polytropos.limits = { guard_load_warning_pct: 90, guard_load_critical_pct: 95 }; return d; };
  let p = await open(H, "/polytropos?view=settings", { "GET /settings": win,
    "GET /machine": machine({ platform: "win32", guard: { pressure: "warning", allowed: false, reason: "memory pressure is warning", limits: { warning_pct: 90, critical_pct: 95 } },
      hermes: null, sleep: null, awake: { works: true, needs: null } }),
    "PUT /settings/polytropos": function (rest, body) { const d = win(); Object.assign(d.polytropos.limits, body); return { saved: Object.keys(body), view: d }; } });
  let tree = p.tree;
  H.clean(p.root, tree, "local models: this machine on Windows");
  expect(H, tree, ["local turns wait", "memory pressure is warning", "not reported by this Hermes", "No result yet.", "18.0 GB free of 32.0 GB, 44% in use"], "this machine on Windows");
  H.assert(!says(H, tree, "is not on this machine"), "Windows keeps itself awake without a tool");
  choose(H.findOne(tree, withId("poly-lm-warn"), "the pause limit"), "96");
  tree = await p.root.settle(p.roots);
  expect(H, tree, ["Pick a share below the one that stops a running turn."], "limits out of order");
  choose(H.findOne(tree, withId("poly-lm-warn"), "the pause limit"), "85");
  tree = await p.root.settle(p.roots);
  const saves = enabled(H, tree, "Save");
  H.assert.strictEqual(saves.length, 1, "only this machine's card can save");
  H.click(saves[0]);
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: limits saved");
  H.assert.deepStrictEqual(puts(H, p.env), [[H.API + "/settings/polytropos", { guard_load_warning_pct: 85 }]], "a save sends the changed limit only");

  p = await open(H, "/polytropos?view=settings");
  H.clean(p.root, p.tree, "local models: this machine on Linux");
  expect(H, p.tree, ["systemd-inhibit is not on this machine, so this switch does nothing here.", "Hermes Desktop has its own: Settings, Keep computer awake, While working.",
    "local turns run", "17,166 MB free of 30,518 MB", "the desktop suspends this machine when it is idle on power", "Messages wait until someone wakes it",
    "Copy the command " + SLEEP_FIX, "Check again"], "this machine on Linux");
  H.assert.strictEqual(H.findAll(p.tree, withId("poly-lm-warn")).length, 0, "the RAM limits are for Windows only");

  for (const c of [["loading", "pending", "Reading this machine"], ["failed", 500, "Could not read this machine"], ["older server", 404, "This server does not report this machine's memory."]]) {
    p = await open(H, "/polytropos?view=settings", { "GET /machine": c[1] });
    H.clean(p.root, p.tree, "local models: this machine " + c[0]);
    expect(H, p.tree, [c[2]], "this machine " + c[0]);
  }
  H.ok("local models: this machine with the guard, Hermes's reading, sleep, keep-awake and the Windows limits");
}

// ------------------------------------------------------------------ the card on Hermes's Models page

async function modelsCard(H) {
  async function card(routes) {
    const env = H.load({ routes: routes || {} });
    const root = env.root(), roots = [env.h(env.registered.slots["models:top"])];
    return { env: env, root: root, roots: roots, tree: await root.settle(roots) };
  }
  let p = await card();
  let tree = p.tree;
  H.clean(p.root, tree, "local models: the Models page card");
  expect(H, tree, ["Polytropos: who answered auto", "Hermes counts every request through the router as the model auto", "in the last 30 days", "Answered by",
    "ollama/qwen3:8b", "30 (63%)", "Local 30 (63%)", "Cloud 18 (38%)", "And 1 other model.", "2 requests no model took.",
    "Hermes lists them on this page under the model it asked for: auto (46), local (4)."], "the Models page card");
  H.assert.strictEqual(H.findAll(tree, H.hasClass("poly-lm-who"))[0].props.title, "ollama/qwen3:8b", "a model's name can be read whole on hover");
  H.click(H.findOne(tree, H.button("7 days"), "the 7 days switch"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "local models: the Models page card, 7 days");
  expect(H, tree, ["in the last 7 days"], "the period switch");
  H.assert(p.env.calls.some(function (c) { return c.url === H.API + "/tally?days=7"; }), "the card asks for that period");

  const empty = { days: [], totals: { requests: 0, local: 0, cloud: 0, failed: 0, served_by: {}, models: {} }, profile: "/home/x/.hermes", streak: 0 };
  for (const c of [["empty", empty, "No request went through the router in the last 30 days."], ["failed", 500, "Could not read the router's tally"],
    ["loading", "pending", "Loading the router's tally"]]) {
    p = await card({ "GET /tally": c[1] });
    H.clean(p.root, p.tree, "local models: the Models page card " + c[0]);
    expect(H, p.tree, [c[2]], "the Models page card " + c[0]);
  }
  p = await card({ "GET /tally": 404 });
  H.assert.strictEqual(H.textOf(p.tree), "", "a server without the tally shows no card");
  H.ok("local models: the card on Hermes's Models page, its periods, empty, failed, loading and an older server");
}

module.exports = {
  slots: ["models:top"],
  fixtures: function (o, NOW) {
    return {
      "GET /local-models": localModels,
      "GET /cloud-models": cloudModels,
      "GET /machine": function () { return machine(); },
      "GET /ollama/advice": advice,
      "GET /tally": tally,
      "POST /actions/ollama.pull": { job: "lm-pull" },
      "GET /jobs/lm-pull": { id: "lm-pull", action: "ollama.pull", state: "done", started: NOW, ended: NOW, error: null, result: { ok: true },
        lines: ["pulling manifest", "pulling 8eeb52dfb3bb: 100% of 9.3 GB", "qwen3:14b is in Ollama"] },
      "POST /actions/ollama.add_local": { job: "lm-add" },
      "GET /jobs/lm-add": { id: "lm-add", action: "ollama.add_local", state: "done", started: NOW, ended: NOW, error: null, result: { ok: true }, lines: ["Ollama is an upstream"] },
    };
  },
  checks: async function (H) {
    await modelsView(H);
    await windowZero(H);
    await modelsStates(H);
    await routeEditor(H);
    await settingsStates(H);
    await machineSettings(H);
    await modelsCard(H);
  },
};
