/* The Polytropos page, with a row in the sidebar. Views as tabs: Now (the live turns), Overview (health, what needs
   attention with its fixes, today, the doctor, the versions), the routing log with each request's route, the models,
   FreeLLMAPI's health and free quota, and Setup (the first-run checklist, 85-onboarding.js). What only the web
   dashboard has gets an "Open in dashboard" button. */

const STYLE = {
  page: { height: "100%", overflowY: "auto", color: "var(--ui-text-primary)" },
  column: { display: "grid", gap: 24, maxWidth: 880, margin: "0 auto", padding: "28px 24px 48px" },
  header: { display: "flex", flexWrap: "wrap", alignItems: "flex-start", justifyContent: "space-between", gap: 12 },
  title: { margin: 0, fontSize: "1.25rem", fontWeight: 600 },
  lead: { margin: "4px 0 0", maxWidth: 560, color: "var(--ui-text-secondary)" },
  actions: { display: "flex", flexWrap: "wrap", gap: 8 },
  heading: { margin: "0 0 4px", fontSize: "0.8125rem", fontWeight: 600, color: "var(--ui-text-secondary)" },
  note: { margin: 0, fontSize: "0.75rem", color: "var(--ui-text-tertiary)" },
  panel: { display: "grid", gap: 24 },
};

const DkTabDefs = [["now", "Now"], ["overview", "Overview"], ["log", "Routing log"], ["models", "Models"],
                 ["freellmapi", "FreeLLMAPI"], ["setup", "Setup"]];
const DkTab = SDK.atom("overview");  // the page's view; palette commands set it before they open the page
let DkSettingsPages = false;  // whether this Desktop has plugin settings pages, for the page's Settings button
POLY.setup.push((ctx) => { DkSettingsPages = typeof ctx.registerSettingsPage === "function"; });

function DkOpen(tab) {
  DkTab.set(tab);
  SDK.host.navigate(PAGE);
}

/** The view, with today's numbers and the last route asked for now and at every poll while this is shown. */
function useFull() {
  useEffect(() => {
    watching += 1;
    refresh(true);
    return () => { watching -= 1; };
  }, []);
  return SDK.useValue(view);
}

function Section(props) {
  return h("section", { "aria-label": props.title },
    h("div", { style: { display: "flex", alignItems: "baseline", justifyContent: "space-between", gap: 8 } },
      h("h2", { style: STYLE.heading }, props.title), props.side || null),
    props.children);
}

function ToneWord(props) {
  return h("span", { style: { display: "inline-flex", alignItems: "center", gap: 6, color: "var(--ui-text-secondary)" } },
    h(SDK.StatusDot, { tone: props.tone }), TONE_WORD[props.tone]);
}

/** Tabs with the arrow keys, Home and End, as a tablist does. */
function DkTabs() {
  const tab = SDK.useValue(DkTab);
  const move = (e) => {
    const at = DkTabDefs.findIndex(([id]) => id === tab), last = DkTabDefs.length - 1;
    const to = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at === 0 ? last : at - 1, Home: 0, End: last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    DkTab.set(DkTabDefs[to][0]);
    const next = e.currentTarget.parentNode && e.currentTarget.parentNode.children[to];
    if (next && next.focus) next.focus();
  };
  return h("div", { className: "poly-dk-tabs", role: "tablist", "aria-label": "Polytropos views" },
    DkTabDefs.map(([id, label]) => h("button", { key: id, type: "button", role: "tab", id: "poly-dk-tab-" + id,
      className: "poly-dk-tab", "aria-selected": tab === id ? "true" : "false", "aria-controls": "poly-dk-panel",
      tabIndex: tab === id ? 0 : -1, onClick: () => DkTab.set(id), onKeyDown: move }, label)));
}

function DkOverview(props) {
  const v = props.v, s = v.status;
  if (!s) return v.problem ? null : h("p", { role: "status", style: STYLE.note }, "Checking Polytropos...");
  return h(React.Fragment, null,
    h(Section, { title: "Health" }, checks(s).map((c) =>
      h(SDK.ListRow, { key: c.title, title: c.title, description: c.line, action: h(ToneWord, { tone: c.tone }) }))),
    h(DkAttention),
    h(Section, { title: "Today" },
      h(SDK.ListRow, { title: "Requests", description: todayText(v) }),
      h(SDK.ListRow, { title: "Last route", description: lastText(v) })),
    h(Section, { title: "Doctor" }, h(SDK.ListRow, { title: "Last run", description: doctorText(s.doctor) })),
    h(Section, { title: "Versions" }, h(SDK.ListRow, { title: "Installed", description: versionsText(s) })));
}

function PolyPage() {
  const v = useFull(), s = v.status, tab = SDK.useValue(DkTab);
  const panel = { now: DkNowView, log: DkLogView, models: DkModelsView, freellmapi: DkFreeView,
                  setup: DkSetupView }[tab] || DkOverview;
  return h("div", { style: STYLE.page },
    h("div", { style: STYLE.column },
      h("header", { style: STYLE.header },
        h("div", null,
          h("h1", { style: STYLE.title }, "Polytropos"),
          h("p", { style: STYLE.lead }, "Sends each request to a local or a cloud model, and shows here where each one "
            + "went. Its settings, Polymetis's among them, are under Settings, Plugins, Polytropos, and the memory graph "
            + "opens as a pane. The rest is in the Polytropos tab of Hermes's web dashboard.")),
        h("div", { style: STYLE.actions },
          h(SDK.Button, { variant: "outline", size: "sm", onClick: () => refresh(true) }, "Refresh"),
          h(SDK.Button, { variant: "outline", size: "sm", onClick: () => live && runDoctor(live) }, "Run doctor"),
          typeof SDK.host.revealPane === "function" ? h(SDK.Button, { variant: "outline", size: "sm",
            onClick: () => SDK.host.revealPane(ID + ":" + MemPaneId) }, "Memory graph") : null,
          DkSettingsPages ? h(SDK.Button, { variant: "outline", size: "sm",
            onClick: () => SDK.host.navigate("/settings?tab=plugins&plugin=" + ID) }, "Settings") : null)),
      v.problem ? h("div", { role: "alert" }, h(SDK.ErrorState, { title: overall(v).text, description: v.problem.text })) : null,
      h(DkOnbWelcome),
      h(DkTabs),
      h("div", { id: "poly-dk-panel", role: "tabpanel", "aria-labelledby": "poly-dk-tab-" + tab, style: STYLE.panel },
        h(panel, { v: v, status: s })),
      v.checked ? h("p", { style: STYLE.note }, "Checked at " + new Date(v.checked).toLocaleTimeString()
        + (v.problem && s ? ". The rows show the last answer." : ".")) : null));
}

POLY.pages.push({ id: "page", path: PAGE, title: "Polytropos", render: () => h(PolyPage),
                  nav: { label: "Polytropos", codicon: "pulse", order: 60 } });
