// --- the Overview's Now card (p2-live-ui): the turns that run right now, each with its chat, what it does and its
// route as it happens. When nothing runs, the last turn in one line, with its route a click away.

/** A turn's line above its route map: what it does now (or how it ended), how long it runs, its chat. */
function LiveTurnHead(props) {
  const m = props.model, words = LivePhaseWords(m);
  const took = m.running && m.started != null ? Math.max(0, (props.now - m.started) * 1000) : m.duration_ms;
  return h("div", { className: "poly-live-turn-head" },
    m.running ? h(LiveBeat) : null,
    h("span", { className: "poly-live-phase" }, words),
    took != null ? h("span", { className: "poly-mono poly-muted" }, seconds(took)) : null,
    h(LiveChatOf, { session: m.session, platform: m.platform, title: props.title }),
    m.running ? h("span", { className: "poly-sr", role: "status" }, words) : null);  // says a new phase, not every second
}

function LiveNowCard(props) {
  const feed = LiveUseFeed();
  const turns = (feed.data && feed.data.turns) || [];
  const running = turns.filter(LiveIsRunning);
  const last = running.length ? null : turns[0] || null;
  const titleOf = LiveUseTitles((running.length ? running : last ? [last] : []).map(function (t) { return t.session; }));
  const [route, setRoute] = useState(false);  // the last turn's route map, when nothing runs
  if (feed.missing) return null;  // a server from before live turns; the restart banner says what to do
  const off = ((props.status || {}).router || {}).traces === false;
  const now = LiveNowS();
  let body;
  if (!feed.data) {
    body = feed.error ? h(ErrorState, { error: feed.error, title: "Could not read the running turns", onRetry: feed.reload })
      : h(Skeleton, { lines: 2, label: "Looking for running turns" });
  } else if (running.length) {
    body = h("ul", { className: "poly-live-turns" }, running.map(function (t) {
      const m = LiveModelOfTurn(t);
      return h("li", { key: LiveTurnKey(t), className: "poly-live-turn" },
        h(LiveTurnHead, { model: m, title: titleOf(t.session), now: now }),
        h(RouteMap, { model: m, now: now }));
    }));
  } else if (off) {
    body = h(EmptyState, { action: h(ViewLink, { view: "settings" }, "Turn it on under Settings, Router") },
      "Turns show here while they run, but the router writes them down only while it saves its traces (save_traces: true).");
  } else if (last) {
    const m = LiveModelOfTurn(last);
    body = h("div", { className: "poly-live-idle" },
      h("p", { className: "poly-live-idle-line" }, h("span", { className: "poly-muted" }, "Nothing runs now. The last turn, " + ago(Number(last.updated) - LiveFeed.skew) + ": "), LiveRouteLine(m)),
      h(LiveChatOf, { session: m.session, platform: m.platform, title: titleOf(m.session) }),
      h("button", { type: "button", className: "poly-link", "aria-expanded": route, onClick: function () { setRoute(!route); } }, route ? "Hide its route" : "Show its route"),
      route ? h(RouteMap, { model: m, now: now }) : null);
  } else {
    body = h(EmptyState, null, "Nothing runs now. A turn shows here, with its route, as soon as it starts.");
  }
  return h(Card, { title: "Now", className: "poly-live-now", label: "Turns running now",
    extra: running.length ? h("span", { className: "poly-live-count" }, h(LiveBeat), plural(running.length, "turn") + " running")
      : h(ViewLink, { view: "log" }, "Routing log ", h(Icon, { name: "arrow" })) },
    feed.error && feed.data ? h("p", { className: "poly-problem", role: "alert" }, "Could not update the running turns: " + feed.error) : null,
    body);
}

POLY.overviewCards.push({ id: "live-now", order: 15, Component: LiveNowCard });
POLY.help.push({ view: "overview", term: "Now", text: "The turns that run right now, with their route as it happens: the route, each model tried, the one that answers and how long it thinks and answers. The router writes them down only while it saves its traces." });
