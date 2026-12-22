// --- Models: the runtimes on this machine and their models, what the router does with them, and FreeLLMAPI's free
// cloud models (docs/dev/local-models.md). Setup, downloads, deletes and tool checks run as server actions.

const LmWindows = [8192, 16384, 32768, 65536, 131072];  // the window presets of ollama.add_local
const LmRuntimeName = { ollama: "Ollama", llamacpp: "Hermes's llama.cpp" };
const LmToolSource = { here: "tested here", matrix: "from the public matrix", "not in matrix": "not in the public matrix",
  "no matrix": "no matrix downloaded yet", down: "Ollama does not answer", "not tested": "not tested" };
// FreeLLMAPI's word for a model: disabled when it turned the model off, else its execution_status or unavailable_reason
const LmStatus = { ready: ["ok", "ready"], needsKey: ["warn", "needs a key"], no_key: ["warn", "needs a key"],
  exhausted: ["bad", "exhausted"], disabled: ["plain", "turned off in FreeLLMAPI"], no_models: ["plain", "no model ready"] };
// why a model on no route still stays: what else uses it (localmodels.held_by)
const LmHeld = { classifier: "The classifier uses it, so it stays.", memory: "Memory recall uses it, so it stays." };
const LmRouterText = {
  auto: "Tries the models of FreeLLMAPI's active fallback chain in order; the first ready one answers.",
  "auto:fast": "Ranks every enabled model by measured speed: throughput and time to the first token.",
  "auto:smart": "Ranks every enabled model by intelligence.",
  fusion: "Several free models answer at once, and a judge model merges their drafts. Slower, and it spends more quota.",
};
const LmVerdict = { fits: ["ok", "fits"], tight: ["warn", "tight"], no: ["bad", "will not fit"], unknown: ["plain", "fit unknown"] };
const LmCap = 200;  // rows of the cloud table; the filter finds the others

function LmModels() {
  const local = usePoll("/local-models", 15000);
  const acts = usePoll("/actions", 30000);
  const ctx = { acts: acts, byId: LmEntries(acts), reload: function () { local.reload(); acts.reload(); } };
  return h("div", { className: "poly-stack" }, h(LmLocal, { local: local, ctx: ctx }), h(LmCloud, { ctx: ctx }));
}

/** The entries of GET /actions by id. */
function LmEntries(acts) {
  const out = {};
  ((acts.data && acts.data.actions) || []).forEach(function (a) { out[a.id] = a; });
  return out;
}

/** Why an action cannot run now, or null when it can. A control repeated on every row shows only when it can run;
    the list says the reason once. */
function LmWhyNot(ctx, id) {
  const entry = ctx.byId[id];
  return entry ? (entry.available === true ? null : entry.why || "It cannot run now.") : noEntry(ctx.acts);
}

/** A server action by its id: its entry of GET /actions, else off with the reason. */
function LmAction(props) {
  const entry = props.ctx.byId[props.id];
  return h(ActionButton, { action: entry, label: props.label, args: props.args, variant: props.variant,
    why: entry ? null : noEntry(props.ctx.acts), onDone: props.onDone || props.ctx.reload });
}

function LmStatusBadge(props) {
  const s = LmStatus[props.status] || ["plain", props.status || "unknown"];
  return h(Badge, { tone: s[0] }, s[1]);
}

function LmRoutes(props) {
  return props.routes && props.routes.length ? h("span", null, props.routes.map(function (r) { return h(Badge, { key: r, tone: "plain" }, r); }))
    : h("span", { className: "poly-muted" }, "none");
}

// --- on this machine

function LmLocal(props) {
  const l = props.local, d = l.data, ctx = props.ctx;
  if (!d) {
    return h(Card, { title: "Local models" }, l.error ? h(ErrorState, { error: l.error, title: "Could not read the local models", onRetry: l.reload })
      : h(Skeleton, { lines: 4, label: "Loading the local models" }));
  }
  const ram = d.ram || {}, runtimes = d.runtimes || [];
  const ollama = runtimes.filter(function (r) { return r.kind === "ollama" && r.running; })[0];
  const roots = {};
  runtimes.forEach(function (r) { if (r.kind === "ollama") roots[r.upstream || ""] = r.url; });
  const tests = LmWhyNot(ctx, "canary.run");
  return h(Card, { title: "Local models", extra: h("span", { className: "poly-muted" }, "RAM: " + bytes(ram.available) + " free of " + bytes(ram.total)) },
    l.error ? h(Problem, { text: "Could not refresh this list: " + l.error }) : null,
    (d.problems || []).map(function (p) { return h(LmWindowZero, { key: p.upstream, problem: p, onDone: ctx.reload }); }),
    h(Section, { title: "Runtimes" }, h("ul", { className: "poly-lm-runtimes" }, runtimes.map(function (rt) {
      return h(LmRuntime, { key: rt.kind + " " + (rt.upstream || rt.url || ""), runtime: rt, install: d.install, platform: d.platform, ctx: ctx });
    }))),
    h(Section, { title: "Models", extra: tests ? h("span", { className: "poly-muted poly-lm-note" }, "Tool checks: " + tests) : null },
      h(LmLocalTable, { models: d.models || [], routes: d.routes || [], roots: roots, ctx: ctx,
        empty: ollama ? "No model is downloaded yet. Download one below." : "No local runtime answers, so there are no models to list." })),
    ollama ? h(Section, { title: "Download a model" }, h(LmDownload, { root: ollama.url, window: ollama.window, suggest: d.suggest, ctx: ctx })) : null);
}

/** A local upstream that a route uses, with a window of 0: the router sends it nothing. The fix sets a window. */
function LmWindowZero(props) {
  const p = props.problem;
  const [run, setRun] = useState({ busy: false, error: null });
  function fix() {
    const windows = {};
    windows[p.upstream] = p.window;
    setRun({ busy: true, error: null });
    send("PUT", "/settings/router", { context_windows: windows }).then(function () {
      setRun({ busy: false, error: null });
      notify(p.upstream + " gets requests again");
      props.onDone();
    }, function (e) { setRun({ busy: false, error: problem(e) }); });
  }
  return h("div", { className: "poly-notes poly-lm-zero" },
    h("p", null, h("strong", null, "Warning: "), "The router sends " + p.upstream + " nothing: its context window is 0, and " +
      p.slots.join(", ") + (p.slots.length === 1 ? " is" : " are") + " on a route."),
    h("div", { className: "poly-lm-fix" },
      h(Button, { variant: "primary", disabled: run.busy, onClick: fix }, run.busy ? "Saving…" : "Set a " + num(p.window) + "-token window"),
      h(ViewLink, { view: "settings" }, "Or pick another under Settings, Router")),
    run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null);
}

function LmRuntime(props) {
  const rt = props.runtime;
  const word = rt.running ? "runs" : rt.installed ? "does not answer" : "is not installed";
  const used = rt.upstream ? "The router uses it as " + rt.upstream + (rt.window ? ", with a window of " + num(rt.window) + " tokens." : ", but its window is 0, so it gets no requests.")
    : "The router does not use it yet.";
  const loaded = rt.loaded && rt.loaded.length ? " Loaded now: " + rt.loaded.join(", ") + "." : rt.running ? " Nothing is loaded now." : "";
  return h("li", { className: "poly-lm-runtime" },
    h("div", { className: "poly-lm-runtime-head" },
      h(StatusDot, { state: rt.running ? "ok" : rt.installed ? "bad" : "off" }),
      h("strong", null, LmRuntimeName[rt.kind] || rt.kind), h("span", null, word),
      rt.version ? h("span", { className: "poly-muted" }, "version " + rt.version) : null,
      rt.url ? h("span", { className: "poly-mono poly-muted" }, rt.url) : null),
    h("p", { className: "poly-muted poly-lm-line" }, used + loaded),
    h(LmRuntimeFix, props));
}

/** The one step that makes a runtime useful: install it, start it, or add it to the router. */
function LmRuntimeFix(props) {
  const rt = props.runtime, ctx = props.ctx;
  if (rt.kind === "llamacpp") {
    if (!rt.running) return h("p", { className: "poly-muted poly-lm-line" }, "Start a local model in Hermes, and its server answers here.");
    return rt.upstream ? null : h(LmAction, { id: "llamacpp.add_local", label: "Use Hermes's own local model", ctx: ctx });
  }
  if (!rt.installed) return h(CopyCommand, { command: props.install, note: "Installs Ollama. Then come back here." });
  if (!rt.running) {
    return props.platform === "darwin" ? h(LmAction, { id: "ollama.start", label: "Start Ollama and keep it running", ctx: ctx })
      : h(CopyCommand, { command: "ollama serve", note: "Or open the Ollama app." });
  }
  return rt.upstream ? null : h(LmAddOllama, { url: rt.url, ctx: ctx });
}

function LmAddOllama(props) {
  const [win, setWin] = useState("32768");
  return h("div", { className: "poly-lm-fix" },
    h(LmWindowSelect, { id: "poly-lm-add-window", value: win, label: "Context window for Ollama's models", onChange: setWin }),
    h(LmAction, { id: "ollama.add_local", label: "Use local Ollama models", args: { url: props.url, window: Number(win) }, ctx: props.ctx }));
}

/** A window preset, and what an 8k window cannot do [124]. */
function LmWindowSelect(props) {
  const note = props.id + "-note", small = props.value === "8192";
  return h("span", { className: "poly-lm-window" },
    h(Select, { id: props.id, value: props.value, label: props.label, "aria-describedby": small ? note : undefined,
      options: LmWindows.map(function (w) { return [String(w), num(w) + " tokens"]; }), onChange: props.onChange }),
    small ? h("span", { id: note, className: "poly-lm-small" }, "An 8k window serves short requests without tools only.") : null);
}

function LmLocalTable(props) {
  if (!props.models.length) return h(EmptyState, null, props.empty);
  const ctx = props.ctx, can = { test: !LmWhyNot(ctx, "canary.run"), del: !LmWhyNot(ctx, "ollama.delete") };
  return h(Table, { caption: "Models on this machine", columns: ["Model", "Runtime", "Size", "Context memory", "Fits", "Loaded", "Tool check", "Routes", "Actions"] },
    props.models.map(function (m) {
      return h(LmLocalRow, { key: m.runtime + "/" + (m.upstream || "") + "/" + m.name, model: m, routes: props.routes, root: props.roots[m.upstream || ""], can: can, ctx: ctx });
    }));
}

function LmLocalRow(props) {
  const m = props.model;
  const detail = [m.params, m.quantization, m.family].filter(Boolean).join(" · ");
  return h("tr", null,
    h("td", null, h("strong", { className: "poly-mono" }, m.name), detail ? h("div", { className: "poly-muted poly-lm-detail" }, detail) : null,
      m.cloud ? h(Badge, { tone: "cloud" }, "runs in the cloud") : null, m.embedding ? h(Badge, { tone: "plain" }, "embeddings only") : null),
    h("td", null, LmRuntimeName[m.runtime] || m.runtime),
    h("td", { className: "poly-mono" }, bytes(m.size)),
    h("td", { className: "poly-mono" }, m.kv != null ? bytes(m.kv) + " at " + tokens(m.window) : "unknown"),
    h("td", null, h(LmFits, { model: m })),
    h("td", null, m.loaded ? h("span", { className: "poly-lm-loaded" }, h(StatusDot, { state: "ok" }), "loaded") : h("span", { className: "poly-muted" }, "no")),
    h("td", null, h(LmToolCheck, { model: m })),
    h("td", null, h(LmRoutes, { routes: m.routes })),
    h("td", null, h(LmRowActions, props)));
}

function LmFits(props) {
  const m = props.model;
  if (m.cloud) return h("span", { className: "poly-muted" }, "not on this machine");
  if (m.fits === true) return h(Badge, { tone: "ok" }, "fits");
  if (m.fits === false) {
    return h("span", null, h(Badge, { tone: "bad" }, "too big"),
      m.max_window ? h("span", { className: "poly-muted poly-lm-detail" }, "fits with a window of " + num(m.max_window) + " tokens") : null);
  }
  return h("span", { className: "poly-muted" }, "unknown");
}

function LmToolCheck(props) {
  const m = props.model, source = LmToolSource[m.tools_source] || m.tools_source || "not tested";
  return h("span", null,
    m.tools === "pass" || m.tools === "fail" ? h(Badge, { tone: m.tools === "pass" ? "ok" : "bad" }, m.tools) : null,
    h("span", { className: "poly-muted" }, source),
    m.tool_calls === false ? h("div", null, h(Badge, { tone: "warn" }, "no tool calls")) : null);
}

function LmRowActions(props) {
  const m = props.model, ctx = props.ctx, chat = !m.embedding;
  const held = m.routes.length ? "On a route, so it stays." : LmHeld[(m.held_by || [])[0]];
  return h("div", { className: "poly-lm-actions" },
    m.slot && chat && m.fits !== false && !m.routes.length && props.routes.length ? h(LmAddToRoute, { slot: m.slot, routes: props.routes, onDone: ctx.reload }) : null,
    m.slot && chat && props.can.test ? h(LmAction, { id: "canary.run", label: "Test tool calling", args: { model: m.slot }, variant: "outline", ctx: ctx }) : null,
    m.runtime !== "ollama" ? null : held ? h("span", { className: "poly-muted poly-lm-detail" }, held)
      : props.can.del ? h(LmAction, { id: "ollama.delete", label: "Delete", args: { model: m.name, url: props.root }, variant: "danger", ctx: ctx }) : null);
}

/** Puts a model first on a route: the routes as saved now, with this model in front. */
function LmAddToRoute(props) {
  const [route, setRoute] = useState("");
  const [run, setRun] = useState({ busy: false, error: null });
  function add() {
    setRun({ busy: true, error: null });
    api("/settings").then(function (s) {
      const v = s.router && s.router.values;
      if (!v) throw new Error((s.router && s.router.problem) || "The router's settings could not be read.");
      const routes = Object.assign({}, v.routes);
      routes[route] = [props.slot].concat((routes[route] || []).filter(function (x) { return x !== props.slot; }));
      return send("PUT", "/settings/router", { routes: routes });
    }).then(function () {
      setRun({ busy: false, error: null });
      notify(props.slot + " is first on " + route);
      setRoute("");
      props.onDone();
    }, function (e) { setRun({ busy: false, error: problem(e) }); });
  }
  return h("div", { className: "poly-lm-fix" },
    h(Select, { value: route, label: "Route to put " + props.slot + " first on", placeholder: "Add to route…", options: props.routes, onChange: setRoute }),
    h(Button, { disabled: !route || run.busy, onClick: add, "aria-label": "Add " + props.slot + " to the route" }, run.busy ? "Adding…" : "Add"),
    run.error ? h("p", { className: "poly-action-error", role: "alert" }, run.error) : null);
}

/** A model to download: first whether it and its context at the window fit this machine, from Ollama's registry,
    then the download. The window starts at the one the router gives Ollama's models. */
function LmDownload(props) {
  const [name, setName] = useState("");
  const [win, setWin] = useState(String(props.window || 32768));
  const [check, setCheck] = useState({ phase: "idle", model: null, window: null, advice: null, error: null });
  const model = name.trim();
  function ask(at) {
    at = at || win;
    if (!model || check.phase === "busy") return;
    setCheck({ phase: "busy", model: model, window: at, advice: null, error: null });
    api("/ollama/advice?model=" + encodeURIComponent(model) + "&window=" + at).then(function (a) {
      setCheck({ phase: "done", model: model, window: at, advice: a, error: null });
    }, function (e) { setCheck({ phase: "failed", model: model, window: at, advice: null, error: problem(e) }); });
  }
  function retry(at) { setWin(at); ask(at); }
  return h("div", { className: "poly-lm-download" },
    props.suggest ? h(LmSuggest, { suggest: props.suggest, root: props.root, window: Number(win), ctx: props.ctx }) : null,
    h("div", { className: "poly-lm-fix" },
      h(Input, { id: "poly-lm-pull", className: "poly-lm-name", value: name, placeholder: "qwen3:8b", "aria-label": "Model to download",
        "aria-describedby": "poly-lm-pull-help", onChange: function (e) { setName(e.target.value); },
        onKeyDown: function (e) { if (e.key === "Enter") { e.preventDefault(); ask(); } } }),
      h(LmWindowSelect, { id: "poly-lm-pull-window", value: win, label: "Context window to check the fit at", onChange: setWin }),
      h(Button, { disabled: !model || check.phase === "busy", onClick: function () { ask(); } }, check.phase === "busy" ? "Checking…" : "Check the fit")),
    h("p", { id: "poly-lm-pull-help", className: "poly-muted poly-lm-note" }, "A name from ollama.com/library, such as qwen3:8b. Polytropos checks its size and its context at the window against this machine's RAM before anything downloads."),
    props.window && Number(win) !== props.window ? h("p", { className: "poly-muted poly-lm-note" }, "The router gives Ollama's models a " + num(props.window) + "-token window. Settings, Router changes it.") : null,
    check.error ? h("p", { className: "poly-action-error", role: "alert" }, check.error) : null,
    check.advice && check.model === model && check.window === win
      ? h(LmAdvice, { key: check.model + " " + check.window, advice: check.advice, root: props.root, window: Number(win), onWindow: retry, ctx: props.ctx }) : null);
}

/** A small chat model to download while Ollama holds none [124], in one click: the download checks the fit first. */
function LmSuggest(props) {
  const s = props.suggest;
  const tools = s.tools === "pass" ? " It passes the tool check of the public matrix on this Ollama version."
    : " Its tool check is not known yet: " + (LmToolSource[s.tools_source] || "not tested") + ".";
  return h("div", { className: "poly-lm-suggest" },
    h("p", null, "Ollama holds no chat model yet. " + s.model + " is a small one." + tools),
    h(LmAction, { id: "ollama.pull", label: "Download " + s.model, args: { model: s.model, url: props.root, window: props.window }, ctx: props.ctx }));
}

function LmAdvice(props) {
  const a = props.advice, v = LmVerdict[a.verdict] || LmVerdict.unknown;
  return h("div", { className: "poly-lm-advice", role: "status" },
    h("p", null, h(Badge, { tone: v[0] }, v[1]), a.model + (a.size ? ", " + bytes(a.size) + " to download. " : ". "), a.text),
    a.verdict !== "no" ? h(LmAction, { id: "ollama.pull", label: "Download " + a.model, args: { model: a.model, url: props.root, window: props.window }, ctx: props.ctx })
      : h("div", { className: "poly-lm-fix" },
        a.max_window ? h(Button, { onClick: function () { props.onWindow(String(a.max_window)); } }, "Check at " + num(a.max_window) + " tokens") : null,
        h(CopyCommand, { command: "ollama pull " + a.model, note: "Polytropos does not download it. To try anyway, run this yourself." })));
}

// --- in the cloud

function LmCloud(props) {
  const ctx = props.ctx;
  const [all, setAll] = useState(false);
  const [filter, setFilter] = useState("");
  const c = usePoll("/cloud-models" + (all ? "?all=true" : ""), 30000);
  const last = useRef(null);
  if (c.data) last.current = c.data;
  const d = c.data || last.current;  // the other list until this one arrives, so the controls stay where they are
  function done() { c.reload(); ctx.acts.reload(); }
  const body = !d ? (c.error ? h(ErrorState, { error: c.error, title: "Could not read FreeLLMAPI's models", onRetry: c.reload })
    : h(Skeleton, { lines: 4, label: "Loading the cloud models" }))
    : !d.available ? h(EmptyState, null, d.reason + ".")
    : h(LmCloudList, { data: d, all: all, setAll: setAll, filter: filter, setFilter: setFilter, loading: !c.data && !c.error, error: c.error, ctx: ctx, onDone: done });
  return h(Card, { title: "Free cloud models (FreeLLMAPI)", extra: d && d.available ? h("span", { className: "poly-muted" }, LmCounts(d.counts)) : null }, body);
}

function LmCounts(counts) {
  counts = counts || {};
  const total = Object.keys(counts).reduce(function (n, k) { return n + counts[k]; }, 0);
  return num(counts.ready || 0) + " of " + plural(total, "model") + " ready";
}

/** In routes first, then ready, then the rest. */
function LmRank(m) { return m.routes.length ? 0 : m.ready ? 1 : 2; }

function LmCloudList(props) {
  const d = props.data, ctx = props.ctx, q = props.filter.trim().toLowerCase();
  const rows = (d.models || []).filter(function (m) {
    return !q || [m.id, m.name, m.owner].some(function (x) { return x && String(x).toLowerCase().indexOf(q) >= 0; });
  });
  function kind(k) { return rows.filter(function (m) { return m.kind === k; }); }
  const models = kind("model").map(function (m, i) { return [m, i]; })  // FreeLLMAPI's order within each rank
    .sort(function (a, b) { return LmRank(a[0]) - LmRank(b[0]) || a[1] - b[1]; }).map(function (p) { return p[0]; });
  const routers = kind("router"), aliases = kind("alias"), tests = LmWhyNot(ctx, "canary.run");
  return h("div", null,
    h("div", { className: "poly-lm-controls" },
      h(Input, { className: "poly-lm-name", value: props.filter, placeholder: "Filter by name or provider", "aria-label": "Filter the cloud models",
        onChange: function (e) { props.setFilter(e.target.value); } }),
      h("label", { className: "poly-lm-switch", htmlFor: "poly-lm-all" }, h(Switch, { id: "poly-lm-all", on: props.all, onChange: props.setAll }), "Show all models")),
    h("p", { className: "poly-muted poly-lm-note" }, props.all ? "Every model FreeLLMAPI knows, also those that need a key or are exhausted."
      : "The models that can answer now, and those a route holds."),
    props.error ? h(Problem, { text: "Could not refresh this list: " + props.error }) : null,
    props.loading ? h("p", { className: "poly-muted", role: "status" }, "Loading…") : null,
    tests ? h("p", { className: "poly-muted poly-lm-note" }, "Tool checks: " + tests) : null,
    rows.length ? null : h(EmptyState, { action: props.all || q ? null : h(Button, { onClick: function () { props.setAll(true); } }, "Show all models") },
      q ? "No cloud model matches " + props.filter.trim() + "." : props.all ? "FreeLLMAPI lists no models."
        : "No cloud model can answer now: they need a key, or their quota is used up until it resets."),
    routers.length ? h(Section, { title: "FreeLLMAPI's routers" }, h("ul", { className: "poly-lm-list" }, routers.map(function (m) {
      return h(LmCloudItem, { key: m.id, model: m, text: LmRouterText[m.id] || (m.id.indexOf("auto:") === 0 ? "The models of FreeLLMAPI's chain " + m.id.slice(5) + ", in its order." : m.name),
        test: !tests, ctx: ctx, onDone: props.onDone });
    }))) : null,
    models.length ? h(Section, { title: "Models" }, h(LmCloudTable, { models: models, test: !tests, ctx: ctx, onDone: props.onDone })) : null,
    aliases.length ? h(Section, { title: "Aliases" }, h("ul", { className: "poly-lm-list" }, aliases.map(function (m) {
      return h(LmCloudItem, { key: m.id, model: m, text: "FreeLLMAPI's name for a free model it picks, for apps that ask for Claude. It is not Claude.", test: false, ctx: ctx });
    }))) : null);
}

function LmCloudItem(props) {
  const m = props.model;
  return h("li", null, h("span", { className: "poly-mono" }, m.id), h(LmStatusBadge, { status: m.status }),
    h("span", { className: "poly-muted" }, "routes:"), h(LmRoutes, { routes: m.routes }),
    m.tested ? h(Badge, { tone: m.tested === "pass" ? "ok" : "bad" }, "tool check " + m.tested) : null,
    props.text ? h("span", { className: "poly-lm-why" }, props.text) : null,
    props.test && m.ready ? h(LmAction, { id: "canary.run", label: "Test tool calling", args: { model: m.slot }, variant: "outline", ctx: props.ctx, onDone: props.onDone }) : null);
}

function LmCloudTable(props) {
  const shown = props.models.slice(0, LmCap);
  return h("div", null,
    h(Table, { caption: "FreeLLMAPI's models", columns: ["Model", "Provider", "Window", "Tools", "Status", "Routes", "Tool check"] },
      shown.map(function (m) { return h(LmCloudRow, { key: m.id, model: m, test: props.test, ctx: props.ctx, onDone: props.onDone }); })),
    props.models.length > shown.length ? h("p", { className: "poly-muted poly-lm-note" }, "Showing " + num(shown.length) + " of " + num(props.models.length) + ". Filter to find the others.") : null);
}

function LmCloudRow(props) {
  const m = props.model;
  return h("tr", null,
    h("td", null, h("span", { className: "poly-mono" }, m.id), m.name && m.name !== m.id ? h("div", { className: "poly-muted poly-lm-detail" }, m.name) : null),
    h("td", null, m.owner || "unknown"),
    h("td", null, h("span", { className: "poly-mono" }, m.window ? tokens(m.window) : "unknown"), m.small ? h(Badge, { tone: "warn" }, "under 64k") : null),
    h("td", null, m.tools === true ? h(Badge, { tone: "ok" }, "tools") : m.tools === false ? h(Badge, { tone: "plain" }, "no tools") : h("span", { className: "poly-muted" }, "unknown")),
    h("td", null, h(LmStatusBadge, { status: m.status })),
    h("td", null, h(LmRoutes, { routes: m.routes })),
    h("td", null, m.tested ? h(Badge, { tone: m.tested === "pass" ? "ok" : "bad" }, m.tested) : h("span", { className: "poly-muted" }, "not tested"),
      props.test && m.ready ? h(LmAction, { id: "canary.run", label: "Test tool calling", args: { model: m.slot }, variant: "outline", ctx: props.ctx, onDone: props.onDone }) : null));
}

POLY.views.push({ id: "models", label: "Models", order: 30, Component: LmModels });
POLY.help.push({ view: "models", term: "Fits", text: "Whether the model and its context memory fit next to what is loaded now, with 4.3 GB kept for the system. A model that does not fit may still fit with a smaller window." });
POLY.help.push({ view: "models", term: "Context memory", text: "What the model's context (its KV cache) takes at the upstream's window. It grows with the window." });
POLY.help.push({ view: "models", term: "Tool check", text: "Whether the model makes tool calls Hermes can use: tested here with Test tool calling, from the public stack-canary matrix, or not known yet. The router tries a model that failed it last." });
POLY.help.push({ view: "models", term: "Window 0", text: "A local upstream whose context window is 0 gets no requests: the router passes it over." });
POLY.help.push({ view: "models", term: "Ready, needs a key, exhausted", text: "FreeLLMAPI's word for each cloud model. Ready: a request works now. Needs a key: no key of yours serves it. Exhausted: every key that serves it is at its limit until a reset. Turned off: switched off in FreeLLMAPI's own settings." });
POLY.help.push({ view: "models", term: "Under 64k", text: "A window under 64,000 tokens, the least Hermes works with." });
POLY.help.push({ view: "models", term: "Routers and aliases", text: "auto, auto:fast, auto:smart and fusion are not models: FreeLLMAPI picks a ready model per request. claude-opus-4-5 and its kin are its names for a free model, for apps that ask for Claude." });
