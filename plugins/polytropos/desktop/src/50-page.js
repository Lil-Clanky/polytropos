/* The Polytropos page, with a row in the sidebar: the health from /status in the Desktop's own rows, today's split,
   the last route, the doctor's last run and the versions. The rest stays in the web dashboard's tab for now. */

const STYLE = {
  page: { height: "100%", overflowY: "auto", color: "var(--ui-text-primary)" },
  column: { display: "grid", gap: 24, maxWidth: 880, margin: "0 auto", padding: "28px 24px 48px" },
  header: { display: "flex", flexWrap: "wrap", alignItems: "flex-start", justifyContent: "space-between", gap: 12 },
  title: { margin: 0, fontSize: "1.25rem", fontWeight: 600 },
  lead: { margin: "4px 0 0", maxWidth: 560, color: "var(--ui-text-secondary)" },
  actions: { display: "flex", gap: 8 },
  heading: { margin: "0 0 4px", fontSize: "0.8125rem", fontWeight: 600, color: "var(--ui-text-secondary)" },
  note: { margin: 0, fontSize: "0.75rem", color: "var(--ui-text-tertiary)" },
};

/** The view, with today's numbers and the last route asked for now and every 30 seconds while this is shown. */
function useFull() {
  useEffect(() => {
    refresh(true);
    const timer = setInterval(() => { if (!document.hidden) refresh(true); }, POLL_MS);
    return () => clearInterval(timer);
  }, []);
  return SDK.useValue(view);
}

function Section(props) {
  return h("section", null, h("h2", { style: STYLE.heading }, props.title), props.children);
}

function ToneWord(props) {
  return h("span", { style: { display: "inline-flex", alignItems: "center", gap: 6, color: "var(--ui-text-secondary)" } },
    h(SDK.StatusDot, { tone: props.tone }), TONE_WORD[props.tone]);
}

function PolyPage() {
  const v = useFull(), s = v.status;
  return h("div", { style: STYLE.page },
    h("div", { style: STYLE.column },
      h("header", { style: STYLE.header },
        h("div", null,
          h("h1", { style: STYLE.title }, "Polytropos"),
          h("p", { style: STYLE.lead }, "Sends each request to a local or a cloud model. The routing log, the models and "
            + "the settings are in the Polytropos tab of Hermes's web dashboard.")),
        h("div", { style: STYLE.actions },
          h(SDK.Button, { variant: "outline", size: "sm", onClick: () => refresh(true) }, "Refresh"),
          h(SDK.Button, { variant: "outline", size: "sm", onClick: () => live && runDoctor(live) }, "Run doctor"))),
      v.problem ? h("div", { role: "alert" }, h(SDK.ErrorState, { title: overall(v).text, description: v.problem.text })) : null,
      !s && !v.problem ? h("p", { role: "status", style: STYLE.note }, "Checking Polytropos...") : null,
      s ? h(Section, { title: "Health" }, checks(s).map((c) =>
        h(SDK.ListRow, { key: c.title, title: c.title, description: c.line, action: h(ToneWord, { tone: c.tone }) }))) : null,
      s ? h(Section, { title: "Today" },
        h(SDK.ListRow, { title: "Requests", description: todayText(v) }),
        h(SDK.ListRow, { title: "Last route", description: lastText(v) })) : null,
      s ? h(Section, { title: "Doctor" }, h(SDK.ListRow, { title: "Last run", description: doctorText(s.doctor) })) : null,
      s ? h(Section, { title: "Versions" }, h(SDK.ListRow, { title: "Installed", description: versionsText(s) })) : null,
      v.checked ? h("p", { style: STYLE.note }, "Checked at " + new Date(v.checked).toLocaleTimeString()
        + (v.problem && s ? ". The rows show the last answer." : ".")) : null));
}

POLY.pages.push({ id: "page", path: PAGE, title: "Polytropos", render: () => h(PolyPage),
                  nav: { label: "Polytropos", codicon: "pulse", order: 60 } });
