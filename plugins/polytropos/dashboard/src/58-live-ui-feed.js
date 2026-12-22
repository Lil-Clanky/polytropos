// --- live turns for the whole page (docs/dev/live-ui.md): one poller of GET /live (docs/dev/live.md) that the
// header dot, the Now card, the routing log and the strips on Hermes's pages share. Every second while the last answer
// held a running turn, else every 10 s; only while the page is visible, and at once when it becomes visible again.
// Also the titles of the chats they name, and the link that opens a chat in Hermes.

const LiveFeed = { state: { data: null, error: null, loading: true, missing: false }, subs: new Set(), timer: null, busy: false, at: 0, skew: 0 };
const LiveTitles = { known: {}, busy: {}, off: false, subs: new Set() };  // session id -> { title, at }
const LiveSessionId = /^[A-Za-z0-9_.:-]{1,128}$/;  // as GET /sessions/titles takes them

function LiveIsRunning(t) { return !!t && t.running === true; }

/** The time on the server's clock, in epoch seconds: the turns' times come from there. */
function LiveNowS() { return Date.now() / 1000 + LiveFeed.skew; }

function LiveFeedDelay() {
  const d = LiveFeed.state.data;
  return d && d.turns.some(LiveIsRunning) ? 1000 : 10000;
}

function LiveFeedSchedule() {
  clearTimeout(LiveFeed.timer);
  LiveFeed.timer = null;
  if (LiveFeed.subs.size && !LiveFeed.state.missing && !document.hidden) LiveFeed.timer = setTimeout(LiveFeedPoll, LiveFeedDelay());
}

function LiveFeedSet(state) {
  LiveFeed.state = state;
  LiveFeed.subs.forEach(function (set) { set(state); });
}

/** Ask /live now, unless an ask is on its way; then wait the delay its answer asks for. A server without /live (404)
    is not asked again. */
function LiveFeedPoll() {
  LiveFeed.timer = null;
  if (LiveFeed.busy || LiveFeed.state.missing || !LiveFeed.subs.size) return;
  LiveFeed.busy = true;
  api("/live").then(function (d) {
    const turns = (d && Array.isArray(d.turns) ? d.turns : []).filter(function (t) { return t && typeof t === "object"; });
    if (d && typeof d.now === "number") LiveFeed.skew = d.now - Date.now() / 1000;
    LiveFeedSet({ data: { turns: turns, now: d && d.now }, error: null, loading: false, missing: false });
  }, function (e) {
    LiveFeedSet({ data: LiveFeed.state.data, error: problem(e), loading: false, missing: isMissing(e) });
  }).then(function () {
    LiveFeed.busy = false;
    LiveFeed.at = Date.now();
    LiveFeedSchedule();
  });
}

function LiveFeedVisible() {
  if (document.hidden) { clearTimeout(LiveFeed.timer); LiveFeed.timer = null; return; }
  if (!LiveFeed.timer && !LiveFeed.busy) LiveFeedPoll();
}

/** The live turns: { data: { turns, now }, error, loading, missing, reload }. Every component that shows them shares
    the one poller, which runs while at least one of them is on the page. */
function LiveUseFeed() {
  const [state, setState] = useState(LiveFeed.state);
  useEffect(function () {
    LiveFeed.subs.add(setState);
    setState(LiveFeed.state);
    if (LiveFeed.subs.size === 1) {
      document.addEventListener("visibilitychange", LiveFeedVisible);
      if (Date.now() - LiveFeed.at >= 1000 || !LiveFeed.state.data) LiveFeedPoll(); else LiveFeedSchedule();
    }
    return function () {
      LiveFeed.subs.delete(setState);
      if (!LiveFeed.subs.size) {
        document.removeEventListener("visibilitychange", LiveFeedVisible);
        clearTimeout(LiveFeed.timer);
        LiveFeed.timer = null;
      }
    };
  }, []);
  return Object.assign({}, state, { reload: function () { clearTimeout(LiveFeed.timer); LiveFeed.timer = null; LiveFeedPoll(); } });
}

/** The turns of the feed that run now, newest first (the server sends them first). */
function LiveRunningTurns(feed) { return ((feed.data && feed.data.turns) || []).filter(LiveIsRunning); }

/** One key for a turn of Hermes, from a turn object or a trace line: the session and the turn id. A line without a
    turn id is a turn of its own: from a router before 0.4.0, or of a turn the router named itself (r…, m…). */
function LiveTurnKey(x) { return x.turn ? "turn:" + (x.session || "") + ":" + x.turn : "line:" + keyOf(x); }

/** A function from session id to its title in Hermes ("" when it has none, or not yet). Asks GET /sessions/titles
    for the ids it does not know, at most 100 at a time, all components together; a chat without a title is asked
    again after a minute, since Hermes titles a new chat after its first answer. */
function LiveUseTitles(ids) {
  const [, setCount] = useState(0);
  const now = Date.now();
  const want = LiveTitles.off ? [] : Array.from(new Set(ids.filter(function (id) {
    if (typeof id !== "string" || !LiveSessionId.test(id) || LiveTitles.busy[id]) return false;
    const k = LiveTitles.known[id];
    return !k || (!k.title && now - k.at > 60000);
  }))).sort().slice(0, 100);
  const key = want.join(",");
  useEffect(function () {
    function bump() { setCount(function (n) { return n + 1; }); }
    LiveTitles.subs.add(bump);
    return function () { LiveTitles.subs.delete(bump); };
  }, []);
  useEffect(function () {
    const asked = key ? key.split(",").filter(function (id) { return !LiveTitles.busy[id]; }) : [];
    if (!asked.length) return;
    asked.forEach(function (id) { LiveTitles.busy[id] = true; });
    api("/sessions/titles?ids=" + encodeURIComponent(asked.join(","))).then(function (d) {
      const got = (d && d.titles) || {};
      asked.forEach(function (id) { LiveTitles.known[id] = { title: typeof got[id] === "string" ? got[id] : "", at: Date.now() }; });
    }, function (e) {
      if (isMissing(e)) LiveTitles.off = true;  // a server before titles: the ids it is
      asked.forEach(function (id) { LiveTitles.known[id] = { title: "", at: Date.now() }; });
    }).then(function () {
      asked.forEach(function (id) { delete LiveTitles.busy[id]; });
      LiveTitles.subs.forEach(function (f) { f(); });
    });
  }, [key]);
  return function (id) { const k = LiveTitles.known[id]; return (k && k.title) || ""; };
}

/** Hermes's address of a chat: its Chat page resumes it. It keeps the profile Hermes put in the URL. */
function LiveChatHref(session) {
  const here = new URLSearchParams(location.search), next = new URLSearchParams();
  next.set("resume", session);
  if (here.get("profile")) next.set("profile", here.get("profile"));
  return basePath() + "/chat?" + next.toString();
}

/** A link to a chat in Hermes, named by its title, else "Untitled chat" as Ponytail names it, the id in its tooltip.
    A plain click stays in the app; the click does not reach a row around it. */
function LiveChatLink(props) {
  const href = LiveChatHref(props.session), title = props.title;
  return h("a", { href: href, className: "poly-link poly-live-chat" + (title ? "" : " poly-muted"),
    title: title ? title + " (session " + props.session + ")" : "Session " + props.session,
    onClick: function (e) {
      if (e.stopPropagation) e.stopPropagation();
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      navigate(href);
    } }, title || "Untitled chat");
}

/** The chat of a turn: a link to it, and its platform. */
function LiveChatOf(props) {
  return h("span", { className: "poly-live-chat-of" },
    props.session ? h(LiveChatLink, { session: props.session, title: props.title }) : h("span", { className: "poly-muted" }, "no chat id"),
    props.platform ? h("span", { className: "poly-live-platform" }, props.platform) : null);
}

/** The dashboard's language (Hermes sets it on the page), for dates and times. */
function LiveLocale() {
  const el = document.documentElement;
  return (el && el.lang) || undefined;
}

/** A time of day to the second, with the date when it is not today. */
function LiveClock(t) {
  if (typeof t !== "number") return "unknown";
  const d = new Date(t * 1000), loc = LiveLocale();
  const time = d.toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  return d.toDateString() === new Date().toDateString() ? time : d.toLocaleDateString(loc, { day: "numeric", month: "short" }) + " " + time;
}

/** The full moment, for a title. */
function LiveMoment(t) { return typeof t === "number" ? new Date(t * 1000).toLocaleString(LiveLocale(), { dateStyle: "medium", timeStyle: "medium" }) : ""; }

/** A small mark that beats while a turn runs; still, it is a filled dot next to words that say running. */
function LiveBeat() { return h("span", { className: "poly-live-beat", "aria-hidden": "true" }); }
