// A small React for the smoke test of the Desktop's live parts (dk_smoke.mjs). Unlike react.mjs, hooks keep their
// state per component and place in the tree, effects run after a render and clean up when their inputs change or the
// component leaves the tree, and a rendered tree can be read as text and clicked.

export const Fragment = "fragment";

export function createElement(type, props, ...children) {
  const kids = children.length === 0 ? {} : { children: children.length === 1 ? children[0] : children };
  return { type, props: Object.assign({}, props, kids) };
}

export class Component {
  constructor(props) { this.props = props; this.state = {}; }
}

const cells = new Map();  // component key -> its hooks' cells, in call order
let frame = null;         // { key, i } of the component that renders now
let seen = null;          // component keys rendered in this pass
let pending = [];         // effects to run once this pass is done
let dirty = false;        // a state changed since the last pass started

/** An atom of the SDK stand-in changed: the next pass shows it. */
export function touch() { dirty = true; }

function cell(make) {
  if (!frame) throw new Error("a hook outside a component");
  if (!cells.has(frame.key)) cells.set(frame.key, []);
  const list = cells.get(frame.key), i = frame.i++;
  if (!(i in list)) list[i] = make();
  return list[i];
}

const same = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, i) => Object.is(x, b[i]));

export function useState(init) {
  const c = cell(() => ({ value: typeof init === "function" ? init() : init }));
  if (!c.set) {
    c.set = (next) => {
      const value = typeof next === "function" ? next(c.value) : next;
      if (!Object.is(value, c.value)) { c.value = value; dirty = true; }
    };
  }
  return [c.value, c.set];
}

export function useEffect(fn, deps) {
  const c = cell(() => ({ deps: null, ran: false, cleanup: null }));
  if (c.ran && same(c.deps, deps)) return;
  c.ran = true;
  c.deps = deps;
  pending.push(() => {
    if (typeof c.cleanup === "function") c.cleanup();
    c.cleanup = fn();
  });
}
export const useLayoutEffect = useEffect;
export const useRef = (init) => cell(() => ({ current: init }));
export function useMemo(fn, deps) {
  const c = cell(() => ({ deps: null, value: undefined, ran: false }));
  if (!c.ran || !same(c.deps, deps)) { c.ran = true; c.deps = deps; c.value = fn(); }
  return c.value;
}
export const useCallback = (fn, deps) => useMemo(() => fn, deps);

function drop(key) {
  (cells.get(key) || []).forEach((c) => { if (c && typeof c.cleanup === "function") c.cleanup(); });
  cells.delete(key);
}

function walk(node, path, out) {
  if (node == null || typeof node === "boolean") return;
  if (typeof node !== "object") { out.text.push(String(node)); return; }
  if (Array.isArray(node)) {
    node.forEach((n, i) => walk(n, path + "." + (n && n.props && n.props.key != null ? "k" + n.props.key : i), out));
    return;
  }
  const { type, props } = node;
  if (!type) throw new Error("an element without a type: does dk_sdk.mjs lack an export that plugin.js uses?");
  if (type === Fragment) { walk(props.children, path, out); return; }
  if (typeof type === "string") {
    const sub = { text: [], hosts: [] };
    walk(props.children, path + "/" + type, sub);
    const text = sub.text.join(" ");
    out.hosts.push({ type, props, text }, ...sub.hosts);
    out.text.push(text);
    return;
  }
  const key = path + ">" + (type.name || "anon");
  seen.add(key);
  if (type.prototype && type.prototype.render) {  // a class component: an error boundary shows its fallback
    const inst = new type(props), sub = { text: [], hosts: [] };
    try {
      walk(inst.render(), key, sub);
    } catch (error) {
      if (!type.getDerivedStateFromError) throw error;
      inst.state = Object.assign({}, inst.state, type.getDerivedStateFromError(error));
      sub.text.length = 0;
      sub.hosts.length = 0;
      walk(inst.render(), key, sub);
    }
    out.text.push(...sub.text);
    out.hosts.push(...sub.hosts);
    return;
  }
  const saved = frame;
  frame = { key, i: 0 };
  let result;
  try { result = type(props); } finally { frame = saved; }
  walk(result, key, out);
}

const settle = (ms) => new Promise((done) => setTimeout(done, ms));
let roots = 0;

/** Mount an element: render() renders once, flush() renders until nothing changes, text() and click() read and use
    the last render, unmount() cleans every effect up. */
export function mount(element) {
  const id = "#" + ++roots;
  const mine = (key) => [">", ".", "/"].some((s) => key.startsWith(id + s));
  const root = { out: { text: [], hosts: [] } };
  root.render = () => {
    seen = new Set();
    pending = [];
    const out = { text: [], hosts: [] };
    walk(element, id, out);
    for (const key of [...cells.keys()]) if (mine(key) && !seen.has(key)) drop(key);
    const run = pending;
    pending = [];
    run.forEach((effect) => effect());
    root.out = out;
    return root;
  };
  root.flush = async (ms = 25) => {
    for (let n = 0; n < 25; n++) {
      dirty = false;
      root.render();
      await settle(ms);
      if (!dirty) return root;
    }
    throw new Error("the tree still changes after 25 renders");
  };
  root.text = () => root.out.text.join(" ").replace(/\s+/g, " ").trim();
  root.hosts = () => root.out.hosts;
  /** The host element of a type whose aria-label, title or text holds `label`. */
  root.find = (label, type = null) => {
    const found = root.out.hosts.find((e) => (!type || e.type === type) && [e.props["aria-label"], e.props.title, e.text]
      .some((s) => typeof s === "string" && s.includes(label)));
    if (!found) throw new Error(`no ${type || "element"} with ${JSON.stringify(label)} in: ${root.text()}`);
    return found;
  };
  root.click = async (label, type = "button") => {
    const el = root.find(label, type);
    if (el.props.disabled) throw new Error(`${JSON.stringify(label)} is disabled`);
    await el.props.onClick({ preventDefault() {}, currentTarget: { parentNode: null } });
    return root.flush();
  };
  root.unmount = () => {
    for (const key of [...cells.keys()]) if (mine(key)) drop(key);
  };
  return root;
}

export default { createElement, Component, Fragment, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback };
