// --- the card on Hermes's Models page [110]: Hermes counts every request through the router as the model auto, so
// this card says which models answered them, on this machine and in the cloud (the router's tally, docs/dev/tally.md).

const LmPeriods = [7, 30, 90];  // the periods of Hermes's Models page
const LmTop = 5;

function LmModelsCard() {
  const [days, setDays] = useState(30);  // Hermes's Models page opens on 30 days and keeps its period to itself
  const t = usePoll("/tally?days=" + days, 60000);
  const last = useRef(null);
  if (t.data) last.current = t.data;
  if (t.missing) return null;  // a server without the tally
  const d = t.data || (t.error ? null : last.current);  // the other period's numbers until this one's arrive
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "Polytropos: who answered auto",
    extra: h("div", { className: "poly-inline" },
      h("div", { className: "poly-chips", role: "group", "aria-label": "Period" }, LmPeriods.map(function (n) {
        return h("button", { key: n, type: "button", "aria-pressed": days === n, className: "poly-chip" + (days === n ? " poly-chip-on" : ""), onClick: function () { setDays(n); } }, n + " days");
      })),
      h(ViewLink, { view: "models" }, "Open Polytropos models ", h(Icon, { name: "arrow" }))) },
    h("p", { className: "poly-muted" }, "Hermes counts every request through the router as the model auto: each model call of a turn, tool calls and Hermes's own titles and summaries too. These models answered them in the last " + plural(days, "day") + "."),
    d ? h(LmTally, { tally: d, days: days }) : t.error ? h(ErrorState, { error: t.error, title: "Could not read the router's tally", onRetry: t.reload })
      : h(Skeleton, { lines: 3, label: "Loading the router's tally" })));
}

function LmTally(props) {
  const t = props.tally.totals || {};
  if (!t.requests) {
    return h(EmptyState, null, "No request went through the router in the last " + plural(props.days, "day") + ". Polytropos counts them while its routing log is on (Settings, Router).");
  }
  const by = LmCounted(t.served_by), asked = LmCounted(t.models);
  const answered = by.reduce(function (a, x) { return a + x[1]; }, 0), rest = by.length - LmTop;
  return h("div", { className: "poly-lm-tally" },
    h(Split, { local: t.local || 0, cloud: t.cloud || 0 }),
    by.length ? h(Section, { title: "Answered by" },
      h("ol", { className: "poly-lm-answered" }, by.slice(0, LmTop).map(function (x) {
        return h("li", { key: x[0] }, h("span", { className: "poly-mono poly-lm-who", title: x[0] }, x[0]), h(Bar, { value: pct(x[1], answered) }),
          h("span", { className: "poly-lm-count" }, num(x[1]) + " (" + pct(x[1], answered) + "%)"));
      })),
      rest > 0 ? h("p", { className: "poly-muted poly-small" }, "And " + plural(rest, "other model") + ".") : null) : null,
    t.failed ? h("p", { className: "poly-small" }, h(Badge, { tone: "bad" }, "failed"), " " + plural(t.failed, "request") + " no model took.") : null,
    asked.length ? h("p", { className: "poly-muted poly-small" }, "Hermes lists them on this page under the model it asked for: " +
      asked.map(function (x) { return x[0] + " (" + num(x[1]) + ")"; }).join(", ") + ".") : null);
}

/** A {name: count} as [[name, count]], most first. */
function LmCounted(counts) {
  return Object.keys(counts || {}).map(function (k) { return [k, counts[k]]; })
    .sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : 1); });
}

POLY.slots.push({ slot: "models:top", Component: LmModelsCard });
