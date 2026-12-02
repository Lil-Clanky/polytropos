"use strict";
/* Smoke test of the built dashboard page, plugins/polytropos/dashboard/dist/index.js, without a browser. It runs on
   its own and from tests/test_dashboard_build.py when node is on PATH:

       node tests/dashboard_smoke.js

   It loads the bundle in a sandbox with a small stand-in for React and for Hermes's plugin SDK, with canned answers
   of the plugin's API, and renders the tab's every view and its cards on Hermes's pages: once with the SDK's
   components and once without them, as on an older Hermes. It fails on what breaks a view in the browser: a render
   error (an error boundary would show it), hooks in another order, an object as a child, a list without keys, a
   control without a name, two elements with one id, a page that keeps rendering. It also follows the in-app links,
   a settings draft, a server action and the fallbacks for a server without /attention. Nothing goes on the network. */

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const DASHBOARD = path.join(__dirname, "..", "plugins", "polytropos", "dashboard");
const BUNDLE = fs.readFileSync(path.join(DASHBOARD, "dist", "index.js"), "utf8");
const VERSION = JSON.parse(fs.readFileSync(path.join(DASHBOARD, "manifest.json"), "utf8")).version;
const API = "/api/plugins/polytropos";
const NOW = Math.floor(Date.now() / 1000);
// tests/smoke/<package>.js adds a package's views, slots, marks, fixtures and checks (docs/dev/dashboard.md, Smoke tests)
const SMOKE = path.join(__dirname, "smoke");
const EXTRA = fs.existsSync(SMOKE) ? fs.readdirSync(SMOKE).filter(function (f) { return f.endsWith(".js"); }).sort()
  .map(function (f) { return require(path.join(SMOKE, f)); }) : [];
const DROP = [].concat(...EXTRA.map(function (e) { return e.drop || []; }));
const VIEWS = ["overview", "log", "models", "quota", "skills", "memory", "settings"]
  .filter(function (v) { return DROP.indexOf(v) < 0; }).concat(...EXTRA.map(function (e) { return e.views || []; }));
// a slot that several packages share is registered once (99-main.js)
const SLOTS = Array.from(new Set(["analytics:top", "header-right", "skills:top"].concat(...EXTRA.map(function (e) { return e.slots || []; })))).sort();
// text only the view itself shows: not its tab, nor its help terms
const MARKS = { overview: "Why the local model was passed over today", log: "Show older requests", models: "Free cloud models (FreeLLMAPI)",
  quota: "of 1,000 left", skills: "Levels per chat", memory: "Always in the prompt", settings: "Channel hints" };
EXTRA.forEach(function (e) { Object.assign(MARKS, e.marks || {}); });

// ------------------------------------------------------------------ a small React: as much of it as the tab uses

function miniReact(makeDom) {
  const FRAGMENT = Symbol("Fragment");
  const run = { current: null, index: 0, dirty: false, effects: [] };

  function fixed(list) { Object.defineProperty(list, "fixed", { value: true }); return list; }  // children given one by one

  function createElement(type, props) {
    const p = Object.assign({}, props);
    const key = p.key == null ? null : String(p.key), ref = p.ref || null;
    delete p.key;
    delete p.ref;
    if (arguments.length === 3) p.children = arguments[2];
    else if (arguments.length > 3) p.children = fixed(Array.prototype.slice.call(arguments, 2));
    return { isElement: true, type: type, props: p, key: key, ref: ref };
  }
  function isValidElement(x) { return !!x && x.isElement === true; }
  function cloneElement(el, props) { return Object.assign({}, el, { props: Object.assign({}, el.props, props) }); }
  function flatten(children, out) {
    if (Array.isArray(children)) children.forEach(function (c) { flatten(c, out); });
    else out.push(children == null || typeof children === "boolean" ? null : children);
    return out;
  }
  const Children = {
    map: function (children, fn) { return children == null ? children : fixed(flatten(children, []).map(fn)); },
    toArray: function (children) { return fixed(flatten(children, []).filter(function (c) { return c != null; })); },
    count: function (children) { return flatten(children, []).length; },
  };
  class Component { constructor(props) { this.props = props; this.state = null; } }
  Component.prototype.isReactComponent = {};

  function same(a, b) { return !!a && !!b && a.length === b.length && a.every(function (x, i) { return Object.is(x, b[i]); }); }
  function hook(kind, make) {
    const inst = run.current;
    if (!inst) throw new Error("a hook ran outside a component");
    const i = run.index++;
    if (!inst.mounted) inst.hooks.push(Object.assign({ kind: kind }, make()));
    else if (!inst.hooks[i] || inst.hooks[i].kind !== kind) throw new Error(inst.name + ": hook " + i + " is a " + kind + " this time: the hooks ran in another order");
    return inst.hooks[i];
  }
  function useState(initial) {
    const h = hook("state", function () { return { value: typeof initial === "function" ? initial() : initial }; });
    if (!h.set) {
      h.set = function (v) {
        const next = typeof v === "function" ? v(h.value) : v;
        if (!Object.is(next, h.value)) { h.value = next; run.dirty = true; }
      };
    }
    return [h.value, h.set];
  }
  function useRef(initial) { return hook("ref", function () { return { box: { current: initial } }; }).box; }
  function useMemo(fn, deps) {
    const h = hook("memo", function () { return { deps: null, value: undefined, ready: false }; });
    if (!h.ready || !same(h.deps, deps)) { h.value = fn(); h.deps = deps; h.ready = true; }
    return h.value;
  }
  function useCallback(fn, deps) { return useMemo(function () { return fn; }, deps); }
  function useEffect(fn, deps) {
    const h = hook("effect", function () { return { deps: null, ran: false, cleanup: null }; });
    if (!h.ran || !deps || !same(h.deps, deps)) run.effects.push({ hook: h, fn: fn, deps: deps });
  }

  const React = { createElement: createElement, Fragment: FRAGMENT, Component: Component, Children: Children,
    isValidElement: isValidElement, cloneElement: cloneElement, useState: useState, useRef: useRef, useMemo: useMemo,
    useCallback: useCallback, useEffect: useEffect, useLayoutEffect: useEffect };

  /** A renderer of one or more roots: settle(roots) renders until nothing changes and returns the host tree, nodes
      of { tag, props, children }. caught: errors error boundaries caught; warnings: what React would warn about. */
  function createRoot() {
    const instances = new Map(), doms = new Map(), caught = [], warnings = [];
    let seen = null;

    function unmount(inst) {
      inst.hooks.forEach(function (h) { if (h.kind === "effect" && h.cleanup) { const c = h.cleanup; h.cleanup = null; c(); } });
    }
    function node(el, id) {
      if (el == null || typeof el === "boolean") return null;
      if (typeof el === "string" || typeof el === "number") return String(el);
      if (Array.isArray(el)) return list(el, id);
      if (!isValidElement(el)) throw new Error("Objects are not valid as a React child: {" + Object.keys(el).join(", ") + "}");
      const type = el.type;
      if (type === FRAGMENT) return node(el.props.children, id + "/#");
      if (typeof type === "string") return host(el, id + "/" + type);
      if (typeof type === "function") return component(el, id + "/" + (type.displayName || type.name || "anonymous"));
      throw new Error("Element type is invalid: " + String(type));
    }
    function list(items, id) {
      const keys = new Set();
      return items.map(function (c, i) {
        const keyed = isValidElement(c) && c.key != null;
        if (isValidElement(c) && !items.fixed) {
          if (!keyed) warnings.push("a child in a list has no key, in " + id);
          else if (keys.has(c.key)) warnings.push("two children in a list have the key " + c.key + ", in " + id);
          if (keyed) keys.add(c.key);
        }
        return node(c, id + "[" + (keyed ? "k:" + c.key : i) + "]");
      });
    }
    function flat(x, out) {
      if (Array.isArray(x)) x.forEach(function (c) { flat(c, out); });
      else if (x != null) out.push(x);
      return out;
    }
    function host(el, id) {
      if (el.ref) {
        if (!doms.has(id)) doms.set(id, makeDom(el.type));
        if (typeof el.ref === "function") el.ref(doms.get(id)); else el.ref.current = doms.get(id);
      }
      return { tag: el.type, props: el.props, children: flat(node(el.props.children, id), []) };
    }
    function component(el, id) {
      const type = el.type;
      seen.add(id);
      let inst = instances.get(id);
      if (!inst || inst.type !== type) {
        if (inst) unmount(inst);
        inst = { type: type, name: type.displayName || type.name || "component", hooks: [], mounted: false };
        instances.set(id, inst);
      }
      if (type.prototype && type.prototype.isReactComponent) return boundary(inst, el, id);
      const outer = [run.current, run.index];
      run.current = inst;
      run.index = 0;
      let out, count;
      try {
        out = type(el.props);
        count = run.index;
      } finally {
        run.current = outer[0];
        run.index = outer[1];
      }
      if (inst.mounted && count !== inst.hooks.length) throw new Error(inst.name + " ran " + count + " hooks, " + inst.hooks.length + " before");
      inst.mounted = true;
      return node(out, id);
    }
    function boundary(inst, el, id) {
      if (!inst.object) { inst.object = new inst.type(el.props); inst.mounted = true; }
      const obj = inst.object, type = inst.type;
      obj.props = el.props;
      if (typeof type.getDerivedStateFromError !== "function" || (obj.state && obj.state.error)) return node(obj.render(), id + "!");
      const mark = run.effects.length;
      try {
        return node(obj.render(), id);
      } catch (error) {
        run.effects.length = mark;  // a render that failed commits nothing
        caught.push(error);
        obj.state = Object.assign({}, obj.state, type.getDerivedStateFromError(error));
        return node(obj.render(), id + "!");
      }
    }
    function effects() {
      const due = run.effects.splice(0);
      due.forEach(function (e) { if (e.hook.cleanup) { const c = e.hook.cleanup; e.hook.cleanup = null; c(); } });
      due.forEach(function (e) {
        const c = e.fn();
        if (c !== undefined && typeof c !== "function") warnings.push("an effect returned " + typeof c + " instead of a cleanup function");
        e.hook.cleanup = typeof c === "function" ? c : null;
        e.hook.deps = e.deps;
        e.hook.ran = true;
      });
    }
    async function settle(roots) {
      for (let pass = 0; pass < 60; pass++) {
        run.dirty = false;
        seen = new Set();
        const tree = flat(roots.map(function (r, i) { return node(r, "#" + i); }), []);
        instances.forEach(function (inst, id) { if (!seen.has(id)) { instances.delete(id); unmount(inst); } });
        effects();
        await new Promise(function (r) { setImmediate(r); });  // the API's answers, and what they set
        await new Promise(function (r) { setImmediate(r); });
        if (!run.dirty) return tree;
      }
      throw new Error("the page kept rendering: 60 passes and still changing");
    }
    // pending(): a component asked to render again since the last settle, as a browser would now
    return { settle: settle, caught: caught, warnings: warnings, pending: function () { return run.dirty; } };
  }

  return { React: React, createRoot: createRoot };
}

// ------------------------------------------------------------------ canned answers of the plugin's API

function settingsData() {
  return {
    router: {
      values: {
        routes: { simple: ["ollama/qwen3:8b", "freellmapi/gemini-2.5-flash"], complex: ["freellmapi/gemini-2.5-flash"] },
        default_route: "complex", channel_hints: { telegram: "simple" },
        classifier: { model: "ollama/qwen3:8b", max_tokens: 16, timeout_s: 8 },
        show_steps: true, save_traces: true, cloud_window_default: 128000, context_windows: { ollama: 32768, freellmapi: 0 },
      },
      problem: null, custom_upstreams: false,
      upstreams: [{ name: "ollama", local: true, base_url: "http://127.0.0.1:11434/v1" },
        { name: "freellmapi", local: false, base_url: "http://127.0.0.1:3001/v1", api_key_env: "FREELLMAPI_API_KEY" }],
      slots: ["ollama/qwen3:8b", "freellmapi/gemini-2.5-flash", "freellmapi/llama-3.3-70b"],
      platforms: [{ name: "telegram", label: "Telegram" }, { name: "whatsapp_cloud", label: "WhatsApp Cloud" }, "cli"],  // a plain name is an older server
    },
    memory: { provider: "holographic", values: { memory_to_cloud: "strip", prefetch_max_tokens: 800 } },
    polytropos: { values: { guard_hook: true, awake: false } },
    polymetis: { installed: true, skills: ["git", "docs"], platforms: ["telegram", "cli"], levels: ["none", "lean", "full"],
      values: { apply: ["tips"], min_score: 2, max_tips: 2, pin: ["git"], block: [], local_tools: ["terminal"], platform_levels: { telegram: "lean" }, log: true } },
  };
}

const ROWS = [
  { time: NOW - 30, turn: "t1", profile: "/home/x/.hermes", platform: "cli", session: "abc123456", tier: "simple", reason: "classifier", classifier_ms: 300,
    slot: "ollama/qwen3:8b", local: true, served_by: "qwen3:8b", usage: { in: 1200, out: 80 }, duration_ms: 2300, memory: "dropped" },
  { time: NOW - 90, turn: "t2", profile: "/home/x/.hermes", tier: "complex", reason: "hint:telegram", slot: "freellmapi/gemini-2.5-flash", local: false,
    skipped: [{ slot: "ollama/qwen3:8b", why: "window", need: 40000, window: 32768 }],
    failed: [{ slot: "freellmapi/x", why: "connection refused" }, { slot: "freellmapi/x", why: "connection refused" }],
    tokens_est: 40000, duration_ms: 12000, memory: "stripped", retried: true },
  { time: NOW - 2 * 86400, turn: "t3", tier: "simple", reason: "", error: "every model failed", duration_ms: 50 },  // from a router before 0.4.0
];

function fixtures(o) {
  o = o || {};
  const series = function (days) {
    const out = [];
    for (let i = days - 1; i >= 0; i--) {
      out.push({ day: new Date(Date.now() - i * 864e5).toISOString().slice(0, 10), local: i % 3, cloud: 2 + (i % 2), failed: i === 2 ? 1 : 0 });
    }
    return out;
  };
  const out = {
    "GET /status": function () {
      const s = {
        time: NOW - 5, versions: { polytropos: VERSION },
        router: { version: "0.4.0", installed: true, default: o.notDefault ? false : true, traces: true, memory_mode: "strip", last_trace: NOW - 60, trace_memory_mode: "strip" },
        freellmapi: { running: true, healthy: true, ready: 3, url: "http://127.0.0.1:3001", version: "1.2.0", key: true },
        ollama: [{ url: "http://127.0.0.1:11434", running: true, loaded: ["qwen3:8b"], version: "0.9.0" }],
        guard: { allowed: true, pressure: "normal" },
        memory: { provider: "holographic", facts: 12 },
        doctor: { time: NOW - 3600, counts: { ok: 1, warn: 1 }, results: [
          { status: "warn", label: "FreeLLMAPI", detail: "one provider is rate limited", fix: "hermes polytropos doctor (after a minute)" },
          { status: "ok", label: "Router", detail: "" }] },
      };
      if (o.apiVersion !== null) s.api_version = o.apiVersion || VERSION;
      return s;
    },
    "GET /summary": function (rest) {
      const days = Number(new URLSearchParams(rest.split("?")[1]).get("days")) || 7;
      return { requests: 1234, turns: 40, fallbacks: 3, failed: 1, classifier_ms: 420, local: 800, cloud: 434, retried: 2,
        tokens: { in: 1234567, out: 45678 }, memory: { stripped: 5, dropped: 1 },
        served_by: [{ name: "qwen3:8b", count: 800 }, { name: "gemini-2.5-flash", count: 434 }],
        skipped: { window: 12, guard: 2, something_new: 1 }, series: series(days) };
    },
    "GET /traces": function (rest) {
      const q = new URLSearchParams(rest.split("?")[1]);
      if (q.get("skip")) return { rows: [{ time: NOW - 5 * 86400, turn: "t0", profile: "/home/x/.hermes", tier: "simple", reason: "", slot: "ollama/qwen3:8b", local: true, duration_ms: 900 }], more: false };
      return { rows: ROWS.slice(0, Number(q.get("limit")) || 50), more: true };
    },
    "GET /models": { local: [
      { upstream: "ollama", name: "qwen3:8b", params: "8B", quantization: "Q4_K_M", family: "qwen3", size: 5.2e9, kv: 1.1e9, window: 32768, fits: true, loaded: true, tools: "pass", routes: ["simple"] },
      { upstream: "ollama", name: "gpt-oss:120b-cloud", cloud: true, size: null, fits: null, loaded: false, tools: null, routes: [] }],
      cloud: { available: true, models: [{ id: "gemini-2.5-flash", status: "ready", tools: "pass" }, { id: "llama-3.3-70b", status: "needsKey" }] } },
    "GET /quota": { available: true, add_key: "http://127.0.0.1:3001/keys",
      pools: [{ pool: "google::flash", platform: "google", remaining: 900, limit: 1000, reset_at: new Date(Date.now() + 3600e3).toISOString(), rate_per_min: 2, low_balance: false },
        { pool: "groq::llama", platform: "groq", remaining: 5, limit: 1000, remaining_pct: 0.5, low_balance: true }],
      providers: [{ platform: "google", name: "Google", status: "healthy", keys: 1 },
        { platform: "groq", status: "rate_limited", keys: 2, resume_at: new Date(Date.now() + 60e3).toISOString(), last_error: "429" }] },
    "GET /skills": { installed: true, apply: ["tips"], levels: { none: 2, lean: 5, full: 1 }, tips: { turns: 10, hits: 4 }, used: 6, offered: 40, records: 30,
      top_used: [{ name: "git", count: 5 }, { name: "docs", count: 2 }], unused: ["old-skill"], span_days: 20,
      recent: [{ time: NOW - 100, platform: "cli", level: "lean", level_reason: "short message", candidates: [["git", 12.5], ["docs", 3]], tip: ["git"], used_skills: ["git"] }] },
    "GET /memory": { provider: "holographic", holographic: "0.3", total: 3, embeddings: true, embedding_model: "nomic-embed-text", budget: 800, hidden: 1,
      builtin: [{ name: "MEMORY.md", entries: ["Likes short answers."], chars: 100, limit: 2200 }, { name: "USER.md", entries: [], chars: 0, limit: 1375 }],
      stores: ["default", "work"], store: "default", searched: 3, problem: null, reindexing: false,
      facts: [{ id: 1, text: "The user prefers short answers.", cat: "preference", trust_level: "low", ents: ["user"] }, { id: 2, text: "Project X uses Python.", ents: [] }],
      vault: { notes: 12, path: "~/notes", indexed: NOW - 7200, exists: true } },
    "GET /settings": settingsData,
    "PUT /settings/router": function (rest, body) {
      const view = settingsData();
      Object.assign(view.router.values, body);
      return { saved: Object.keys(body), view: view };
    },
    "GET /attention": { checked_at: NOW - 20, items: [
      { id: "router-default", part: "router", level: "warn", title: "The router is not this profile's default model", detail: "Hermes sends turns straight to one model.", fix: { command: "hermes polytropos setup" } },
      { id: "memory-embeddings", part: "memory", level: "info", title: "Holographic searches by words only", detail: null, fix: null },
      { id: "freellmapi-down", part: "freellmapi", level: "fail", title: "FreeLLMAPI is not running", detail: "Cloud models do not answer.", fix: { action: "freellmapi.start", label: "Start FreeLLMAPI" } },
      { id: "polymetis-log", part: "polymetis", level: "warn", title: "Polymetis does not log its choices", detail: "The Skills view stays empty.", fix: { action: "polymetis.log", label: "Turn on the log" } }] },
    "GET /actions": { actions: [
      { id: "freellmapi.start", label: "Start FreeLLMAPI", part: "freellmapi", confirm: null, available: true, why: null },
      { id: "polymetis.log", label: "Turn on the log", part: "polymetis", confirm: "This changes config.yaml.", available: false, why: "Polymetis is not installed in this profile." }] },
    "POST /actions/freellmapi.start": { job: "j1" },
    "GET /jobs/j1": { id: "j1", action: "freellmapi.start", state: "done", started: NOW, ended: NOW, lines: ["Starting FreeLLMAPI", "It answers on port 3001"], result: { ok: true }, error: null },
  };
  EXTRA.forEach(function (e) { if (e.fixtures) Object.assign(out, e.fixtures(o, NOW)); });
  return out;
}

// ------------------------------------------------------------------ the browser and Hermes around the bundle

function sdkComponents(React, broken) {
  const h = React.createElement;
  function as(name, tag, drop) {
    if (broken.indexOf(name) >= 0) return function () { throw new Error(name + " broke"); };
    return function (props) {
      const p = Object.assign({}, props, { "data-sdk": name });
      (drop || []).forEach(function (k) { delete p[k]; });
      return h(tag, p);
    };
  }
  return {
    Card: as("Card", "div"), CardHeader: as("CardHeader", "div"), CardTitle: as("CardTitle", "h3"), CardContent: as("CardContent", "div"),
    Input: as("Input", "input"), Label: as("Label", "label"), Separator: as("Separator", "hr"),
    TabsList: as("TabsList", "div"), TabsTrigger: as("TabsTrigger", "button", ["active", "value"]),
    Badge: as("Badge", "span", ["tone"]), Button: as("Button", "button", ["size", "outlined", "ghost", "destructive"]),
    Checkbox: as("Checkbox", "button", ["checked", "onCheckedChange"]),
    ConfirmDialog: function (p) {
      return p.open ? h("div", { role: "alertdialog", "aria-label": p.title }, h("p", null, p.description),
        h("button", { type: "button", onClick: p.onConfirm }, p.confirmLabel), h("button", { type: "button", onClick: p.onCancel }, p.cancelLabel)) : null;
    },
    Toast: function (p) { return p.toast ? h("div", { role: "status", "data-sdk": "Toast" }, p.toast.message) : null; },
  };
}

function sdkToast(React) {
  return function useToast() {
    const pair = React.useState(null);
    const show = React.useCallback(function (message, type) { pair[1]({ message: message, type: type }); }, []);
    return { toast: pair[0], showToast: show };
  };
}

/** Load the bundle as Hermes would. options: components (the SDK's, else none), sdkVersion, broken (SDK component
    names that throw), url, basePath, asideWidth, footer ({ width, siblings }: the sidebar footer's width and the widths
    of the switchers beside the slot), navigation (the browser has the Navigation API), fixtures (options
    of fixtures()) and routes (answers to replace: "pending" never answers, a number fails with that status). */
function load(options) {
  const opts = Object.assign({ components: true, sdkVersion: "1.1.0", broken: [], url: "/polytropos", basePath: "", asideWidth: 256 }, options);
  const env = { calls: [], listeners: {}, registered: { name: null, page: null, slots: {} }, reloads: 0, asideWidth: opts.asideWidth, basePath: opts.basePath };
  const mini = miniReact(function (tag) {
    const aside = { tagName: "ASIDE", getBoundingClientRect: function () { return { top: 0, left: 0, width: env.asideWidth, height: 800 }; } };
    const d = { tagName: String(tag).toUpperCase(), offsetHeight: 20, parentElement: aside,
      style: { setProperty: function () {} }, classList: { add: function () {}, remove: function () {} },
      closest: function (selector) { return selector === "aside" ? aside : null; },
      getBoundingClientRect: function () { return { top: 0, left: 0, width: 200, height: 20 }; }, focus: function () {} };
    if (opts.footer) {  // Hermes's sidebar footer: a row of the element and the switchers beside it, 12 px padding, 8 px gaps
      const foot = { clientWidth: opts.footer.width, computed: { paddingLeft: "12px", paddingRight: "12px" } };
      d.parentElement = { parentElement: foot, computed: { columnGap: "8px" }, children: [d].concat(opts.footer.siblings.map(function (w) {
        return { getBoundingClientRect: function () { return { width: w }; } };
      })) };
      d.querySelector = function (s) { return s === ".poly-header-name" ? { scrollWidth: 57, clientWidth: 40 } : null; };  // a name cut by 17 px
    }
    return d;
  });
  const React = mini.React;
  const routes = Object.assign(fixtures(opts.fixtures), opts.routes || {});
  const start = new URL(opts.url, "http://localhost");
  const location = { pathname: start.pathname, search: start.search, hash: "", reload: function () { env.reloads++; } };
  function setUrl(href) { const u = new URL(href, "http://localhost"); location.pathname = u.pathname; location.search = u.search; }
  // the Navigation API sees every push, popstate or not
  const navigation = opts.navigation ? { listeners: [], addEventListener: function (type, fn) { if (type === "currententrychange") navigation.listeners.push(fn); },
    removeEventListener: function (type, fn) { navigation.listeners = navigation.listeners.filter(function (f) { return f !== fn; }); } } : undefined;
  const history = { state: null, pushState: function (state, title, href) {
    history.state = state;
    setUrl(href);
    if (navigation) navigation.listeners.slice().forEach(function (f) { f({ type: "currententrychange" }); });
  } };
  const sdk = {
    React: React,
    components: opts.components ? sdkComponents(React, opts.broken) : undefined,
    hooks: opts.components ? { useToast: sdkToast(React) } : {},
    fetchJSON: function (url, init) {
      const method = (init && init.method) || "GET";
      const body = init && init.body != null ? JSON.parse(init.body) : null;
      env.calls.push({ method: method, url: url, body: body });
      if (url.indexOf(API + "/") !== 0) return Promise.reject(new Error("outside the plugin's API: " + url));
      const rest = url.slice(API.length), answer = routes[method + " " + rest.split("?")[0]];
      if (answer === "pending") return new Promise(function () {});
      if (answer == null || typeof answer === "number") {
        const status = answer == null ? 404 : answer, e = new Error(status === 404 ? "404: Not Found" : "The server failed (" + status + ")");
        e.status = status;
        return Promise.reject(e);
      }
      return Promise.resolve(JSON.parse(JSON.stringify(typeof answer === "function" ? answer(rest, body) : answer)));
    },
  };
  if (opts.sdkVersion) sdk.sdkVersion = opts.sdkVersion;
  const win = {
    console: console, URL: URL, URLSearchParams: URLSearchParams,
    setTimeout: function () { return 0; }, clearTimeout: function () {}, setInterval: function () { return 0; }, clearInterval: function () {},
    location: location, history: history, navigation: navigation, navigator: {}, isSecureContext: false,
    document: { hidden: false, documentElement: { lang: "en" }, addEventListener: function () {}, removeEventListener: function () {},
      createRange: function () { return { selectNodeContents: function () {} }; } },
    getSelection: function () { return { removeAllRanges: function () {}, addRange: function () {} }; },
    getComputedStyle: function (n) { return n.computed || {}; },
    CSS: { registerProperty: function () {} },
    ResizeObserver: class { constructor(cb) { this.cb = cb; } observe() { this.cb([]); } disconnect() {} },
    PopStateEvent: class { constructor(type, init) { this.type = type; this.state = init && init.state; } },
    addEventListener: function (type, fn) { (env.listeners[type] = env.listeners[type] || []).push(fn); },
    removeEventListener: function (type, fn) { env.listeners[type] = (env.listeners[type] || []).filter(function (f) { return f !== fn; }); },
    dispatchEvent: function (event) { (env.listeners[event.type] || []).slice().forEach(function (f) { f(event); }); return true; },
    __HERMES_BASE_PATH__: opts.basePath,
    __HERMES_PLUGIN_SDK__: sdk,
    __HERMES_PLUGINS__: {
      register: function (name, component) { env.registered.name = name; env.registered.page = component; },
      registerSlot: function (name, slot, component) { assert.strictEqual(name, "polytropos"); env.registered.slots[slot] = component; },
    },
  };
  win.window = win;
  const context = vm.createContext(win);
  vm.runInContext(BUNDLE, context, { filename: "dist/index.js" });
  env.rerun = function () { vm.runInContext(BUNDLE, context, { filename: "dist/index.js" }); };  // Hermes on a switch of profile
  env.h = React.createElement;
  env.root = mini.createRoot;
  env.location = location;
  env.history = history;
  env.window = win;
  env.href = function (view) { return opts.basePath + "/polytropos" + (view === "overview" ? "" : "?view=" + view); };
  env.go = function (href) { setUrl(href); win.dispatchEvent(new win.PopStateEvent("popstate", { state: null })); };  // Back or Forward
  env.asked = function (route) { return env.calls.filter(function (c) { return c.url === API + route; }).length; };
  return env;
}

// ------------------------------------------------------------------ reading the rendered tree

function textOf(n) { return n == null ? "" : typeof n === "string" ? n : Array.isArray(n) ? n.map(textOf).join("") : textOf(n.children); }
function findAll(n, test, out) {
  out = out || [];
  if (Array.isArray(n)) n.forEach(function (c) { findAll(c, test, out); });
  else if (n && typeof n === "object") { if (test(n)) out.push(n); findAll(n.children, test, out); }
  return out;
}
function findOne(n, test, what) {
  const found = findAll(n, test);
  if (!found.length) throw new Error("not found: " + what);
  return found[0];
}
function hasClass(name) { return function (n) { return (" " + (n.props.className || "") + " ").indexOf(" " + name + " ") >= 0; }; }
function button(text) { return function (n) { return n.tag === "button" && textOf(n).trim() === text; }; }
function click(n, extra) {
  const e = Object.assign({ button: 0, defaultPrevented: false, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false }, extra);
  e.preventDefault = function () { e.defaultPrevented = true; };
  n.props.onClick(e);
  return e;
}
function current(tree) { return findOne(tree, function (n) { return n.props["aria-current"] === "page"; }, "the current tab").props["data-view"]; }
function steps(tree) { return findOne(tree, function (n) { return n.props.role === "switch" && n.props["aria-label"] === "Show the router's steps"; }, "the steps switch"); }
function posts(env) { return env.calls.filter(function (c) { return c.method === "POST"; }).map(function (c) { return c.url; }); }

const CONTROLS = ["a", "button", "input", "select", "textarea"];

/** What every rendered state must hold: no part caught an error, nothing React would warn about, every control has a
    name, and no id is used twice (a label would name the wrong control). */
function clean(root, tree, where) {
  assert.deepStrictEqual(root.caught.map(String), [], where + ": an error boundary caught an error");
  assert.deepStrictEqual(root.warnings, [], where + ": React would warn");
  assert(textOf(tree).indexOf("hit an error") < 0, where + ": a part shows an error");
  const ids = new Set(), labelled = new Set(), wrapped = new Set();
  findAll(tree, function (n) { return n.props.id != null; }).forEach(function (n) {
    assert(!ids.has(n.props.id), where + ": two elements have the id " + n.props.id);
    ids.add(n.props.id);
  });
  findAll(tree, function (n) { return n.tag === "label"; }).forEach(function (label) {
    if (label.props.htmlFor) labelled.add(label.props.htmlFor);
    findAll(label.children, function (n) { return CONTROLS.indexOf(n.tag) >= 0; }).forEach(function (c) { wrapped.add(c); });
  });
  findAll(tree, function (n) { return CONTROLS.indexOf(n.tag) >= 0; }).forEach(function (n) {
    const named = n.props["aria-label"] || ((n.tag === "a" || n.tag === "button") && textOf(n).trim()) || labelled.has(n.props.id) || wrapped.has(n);
    assert(named, where + ": a " + n.tag + " without a name (" + Object.keys(n.props).join(", ") + ")");
  });
}

function ok(text) { console.log("ok - " + text); }

// ------------------------------------------------------------------ the checks

/** Every view through its tab and the URL, with every check of clean(). */
async function everyView(env, root, roots, label) {
  let tree = await root.settle(roots);
  const tabs = findAll(tree, function (n) { return n.props["data-view"]; }).map(function (n) { return n.props["data-view"]; });
  assert.deepStrictEqual(tabs.slice().sort(), VIEWS.slice().sort(), label + ": the nav lists every view");
  const pick = function (t) { return findOne(t, function (n) { return n.props.id === "poly-nav-pick"; }, "the phone's view list"); };
  assert.deepStrictEqual(findAll(pick(tree), function (n) { return n.tag === "option"; }).map(function (n) { return n.props.value; }), tabs,
    label + ": the phone's view list has the nav's views in its order");
  pick(tree).props.onChange({ target: { value: "settings" } });
  tree = await root.settle(roots);
  assert.strictEqual(current(tree), "settings", label + ": the phone's view list opens a view");
  for (const view of VIEWS) {
    env.go(env.href(view));
    tree = await root.settle(roots);
    clean(root, tree, label + " " + view);
    assert.strictEqual(current(tree), view, label + ": " + view + " is the current tab");
    assert(textOf(tree).indexOf(MARKS[view]) >= 0, label + " " + view + ": shows " + MARKS[view]);
  }
  ok(label + ": every view renders, through ?view=");
  return tree;
}

async function withComponents() {
  const label = "SDK components";
  const env = load({ components: true, url: "/polytropos?view=freellmapi" });
  assert.strictEqual(env.registered.name, "polytropos");
  assert.deepStrictEqual(Object.keys(env.registered.slots).sort(), SLOTS, "every slot is registered");
  const h = env.h, root = env.root();
  const roots = [h(env.registered.page), h(env.registered.slots["header-right"])];

  let tree = await root.settle(roots);
  clean(root, tree, label + " first load");
  assert.strictEqual(current(tree), "freellmapi", "the URL's ?view= opens that view");
  assert.strictEqual(env.asked("/attention"), 1, "the page and the header dot share one /attention");
  assert.strictEqual(env.asked("/status"), 1, "one /status for the page");
  assert(findAll(tree, function (n) { return n.props["data-sdk"] === "TabsTrigger"; }).length === VIEWS.length, "the nav uses the SDK's tabs");
  ok(label + ": registered, opened on ?view=freellmapi, polls shared");

  tree = await everyView(env, root, roots, label);

  // the attention list, worst first, and the header dot with the worst
  env.go(env.href("overview"));
  tree = await root.settle(roots);
  const items = findAll(tree, hasClass("poly-attention-item"));
  assert.deepStrictEqual(items.map(function (n) { return n.props.className.split(" ").pop(); }),
    ["poly-attention-fail", "poly-attention-warn", "poly-attention-warn", "poly-attention-info"], "attention items, worst first");
  assert(textOf(items[0]).indexOf("Problem: FreeLLMAPI is not running") === 0, "an item says its level in words");
  assert(textOf(tree).indexOf("Polymetis is not installed in this profile.") >= 0, "an unavailable action says why");
  assert(findOne(tree, button("Turn on the log"), "the unavailable action").props.disabled, "an unavailable action is disabled");
  const pill = findOne(tree, hasClass("poly-header-pill"), "the header pill");
  assert.strictEqual(pill.props["aria-label"], "Polytropos: FreeLLMAPI is not running, and 3 more items");
  assert(findAll(pill, hasClass("poly-dot-bad")).length === 1, "the header dot shows the worst level");
  assert(textOf(tree).indexOf("Restart hermes dashboard") < 0, "no restart banner when the versions match");
  ok(label + ": attention worst first, header dot, no restart banner");

  // a command to copy, without a clipboard: it is selected instead
  click(findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Copy the command hermes polytropos setup"; }, "Copy"));
  tree = await root.settle(roots);
  assert(findAll(tree, button("Selected")).length === 1, "Copy without a clipboard selects the command");

  // an action: POST, its job, done, a toast
  click(findOne(tree, button("Start FreeLLMAPI"), "the action button"));
  tree = await root.settle(roots);
  clean(root, tree, label + " after an action");
  const post = env.calls.filter(function (c) { return c.method === "POST"; })[0];
  assert.deepStrictEqual([post.url, post.body], [API + "/actions/freellmapi.start", { args: {} }], "the action posts its args");
  assert(env.asked("/jobs/j1") >= 1, "the action follows its job");
  const after = textOf(tree);
  assert(after.indexOf("Done") >= 0 && after.indexOf("Start FreeLLMAPI: done") >= 0, "the action says done, in place and as a toast");
  assert(after.indexOf("Log, 2 lines") >= 0, "the job's log is there to open");
  ok(label + ": copy command, server action with its job and toast");

  // in-app links: a plain click stays in the app, a ctrl-click is the browser's
  const link = findOne(tree, function (n) { return n.tag === "a" && textOf(n).indexOf("Open the routing log") === 0; }, "the log link");
  assert.strictEqual(link.props.href, "/polytropos?view=log");
  const ctrl = click(link, { ctrlKey: true });
  assert(!ctrl.defaultPrevented && env.location.search === "", "a ctrl-click is left to the browser");
  const plain = click(link);
  assert(plain.defaultPrevented && env.location.search === "?view=log", "a plain click navigates in the app");
  assert(typeof env.history.state.idx === "number" && typeof env.history.state.key === "string", "the entry is shaped like React Router's");
  tree = await root.settle(roots);
  assert.strictEqual(current(tree), "log", "the link opens the log");

  // a row of the log opens its route map; Show older asks by place
  click(findOne(tree, button("Show older requests"), "Show older"));
  tree = await root.settle(roots);
  assert(env.calls.some(function (c) { return c.url === API + "/traces?limit=50&kind=all&skip=3"; }), "Show older asks for the rows after those shown");
  const row = findOne(tree, function (n) { return n.tag === "tr" && n.props.tabIndex === 0; }, "a log row");
  const key = { key: "Enter", preventDefault: function () {} };
  row.props.onKeyDown(key);
  tree = await root.settle(roots);
  clean(root, tree, label + " open row");
  assert(findAll(tree, function (n) { return n.props["aria-label"] === "Route of this turn"; }).length === 1, "Enter opens the route map");
  assert(textOf(tree).indexOf("? marks a line from a router before 0.4.0") >= 0, "the ? badge is explained");
  ok(label + ": in-app links, React Router entries, log rows and paging");

  // a request opened from the Overview opens in the log
  env.go(env.href("overview"));
  tree = await root.settle(roots);
  click(findAll(tree, hasClass("poly-mini-row"))[1]);
  tree = await root.settle(roots);
  assert.strictEqual(current(tree), "log");
  const open = findAll(tree, function (n) { return n.tag === "tr" && n.props["aria-expanded"] === true; });
  assert(open.length === 1 && textOf(open[0]).indexOf("gemini-2.5-flash") >= 0, "the request opened from the Overview is open in the log");
  ok(label + ": a request from the Overview opens in the log");

  // settings: an edit stays as a draft across views, and a save sends only what changed
  env.go(env.href("settings"));
  tree = await root.settle(roots);
  findOne(tree, function (n) { return n.tag === "select" && n.props["aria-label"] === "Route for Telegram"; }, "a channel hint, named by Hermes's label");
  assert.deepStrictEqual(findAll(findOne(tree, function (n) { return n.props.id === "poly-hints"; }, "the platform to add"), function (n) { return n.tag === "option"; }).map(textOf),
    ["Add a platform…", "WhatsApp Cloud (whatsapp_cloud)", "cli"], "the platforms to add: Hermes's label and its name, or the name alone");
  assert.strictEqual(steps(tree).props["aria-checked"], true);
  click(steps(tree));
  tree = await root.settle(roots);
  assert.strictEqual(steps(tree).props["aria-checked"], false);
  assert(textOf(tree).indexOf("Not saved · ") >= 0, "an edit is marked not saved");
  env.go(env.href("overview"));
  tree = await root.settle(roots);
  clean(root, tree, label + " draft on the Overview");
  assert(textOf(tree).indexOf("Unsaved changes in Router stay as a draft") >= 0, "other views remind of the draft");
  assert(textOf(findOne(tree, function (n) { return n.props["data-view"] === "settings"; }, "the settings tab")).indexOf("(unsaved changes)") >= 0, "the tab is marked");
  assert(textOf(tree).indexOf("Settings, unsaved changes") >= 0, "and so is the phone's view list");
  const leave = { preventDefault: function () { leave.stopped = true; } };
  env.listeners.beforeunload.forEach(function (f) { f(leave); });
  assert(leave.stopped, "leaving the page with a draft asks first");
  env.go(env.href("settings"));
  tree = await root.settle(roots);
  assert.strictEqual(steps(tree).props["aria-checked"], false, "the draft is back");
  const saves = findAll(tree, function (n) { return n.tag === "button" && textOf(n) === "Save" && !n.props.disabled; });
  assert.strictEqual(saves.length, 1, "only the edited card can save");
  click(saves[0]);
  tree = await root.settle(roots);
  clean(root, tree, label + " saved");
  const put = env.calls.filter(function (c) { return c.method === "PUT"; });
  assert.deepStrictEqual(put.map(function (c) { return [c.url, c.body]; }), [[API + "/settings/router", { show_steps: false }]], "a save sends only what changed");
  assert(textOf(tree).indexOf("✓ Saved") >= 0 && textOf(tree).indexOf("Not saved") < 0, "the card says saved");
  const left = { preventDefault: function () { left.stopped = true; } };
  env.listeners.beforeunload.forEach(function (f) { f(left); });
  assert(!left.stopped, "without a draft the page leaves freely");
  ok(label + ": settings drafts across views, the leave guard, a save of the changed keys only");

  // the cards on Hermes's own pages, and the header in a collapsed sidebar
  const pages = env.root();
  const slots = [h(env.registered.slots["analytics:top"]), h(env.registered.slots["skills:top"]), h(env.registered.slots["header-right"])];
  tree = await pages.settle(slots);
  clean(pages, tree, label + " slots");
  assert(textOf(tree).indexOf("in the last 30 days") >= 0, "the analytics card opens on 30 days, as Hermes's page does");
  assert(textOf(tree).indexOf("Polymetis skill choices") >= 0, "the skills card renders");
  click(findOne(tree, button("7 days"), "the 7 days switch"));
  tree = await pages.settle(slots);
  assert(textOf(tree).indexOf("in the last 7 days") >= 0, "the period switch works");
  env.asideWidth = 56;
  const narrow = env.root();
  tree = await narrow.settle([h(env.registered.slots["header-right"])]);
  clean(narrow, tree, label + " collapsed sidebar");
  const dot = findOne(tree, hasClass("poly-header-pill"), "the header pill");
  assert(hasClass("poly-header-compact")(dot) && textOf(dot) === "", "a collapsed sidebar shows only the dot, named by its label");
  for (const [width, compact] of [[216, true], [600, false]]) {  // the name needs 217 px; the switchers and gaps take 170
    const foot = load({ footer: { width: width, siblings: [70, 60] } }), r = foot.root();
    const pill = findOne(await r.settle([foot.h(foot.registered.slots["header-right"])]), hasClass("poly-header-pill"), "the header pill");
    assert.strictEqual(hasClass("poly-header-compact")(pill), compact, "a sidebar footer " + width + " px wide: " + (compact ? "only the dot, where the name would be cut" : "the name"));
  }
  ok(label + ": slots, the period switch, the header in a collapsed sidebar");
}

async function withoutComponents() {
  const label = "no SDK components";
  // an older Hermes: no components, no sdkVersion, a base path; an older server: no /attention, an older api_version
  const env = load({ components: false, sdkVersion: null, basePath: "/hermes", url: "/hermes/polytropos?view=memory",
    fixtures: { apiVersion: "0.3.9", notDefault: true }, routes: { "GET /attention": 404, "GET /actions": 404 } });
  assert.deepStrictEqual(Object.keys(env.registered.slots).sort(), SLOTS, label + ": every slot is registered");
  const h = env.h, root = env.root();
  const roots = [h(env.registered.page), h(env.registered.slots["header-right"])];
  let tree = await root.settle(roots);
  clean(root, tree, label + " first load");
  assert.strictEqual(current(tree), "memory", "?view= under a base path");
  assert(findAll(tree, function (n) { return n.props["data-sdk"]; }).length === 0, "nothing from the SDK's components");
  tree = await everyView(env, root, roots, label);

  env.go(env.href("overview"));
  tree = await root.settle(roots);
  const text = textOf(tree);
  assert.strictEqual(env.asked("/attention"), 1, "a server without /attention is asked once");
  assert(text.indexOf("hermes polytropos setup") >= 0, "without /attention the Overview shows the router notes");
  assert(text.indexOf("Restart hermes dashboard to finish the update") >= 0 && text.indexOf("still runs Polytropos 0.3.9") >= 0, "the restart banner");
  const pill = findOne(tree, hasClass("poly-header-pill"), "the header pill");
  assert.strictEqual(pill.props["aria-label"], "Polytropos: FreeLLMAPI healthy, local models may run", "without /attention the dot follows /status");
  assert.strictEqual(pill.props.href, "/hermes/polytropos", "links keep the base path");
  const link = findOne(tree, function (n) { return n.tag === "a" && textOf(n).indexOf("Open the routing log") === 0; }, "the log link");
  assert.strictEqual(link.props.href, "/hermes/polytropos?view=log");
  click(findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Copy the command hermes polytropos setup"; }, "Copy"));
  click(findOne(tree, function (n) { return n.tag === "button" && n.props["aria-label"] === "Copy the command hermes polytropos doctor"; }, "the doctor's Copy"));
  tree = await root.settle(roots);
  clean(root, tree, label + " copied");
  ok(label + ": fallbacks for /attention and /actions, the restart banner, a base path");

  const pages = env.root();
  tree = await pages.settle([h(env.registered.slots["analytics:top"]), h(env.registered.slots["skills:top"])]);
  clean(pages, tree, label + " slots");
  assert(textOf(tree).indexOf("Polytropos routing") >= 0 && textOf(tree).indexOf("Polymetis skill choices") >= 0, "both cards render");
  ok(label + ": slots");
}

async function unknownSdk() {
  const env = load({ sdkVersion: "2.0.0" });
  assert.deepStrictEqual(Object.keys(env.registered.slots), [], "no slots on an SDK it does not know");
  const root = env.root();
  const tree = await root.settle([env.h(env.registered.page)]);
  assert(textOf(tree).indexOf("This Polytropos does not know this Hermes") >= 0 && textOf(tree).indexOf("2.0.0") >= 0, "the tab says so");
  assert.strictEqual(env.calls.length, 0, "and asks the API nothing");
  ok("an SDK of another major version: a plain notice, no slots");
}

async function brokenComponents() {
  const env = load({ broken: ["TabsList", "Card"] });
  const h = env.h, root = env.root();
  let tree = await root.settle([h(env.registered.page)]);
  const text = textOf(tree);
  assert(text.indexOf("Polytropos hit an error") >= 0 && text.indexOf("TabsList broke") >= 0, "the page boundary shows what broke");
  click(findOne(tree, button("Reload"), "Reload"));
  assert.strictEqual(env.reloads, 1, "Reload reloads");
  const pages = env.root();
  tree = await pages.settle([h(env.registered.slots["analytics:top"]), h(env.registered.slots["skills:top"]), h(env.registered.slots["header-right"])]);
  assert.strictEqual(pages.caught.length, 2, "both cards broke");
  assert.strictEqual(tree.length, 1, "a broken card renders nothing on Hermes's page");
  assert(hasClass("poly-header-slot")(tree[0]), "the header dot, without a card, still renders");
  ok("a broken SDK component: the page shows the error and Reload, a slot shows nothing");
}

/** A fix runs only through the server's own entry of its action, which says what to confirm and whether it may run:
    while GET /actions loads, after it fails, and for an action it does not list, the button stays off and says why. */
async function actionsNeedTheServersEntry() {
  const cases = [["pending", "Checking whether it can run…"], [500, "Could not check whether it can run: The server failed (500)"],
    [404, "This server does not run actions yet."], [{ actions: [] }, "This server does not offer this action."]];
  for (const c of cases) {
    const label = "/actions " + JSON.stringify(c[0]);
    const env = load({ routes: { "GET /actions": c[0] } });
    const root = env.root(), roots = [env.h(env.registered.page)];
    let tree = await root.settle(roots);
    clean(root, tree, label);
    ["Start FreeLLMAPI", "Turn on the log"].forEach(function (text) {
      const fix = findOne(tree, button(text), text);
      assert(fix.props.disabled, label + ": " + text + " stays off");
      click(fix);  // even a click that reaches it
    });
    tree = await root.settle(roots);
    assert(textOf(tree).indexOf(c[1]) >= 0, label + ": says " + c[1]);
    assert.deepStrictEqual(posts(env), [], label + ": nothing runs");
  }
  // with its entry, an action that asks first runs only after the confirmation
  const entries = fixtures()["GET /actions"];
  entries.actions[1] = Object.assign({}, entries.actions[1], { available: true, why: null });
  const env = load({ routes: { "GET /actions": entries, "POST /actions/polymetis.log": { result: { ok: true } } } });
  const root = env.root(), roots = [env.h(env.registered.page)];
  let tree = await root.settle(roots);
  click(findOne(tree, button("Turn on the log"), "the fix"));
  tree = await root.settle(roots);
  const dialog = findOne(tree, function (n) { return n.props.role === "alertdialog"; }, "the confirmation");
  assert.strictEqual(textOf(dialog).indexOf("This changes config.yaml."), 0, "the dialog says the server's confirmation");
  assert.deepStrictEqual(posts(env), [], "nothing runs before the confirmation");
  click(findOne(dialog, button("Turn on the log"), "Confirm"));
  tree = await root.settle(roots);
  clean(root, tree, "confirmed action");
  assert.deepStrictEqual(posts(env), [API + "/actions/polymetis.log"], "the confirmation runs it");
  ok("an attention fix runs only through the server's entry, and after its confirmation");
}

async function headerWhenAttentionFails() {
  const env = load({ url: "/sessions", routes: { "GET /attention": 500 } });
  const root = env.root();
  const tree = await root.settle([env.h(env.registered.slots["header-right"])]);
  clean(root, tree, "header, /attention failing");
  const pill = findOne(tree, hasClass("poly-header-pill"), "the header pill");
  assert.strictEqual(pill.props["aria-label"], "Polytropos: could not check what needs attention");
  assert(findAll(pill, hasClass("poly-dot-warn")).length === 1 && pill.props.href === "/polytropos", "a warning that opens the Overview");
  ok("the header dot warns when /attention fails");
}

/** Nothing passed over today: the routes say whether a request could go local, and the fix is where it really is. */
async function nothingPassedOver() {
  const quiet = function (local) { return function (rest) { const s = fixtures()["GET /summary"](rest); s.skipped = {}; s.local = local; return s; }; };
  const settings = function (change) { return function () { const d = settingsData(); change(d.router); return d; }; };
  function cloudOnly(r) { r.values.routes = { simple: ["freellmapi/gemini-2.5-flash"], complex: ["freellmapi/gemini-2.5-flash"] }; }
  const cases = [
    ["a route with a local model", quiet(0), settingsData, "No local model was passed over today.", null],
    ["no local upstream", quiet(0), settings(function (r) { cloudOnly(r); r.upstreams = r.upstreams.filter(function (u) { return !u.local; }); r.slots = r.slots.slice(1); }),
      "The router has no local upstream, so every request goes to the cloud.", "Copy the command hermes config edit"],
    ["a local model in no route", quiet(0), settings(cloudOnly), "No route has a local model, so every request goes to the cloud.", "Add one under Settings, Routes"],
    ["no local model to add", quiet(0), settings(function (r) { cloudOnly(r); r.slots = r.slots.slice(1); }),
      "No route has a local model, and Polytropos finds none to add.", "See the local models"],
    ["requests went local", quiet(5), 500, "No local model was passed over today.", null],
  ];
  for (const c of cases) {
    const env = load({ routes: { "GET /summary": c[1], "GET /settings": c[2] } });
    const root = env.root();
    const tree = await root.settle([env.h(env.registered.page)]);
    clean(root, tree, c[0]);
    assert(textOf(tree).indexOf(c[3]) >= 0, c[0] + ": says " + c[3]);
    if (c[4]) findOne(tree, function (n) { return n.props["aria-label"] === c[4] || textOf(n) === c[4]; }, c[0] + ": " + c[4]);
    if (c[2] === 500) assert.strictEqual(env.asked("/settings"), 0, c[0] + ": no need to read the routes");
  }
  ok("nothing passed over: what the routes allow, and the real way to change it");
}

/** Hermes's router pushes its own entries (its sidebar link to the tab) without popstate and does not render the tab
    again: the page follows through the Navigation API, and without it on its next render or a click on its tabs. */
async function followsHermesRouter() {
  for (const api of [true, false]) {
    const label = api ? "with the Navigation API" : "without the Navigation API";
    const env = load({ url: "/polytropos?view=log", navigation: api });
    const root = env.root(), roots = [env.h(env.registered.page)];
    let tree = await root.settle(roots);
    assert.strictEqual(current(tree), "log");
    env.history.pushState({ usr: null, key: "x", idx: 5 }, "", "/polytropos");
    assert.strictEqual(root.pending(), api, label + ": the push asks the page to render again");
    if (!api) {
      click(findOne(tree, function (n) { return n.props["data-view"] === "overview"; }, "the Overview tab"));  // on the page as it still shows
      assert(root.pending(), label + ": a click on the tab of the address shown renders the page again");
    }
    tree = await root.settle(roots);
    assert.strictEqual(current(tree), "overview", label + ": the page shows the address's view");
  }
  ok("the view follows Hermes's own router");
}

/** Hermes runs the bundle again on every switch of profile: a draft waits for its profile, another profile does not
    see it, and the leave guard is added once. */
async function draftsSurviveAProfileSwitch() {
  const env = load({ url: "/polytropos?view=settings" });
  let root = env.root();
  let tree = await root.settle([env.h(env.registered.page)]);
  click(steps(tree));
  tree = await root.settle([env.h(env.registered.page)]);
  assert.strictEqual(steps(tree).props["aria-checked"], false);
  for (const [url, edited] of [["/polytropos?view=settings&profile=beta", false], ["/polytropos?view=settings", true]]) {
    await root.settle([]);  // Hermes unmounts the page of the profile it leaves
    env.go(url);
    env.rerun();
    root = env.root();
    tree = await root.settle([env.h(env.registered.page)]);
    clean(root, tree, url);
    assert.strictEqual(steps(tree).props["aria-checked"], !edited, url + (edited ? ": the draft is back" : ": another profile has no draft"));
    assert.strictEqual(textOf(tree).indexOf("Not saved") >= 0, edited, url + ": the card says whether it is saved");
  }
  assert.strictEqual(env.listeners.beforeunload.length, 1, "one leave guard, however often the bundle runs");
  ok("settings drafts across a switch of profile");
}

/** The FreeLLMAPI tile says the server's health state, as the attention list does: info stays ok. Without a state (its
    check failed) it says whether FreeLLMAPI answers. */
async function freellmapiTile() {
  const cases = [
    [{ state: "no_key", level: "fail", title: "Connect FreeLLMAPI to this profile" }, "bad", "Connect FreeLLMAPI to this profile"],
    [{ state: "providers_limited", level: "warn", title: "Every FreeLLMAPI provider is rate limited" }, "warn", "Every FreeLLMAPI provider is rate limited"],
    [{ state: "client_profile_key", level: "info", title: "Quota needs FreeLLMAPI's unified key" }, "ok", "Quota needs FreeLLMAPI's unified key"],
    [{ state: "healthy", level: "ok", title: "FreeLLMAPI is healthy" }, "ok", "Healthy · 3 providers ready"],
    [null, "ok", "Healthy · 3 providers ready"],
  ];
  for (const c of cases) {
    const label = "health " + (c[0] ? c[0].state : "null");
    const status = function () { const s = fixtures()["GET /status"](); s.freellmapi.health = c[0]; return s; };
    const env = load({ routes: { "GET /status": status } });
    const root = env.root();
    const tree = await root.settle([env.h(env.registered.page)]);
    clean(root, tree, label);
    const tile = findOne(tree, function (n) { return hasClass("poly-tile")(n) && textOf(n).indexOf("FreeLLMAPI") === 0; }, "the FreeLLMAPI tile");
    assert(hasClass("poly-tile-" + c[1])(tile), label + ": the tile is " + c[1]);
    assert(textOf(tile).indexOf(c[2]) >= 0, label + ": the tile says " + c[2]);
  }
  ok("the FreeLLMAPI tile follows the server's health state");
}

/** A doctor run takes the server's verdict: a failure shows its reason and the run's output, and a run that saved is
    a success even when the server's clock is behind the browser's. */
async function doctorRun() {
  const failed = "The doctor stopped before it saved results (exit code 1)";
  const cases = [
    [{ exit_code: 1, error: failed, lines: ["$ hermes polytropos doctor --yes", "Traceback (most recent call last):", failed] }, "The doctor stopped early"],
    [{ exit_code: 0, error: null, lines: ["$ hermes polytropos doctor --yes"] }, "Doctor finished"],
  ];
  for (const c of cases) {
    const last = fixtures()["GET /status"]().doctor;  // saved an hour ago by the server's clock
    const env = load({ routes: { "POST /doctor": { running: true, job: "d1" }, "GET /doctor": Object.assign({ running: false, job: "d1", last: last }, c[0]) } });
    const root = env.root(), roots = [env.h(env.registered.page)];
    let tree = await root.settle(roots);
    click(findOne(tree, button("Run the doctor"), "Run the doctor"));
    tree = await root.settle(roots);
    clean(root, tree, c[1]);
    const text = textOf(tree);
    assert(text.indexOf(c[1]) >= 0, c[1] + ": the toast says so");
    assert(text.indexOf("1 warning") >= 0 && text.indexOf("1 OK") >= 0, "the card counts as the Doctor view does");
    findOne(tree, function (n) { return n.tag === "a" && textOf(n).indexOf("Open the Doctor view") === 0; }, "the way to the Doctor view");
    const output = findAll(tree, function (n) { return n.tag === "details" && textOf(n).indexOf("Show the output") === 0; });
    if (c[0].error) {
      findOne(tree, function (n) { return n.props.role === "alert" && textOf(n) === failed; }, "the server's reason");
      assert(output.length === 1 && textOf(output[0]).indexOf("Traceback (most recent call last):") >= 0, "the run's output is there to open");
    } else {
      assert(findAll(tree, function (n) { return n.props.role === "alert"; }).length === 0 && output.length === 0, "a run that saved shows no problem");
    }
  }
  ok("a doctor run: the server's verdict, and the output of a failed run");
}

/** Numbers and dates follow the dashboard's language, which Hermes keeps on <html lang>. */
async function dashboardLanguage() {
  const env = load();
  env.window.document.documentElement.lang = "de";
  const root = env.root();
  const tree = await root.settle([env.h(env.registered.page)]);
  clean(root, tree, "German");
  const text = textOf(tree);
  assert(text.indexOf("1.234") >= 0 && text.indexOf("1,234") < 0, "numbers group the German way");
  assert.strictEqual(findOne(tree, hasClass("poly-count-2"), "a count over a thousand").props.style["--poly-sep"], "\".\"", "so do the counters");
  assert(text.indexOf("Montag") >= 0, "the week names its days in German");
  ok("numbers and dates in the dashboard's language");
}

/** A request opened from the Overview opens in the log once, not again on every later visit. */
async function requestOpensOnce() {
  const env = load();
  const root = env.root(), roots = [env.h(env.registered.page)];
  const open = function (tree) { return findAll(tree, function (n) { return n.tag === "tr" && n.props["aria-expanded"] === true; }).length; };
  let tree = await root.settle(roots);
  click(findAll(tree, hasClass("poly-mini-row"))[1]);
  tree = await root.settle(roots);
  assert.strictEqual(open(tree), 1, "the request is open in the log");
  env.go(env.href("overview"));
  await root.settle(roots);
  env.go(env.href("log"));
  tree = await root.settle(roots);
  assert.strictEqual(current(tree), "log");
  assert.strictEqual(open(tree), 0, "a later visit to the log opens nothing");
  ok("a request from the Overview opens in the log once");
}

(async function main() {
  await withComponents();
  await withoutComponents();
  await unknownSdk();
  await brokenComponents();
  await actionsNeedTheServersEntry();
  await headerWhenAttentionFails();
  await nothingPassedOver();
  await followsHermesRouter();
  await draftsSurviveAProfileSwitch();
  await freellmapiTile();
  await doctorRun();
  await dashboardLanguage();
  await requestOpensOnce();
  const H = { assert: assert, load: load, fixtures: fixtures, textOf: textOf, findAll: findAll, findOne: findOne,
    hasClass: hasClass, button: button, click: click, current: current, steps: steps, posts: posts, clean: clean, ok: ok,
    everyView: everyView, NOW: NOW, VERSION: VERSION, API: API };
  for (const e of EXTRA) if (e.checks) await e.checks(H);
  console.log("all dashboard smoke checks passed");
})().catch(function (error) {
  console.error("FAIL: " + (error && error.stack || error));
  process.exit(1);
});
