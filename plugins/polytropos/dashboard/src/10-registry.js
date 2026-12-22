// --- the registries: every view, slot, overview card, settings section and help entry adds itself here, so a new
// one is one new file. docs/dev/dashboard.md shows an entry of each.

const POLY = {
  views: [],             // { id, label, order, Component, hidden }: the nav, ?view=<id> and the page body
  slots: [],             // { slot, Component }: cards on Hermes's own pages, each inside an error boundary
  overviewCards: [],     // { id, order, Component }: the Overview, top to bottom
  settingsSections: [],  // { id, label, order, Component }: the Settings view, top to bottom
  help: [],              // { term, text, view }: the terms under a view; without a view, under every view
};

/** A registry list sorted by `order`, then by id. */
function ordered(list) {
  return list.slice().sort(function (a, b) {
    return (a.order || 0) - (b.order || 0) || String(a.id).localeCompare(String(b.id));
  });
}
