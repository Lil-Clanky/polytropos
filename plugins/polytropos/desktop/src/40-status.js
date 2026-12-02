/* The status bar item: a dot and a few words for the overall state, and a menu with the health, today's local and
   cloud split and the last route. It is a data item, so it looks and hides like the Desktop's own; a data item gets
   no error boundary from the Desktop, so its label and menu each sit in a Guard. */

class Guard extends React.Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error) { console.error("[polytropos]", error); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

const ROW = { display: "flex", alignItems: "center", gap: 6 };

function StatusLabel() {
  const state = overall(SDK.useValue(view));
  return h("span", { style: ROW }, h(SDK.StatusDot, { tone: state.tone }), state.text);
}

function StatusMenu() {
  const v = useFull(), s = v.status;
  return h(React.Fragment, null,
    h("div", { style: { display: "grid", gap: 6, padding: "10px 12px", fontSize: "0.75rem", color: "var(--ui-text-secondary)" } },
      h("div", { style: { fontWeight: 600, color: "var(--ui-text-primary)" } }, overall(v).text),
      v.problem ? h("div", null, v.problem.text) : null,
      s ? checks(s).map((c) => h("div", { key: c.title, style: ROW }, h(SDK.StatusDot, { tone: c.tone }),
        h("span", null, c.title + ": " + c.line))) : null,
      s ? h("div", null, "Today: " + todayText(v)) : null,
      s ? h("div", null, "Last route: " + lastText(v)) : null,
      POLY.menuRows.slice().sort((a, b) => (a.order || 0) - (b.order || 0))
        .map((r) => h(Guard, { key: r.id, fallback: null }, h(r.Component, { view: v })))),
    h(SDK.DropdownMenuSeparator),
    h(SDK.DropdownMenuItem, { onSelect: () => SDK.host.navigate(PAGE) }, "Open Polytropos"),
    h(SDK.DropdownMenuItem, { onSelect: () => live && runDoctor(live) }, "Run Polytropos doctor"));
}

POLY.statusItems.push({
  id: "status", side: "right", order: 90,
  item: {
    id: "polytropos-status",
    variant: "menu",
    label: h(Guard, { fallback: "Polytropos" }, h(StatusLabel)),
    title: "Polytropos routing health",
    menuContent: () => h(Guard, { fallback: h("div", { style: { padding: "10px 12px" } }, "Polytropos could not show this.") },
      h(StatusMenu)),
    toggleLabel: "Polytropos",
  },
});
