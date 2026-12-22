// A stand-in for React in the Desktop smoke test: elements are plain objects and hooks keep nothing between renders.
// Effects are collected, so the test can run them the way React would after a render.

export const effects = [];
export const Fragment = "fragment";

export function createElement(type, props, ...children) {
  const kids = children.length === 0 ? {} : { children: children.length === 1 ? children[0] : children };
  return { type, props: Object.assign({}, props, kids) };
}

export class Component {
  constructor(props) { this.props = props; this.state = {}; }
}

export const useState = (init) => [typeof init === "function" ? init() : init, () => {}];
export const useEffect = (fn) => { effects.push(fn); };
export const useLayoutEffect = useEffect;
export const useRef = (init) => ({ current: init });
export const useMemo = (fn) => fn();
export const useCallback = (fn) => fn;

export default { createElement, Component, Fragment, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback };
