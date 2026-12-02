/* The row right above the input, one per composer (useComposerSession), so split tiles each follow their own chat.
   While a turn runs it draws the steps left to right as the web dashboard's route map does: the route, models passed
   over (dashed), failed tries (red), and the model that answers (green on this machine, the accent in the cloud). A few
   seconds after the turn ends it folds to one line, which stays until the next turn or until it is closed. For a chat
   on the router the row ends in "Keep on this machine" (80-dk-composer.js), since composer.top is the one composer
   area that is told its chat. */

const DkFoldMs = 4000;
const DkSrWords = { skip: "Passed over: ", fail: "Failed: ", answer: "Answer from: " };
const DkNodeClass = { skip: " poly-dk-node-skip", fail: " poly-dk-node-bad", answer: " poly-dk-node-answer" };

/** The composer's chat: { sessionId (null on a fresh draft), storedSessionId }. */
function DkSession() {
  return SDK.useComposerSession ? SDK.useComposerSession() || {} : {};
}

function DkNodeList(props) {
  const nodes = props.nodes, ref = useRef(null), last = nodes[nodes.length - 1] || {};
  useLayoutEffect(() => {  // the newest step matters most: keep it in view when the row is wider than its room
    const el = ref.current;
    if (el) el.scrollLeft = el.scrollWidth;
  }, [nodes.length, last.key, last.kind, last.sub]);
  return h("div", { ref: ref, className: "poly-dk-strip", role: "list", "aria-label": props.label },
    nodes.map((n, i) => h(React.Fragment, { key: n.key },
      i ? h("span", { className: "poly-dk-link" + (n.kind === "skip" ? " poly-dk-link-skip" : ""), "aria-hidden": "true" }) : null,
      h("span", { role: "listitem", className: "poly-dk-node" + (DkNodeClass[n.kind] || "")
          + (n.local === true ? " poly-dk-node-local" : n.local === false ? " poly-dk-node-cloud" : "")
          + (props.live && i === nodes.length - 1 ? " poly-dk-node-now" : "") },
        n.local != null ? h("span", { className: "poly-dk-dot " + (n.local ? "poly-dk-local" : "poly-dk-cloud"), "aria-hidden": "true" }) : null,
        DkSrWords[n.kind] ? h("span", { className: "poly-dk-sr" }, DkSrWords[n.kind]) : null,
        h("span", null, n.title),
        n.local != null ? h("span", { className: "poly-dk-sr" }, n.local ? ", on this machine" : ", in the cloud") : null,
        n.sub ? h("span", { className: "poly-dk-node-sub" }, n.sub) : null))));
}

function DkComposerStrip() {
  const s = DkSession(), lv = SDK.useValue(DkLive), chats = SDK.useValue(DkChats), keep = SDK.useValue(DkKeep);
  const marks = SDK.useValue(DkMarks);
  const chat = { sessionId: s.sessionId || null, storedSessionId: s.storedSessionId || null };
  const ids = [chat.sessionId, chat.storedSessionId].filter(Boolean);
  const turn = ids.length ? DkTurnsOf(lv, ids)[0] || null : null;
  const mark = turn ? DkKey(turn) + "@" + turn.updated : "";
  const [folded, setFolded] = useState("");
  const [closed, setClosed] = useState("");
  const ended = DkEnded(turn);
  useEffect(() => {
    if (!ended) return undefined;
    const id = setTimeout(() => setFolded(mark), DkFoldMs);
    return () => clearTimeout(id);
  }, [mark, ended]);
  useEffect(() => {  // the model pill's label asks which chats are on screen
    const me = { sessionId: chat.sessionId, storedSessionId: chat.storedSessionId };
    DkOnScreen.set(DkOnScreen.get().concat([me]));
    return () => DkOnScreen.set(DkOnScreen.get().filter((x) => x !== me));
  }, [chat.sessionId, chat.storedSessionId]);
  const on = DkChatOn(chat, chats, lv, keep);
  const toggle = on && on.router && on.model && chat.sessionId && SDK.host && typeof SDK.host.request === "function"
    ? h(DkKeepToggle, { chat: chat, on: on.model === "local", none: marks.local === "none" }) : null;
  let route = null;
  if (turn && ended && (folded === mark || DkNow() - turn.updated > DkFoldMs / 1000)) {
    const sum = DkSummary(turn);
    route = closed === DkKey(turn) ? null : h("div", { className: "poly-dk-summary", role: "status" },
      h("span", { className: "poly-dk-dot poly-dk-" + sum.tone, "aria-hidden": "true" }),
      h("span", null, "Polytropos: " + sum.text),
      h("button", { type: "button", "aria-label": "Hide this route summary", onClick: () => setClosed(DkKey(turn)) }, "×"));
  } else if (turn) {
    const nodes = DkTurnNodes(turn);
    route = h(React.Fragment, null,
      h("span", { className: "poly-dk-sr", role: "status" }, "Polytropos: " + DkPhaseText(turn)),  // said once per step
      nodes.length ? h(DkNodeList, { nodes: nodes, live: turn.running === true, label: "Route of this turn" })
        : h("div", { className: "poly-dk-summary" }, "Polytropos: " + DkPhaseText(turn)));
  }
  if (!route && !toggle) return null;
  return h("div", { className: "poly-dk-top" }, h("div", { className: "poly-dk-top-route" }, route), toggle);
}

POLY.composer.push({ id: "route", area: "composer.top", order: 10, render: () => h(DkComposerStrip) });
