// --- registration: the page and every registered slot, each inside an error boundary

const PLUGINS = window.__HERMES_PLUGINS__;
if (sdkMismatch()) {
  PLUGINS.register("polytropos", SdkMismatch);  // a plain message on the tab, and no cards on Hermes's own pages
} else {
  PLUGINS.register("polytropos", guarded(Page, false));
  if (PLUGINS.registerSlot) {
    // Hermes keeps one component per plugin and slot, so entries that share a slot render together, in file order.
    const bySlot = {};
    POLY.slots.forEach(function (s) { (bySlot[s.slot] = bySlot[s.slot] || []).push(guarded(s.Component, true)); });
    Object.keys(bySlot).forEach(function (slot) {
      const parts = bySlot[slot];
      PLUGINS.registerSlot("polytropos", slot, parts.length === 1 ? parts[0] : function () {
        return h(React.Fragment, null, parts.map(function (Part, i) { return h(Part, { key: i }); }));
      });
    });
  }
}
