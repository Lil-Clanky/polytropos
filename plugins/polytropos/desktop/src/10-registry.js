/* What this half adds to Hermes Desktop, by kind. Later files push their parts here; activate() in 90-plugin.js
   registers them all through ctx, and ctx takes them away again when the plugin is turned off or reloaded. */

const POLY = {
  pages: [],        // { id, path, title, render, nav: { label, codicon, order } }: a routes page and its sidebar.nav row
  statusItems: [],  // { id, side: "left" | "right", order, item }: a StatusbarItem in statusBar.left or .right
  settings: [],     // { id, title, icon, order, render, children }: a page in Settings, Plugins
  palette: [],      // { id, label, keywords, run(ctx) }: a command palette row
  keybinds: [],     // { id, label, category, defaults, run(ctx) }: a keyboard shortcut
  panes: [],        // { id, title, render, data: { placement, dock, width, height } }: a pane
  composer: [],     // { id, area: "composer.top", render } or a data area such as "composer.modelPill"
  menuRows: [],     // { id, order, Component({ view }) }: a line in the status bar item's menu, under the last route
  areas: [],        // anything else, as ctx.register takes it: { id, area, order, title, render, data }
  setup: [],        // (ctx) => void, run first: timers and listeners through ctx, so they stop with the plugin
  styles: [],       // CSS text with poly-dk- (or the package's own) classes: one <style> while the plugin is on
};

/** Every part for ctx.registerMany, settings pages and setup aside. */
function contributions(ctx) {
  const out = [];
  POLY.pages.forEach((p) => {
    out.push({ id: p.id, area: "routes", title: p.title, data: { path: p.path }, render: p.render });
    if (p.nav) out.push({ id: p.id + "-nav", area: "sidebar.nav", order: p.nav.order,
                          data: { path: p.path, label: p.nav.label, codicon: p.nav.codicon } });
  });
  POLY.statusItems.forEach((s) => out.push({ id: s.id, area: "statusBar." + s.side, order: s.order, data: s.item }));
  POLY.palette.forEach((c) => out.push({ id: c.id, area: "palette", data: command(ctx, c) }));
  POLY.keybinds.forEach((k) => out.push({ id: k.id, area: "keybinds", data: command(ctx, k) }));
  POLY.panes.forEach((p) => out.push(Object.assign({ area: "panes" }, p)));
  return out.concat(POLY.composer, POLY.areas);
}

/** A palette row or keybind: its id namespaced as the Desktop's own are (kanban.open), and run given ctx. */
function command(ctx, c) {
  return Object.assign({}, c, { id: ID + "." + c.id, run: () => c.run(ctx) });
}
