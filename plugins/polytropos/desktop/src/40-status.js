/* The status bar item. While a turn runs it says what the router does now; otherwise the overall state and today's
   local share. Its menu holds the health, today's split, the last route, the lowest free quota pools and the menu rows
   of other packages. It is a data item, so it looks and hides like the Desktop's own; a data item gets no error
   boundary from the Desktop, so its label and menu each sit in a Guard. */

class Guard extends React.Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error) { console.error("[polytropos]", error); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

const ROW = { display: "flex", alignItems: "center", gap: 6 };

/** Today's local share for the bar, from the glance: "" until the router counted a request today. */
function DkShareText(g) {
  const t = g && g.today;
  return t && t.local + t.cloud > 0 ? " · " + pct(t.local, t.local + t.cloud) + "% local today" : "";
}

function StatusLabel() {
  const v = SDK.useValue(view), lv = SDK.useValue(DkLive), g = SDK.useValue(DkGlance);
  const run = DkRunningOf(lv);
  if (run) return h("span", { style: ROW }, h(SDK.StatusDot, { tone: "good" }), "Polytropos: " + DkPhaseText(run));
  const state = overall(v);
  return h("span", { style: ROW }, h(SDK.StatusDot, { tone: state.tone }),
    state.text + (state.tone === "good" ? DkShareText(g) : ""));
}

function StatusMenu() {
  const v = useFull(), s = v.status, lv = SDK.useValue(DkLive), g = SDK.useValue(DkGlance);
  const run = DkRunningOf(lv), pools = g && g.pools;
  return h(React.Fragment, null,
    h("div", { style: { display: "grid", gap: 6, padding: "10px 12px", fontSize: "0.75rem", color: "var(--ui-text-secondary)" } },
      h("div", { style: { fontWeight: 600, color: "var(--ui-text-primary)" } }, overall(v).text),
      v.problem ? h("div", null, v.problem.text) : null,
      run ? h("div", { role: "status" }, "Now: " + DkPhaseText(run)) : null,
      s ? checks(s).map((c) => h("div", { key: c.title, style: ROW }, h(SDK.StatusDot, { tone: c.tone }),
        h("span", null, c.title + ": " + c.line))) : null,
      s ? h("div", null, "Today: " + todayText(v)) : null,
      s ? h("div", null, "Last route: " + lastText(v)) : null,
      pools && pools.available === false ? h("div", null, "Free quota: " + pools.reason) : null,
      pools && pools.available && pools.pools.length
        ? h("div", null, "Lowest free quota: " + pools.pools.slice(0, 2).map(DkPoolText).join("; ")) : null,
      POLY.menuRows.slice().sort((a, b) => (a.order || 0) - (b.order || 0))
        .map((r) => h(Guard, { key: r.id, fallback: null }, h(r.Component, { view: v })))),
    h(SDK.DropdownMenuSeparator),
    h(SDK.DropdownMenuItem, { onSelect: () => DkOpen("overview") }, "Open Polytropos"),
    h(SDK.DropdownMenuItem, { onSelect: () => DkOpen("log") }, "Open the routing log"),
    h(SDK.DropdownMenuItem, { onSelect: () => live && runDoctor(live) }, "Run Polytropos doctor"));
}

POLY.statusItems.push({
  id: "status", side: "right", order: 90,
  item: {
    id: "polytropos-status",
    variant: "menu",
    label: h(Guard, { fallback: "Polytropos" }, h(StatusLabel)),
    title: "Polytropos: routing now, health and today's local share",
    menuContent: () => h(Guard, { fallback: h("div", { style: { padding: "10px 12px" } }, "Polytropos could not show this.") },
      h(StatusMenu)),
    toggleLabel: "Polytropos",
  },
});
