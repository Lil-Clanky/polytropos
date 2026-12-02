/* The composer's model pill reads "Polytropos · <the model that answered last>" for the router's models, its model menu
   marks the router's rows local or cloud, and "Keep this chat on this machine" switches the chat to the router's
   `local` model and back to `auto`, as the Desktop's own model menu changes a chat's model (config.set with
   --session). The Desktop keeps a pill label and a row mark until their contribution changes, so both are registered
   again whenever what they say changes. */

const DkProvider = "polytropos-router";
const DkPseudoModels = ["auto", "local", "cloud", "simple", "complex"];  // the router's models before /desktop/models answers
const DkKeep = SDK.atom({});  // runtime session id -> on or off, as this Desktop last set it
const DkNoAtom = SDK.atom(null);

function DkHostAtom(name) {
  const state = SDK.host && SDK.host.state;
  return (state && state[name]) || DkNoAtom;  // an older Desktop lacks some
}

function DkRouterModel(model, marks) {
  return !!model && (Object.keys(marks).length ? Object.prototype.hasOwnProperty.call(marks, model) : DkPseudoModels.indexOf(model) >= 0);
}

/** The model that answered the focused chat last: its live turn, else its row's /desktop/sessions answer. */
function DkLastModel() {
  const ids = ["focusedSessionId", "focusedStoredSessionId", "activeSessionId"].map((n) => DkHostAtom(n).get()).filter(Boolean);
  const t = ids.length ? DkTurnsOf(DkLive.get(), ids).find((x) => x.slot) : null;
  if (t) return DkModel(t);
  const info = DkRows.get()[DkHostAtom("focusedStoredSessionId").get()];
  return info && info.last ? modelOf(info.last) : null;
}

function DkPillLabel(p, last, marks) {
  if (!p || !DkRouterModel(p.model, marks)) return null;  // another provider's model: the Desktop's own label
  const name = last || p.model;
  return p.compact ? name : "Polytropos · " + name;
}

function DkDecorate(row, marks) {
  if (!row || row.provider !== DkProvider || !marks[row.model]) return null;
  return { badge: DkMarkWord[marks[row.model]] || marks[row.model] };
}

POLY.setup.push((ctx) => {
  let pill = null, menu = null, shown = null;
  const drop = (undo) => { if (typeof undo === "function") undo(); };
  const put = () => {
    const last = DkLastModel(), marks = DkMarks.get(), key = last + "|" + JSON.stringify(marks);
    if (key === shown || live !== ctx) return;
    shown = key;
    drop(pill);
    drop(menu);
    pill = ctx.register({ id: "model-pill", area: "composer.modelPill", data: { label: (p) => DkPillLabel(p, last, marks) } });
    menu = ctx.register({ id: "model-marks", area: "modelMenu.row", data: { decorate: (row) => DkDecorate(row, marks) } });
  };
  put();
  [DkLive, DkMarks, DkRows, DkHostAtom("focusedSessionId"), DkHostAtom("focusedStoredSessionId")]
    .forEach((store) => ctx.onDispose(store.listen(put)));
});

/** Switch a chat to the router's local model, or back to auto. */
async function DkSetKeep(sessionId, on) {
  try {
    const answer = await SDK.host.request("config.set", { session_id: sessionId, key: "model",
                                                          value: (on ? "local" : "auto") + " --provider " + DkProvider + " --session" });
    if (answer && answer.confirm_required) {
      SDK.host.notify({ kind: "info", title: "Polytropos", message: (answer.confirm_message || "Hermes asks to confirm this change.")
        + " Choose the model in the model menu to go ahead." });
      return;
    }
    DkKeep.set(Object.assign({}, DkKeep.get(), { [sessionId]: on }));
    if (answer && answer.deferred) {
      SDK.host.notify({ kind: "info", title: "Polytropos", message: on ? "This chat stays on this machine from its next turn."
        : "Polytropos picks the model for this chat again from its next turn." });
    }
  } catch (error) {
    SDK.host.notify({ kind: "error", title: "Polytropos", message: "The chat's model could not be changed: " + String((error && error.message) || error) });
  }
}

function DkKeepLocal() {
  const s = DkSession(), lv = SDK.useValue(DkLive), keep = SDK.useValue(DkKeep), marks = SDK.useValue(DkMarks);
  const focused = SDK.useValue(DkHostAtom("focusedSessionId")), model = SDK.useValue(DkHostAtom("model"));
  const [busy, setBusy] = useState(false);
  if (!s.sessionId || !SDK.host || typeof SDK.host.request !== "function") return null;  // a fresh draft has no chat yet
  const turn = DkTurnsOf(lv, [s.sessionId, s.storedSessionId].filter(Boolean))[0];
  const mine = focused === s.sessionId && DkRouterModel(model, marks);
  if (!turn && !mine) return null;  // a chat that is not on the router
  const on = s.sessionId in keep ? keep[s.sessionId] : mine ? model === "local" : turn.model === "local";
  const none = marks.local === "none" && !on;
  return h("button", { type: "button", className: "poly-dk-toggle", "aria-pressed": on ? "true" : "false",
    disabled: busy || none,
    title: none ? "The routes hold no model on this machine. Add one in the web dashboard's Models view."
      : on ? "This chat stays on this machine. Press to let Polytropos pick local or cloud again."
        : "Keep this chat on this machine: Polytropos then uses only local models for it.",
    onClick: async () => { setBusy(true); await DkSetKeep(s.sessionId, !on); setBusy(false); } },
    h("span", { className: "poly-dk-dot " + (on ? "poly-dk-local" : "poly-dk-muted"), "aria-hidden": "true" }),
    "Keep on this machine");
}

POLY.composer.push({ id: "keep-local", area: "composer.actions", order: 50, render: () => h(DkKeepLocal) });
