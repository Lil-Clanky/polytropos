// p2-onboarding: the Setup view, the welcome dialog in Hermes's overlay slot, the reminder after Later in its pre-main
// slot and the Overview's setup card (docs/dev/onboarding.md). Loaded by tests/dashboard_smoke.js; docs/dev/dashboard.md,
// Smoke tests, has the shape. The views of other packages (freellmapi, savers) may be in the bundle or not: the checks
// that lead to them look which it is.

const OPTIONAL = ["local", "memory", "savers", "privacy", "desktop", "login"];
const READY = ["ok", "skipped", "na"];

function step(id, title, state, detail, extra) {
  return Object.assign({ id: id, title: title, state: state, detail: detail, optional: OPTIONAL.indexOf(id) >= 0, by_hand: id === "desktop",
    actions: [], command: null, command_note: null, link: null, warning: null, mark: null }, extra || {});
}
function act(id, label, restart) { return { id: id, label: label, restart: !!restart }; }

const PROVIDERS = [
  { id: "kilo", name: "Kilo", logs: true, trains: true, human_review: false, note: "Kilo logs prompts and outputs and uses them for training.", off_by_default: true, on: true },
  { id: "aihorde", name: "AI Horde", logs: true, trains: false, human_review: false, note: "Volunteer workers run the models, so each prompt goes to a stranger's computer.", off_by_default: true, on: false },
  { id: "ovh", name: "OVHcloud", logs: true, trains: false, human_review: false, note: "Anonymous use without an account, so no agreement covers your prompts.", off_by_default: true, on: false },
  { id: "google", name: "Google AI Studio", logs: true, trains: true, human_review: true, note: "Outside the EEA, the UK and Switzerland, Google uses free-tier prompts.", off_by_default: false, on: null },
];

/** A profile half set up, as GET /onboarding/checklist shows it before the saved marks. */
function liveSteps(o) {
  const level = o.onbLevelAction ? { id: "ponytail.set_level", label: "Set ponytail's level", arg: "level", restart: false } : null;
  const steps = [
    o.onbKey ? step("freellmapi", "FreeLLMAPI runs", "ok", "It answers at http://127.0.0.1:3001, release 1.2.0.")
      : step("freellmapi", "FreeLLMAPI runs", "todo", "FreeLLMAPI is not running. Cloud models do not answer.",
        { actions: [act("freellmapi.start", "Start FreeLLMAPI")], command: "hermes polytropos service start" }),
    o.onbKey ? step("key", "Connect FreeLLMAPI", "todo", "FreeLLMAPI has no key for this profile. Connect fetches its unified key into this profile.",
      { actions: [act("freellmapi.connect", "Connect")], command: "hermes config set FREELLMAPI_API_KEY <key>",
        command_note: "with the unified key from FreeLLMAPI's dashboard at http://127.0.0.1:3001",
        link: { view: "freellmapi", href: "http://127.0.0.1:3001", label: "Open FreeLLMAPI", loopback_only: true } })
      : step("key", "Connect FreeLLMAPI", "wait", "This waits for FreeLLMAPI to run."),
    step("router", "The router is the default model", "todo", "Hermes sends each turn straight to one model, so the router never runs.",
      { actions: [act("router.make_default", "Put the router back")], command: "hermes polytropos default",
        warning: "FreeLLMAPI's own Connect Hermes made gemini-2.5-flash the default model, so turns skip the router." }),
    step("local", "A local model", "todo", "Every turn goes to the cloud.",
      { actions: [act("ollama.add_local", "Add Ollama"), act("llamacpp.add_local", "Use Hermes's llama.cpp")], command: "hermes config edit",
        command_note: "add an upstream with local: true under plugins.entries.polytropos-router.upstreams" }),
    step("memory", "Memory", "ok", "Holographic keeps facts in this profile."),
    step("savers", "Token savers", "todo", "Three helpers that cut what each turn costs. Each is optional.", { items: [
      step("ponytail", "ponytail", "ok", "Level full. Each level but off adds about 700 tokens to each turn that goes to the cloud.",
        { level: "full", levels: ["off", "lite", "full", "ultra"], level_source: "ponytail's default", level_action: level,
          level_command: "hermes config set PONYTAIL_DEFAULT_MODE {level}" }),
      o.onbRtk ? step("rtk", "rtk", "ok", "Shrinks command output before the model reads it.")
        : step("rtk", "rtk", "todo", "Shrinks command output before the model reads it.",
          { actions: [act("install.rtk", "Install rtk", true)], command: "hermes polytropos install --only rtk" }),
      step("graphify", "graphify", "ok", "Maps a codebase from its code alone. In a chat, /graphify maps a project's folder.",
        { link: { view: "savers", label: "Build a graph for a project" }, command: "graphify update",
          command_note: "in a project's folder: maps it from the code, free and without a model" })] }),
    step("privacy", "Which providers may see prompts", "todo", "Kilo is on. It logs or trains on prompts.",
      { actions: [act("freellmapi.privacy_default", "Turn them off")], providers: PROVIDERS, skip_label: "Keep them on",
        link: { view: "freellmapi", href: "http://127.0.0.1:3001/keys", label: "Choose providers yourself", loopback_only: true } }),
    step("desktop", "Hermes Desktop", "todo", "Hermes Desktop has a Polytropos half. Switch it on in Capabilities, Plugins.", { skip_label: "I don't use Desktop" }),
  ];
  if (o.onbWindows) {
    steps.push(step("login", "FreeLLMAPI starts at login", "todo", "After a restart, cloud turns fail until you open FreeLLMAPI.",
      { actions: [act("freellmapi.login_start", "Start at login")] }));
  }
  return steps;
}

function checklist(o, NOW, saved) {
  const steps = liveSteps(o);
  if (o.onbAllReady) steps.forEach(function (s) { s.state = "ok"; });
  steps.forEach(function (s) {
    s.mark = saved.marks[s.id] || null;
    if (s.mark && s.state !== "ok") s.state = s.mark === "done" ? "ok" : "skipped";
  });
  const ready = steps.filter(function (s) { return READY.indexOf(s.state) >= 0; }).length;
  const done = saved.state === "done";
  steps.push(step("done", "Done", done ? "ok" : "todo", done ? "Setup is finished." : "Send Hermes a message: the routing log shows which model took it.",
    { open: steps.length - ready, last_turn: NOW - 60 }));
  return { state: saved.state, marks: saved.marks, updated: saved.updated, platform: o.onbWindows ? "win32" : "linux", steps: steps,
    counts: { ready: ready, total: steps.length - 1 } };
}

// options of fixtures(): onbState (the saved answer, "seen" unless given), onbMarks, onbWindows, onbLevelAction, onbKey
// (FreeLLMAPI runs and waits for its key), onbRtk (rtk set up), onbAllReady (every step done)
function fixtures(o, NOW) {
  const saved = { state: o.onbState || "seen", marks: Object.assign({}, o.onbMarks || { desktop: "done" }), updated: NOW - 3600 };
  function answer() { return { state: saved.state, marks: saved.marks, updated: saved.updated }; }
  return {
    "GET /onboarding": answer,
    "PUT /onboarding": function (rest, body) {
      if (body.state) saved.state = body.state;
      Object.keys(body.marks || {}).forEach(function (k) { if (body.marks[k] == null) delete saved.marks[k]; else saved.marks[k] = body.marks[k]; });
      saved.updated = NOW;
      return answer();
    },
    "GET /onboarding/checklist": function () { return checklist(o, NOW, saved); },
  };
}

// ------------------------------------------------------------------ helpers

function byLabel(H, tree, label) { return H.findOne(tree, function (n) { return n.props["aria-label"] === label; }, label); }
function allByLabel(H, tree, label) { return H.findAll(tree, function (n) { return n.props["aria-label"] === label; }); }
function dialogs(H, tree) { return H.findAll(tree, function (n) { return n.props.role === "dialog"; }); }
function puts(env) { return env.calls.filter(function (c) { return c.method === "PUT"; }).map(function (c) { return [c.url, c.body]; }); }
function posts(env) { return env.calls.filter(function (c) { return c.method === "POST"; }).map(function (c) { return [c.url, c.body]; }); }
function withActions(H, extra) { return { actions: H.fixtures()["GET /actions"].actions.concat(extra) }; }
function hasView(H, tree, id) { return H.findAll(tree, function (n) { return n.props["data-view"] === id; }).length > 0; }
function linkTo(H, tree, label) { return H.findOne(tree, function (n) { return n.tag === "a" && H.textOf(n).indexOf(label) === 0; }, "the link " + label); }

async function page(H, options, withOverlay) {
  const env = H.load(options);
  const root = env.root(), roots = [env.h(env.registered.page)];
  if (withOverlay) roots.push(env.h(env.registered.slots.overlay));
  const tree = await root.settle(roots);
  return { env: env, root: root, roots: roots, tree: tree };
}

// ------------------------------------------------------------------ the checks

async function setupView(H) {
  const p = await page(H, { url: "/polytropos?view=setup" });
  let tree = p.tree;
  H.clean(p.root, tree, "setup");
  H.assert.strictEqual(H.current(tree), "setup");
  const text = H.textOf(tree);
  H.assert(text.indexOf("2 of 8 steps done") >= 0, "the header counts the steps that need nothing more");
  H.assert(text.indexOf("Warning: FreeLLMAPI's own Connect Hermes made gemini-2.5-flash the default model") >= 0, "the router step warns that Connect Hermes replaced it");
  // an action this server does not list: its command instead of a button
  byLabel(H, tree, "Copy the command hermes polytropos default");
  H.assert.strictEqual(H.findAll(tree, H.button("Put the router back")).length, 0, "no button for an action the server lacks");
  byLabel(H, tree, "Copy the command hermes config edit");
  H.assert(text.indexOf("add an upstream with local: true") >= 0, "the command's note");
  byLabel(H, tree, "Copy the command hermes polytropos install --only rtk");
  // graphify's graph is built per project in Token savers (p2-rtk-graphify); a tab without that view shows the command
  if (hasView(H, tree, "savers")) {
    H.assert.strictEqual(linkTo(H, tree, "Build a graph for a project").props.href, "/polytropos?view=savers");
    H.assert.strictEqual(allByLabel(H, tree, "Copy the command graphify update").length, 0, "no command where the view builds the graph");
  } else {
    byLabel(H, tree, "Copy the command graphify update");
    H.assert(H.textOf(tree).indexOf("Build a graph for a project") < 0, "no link to a view the tab lacks");
  }
  // the providers that log or train, and the page to choose them: FreeLLMAPI's own while this tab has no view for it
  H.assert(text.indexOf("Off unless you choose them:") >= 0 && text.indexOf("Kilo") >= 0 && text.indexOf("Other providers with a privacy note") >= 0, "the providers");
  const link = H.findOne(tree, function (n) { return n.tag === "a" && H.textOf(n).indexOf("Choose providers yourself") === 0; }, "the providers link");
  if (link.props.href === "http://127.0.0.1:3001/keys") {
    H.assert.strictEqual(link.props.target, "_blank");
    H.assert.strictEqual(link.props.rel, "noopener noreferrer");
    H.assert(text.indexOf("It opens only in a browser on the machine that runs FreeLLMAPI.") >= 0, "a loopback-only page says so");
  } else {
    H.assert.strictEqual(link.props.href, "/polytropos?view=freellmapi", "a FreeLLMAPI view, once the tab has one");
  }
  // an action the server runs: its job, then the checklist checks again
  const asked = p.env.asked("/onboarding/checklist");
  H.click(H.findOne(tree, H.button("Start FreeLLMAPI"), "Start FreeLLMAPI"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup after an action");
  H.assert.deepStrictEqual(posts(p.env), [[H.API + "/actions/freellmapi.start", { args: {} }]]);
  H.assert(p.env.asked("/jobs/j1") >= 1, "it follows the action's job");
  H.assert(p.env.asked("/onboarding/checklist") > asked, "the checklist checks again when the job ends");
  H.ok("setup: live steps, commands for missing actions, the [75] warning, an action that checks again");
}

async function actionStates(H) {
  let p = await page(H, { url: "/polytropos?view=setup", routes: { "GET /actions": "pending" } });
  H.clean(p.root, p.tree, "setup, /actions loading");
  H.assert(H.findOne(p.tree, H.button("Start FreeLLMAPI"), "Start FreeLLMAPI").props.disabled, "an action stays off while /actions loads");
  H.assert(H.textOf(p.tree).indexOf("Checking whether it can run…") >= 0);
  H.assert.strictEqual(allByLabel(H, p.tree, "Copy the command hermes polytropos service start").length, 0, "no command before /actions answers");

  p = await page(H, { url: "/polytropos?view=setup", routes: { "GET /actions": 404 } });
  H.clean(p.root, p.tree, "setup, a server without actions");
  byLabel(H, p.tree, "Copy the command hermes polytropos service start");
  H.assert.strictEqual(H.findAll(p.tree, H.button("Start FreeLLMAPI")).length, 0, "without actions every step shows its command");

  p = await page(H, { url: "/polytropos?view=setup", routes: { "GET /actions": 500 } });
  H.clean(p.root, p.tree, "setup, /actions failing");
  H.assert(H.textOf(p.tree).indexOf("Could not check whether it can run: The server failed (500)") >= 0, "a failed /actions says so");
  byLabel(H, p.tree, "Copy the command hermes polytropos service start");

  const entries = { actions: [
    { id: "freellmapi.start", label: "Start FreeLLMAPI", part: "freellmapi", confirm: null, available: false, why: "FreeLLMAPI runs as a desktop app here." },
    { id: "ollama.add_local", label: "Add Ollama", part: "ollama", confirm: null, available: true, why: null },
    { id: "llamacpp.add_local", label: "Use Hermes's llama.cpp", part: "router", confirm: null, available: false, why: "Hermes runs no llama.cpp server." }] };
  p = await page(H, { url: "/polytropos?view=setup", routes: { "GET /actions": entries, "POST /actions/ollama.add_local": { result: { ok: true } } } });
  H.clean(p.root, p.tree, "setup, actions that may not run");
  const text = H.textOf(p.tree);
  H.assert(text.indexOf("Start FreeLLMAPI cannot run here: FreeLLMAPI runs as a desktop app here.") >= 0, "an action that may not run says why");
  byLabel(H, p.tree, "Copy the command hermes polytropos service start");
  H.assert.strictEqual(allByLabel(H, p.tree, "Copy the command hermes config edit").length, 0, "no command while one of the step's actions can run");
  H.assert.strictEqual(H.findAll(p.tree, H.button("Use Hermes's llama.cpp")).length, 0, "only the actions that can run are buttons");
  H.click(H.findOne(p.tree, H.button("Add Ollama"), "Add Ollama"));
  const tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup, Add Ollama done");
  H.assert.deepStrictEqual(posts(p.env), [[H.API + "/actions/ollama.add_local", { args: {} }]], "the action runs by its id");
  H.ok("setup: actions while /actions loads, fails, is missing, or lists one that may not run");
}

async function marksAndFinish(H) {
  const p = await page(H, { url: "/polytropos?view=setup" });
  let tree = p.tree;
  H.click(byLabel(H, tree, "Skip: A local model"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup, a step skipped");
  H.assert.deepStrictEqual(puts(p.env), [[H.API + "/onboarding", { marks: { local: "skipped" } }]], "Skip saves a mark");
  H.assert(H.textOf(H.findOne(tree, H.hasClass("poly-onb-step-skipped"), "the skipped step")).indexOf("A local model") >= 0);
  H.assert(H.textOf(tree).indexOf("3 of 8 steps done") >= 0, "a skipped step counts as handled");
  H.assert.strictEqual(allByLabel(H, tree, "Copy the command hermes config edit").length, 0, "a skipped step offers no fix");
  // a step only you can check: undo its mark, then mark it done again
  H.click(byLabel(H, tree, "Undo: Hermes Desktop"));
  tree = await p.root.settle(p.roots);
  byLabel(H, tree, "I don't use Desktop: Hermes Desktop");
  H.click(byLabel(H, tree, "Mark as done: Hermes Desktop"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup, marks");
  H.assert.deepStrictEqual(puts(p.env).slice(1), [[H.API + "/onboarding", { marks: { desktop: null } }], [H.API + "/onboarding", { marks: { desktop: "done" } }]]);
  // finish: the summary, the checklist again, and back
  H.assert(H.textOf(tree).indexOf("5 steps still open") >= 0, "Finish says how many steps are open");
  H.click(H.findOne(tree, H.button("Finish setup"), "Finish setup"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup finished");
  H.assert.deepStrictEqual(puts(p.env).pop(), [H.API + "/onboarding", { state: "done" }]);
  let text = H.textOf(tree);
  H.assert(text.indexOf("All set") >= 0 && text.indexOf("Setup is finished. 5 steps need a look now.") >= 0, "the summary");
  H.findOne(tree, function (n) { return n.tag === "a" && H.textOf(n).indexOf("Open the routing log") === 0; }, "the log link");
  H.click(H.findOne(tree, H.button("Show the checklist"), "Show the checklist"));
  tree = await p.root.settle(p.roots);
  H.assert(H.textOf(tree).indexOf("Optional steps can be skipped") >= 0, "the checklist stays reachable");
  H.click(H.findOne(tree, H.button("Back to the summary"), "Back to the summary"));
  tree = await p.root.settle(p.roots);
  text = H.textOf(tree);
  H.assert(text.indexOf("All set") >= 0 && text.indexOf("Optional steps can be skipped") < 0, "and back to the summary");
  H.ok("setup: skip, undo, mark done, finish, the All set summary");
}

async function failedMark(H) {
  const p = await page(H, { url: "/polytropos?view=setup", routes: { "PUT /onboarding": 500 } });
  H.click(byLabel(H, p.tree, "Keep them on: Which providers may see prompts"));
  const tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup, a mark not saved");
  H.assert(H.textOf(tree).indexOf("Could not save: The server failed (500)") >= 0, "a mark that was not saved says so");
  H.assert.strictEqual(H.findAll(tree, H.hasClass("poly-onb-step-skipped")).length, 0, "and the step stays as it was");
  H.ok("setup: a mark the server could not save");
}

async function checklistStates(H) {
  const cases = [["pending", "Checking what is set up"], [500, "Could not check the setup: The server failed (500)"],
    [404, "This dashboard still runs a Polytropos server without the setup checklist."]];
  for (const c of cases) {
    const p = await page(H, { url: "/polytropos?view=setup", routes: { "GET /onboarding/checklist": c[0] } });
    H.clean(p.root, p.tree, "checklist " + c[0]);
    if (c[0] === "pending") byLabel(H, p.tree, c[1]);
    else H.assert(H.textOf(p.tree).indexOf(c[1]) >= 0, "checklist " + c[0] + ": says " + c[1]);
    if (c[0] === 500) H.findOne(p.tree, H.button("Try again"), "Try again");
    const o = await page(H, { routes: { "GET /onboarding/checklist": c[0] } });
    H.clean(o.root, o.tree, "overview, checklist " + c[0]);
    H.assert.strictEqual(H.findAll(o.tree, H.hasClass("poly-onb-card")).length, 0, "the Overview leaves its setup card out");
  }
  H.ok("setup: loading, failing and a server without the checklist");
}

async function ponytailLevel(H) {
  const entry = { id: "ponytail.set_level", label: "Set ponytail's level", part: "ponytail", confirm: null, available: true, why: null };
  let p = await page(H, { url: "/polytropos?view=setup", fixtures: { onbLevelAction: true },
    routes: { "GET /actions": withActions(H, [entry]), "POST /actions/ponytail.set_level": { result: { ok: true } } } });
  function level(tree) { return H.findOne(tree, function (n) { return n.tag === "select" && n.props.id === "poly-onb-ponytail-level"; }, "the level"); }
  H.assert.strictEqual(level(p.tree).props.value, "full");
  level(p.tree).props.onChange({ target: { value: "lite" } });
  let tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "a level chosen");
  H.click(H.findOne(tree, H.button("Use level lite"), "Use level lite"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "a level set");
  H.assert.deepStrictEqual(posts(p.env), [[H.API + "/actions/ponytail.set_level", { args: { level: "lite" } }]], "the level goes as the action's argument");
  H.assert(H.textOf(tree).indexOf("The gateway loads the change when it starts again.") < 0, "ponytail reads a new level on the next turn");
  H.assert.strictEqual(allByLabel(H, tree, "Copy the command hermes gateway restart").length, 0, "no restart to copy");
  H.assert.strictEqual(H.findAll(tree, H.button("Restart gateway")).length, 0, "no Restart gateway");

  p = await page(H, { url: "/polytropos?view=setup" });
  level(p.tree).props.onChange({ target: { value: "ultra" } });
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "a level chosen, no action");
  byLabel(H, tree, "Copy the command hermes config set PONYTAIL_DEFAULT_MODE ultra");
  H.assert.deepStrictEqual(posts(p.env), [], "without the action nothing runs");
  H.ok("setup: ponytail's level, through its action or its command");
}

async function windowsLogin(H) {
  const entry = { id: "freellmapi.login_start", label: "Start at login", part: "freellmapi", confirm: null, available: true, why: null };
  const p = await page(H, { url: "/polytropos?view=setup", fixtures: { onbWindows: true }, routes: { "GET /actions": withActions(H, [entry]) } });
  H.clean(p.root, p.tree, "setup on Windows");
  H.assert(H.textOf(p.tree).indexOf("2 of 9 steps done") >= 0, "Windows has a step more");
  H.assert(!H.findOne(p.tree, H.button("Start at login"), "Start at login").props.disabled);
  H.ok("setup: the Windows-only step");
}

async function welcome(H) {
  // a new profile: the welcome, as a panel that names itself without Hermes's Dialog
  let env = H.load({ url: "/sessions", fixtures: { onbState: "new" } });
  let root = env.root(), roots = [env.h(env.registered.slots.overlay)];
  let tree = await root.settle(roots);
  H.clean(root, tree, "welcome");
  const panel = dialogs(H, tree)[0];
  H.assert(panel && panel.props["aria-labelledby"] === "poly-onb-title" && panel.props["aria-describedby"] === "poly-onb-lines", "a named dialog");
  const said = H.textOf(panel);
  ["Polytropos picks a model for every turn", "the next one in its route takes over", "Recalled memories stay on this machine"]
    .forEach(function (line) { H.assert(said.indexOf(line) >= 0, "the welcome says: " + line); });
  H.findOne(panel, function (n) { return n.tag === "svg" && n.props["aria-hidden"] === "true" && n.props.className === "poly-onb-fan"; }, "the fan");
  H.click(H.findOne(panel, H.button("Set up"), "Set up"));
  tree = await root.settle(roots);
  H.clean(root, tree, "welcome, Set up");
  H.assert.deepStrictEqual(puts(env), [[H.API + "/onboarding", { state: "seen" }]], "Set up saves the answer");
  H.assert.strictEqual(env.location.pathname + env.location.search, "/polytropos?view=setup", "and opens the Setup view");
  H.assert.strictEqual(tree.length, 0, "and the welcome closes");

  // Later, and Escape, which counts as Later
  for (const how of ["Later", "Escape"]) {
    env = H.load({ fixtures: { onbState: "new" } });
    root = env.root();
    roots = [env.h(env.registered.slots.overlay)];
    tree = await root.settle(roots);
    if (how === "Later") H.click(H.findOne(tree, H.button("Later"), "Later"));
    else dialogs(H, tree)[0].props.onKeyDown({ key: "Escape", preventDefault: function () {} });
    tree = await root.settle(roots);
    H.assert.deepStrictEqual(puts(env), [[H.API + "/onboarding", { state: "skipped" }]], how + " saves skipped");
    H.assert.strictEqual(tree.length, 0, how + " closes it");
  }

  // answered before, or a server without the route: nothing
  for (const routes of [{}, { "GET /onboarding": 404 }, { "GET /onboarding": 500 }]) {
    env = H.load({ routes: routes });
    root = env.root();
    tree = await root.settle([env.h(env.registered.slots.overlay)]);
    H.assert.strictEqual(tree.length, 0, "no welcome: " + JSON.stringify(routes));
  }

  // a save that fails: the dialog says so, and Close only hides it
  env = H.load({ fixtures: { onbState: "new" }, routes: { "PUT /onboarding": 500 } });
  root = env.root();
  roots = [env.h(env.registered.slots.overlay)];
  tree = await root.settle(roots);
  H.click(H.findOne(tree, H.button("Later"), "Later"));
  tree = await root.settle(roots);
  H.clean(root, tree, "welcome, save failed");
  H.assert(H.textOf(tree).indexOf("Could not save your answer: The server failed (500)") >= 0, "a failed save says so");
  H.click(H.findOne(tree, H.button("Close"), "Close"));
  tree = await root.settle(roots);
  H.assert.strictEqual(tree.length, 0, "Close hides it");
  H.assert.strictEqual(puts(env).length, 1, "and saves nothing more");
  H.ok("welcome: once per profile, Set up opens Setup, Later and Escape save, a failed save");
}

async function welcomeInHermesDialog(H) {
  const env = H.load({ url: "/sessions", fixtures: { onbState: "new" } });
  const h = env.h;
  function as(name, tag) { return function (p) { return h(tag, Object.assign({}, p, { "data-sdk": name })); }; }
  Object.assign(env.window.__HERMES_PLUGIN_SDK__.components, {
    Dialog: function (p) { return p.open ? h("div", { "data-sdk": "Dialog", "data-open-change": p.onOpenChange }, p.children) : null; },
    DialogContent: function (p) { return h("div", Object.assign({}, p, { role: "dialog", "data-sdk": "DialogContent" })); },
    DialogHeader: as("DialogHeader", "div"), DialogFooter: as("DialogFooter", "div"),
    DialogTitle: as("DialogTitle", "h2"), DialogDescription: as("DialogDescription", "p") });
  env.rerun();  // the bundle reads the SDK's components when it runs
  const root = env.root(), roots = [h(env.registered.slots.overlay)];
  let tree = await root.settle(roots);
  H.clean(root, tree, "welcome in Hermes's Dialog");
  const content = H.findOne(tree, function (n) { return n.props["data-sdk"] === "DialogContent"; }, "Hermes's DialogContent");
  H.assert(H.hasClass("poly")(content) && H.hasClass("poly-onb-dialog")(content), "the content carries the tab's tokens");
  H.findOne(content, function (n) { return n.props["data-sdk"] === "DialogTitle" && H.textOf(n) === "Welcome to Polytropos"; }, "Hermes's title");
  H.findOne(content, function (n) { return n.props["data-sdk"] === "DialogDescription" && H.textOf(n).indexOf("Polytropos picks a model") === 0; }, "the lines describe it");
  H.findOne(tree, function (n) { return n.props["data-sdk"] === "Dialog"; }, "the Dialog").props["data-open-change"](false);  // Escape, its X, a click outside
  tree = await root.settle(roots);
  H.assert.deepStrictEqual(puts(env), [[H.API + "/onboarding", { state: "skipped" }]], "closing Hermes's Dialog counts as Later");
  H.assert.strictEqual(tree.length, 0);
  H.ok("welcome: in Hermes's own Dialog when the SDK has it");
}

async function welcomeAgain(H) {
  const p = await page(H, { url: "/polytropos?view=setup", fixtures: { onbState: "done" } }, true);
  let tree = p.tree;
  H.clean(p.root, tree, "all set, with the overlay");
  H.assert.strictEqual(dialogs(H, tree).length, 0, "no welcome once answered");
  H.click(H.findOne(tree, H.button("Show the welcome again"), "Show the welcome again"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "the welcome again");
  H.click(H.findOne(dialogs(H, tree)[0], H.button("Later"), "Later"));
  tree = await p.root.settle(p.roots);
  H.assert.strictEqual(dialogs(H, tree).length, 0, "Later closes it");
  H.assert.deepStrictEqual(puts(p.env), [], "shown again, it saves nothing");
  H.ok("welcome: shown again from the summary, without saving");
}

async function overviewCard(H) {
  let p = await page(H, {});
  H.clean(p.root, p.tree, "overview with the setup card");
  const card = H.findOne(p.tree, H.hasClass("poly-onb-card"), "the setup card");
  H.assert(H.textOf(card).indexOf("2 of 8 steps done") >= 0 && H.textOf(card).indexOf("Next: FreeLLMAPI runs") >= 0, "how far, and the next step");
  const link = H.findOne(card, function (n) { return n.tag === "a"; }, "Open Setup");
  H.assert.strictEqual(link.props.href, "/polytropos?view=setup");
  H.click(link);
  const tree = await p.root.settle(p.roots);
  H.assert.strictEqual(H.current(tree), "setup", "the card opens Setup");
  p = await page(H, { fixtures: { onbState: "done" } });
  H.assert.strictEqual(H.findAll(p.tree, H.hasClass("poly-onb-card")).length, 0, "no card once setup is finished");
  H.ok("overview: the setup card until setup is finished");
}

async function olderHermes(H) {
  const p = await page(H, { components: false, sdkVersion: null, url: "/polytropos?view=setup", fixtures: { onbState: "new" } }, true);
  H.clean(p.root, p.tree, "no SDK components: setup and the welcome");
  H.assert(H.textOf(p.tree).indexOf("Optional steps can be skipped") >= 0);
  H.assert.strictEqual(dialogs(H, p.tree)[0].props["aria-modal"], "false", "the welcome as a panel that leaves the page usable");
  H.ok("setup and the welcome without the SDK's components");
}

async function connectFails(H) {
  const connect = { id: "freellmapi.connect", label: "Connect", part: "freellmapi", confirm: null, available: true, why: null };
  const failed = { id: "j2", action: "freellmapi.connect", state: "failed", started: 1764633600, ended: 1764633601,
    lines: ["Asking FreeLLMAPI for its unified key", "FreeLLMAPI answered 401"], result: null, error: "FreeLLMAPI wants a sign-in before it hands out its key." };
  const p = await page(H, { url: "/polytropos?view=setup", fixtures: { onbKey: true },
    routes: { "GET /actions": withActions(H, [connect]), "POST /actions/freellmapi.connect": { job: "j2" }, "GET /jobs/j2": failed } });
  let tree = p.tree;
  H.clean(p.root, tree, "setup, the key step");
  H.assert.strictEqual(allByLabel(H, tree, "Copy the command hermes config set FREELLMAPI_API_KEY <key>").length, 0, "no command while Connect can run");
  function toFreellmapi(tree) {  // the tab's FreeLLMAPI view, with its sign-in, once the tab has it; else FreeLLMAPI's dashboard
    const link = linkTo(H, tree, "Open FreeLLMAPI");
    H.assert.strictEqual(link.props.href, hasView(H, tree, "freellmapi") ? "/polytropos?view=freellmapi" : "http://127.0.0.1:3001");
  }
  toFreellmapi(tree);
  H.click(H.findOne(tree, H.button("Connect"), "Connect"));
  tree = await p.root.settle(p.roots);
  H.clean(p.root, tree, "setup, Connect failed");
  const text = H.textOf(tree);
  H.assert(text.indexOf("FreeLLMAPI wants a sign-in before it hands out its key.") >= 0, "the job's error");
  byLabel(H, tree, "Copy the command hermes config set FREELLMAPI_API_KEY <key>");
  H.assert(text.indexOf("or by hand, with the unified key from FreeLLMAPI's dashboard at http://127.0.0.1:3001") >= 0, "the manual way once Connect failed");
  toFreellmapi(tree);
  H.ok("setup: a key step whose Connect fails shows the command and the way to FreeLLMAPI");
}

async function restartGateway(H) {
  const rtk = { id: "install.rtk", label: "Install rtk", part: "rtk", confirm: null, available: true, why: null };
  for (const exit of [0, 1]) {
    const p = await page(H, { url: "/polytropos?view=setup",
      routes: { "GET /actions": withActions(H, [rtk]), "POST /actions/install.rtk": { result: { ok: true } } } });
    const asked = [];
    p.env.window.__HERMES_PLUGIN_SDK__.api = {  // Hermes's API client, as its SDK hands it over
      restartGateway: function () { asked.push("restart"); return Promise.resolve({ ok: true }); },
      getActionStatus: function (name, lines) { asked.push("status " + name + " " + lines); return Promise.resolve({ running: false, exit_code: exit, lines: [] }); } };
    H.click(H.findOne(p.tree, H.button("Install rtk"), "Install rtk"));
    let tree = await p.root.settle(p.roots);
    H.clean(p.root, tree, "setup, an action the gateway loads when it starts");
    H.assert(H.textOf(tree).indexOf("The gateway loads the change when it starts again.") >= 0);
    H.assert.strictEqual(allByLabel(H, tree, "Copy the command hermes gateway restart").length, 0, "a button, not the command");
    H.click(H.findOne(tree, H.button("Restart gateway"), "Restart gateway"));
    tree = await p.root.settle(p.roots);
    H.clean(p.root, tree, "setup, the restart asked");
    const question = byLabel(H, tree, "Restart the gateway?");
    H.assert.strictEqual(question.props.role, "alertdialog");
    H.assert(H.textOf(question).indexOf("Chats that are running stop") >= 0, "the question says what a restart stops");
    H.assert.deepStrictEqual(asked, [], "nothing restarts before the answer");
    const before = p.env.asked("/onboarding/checklist");
    H.click(H.findOne(question, H.button("Restart gateway"), "the dialog's Restart gateway"));
    tree = await p.root.settle(p.roots);
    H.clean(p.root, tree, "setup, the gateway restarted with exit " + exit);
    H.assert.deepStrictEqual(asked, ["restart", "status gateway-restart 5"], "Hermes's restart, then its state");
    if (exit === 0) H.findOne(tree, function (n) { return n.props.role === "status" && H.textOf(n) === "Restarted"; }, "Restarted");
    else H.findOne(tree, function (n) { return n.props.role === "alert" && H.textOf(n) === "The restart ended with exit code 1."; }, "the exit code");
    H.assert(p.env.asked("/onboarding/checklist") > before, "the checklist checks again");
  }
  H.ok("setup: Restart gateway through Hermes's API, after a question, and a restart that fails");
}

async function saverNumbers(H) {
  const rtk = { installed: true, scope: "machine", error: null, total: { saved: 1234567, commands: 412, input: 2000000, pct: 61.7 } };
  const graphify = { installed: true, skill: true, projects: [
    { id: "p1", name: "polytropos", root: "/home/x/polytropos", listed: true, graph: { nodes: 1200 } },
    { id: "p2", name: "notes", root: "/home/x/notes", listed: true, graph: null }] };
  const cases = [
    [{ "GET /rtk": rtk, "GET /graphify": graphify }, ["Saved so far: 1.2M tokens, 62% of the command output it shrank.",
      "The count covers every agent on this machine, unless the per-profile ledger in Token savers is on.",
      "1 of 2 projects that Hermes knows for this profile has a code graph."]],
    [{ "GET /rtk": Object.assign({}, rtk, { scope: "profile" }), "GET /graphify": { installed: true, projects: [] } },
      ["This profile's own count: its per-profile ledger is on.", "Hermes knows no project folder for this profile yet."]],
    [{ "GET /rtk": { installed: true, scope: "machine", error: "rtk gain exited with 1", total: {} }, "GET /graphify": "pending" },
      ["rtk gave no count: rtk gain exited with 1"]],
    [{ "GET /rtk": 500, "GET /graphify": 500 }, ["Could not read rtk's savings: The server failed (500)", "Could not list the projects: The server failed (500)"]],
    [{ "GET /rtk": 404, "GET /graphify": 404 }, []],  // a server without p2-rtk-graphify's routes
  ];
  for (const [i, c] of cases.entries()) {
    const p = await page(H, { url: "/polytropos?view=setup", fixtures: { onbRtk: true }, routes: c[0] });
    H.clean(p.root, p.tree, "setup, the savers' numbers, case " + i);
    const text = H.textOf(p.tree);
    c[1].forEach(function (said) { H.assert(text.indexOf(said) >= 0, "says: " + said); });
    if (!c[1].length) {
      ["Saved so far", "rtk's savings", "projects that Hermes knows", "list the projects"].forEach(function (said) { H.assert(text.indexOf(said) < 0, "nothing of " + said); });
    }
  }
  H.ok("setup: rtk's savings and the projects with a code graph, from Token savers' routes, or nothing without them");
}

async function reminder(H) {
  async function at(url, options) {
    const env = H.load(Object.assign({ url: url, fixtures: { onbState: "skipped" } }, options || {}));
    const root = env.root(), roots = [env.h(env.registered.slots["pre-main"])];
    return { env: env, root: root, roots: roots, tree: await root.settle(roots) };
  }
  // after Later, with steps left: one line above Hermes's pages, which leads to Setup
  let r = await at("/sessions");
  H.clean(r.root, r.tree, "the reminder");
  const line = byLabel(H, r.tree, "Polytropos setup");
  H.assert.strictEqual(line.tag, "section");
  H.assert(H.textOf(line).indexOf("Polytropos setup: 2 of 8 steps done. Next: FreeLLMAPI runs.") >= 0, "how far, and the next step");
  H.assert.strictEqual(linkTo(H, line, "Open Setup").props.href, "/polytropos?view=setup");
  H.click(byLabel(H, line, "Don't remind me about Polytropos setup"));
  let tree = await r.root.settle(r.roots);
  H.clean(r.root, tree, "the reminder turned off");
  H.assert.deepStrictEqual(puts(r.env), [[H.API + "/onboarding", { state: "done" }]], "Don't remind me saves what Finish setup saves");
  H.assert.strictEqual(tree.length, 0, "and the line goes");

  r = await at("/hermes/sessions", { basePath: "/hermes" });
  H.assert.strictEqual(linkTo(H, r.tree, "Open Setup").props.href, "/hermes/polytropos?view=setup", "under a base path");

  // a save that fails says so, and the line stays
  r = await at("/sessions", { routes: { "PUT /onboarding": 500 } });
  H.click(byLabel(H, r.tree, "Don't remind me about Polytropos setup"));
  tree = await r.root.settle(r.roots);
  H.clean(r.root, tree, "the reminder, a save that failed");
  H.assert(H.textOf(H.findOne(tree, function (n) { return n.props.role === "alert"; }, "the error")).indexOf("Could not save: The server failed (500)") >= 0);
  byLabel(H, tree, "Polytropos setup");

  // no line in the tab itself, which has its Setup card, nor while the welcome waits, after Set up, once setup is
  // finished or every step is done, nor when the server cannot say
  const none = [["/polytropos", {}], ["/polytropos/?view=setup", {}], ["/hermes/polytropos", { basePath: "/hermes" }],
    ["/sessions", { fixtures: { onbState: "new" } }], ["/sessions", { fixtures: { onbState: "seen" } }],
    ["/sessions", { fixtures: { onbState: "done" } }], ["/sessions", { fixtures: { onbState: "skipped", onbAllReady: true } }],
    ["/sessions", { routes: { "GET /onboarding": 404 } }], ["/sessions", { routes: { "GET /onboarding/checklist": 500 } }],
    ["/sessions", { routes: { "GET /onboarding/checklist": "pending" } }]];
  for (const c of none) {
    r = await at(c[0], c[1]);
    H.assert.strictEqual(r.tree.length, 0, "no line: " + c[0] + " " + JSON.stringify(c[1]));
    if (c[1].fixtures && c[1].fixtures.onbState === "seen") H.assert.strictEqual(r.env.asked("/onboarding/checklist"), 0, "the checklist is asked only after Later");
  }
  H.ok("reminder: after Later on every page but the tab, Don't remind me, a failed save, and when it stays away");
}

module.exports = {
  views: ["setup"],
  slots: ["overlay", "pre-main"],
  marks: { setup: "Optional steps can be skipped" },
  fixtures: fixtures,
  checks: async function (H) {
    await setupView(H);
    await actionStates(H);
    await marksAndFinish(H);
    await failedMark(H);
    await checklistStates(H);
    await ponytailLevel(H);
    await connectFails(H);
    await restartGateway(H);
    await saverNumbers(H);
    await windowsLogin(H);
    await welcome(H);
    await welcomeInHermesDialog(H);
    await welcomeAgain(H);
    await reminder(H);
    await overviewCard(H);
    await olderHermes(H);
  },
};
