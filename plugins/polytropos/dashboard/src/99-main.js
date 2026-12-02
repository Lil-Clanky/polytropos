// --- registration: the page and every registered slot, each inside an error boundary

const PLUGINS = window.__HERMES_PLUGINS__;
if (sdkMismatch()) {
  PLUGINS.register("polytropos", SdkMismatch);  // a plain message on the tab, and no cards on Hermes's own pages
} else {
  PLUGINS.register("polytropos", guarded(Page, false));
  if (PLUGINS.registerSlot) {
    POLY.slots.forEach(function (s) { PLUGINS.registerSlot("polytropos", s.slot, guarded(s.Component, true)); });
  }
}
