// --- the strip on Hermes's Chat page (slot chat:top, p2-live-ui): this profile's newest running turn as a small route
// map with what it does now; when nothing runs, the last route in one line. Hermes gives a plugin there no way to know
// which chat is on screen (no props, no session id), so the strip shows the profile's newest turn and names its chat.
// With several chats that can be another one, as its tooltip and its text for screen readers say.

const LiveStripTip = "Polytropos shows the newest turn of this profile here. Hermes does not tell plugins which chat is on screen, so with several chats this can be another chat than the one you see.";

function LiveChatStrip() {
  const feed = LiveUseFeed();
  const turns = (feed.data && feed.data.turns) || [];
  const turn = turns.filter(LiveIsRunning)[0] || turns[0] || null;  // running ones come first
  const idle = !!feed.data && !turn;
  const last = usePoll(idle ? "/traces?limit=1&kind=all" : null, 60000);  // older than /live keeps: the newest trace line
  const line = idle && last.data && Array.isArray(last.data.rows) && last.data.rows[0] ? last.data.rows[0] : null;
  const m = turn ? LiveModelOfTurn(turn) : line ? LiveModelOfLines([line]) : null;
  const titleOf = LiveUseTitles(m && m.session ? [m.session] : []);
  if (feed.missing || (!feed.data && !feed.error)) return null;  // nothing on Hermes's page until there is something to say
  if (!m) {
    if (feed.data) return null;  // no turn yet
    return h("div", { className: "poly poly-live-strip" },
      h("span", { className: "poly-live-strip-name" }, "Polytropos"),
      h("span", { className: "poly-muted" }, "Could not read the running turns: " + feed.error),
      h("button", { type: "button", className: "poly-link", onClick: feed.reload }, "Try again"));
  }
  const now = LiveNowS(), words = LivePhaseWords(m);
  const took = m.running && m.started != null ? Math.max(0, (now - m.started) * 1000) : null;
  const when = turn ? Number(turn.updated) - LiveFeed.skew : line.time;
  return h("div", { className: "poly poly-live-strip" + (m.running ? " poly-live-strip-running" : ""), title: LiveStripTip },
    h("span", { className: "poly-live-strip-name" }, m.running ? h(LiveBeat) : null, "Polytropos"),
    m.running ? h(RouteMap, { model: m, mini: true }) : null,
    m.running ? h("span", { className: "poly-live-phase" }, words)
      : h("span", { className: "poly-live-strip-line" }, h("span", { className: "poly-muted" }, "Last route: "), LiveRouteLine(m)),
    h("span", { className: "poly-mono poly-muted" }, took != null ? seconds(took) : ago(when)),
    m.session ? h("span", { className: "poly-live-strip-chat" }, h("span", { className: "poly-muted" }, "chat"), h(LiveChatLink, { session: m.session, title: titleOf(m.session) })) : null,
    h("span", { className: "poly-sr" }, LiveStripTip),
    m.running ? h("span", { className: "poly-sr", role: "status" }, words) : null,
    h(ViewLink, { view: "log", className: "poly-link poly-live-strip-link" }, "Routing log"));
}

POLY.slots.push({ slot: "chat:top", Component: LiveChatStrip });
