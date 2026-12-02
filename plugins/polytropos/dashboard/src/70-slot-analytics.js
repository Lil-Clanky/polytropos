// --- the card on Hermes's Analytics page: where the router's requests went

const ANALYTICS_DAYS = [7, 30];  // /summary counts up to 30 days

function AnalyticsCard() {
  // Hermes's Analytics page opens on 30 days and keeps its period to itself, so the card has its own switch.
  const [days, setDays] = useState(30);
  const s = usePoll("/summary?days=" + days, 60000);
  const last = useRef(null);
  if (s.data) last.current = s.data;
  const d = s.data || last.current;  // the other period's numbers until this one's arrive
  const rtk = usePoll("/rtk?days=" + days, 60000), tally = usePoll("/tally?days=" + days, 60000);  // p2-rtk-graphify
  const graphs = usePoll("/graphify", 300000);
  if (!d && !rtk.data && !tally.data) return null;
  return h("div", { className: "poly poly-slot" }, d ? h(RgRouting, { d: d, days: days, setDays: setDays }) : null,
    h(RgSavingsCard, { rtk: rtk.data, tally: tally.data, graphs: graphs.data, days: days }));
}

/** The routing card itself: where the router's requests went (p2-rtk-graphify moved it out of AnalyticsCard). */
function RgRouting(props) {
  const d = props.d, days = props.days, setDays = props.setDays;
  const series = d.series || [];
  const sum = series.reduce(function (a, x) { return { local: a.local + x.local, cloud: a.cloud + x.cloud }; }, { local: 0, cloud: 0 });
  return h(Card, { title: "Polytropos routing",
    extra: h("div", { className: "poly-inline" },
      h("div", { className: "poly-chips", role: "group", "aria-label": "Period" }, ANALYTICS_DAYS.map(function (n) {
        return h("button", { key: n, type: "button", "aria-pressed": days === n, className: "poly-chip" + (days === n ? " poly-chip-on" : ""), onClick: function () { setDays(n); } }, n + " days");
      })),
      h(ViewLink, { view: "overview" }, "Open Polytropos ", h(Icon, { name: "arrow" }))) },
    h("p", { className: "poly-muted" }, "Hermes counts every request through the router as the model auto: each model call of a turn, tool calls and Hermes's own titles and summaries too. This is where those requests went in the last " + plural(series.length || days, "day") + "."),
    h(Split, { local: sum.local, cloud: sum.cloud }),
    h(Week, { series: series }));
}

// p2-rtk-graphify: the tokens card, under the routing card. Tokens only, never money: what rtk cut from the agent's
// command output (GET /rtk), the tokens of the router's requests on this machine and in the cloud (GET /tally), and
// how often graphify answered from a code graph (GET /graphify, when its query log is on).
function RgTokens(t) { return t ? (t.in || 0) + (t.out || 0) : 0; }

function RgSavingsCard(props) {
  const rtk = props.rtk && props.rtk.installed && !props.rtk.error ? props.rtk : null;
  const tally = props.tally && props.tally.totals ? props.tally : null;
  if (!rtk && !tally) return null;
  const tok = (tally && tally.totals.tokens) || {};
  const unknown = ((tok.local && tok.local.unknown) || 0) + ((tok.cloud && tok.cloud.unknown) || 0);
  const log = props.graphs && props.graphs.log && props.graphs.log.on ? props.graphs.log : null;
  const queries = log ? (props.graphs.projects || []).reduce(function (a, p) { return a + ((p.usage && p.usage.queries) || 0); }, 0) : 0;
  return h(Card, { title: "Polytropos tokens", label: "Polytropos tokens", extra: h(ViewLink, { view: "savers" }, "Token savers ", h(Icon, { name: "arrow" })) },
    h("p", { className: "poly-muted" }, "Tokens, not money, in the last " + plural(props.days, "day") + "."),
    h("div", { className: "poly-stats" },
      rtk ? h(Stat, { value: rtk.period.saved, label: "estimated tokens rtk cut from command output, " + (rtk.scope === "profile" ? "this profile" : "all agents on this machine") }) : null,
      rtk && typeof rtk.period.pct === "number" ? h(Stat, { value: rtk.period.pct + "%", label: "of that output rtk cut" }) : null,
      tally ? h(Stat, { value: RgTokens(tok.local), label: "tokens of the router's requests on this machine" }) : null,
      tally ? h(Stat, { value: RgTokens(tok.cloud), label: "tokens of the router's requests to cloud models" }) : null),
    unknown ? h("p", { className: "poly-muted" }, plural(unknown, "request") + " sent no token counts, so they are not in these numbers.") : null,
    log ? h("p", { className: "poly-muted" }, "graphify answered " + plural(queries, "query", "queries") + " of the agent from code graphs in the last " +
      plural(log.days || 30, "day") + ", instead of the agent reading files.") : null);
}

POLY.slots.push({ slot: "analytics:top", Component: AnalyticsCard });
