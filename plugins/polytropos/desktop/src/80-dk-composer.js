/* The model pill, the model menu and "Keep on this machine". The pill reads "Polytropos · <the model that answered
   last>" for a chat on the router, the model menu marks the router's rows local or cloud, and the toggle switches a
   chat to the router's `local` model and back to `auto` as the Desktop's own model menu changes a chat's model:
   config.set with --session, through the Desktop's confirm dialog when Hermes asks for one. The toggle sits in the
   route row above the input (45-dk-strip.js): only composer.top is told which chat its composer holds.

   What a chat runs comes from Hermes's session.info events, else from the chat's live turns. A chat with neither
   shows the Desktop's own pill and no toggle. The pill's label is asked with a model's name only, not its chat, so it
   names the model that answered only while one composer on screen runs that model on the router, and keeps the
   Desktop's own label while a composer on screen could show the same name from another provider. The Desktop keeps a
   pill label and a row mark until their contribution changes, so both are registered again when what they say does. */

const DkProvider = "polytropos-router";
const DkChats = SDK.atom({});     // runtime session id -> { model, provider }, as Hermes's last session.info said
const DkKeep = SDK.atom({});      // runtime session id -> { on, at, ids }: what this Desktop set, until Hermes says more
const DkOnScreen = SDK.atom([]);  // the composers on screen: { sessionId, storedSessionId }, from their route rows

/** What a composer's chat runs: { model, router }, model null while its turn has not decided; null when nothing
    says (a fresh draft, or a chat without an event or a turn since the plugin started). */
function DkChatOn(s, chats, lv, keep) {
  const kept = s.sessionId ? keep[s.sessionId] : null;
  if (kept) return { model: kept.on ? "local" : "auto", router: true };
  const info = s.sessionId ? chats[s.sessionId] : null;
  if (info) return { model: info.model, router: info.provider === DkProvider };
  const ids = [s.sessionId, s.storedSessionId].filter(Boolean);
  const turns = ids.length ? DkTurnsOf(lv, ids) : [];
  const decided = turns.find((t) => t.model);
  return turns.length ? { model: decided ? decided.model : null, router: true } : null;
}

/** The model that answered a chat last: its newest live turn's, else its row's /desktop/sessions answer. */
function DkLastOf(s, lv, rows) {
  const ids = [s.sessionId, s.storedSessionId].filter(Boolean);
  const t = ids.length ? DkTurnsOf(lv, ids).find((x) => x.slot) : null;
  if (t) return DkModel(t);
  const info = s.storedSessionId ? rows[s.storedSessionId] : null;
  return info && info.last ? modelOf(info.last) : null;
}

/** The pill's words for each router model that a composer on screen runs. */
function DkPillWords(screen, chats, lv, rows, keep) {
  const by = {}, words = {}, seen = new Set();
  for (const s of screen) {
    const id = s.sessionId + " " + s.storedSessionId;
    if (seen.has(id)) continue;  // one chat in two composers is one chat
    seen.add(id);
    const on = DkChatOn(s, chats, lv, keep);
    if (!on || !on.model) return {};  // its pill can show a router model's name that is not its router's
    (by[on.model] = by[on.model] || []).push(on.router ? s : null);
  }
  Object.keys(by).forEach((model) => {
    const list = by[model];
    if (list.indexOf(null) < 0) words[model] = (list.length === 1 && DkLastOf(list[0], lv, rows)) || model;
  });
  return words;
}

function DkPillLabel(p, words) {
  if (!p || typeof p.model !== "string" || !Object.prototype.hasOwnProperty.call(words, p.model)) return null;
  return p.compact ? words[p.model] : "Polytropos · " + words[p.model];
}

function DkDecorate(row, marks) {
  if (!row || row.provider !== DkProvider || !marks[row.model]) return null;
  return { badge: DkMarkWord[marks[row.model]] || marks[row.model] };
}

function DkForget(store, id) {
  if (!(id in store.get())) return;
  const next = Object.assign({}, store.get());
  delete next[id];
  store.set(next);
}

POLY.setup.push((ctx) => {
  let pill = null, menu = null, shown = null;
  const drop = (undo) => { if (typeof undo === "function") undo(); };
  const put = () => {
    if (live !== ctx) return;
    const words = DkPillWords(DkOnScreen.get(), DkChats.get(), DkLive.get(), DkRows.get(), DkKeep.get());
    const marks = DkMarks.get(), key = JSON.stringify([words, marks]);
    if (key === shown) return;
    shown = key;
    drop(pill);
    drop(menu);
    pill = ctx.register({ id: "model-pill", area: "composer.modelPill", data: { label: (p) => DkPillLabel(p, words) } });
    menu = ctx.register({ id: "model-marks", area: "modelMenu.row", data: { decorate: (row) => DkDecorate(row, marks) } });
  };
  const anew = () => { DkChats.set({}); DkKeep.set({}); };
  anew();
  ctx.onDispose(anew);
  ctx.onDispose(SDK.host.state.profile.listen(anew));
  ctx.onDispose(SDK.host.state.connectionId.listen(anew));
  if (typeof ctx.onEvent === "function") {
    ctx.onEvent("session.info", (event) => {
      const p = event && event.payload, sid = event && event.session_id;
      if (live !== ctx || !sid || !p || typeof p.model !== "string" || typeof p.provider !== "string") return;
      const old = DkChats.get()[sid];
      if (!old || old.model !== p.model || old.provider !== p.provider) {
        DkChats.set(Object.assign({}, DkChats.get(), { [sid]: { model: p.model, provider: p.provider } }));
      }
      DkForget(DkKeep, sid);  // Hermes says what the chat runs now
    });
  }
  ctx.onDispose(DkLive.listen((lv) => {  // a turn that started after the switch says what the chat runs now
    const keep = DkKeep.get();
    Object.keys(keep).forEach((sid) => {
      if (DkTurnsOf(lv, keep[sid].ids).some((t) => t.model && (t.started || 0) > keep[sid].at)) DkForget(DkKeep, sid);
    });
  }));
  put();
  [DkLive, DkMarks, DkRows, DkChats, DkKeep, DkOnScreen].forEach((store) => ctx.onDispose(store.listen(put)));
});

/** Switch a chat to the router's local model, or back to auto. */
async function DkSetKeep(chat, on) {
  const params = { session_id: chat.sessionId, key: "model",
                   value: (on ? "local" : "auto") + " --provider " + DkProvider + " --session" };
  try {
    let answer = await SDK.host.request("config.set", params);
    if (answer && answer.confirm_required) {
      if (typeof SDK.surfaceModelSwitchConfirm !== "function") {  // an older Desktop: its own model menu asks
        SDK.host.notify({ kind: "info", title: "Polytropos", message: (answer.confirm_message || "Hermes asks to confirm this change.")
          + " Choose the model in the model menu to go ahead." });
        return;
      }
      let confirmed = null;
      const applied = await SDK.surfaceModelSwitchConfirm({
        confirmMessage: answer.confirm_message, model: on ? "local" : "auto",
        failureMessage: "The chat's model could not be changed.", isStale: () => !live,
        finish: (result) => { confirmed = result; },
        requestConfirmed: () => SDK.host.request("config.set", Object.assign({}, params, { confirm_expensive_model: true })) });
      if (!applied) return;  // declined, or failed with the Desktop's own message
      answer = confirmed;
    }
    DkKeep.set(Object.assign({}, DkKeep.get(), { [chat.sessionId]: { on: on, at: DkNow(),
      ids: [chat.sessionId, chat.storedSessionId].filter(Boolean) } }));
    if (answer && answer.deferred) {
      SDK.host.notify({ kind: "info", title: "Polytropos", message: on ? "This chat stays on this machine from its next turn."
        : "Polytropos picks the model for this chat again from its next turn." });
    }
  } catch (error) {
    SDK.host.notify({ kind: "error", title: "Polytropos", message: "The chat's model could not be changed: " + String((error && error.message) || error) });
  }
}

/** The toggle for a composer's chat on the router. Without a model on this machine it stays focusable and says why. */
function DkKeepToggle(props) {
  const [busy, setBusy] = useState(false);
  const on = props.on, none = props.none && !on;
  const press = async () => {
    if (busy || none) return;
    setBusy(true);
    try { await DkSetKeep(props.chat, !on); } finally { setBusy(false); }
  };
  return h("button", { type: "button", className: "poly-dk-toggle", "aria-pressed": on ? "true" : "false",
    "aria-disabled": none ? "true" : undefined, disabled: busy,
    title: none ? "The routes hold no model on this machine. Add one in the web dashboard's Models view."
      : on ? "This chat stays on this machine. Press to let Polytropos pick local or cloud again."
        : "Keep this chat on this machine: Polytropos then uses only local models for it.",
    onClick: press },
    h("span", { className: "poly-dk-dot " + (on ? "poly-dk-local" : "poly-dk-muted"), "aria-hidden": "true" }),
    "Keep on this machine");
}
