// --- charts shared by the Overview and the cards on Hermes's pages

function dayTotal(d) { return d.local + d.cloud + d.failed; }

/** Local against cloud requests: one bar, and a legend with the counts and shares as text. */
function Split(props) {
  const total = props.local + props.cloud;
  const local = total ? (100 * props.local) / total : 0;
  return h("div", { className: "poly-split" },
    h("div", { className: "poly-split-bar", role: "img", "aria-label": props.local + " local and " + props.cloud + " cloud requests" },
      h("span", { className: "poly-split-local", style: { width: local + "%" } }),
      h("span", { className: "poly-split-cloud", style: { width: (total ? 100 - local : 0) + "%" } })),
    h("div", { className: "poly-split-legend" },
      h("span", null, h("i", { className: "poly-key poly-key-local" }), "Local ", h("strong", null, num(props.local)), " (" + pct(props.local, total) + "%)"),
      h("span", null, h("i", { className: "poly-key poly-key-cloud" }), "Cloud ", h("strong", null, num(props.cloud)), " (" + pct(props.cloud, total) + "%)")));
}

/** Requests per day as stacked bars (oldest left), each with its total on top, and a legend with the period's
    totals. Failed requests are hatched, so they differ from local ones by more than colour. Over 10 days the bars
    drop their totals and label every fifth day; screen readers get every day in words. */
function Week(props) {
  const series = props.series || [];
  const max = Math.max(1, ...series.map(dayTotal));
  const many = series.length > 10;
  const sum = series.reduce(function (a, d) { return { local: a.local + d.local, cloud: a.cloud + d.cloud, failed: a.failed + d.failed }; }, { local: 0, cloud: 0, failed: 0 });
  return h("div", { className: "poly-week-wrap" },
    h("div", { className: "poly-week" + (many ? " poly-week-many" : ""), role: "list", "aria-label": "Requests per day",
      style: { gridTemplateColumns: "repeat(" + Math.max(1, series.length) + ", minmax(0, 1fr))" } },
      series.map(function (d, i) {
        const total = dayTotal(d), date = new Date(d.day + "T12:00:00");
        const label = many ? (i % 5 === 0 || i === series.length - 1 ? String(date.getDate()) : "") : date.toLocaleDateString(locale(), { weekday: "short" });
        return h("div", { key: d.day, className: "poly-week-day", role: "listitem" },
          h("div", { className: "poly-week-total", "aria-hidden": "true" }, many ? "" : num(total)),
          h("div", { className: "poly-week-bar" },
            h("div", { className: "poly-week-stack", style: { height: (100 * total) / max + "%", animationDelay: i * 40 + "ms" } },
              h("span", { className: "poly-week-failed", style: { flexGrow: d.failed } }),
              h("span", { className: "poly-week-cloud", style: { flexGrow: d.cloud } }),
              h("span", { className: "poly-week-local", style: { flexGrow: d.local } }))),
          h("div", { className: "poly-week-label", "aria-hidden": "true" }, label),
          h("span", { className: "poly-sr" }, date.toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" }) + ": " +
            plural(total, "request") + ", " + d.local + " local, " + d.cloud + " cloud" + (d.failed ? ", " + d.failed + " that no model took" : "")));
      })),
    h("ul", { className: "poly-legend poly-week-legend" },
      h("li", null, h("i", { className: "poly-key poly-key-local" }), "Local ", h("strong", null, num(sum.local))),
      h("li", null, h("i", { className: "poly-key poly-key-cloud" }), "Cloud ", h("strong", null, num(sum.cloud))),
      sum.failed ? h("li", null, h("i", { className: "poly-key poly-key-failed" }), "No model took it ", h("strong", null, num(sum.failed))) : null,
      h("li", null, plural(sum.local + sum.cloud + sum.failed, "request") + " in " + plural(series.length, "day"))));
}
