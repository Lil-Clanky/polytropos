// --- the card on Hermes's Plugins page [117]: what Polytropos moves to its pins (the programs, FreeLLMAPI and the
// embedding model), installed against pinned, with the action that updates them. Hermes's own list on that page
// updates the pack's plugins, so the card hands those to it [179]. Nothing shows while it loads or cannot say.

function PartsPluginsCard() {
  const list = usePoll("/parts", 60000);
  const more = usePoll("/parts/details", 60000);
  const actions = usePoll("/actions", 60000);
  if (!list.data) return null;
  const parts = list.data.parts || [];
  const pack = parts.filter(function (p) { return p.id === "polytropos"; })[0];
  const ours = parts.filter(function (p) { return p.installed && p.pinned && p.kind !== "plugin"; });
  const behind = ours.filter(function (p) { return p.update_available; });
  const gateway = more.data && more.data.gateway;
  const byId = PartsById(actions);
  function reload() { list.reload(); more.reload(); actions.reload(); }
  function state(p) {
    return p.update_available === true ? h(Badge, { tone: "warn" }, "behind") : p.update_available === false ? h(Badge, { tone: "ok" }, "at its pin")
      : h(Badge, { tone: "plain" }, "not compared");
  }
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polytropos parts",
    extra: h(ViewLink, { view: "parts" }, "All parts ", h(Icon, { name: "arrow" })) },
    pack && pack.update_available ? h("ul", { className: "poly-parts-notes" }, (pack.notes || []).map(function (n, i) { return h("li", { key: i }, n); })) : null,
    h("p", { className: "poly-muted" }, "Hermes's list on this page updates the pack's plugins, and All parts says how each one moves. Polytropos moves what it installed beside them to the versions it pins:"),
    gateway && gateway.stale ? h(PartsGateway, { gateway: gateway, onDone: reload }) : null,
    ours.length ? h(Table, { columns: ["Part", "Installed", "Pinned", "State"], caption: "What Polytropos installed, against its pins" }, ours.map(function (p) {
      return h("tr", { key: p.id }, h("td", null, p.name), h("td", { className: "poly-mono" }, p.version || "unknown"),
        h("td", { className: "poly-mono" }, p.pinned), h("td", null, state(p)));
    })) : h(EmptyState, null, "Polytropos has installed nothing beside the plugins yet."),
    behind.length ? h("div", { className: "poly-parts-controls" }, PartsFixes(behind).map(function (id) {
      return h(PartsAction, { key: id, id: id, byId: byId, actions: actions, onDone: reload, variant: id === "update.programs" ? "primary" : "outline" });
    })) : null));
}

POLY.slots.push({ slot: "plugins:top", Component: PartsPluginsCard });
