// --- the card on Hermes's Analytics page: where the router's requests went

const ANALYTICS_DAYS = [7, 30];  // /summary counts up to 30 days

function AnalyticsCard() {
  // Hermes's Analytics page opens on 30 days and keeps its period to itself, so the card has its own switch.
  const [days, setDays] = useState(30);
  const s = usePoll("/summary?days=" + days, 60000);
  const last = useRef(null);
  if (s.data) last.current = s.data;
  const d = s.data || last.current;  // the other period's numbers until this one's arrive
  if (!d) return null;
  const series = d.series || [];
  const sum = series.reduce(function (a, x) { return { local: a.local + x.local, cloud: a.cloud + x.cloud }; }, { local: 0, cloud: 0 });
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polytropos routing",
    extra: h("div", { className: "poly-inline" },
      h("div", { className: "poly-chips", role: "group", "aria-label": "Period" }, ANALYTICS_DAYS.map(function (n) {
        return h("button", { key: n, type: "button", "aria-pressed": days === n, className: "poly-chip" + (days === n ? " poly-chip-on" : ""), onClick: function () { setDays(n); } }, n + " days");
      })),
      h(ViewLink, { view: "overview" }, "Open Polytropos ", h(Icon, { name: "arrow" }))) },
    h("p", { className: "poly-muted" }, "Hermes counts every request through the router as the model auto: each model call of a turn, tool calls and Hermes's own titles and summaries too. This is where those requests went in the last " + plural(series.length || days, "day") + "."),
    h(Split, { local: sum.local, cloud: sum.cloud }),
    h(Week, { series: series })));
}

POLY.slots.push({ slot: "analytics:top", Component: AnalyticsCard });
