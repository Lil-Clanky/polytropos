// --- the strip on Hermes's Sessions page (slot sessions:top, p2-live-ui): where today's turns went, since Hermes's
// own pages name only the model auto. Today's turns, the share a model on this machine answered, the failures, the
// models that answered most, and a link to the tab.

function LiveSessionsStrip() {
  const s = usePoll("/summary?days=7", 60000);  // the Overview's own question, so the server answers it from its cache
  if (s.missing || (!s.data && !s.error)) return null;  // nothing on Hermes's page until there is something to say
  if (!s.data) {
    return h("div", { className: "poly poly-live-strip" },
      h("span", { className: "poly-live-strip-name" }, "Polytropos"),
      h("span", { className: "poly-muted" }, "Could not count today's turns: " + s.error),
      h("button", { type: "button", className: "poly-link", onClick: s.reload }, "Try again"));
  }
  const d = s.data, answered = (d.local || 0) + (d.cloud || 0), top = (d.served_by || []).slice(0, 2);
  return h("div", { className: "poly poly-live-strip", role: "region", "aria-label": "Polytropos today" },
    h("span", { className: "poly-live-strip-name" }, "Polytropos today"),
    d.requests ? [
      h("span", { key: "turns" }, d.turns ? plural(d.turns, "turn") : plural(d.requests, "request")),
      h("span", { key: "local" }, answered ? pct(d.local || 0, answered) + "% local" : "none answered yet"),
      d.failed ? h("span", { key: "failed", className: "poly-live-failed" }, h(StatusDot, { state: "bad" }), plural(d.failed, "request") + " failed")
        : h("span", { key: "failed", className: "poly-muted" }, "no failures"),
      top.length ? h("span", { key: "top", className: "poly-muted" }, "most answers: " + top.map(function (x) { return x.name + " (" + num(x.count) + ")"; }).join(", ")) : null,
    ] : h("span", { className: "poly-muted" }, "No turns yet today."),
    h(ViewLink, { view: "overview", className: "poly-link poly-live-strip-link" }, "Open Polytropos"));
}

POLY.slots.push({ slot: "sessions:top", Component: LiveSessionsStrip });
