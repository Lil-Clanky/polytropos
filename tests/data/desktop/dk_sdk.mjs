// A stand-in for @hermes/plugin-sdk in the smoke test of the Desktop's live parts (dk_smoke.mjs): the exports plugin.js
// uses, with the host state a composer, a tile and the model menu read. Components render real buttons and switches,
// so the test can click them; `calls` records what the host was asked to do.

import { createElement as h, touch } from "./dk_react.mjs";

export const calls = { navigate: [], notify: [], request: [] };

/** Like a nanostores atom: listen() hears each change of value and returns its unbind. */
export function atom(value) {
  const listeners = new Set();
  return {
    get: () => value,
    set: (next) => {
      if (next === value) return;
      value = next;
      touch();
      [...listeners].forEach((listener) => listener(value));
    },
    listen: (listener) => { listeners.add(listener); return () => listeners.delete(listener); },
  };
}
export const useValue = (store) => store.get();

/** What useComposerSession answers: the composer the test renders. */
export const composer = { session: { sessionId: null, storedSessionId: null } };
export const useComposerSession = () => composer.session;

export const host = {
  state: { profile: atom("default"), connectionId: atom(null), focusedSessionId: atom(null),
           focusedStoredSessionId: atom(null), activeSessionId: atom(null), model: atom("") },
  navigate: (path) => { calls.navigate.push(path); },
  notify: (note) => { calls.notify.push(note); return "note"; },
  answer: async () => ({}),  // the test sets what the gateway answers
  request: async (method, params) => { calls.request.push([method, params]); return host.answer(method, params); },
};

export const Button = (props) => h("button", { onClick: props.onClick, disabled: props.disabled, title: props.title,
                                               "aria-label": props["aria-label"] }, props.children);
export const DropdownMenuItem = (props) => h("menuitem", { onClick: props.onSelect }, props.children);
export const DropdownMenuSeparator = () => null;
export const ErrorState = (props) => h("div", null, props.title, props.description, props.children);
export const ListRow = (props) => h("div", null, props.title, props.description, props.hint, props.action, props.below);
export const StatusDot = () => null;
export const ToggleRow = (props) => h("switch", { "aria-label": props.label, "aria-checked": String(!!props.checked),
                                                  disabled: props.disabled, onClick: () => props.onChange(!props.checked) },
                                      props.label, props.description);
