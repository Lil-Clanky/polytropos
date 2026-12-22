// A stand-in for @hermes/plugin-sdk in the Desktop smoke test: only the exports plugin.js uses. A component renders
// the props that carry its text, so the test can read what the user would see. `calls` records what the host did.

import { createElement as h } from "./react.mjs";

export const calls = { navigate: [], notify: [] };

/** Like a nanostores atom: listen() hears each change of value and returns its unbind. */
export function atom(value) {
  const listeners = new Set();
  return {
    get: () => value,
    set: (next) => {
      if (next === value) return;
      value = next;
      [...listeners].forEach((listener) => listener(value));
    },
    listen: (listener) => { listeners.add(listener); return () => listeners.delete(listener); },
  };
}
export const useValue = (store) => store.get();

export const host = {
  state: { profile: atom("default"), connectionId: atom(null) },
  navigate: (path) => { calls.navigate.push(path); },
  notify: (note) => { calls.notify.push(note); return "note"; },
};

const showing = (...keys) => (props) => h("div", null, ...keys.map((key) => props[key]));
export const Button = showing("children");
export const DropdownMenuItem = showing("children");
export const DropdownMenuSeparator = () => null;
export const ErrorState = showing("title", "description", "children");
export const ListRow = showing("title", "description", "hint", "action", "below");
export const StatusDot = () => null;
