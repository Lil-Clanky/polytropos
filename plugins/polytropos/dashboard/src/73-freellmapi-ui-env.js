// --- the card on Hermes's Keys page (slot env:top) for FREELLMAPI_API_KEY (freellmapi-ui) [111]: what the key is,
// whether this profile has one FreeLLMAPI accepts, and Connect, which fetches it from FreeLLMAPI and saves it. The
// card never shows the key.

/** The key's state from /status's FreeLLMAPI card: { dot, word, text, connect }. */
function FlKeyState(fl) {
  const hl = fl.health, state = hl && hl.state;
  const down = fl.running === false || ["not_installed", "not_running", "port_moved"].indexOf(state) >= 0;
  if (!fl.key) {
    return { dot: "warn", word: "Not set", connect: true, text: "This profile has no FREELLMAPI_API_KEY, so cloud turns and the classifier fail." +
      (down ? " Start FreeLLMAPI first, then Connect." : "") };
  }
  if (state === "key_refused") return { dot: "bad", word: "Refused", connect: true, text: "FreeLLMAPI refused this key: it was changed or made anew there." };
  if (state === "client_profile_key") return { dot: "warn", word: "Client key", connect: true, text: "This is a client key: turns work, but quota and usage need the unified key." };
  if (down) return { dot: "off", word: "Not checked", text: "The key is set. FreeLLMAPI is not running, so Polytropos cannot check it now." };
  if (hl && hl.unified_key === true) return { dot: "ok", word: "Accepted", text: "The key is set and FreeLLMAPI accepts it as its unified key." };
  return { dot: "off", word: "Set", text: "The key is set. Polytropos could not check it against FreeLLMAPI just now." };
}

function FlEnvCard() {
  const st = usePoll("/status", 30000), fl = st.data && st.data.freellmapi;
  const shown = fl ? FlKeyState(fl) : null;
  const actions = FlUseActions(!(shown && shown.connect));
  const [checking, setChecking] = useState(false);
  if (!st.data && !st.error) return null;  // as Hermes's own cards: nothing until there is something to say
  const fix = fl && fl.health && fl.health.fix;
  function again() {  // a fresh check: the server forgets its cached one first (an older server has no such route)
    setChecking(true);
    FlSend("POST", "/freellmapi/check").catch(function () { return null; })
      .then(function () { return st.reload(); }).then(function () { setChecking(false); });
  }
  return h("div", { className: "poly poly-slot" }, h(Card, { title: "FreeLLMAPI key", className: "poly-fl-env", label: "FreeLLMAPI key",
    extra: shown ? h(Badge, { tone: shown.dot === "off" ? "plain" : shown.dot }, shown.word) : null },
    h("p", { className: "poly-muted" }, "FREELLMAPI_API_KEY is FreeLLMAPI's unified key. The Polytropos router uses it for the free cloud models, the classifier, quota and usage. Connect fetches it from FreeLLMAPI and saves it in this profile, so there is nothing to copy. Provider keys, such as Groq's or Google's, go into FreeLLMAPI on Polytropos's FreeLLMAPI page, not here."),
    !fl ? h(ErrorState, { error: st.error || "This server sends no FreeLLMAPI card.", title: "Could not read the key's state", onRetry: st.reload }) : null,
    shown ? h("div", { className: "poly-fl-env-state", role: "status" }, h(StatusDot, { state: shown.dot }), h("span", null, shown.text)) : null,
    shown ? h("div", { className: "poly-fl-env-actions" },
      shown.connect ? h(FlAction, { id: "freellmapi.connect", label: fix && fix.action === "freellmapi.connect" ? fix.label : "Connect", actions: actions }) : null,
      h(Button, { variant: shown.connect ? "ghost" : "outline", onClick: again, disabled: checking, "aria-busy": checking },
        checking ? "Checking…" : "Check again"),
      h(ViewLink, { view: "freellmapi" }, "Open FreeLLMAPI in Polytropos ", h(Icon, { name: "arrow" }))) : null));
}

POLY.slots.push({ slot: "env:top", Component: FlEnvCard });
