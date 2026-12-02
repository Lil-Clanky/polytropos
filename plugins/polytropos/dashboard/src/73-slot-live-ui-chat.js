// --- the strip on Hermes's Chat page (slot chat:top, p2-live-ui): the newest running turn of the chat as a small route
// map with what it does now; when nothing runs, its last route in one line. Hermes gives a plugin there no props. A
// resumed chat names itself in the address (?resume=<id>), so the strip follows that chat; a new chat does not, so the
// strip shows the profile's newest turn of any chat and names it "newest chat", which with several chats can be another
// one, as a short note beside it says to everyone and its tooltip says at length.

const LiveStripTip = "Polytropos shows the newest turn of this profile here. Hermes does not tell plugins which chat is on screen, so with several chats this can be another chat than the one you see.";
const LiveStripTipChat = "Polytropos shows the newest turn of this chat here. When Hermes goes on with the chat under a new session, as after it compressed the conversation, reload the page to follow it.";

function LiveChatStrip() {
  const feed = LiveUseFeed();
  const resume = new URLSearchParams(location.search).get("resume");  // read at every render: Hermes changes it in place
  const ours = function (x) { return resume ? x.session === resume : !!x.session; };  // a request of no chat is no chat's turn
  const turns = ((feed.data && feed.data.turns) || []).filter(ours);
  const turn = turns.filter(LiveIsRunning)[0] || turns[0] || null;  // running ones come first
  const idle = !!feed.data && !turn;
  const last = usePoll(idle ? "/traces?limit=50&kind=all" : null, 60000);  // older than /live keeps: the newest trace line of the chat
  const line = idle && last.data && Array.isArray(last.data.rows) ? last.data.rows.filter(ours)[0] || null : null;
  const m = turn ? LiveModelOfTurn(turn) : line ? LiveModelOfLines([line]) : null;
  const titleOf = LiveUseTitles(m && m.session ? [m.session] : []);
  if (feed.missing || (!feed.data && !feed.error)) return null;  // nothing on Hermes's page until there is something to say
  if (!m) {
    if (feed.data) return null;  // no turn of the chat yet
    return h("div", { className: "poly poly-live-strip" },
      h("span", { className: "poly-live-strip-name" }, "Polytropos"),
      h("span", { className: "poly-muted" }, "Could not read the running turns: " + feed.error),
      h("button", { type: "button", className: "poly-link", onClick: feed.reload }, "Try again"));
  }
  const now = LiveNowS(), words = LivePhaseWords(m), tip = resume ? LiveStripTipChat : LiveStripTip;
  const took = m.running && m.started != null ? Math.max(0, (now - m.started) * 1000) : null;
  const when = turn ? Number(turn.updated) - LiveFeed.skew : line.time;
  return h("div", { className: "poly poly-live-strip" + (m.running ? " poly-live-strip-running" : ""), title: tip },
    h("span", { className: "poly-live-strip-name" }, m.running ? h(LiveBeat) : null, "Polytropos"),
    m.running ? h(RouteMap, { model: m, mini: true }) : null,
    m.running ? h("span", { className: "poly-live-phase" }, words)
      : h("span", { className: "poly-live-strip-line" }, h("span", { className: "poly-muted" }, "Last route: "), LiveRouteLine(m)),
    h("span", { className: "poly-mono poly-muted" }, took != null ? seconds(took) : ago(when)),
    m.session ? h("span", { className: "poly-live-strip-chat" }, h("span", { className: "poly-muted" }, resume ? "chat" : "newest chat"), h(LiveChatLink, { session: m.session, title: titleOf(m.session) })) : null,
    h("span", { className: resume ? "poly-sr" : "poly-muted poly-live-strip-note" }, resume ? tip : "With several chats this can be another one."),
    m.running ? h("span", { className: "poly-sr", role: "status" }, words) : null,
    h(ViewLink, { view: "log", className: "poly-link poly-live-strip-link" }, "Routing log"));
}

POLY.slots.push({ slot: "chat:top", Component: LiveChatStrip });
