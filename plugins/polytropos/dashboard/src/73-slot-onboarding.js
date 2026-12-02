// --- the welcome dialog (p2-onboarding), in Hermes's overlay slot, so it opens on whichever page the dashboard shows
// first: once per profile, until it is answered. The answer lives on the server (GET and PUT /onboarding), never in the
// browser, so another browser does not ask again. Hermes's own Dialog when the SDK hands it over, else a calm panel in
// the corner that leaves the page usable. Set up opens the Setup view (58-view-onboarding.js).

const OnbLines = [
  "Polytropos picks a model for every turn: a local one on this machine, or a free cloud model through FreeLLMAPI.",
  "When a model fails or runs out of free quota, the next one in its route takes over.",
  "Recalled memories stay on this machine, and the Polytropos tab shows where each turn went.",
];
const OnbFanY = [18, 46, 74, 102, 130];  // where the models sit; the first two are local
const OnbDialog = !!(C.Dialog && C.DialogContent && C.DialogTitle && C.DialogDescription);

/** Paths fanning out from a turn to every model it may take, then the one the router picks: "of many ways". CSS draws
    it in (99-motion.css turns that off); at rest it is the whole picture. */
function OnbFan() {
  function path(y) { return "M36 74 C110 74 128 " + y + " 202 " + y; }
  return h("svg", { className: "poly-onb-fan", viewBox: "0 0 320 148", "aria-hidden": "true" },
    OnbFanY.map(function (y, i) { return h("path", { key: "p" + y, className: "poly-onb-path", d: path(y), pathLength: 1, style: { "--poly-i": i } }); }),
    h("path", { className: "poly-onb-chosen", d: path(OnbFanY[1]), pathLength: 1 }),
    h("circle", { className: "poly-onb-source", cx: 28, cy: 74, r: 8 }),
    OnbFanY.map(function (y, i) {
      return h("rect", { key: "n" + y, className: "poly-onb-node poly-onb-node-" + (i < 2 ? "local" : "cloud"), x: 202, y: y - 6, width: 12, height: 12, style: { "--poly-i": i } });
    }),
    h("text", { className: "poly-onb-fan-label", x: 224, y: 36 }, "local"),
    h("text", { className: "poly-onb-fan-label", x: 224, y: 106 }, "free cloud"),
    h("text", { className: "poly-onb-fan-label", x: 28, y: 100, textAnchor: "middle" }, "a turn"));
}

function OnbWelcome() {
  const ob = usePoll("/onboarding", 600000);
  const [closed, setClosed] = useState(false);  // answered here, or hidden after a save that failed
  const [replay, setReplay] = useState(false);  // shown again from Setup's summary: nothing to save
  const [saving, setSaving] = useState(null);   // the answer on its way: "seen" or "skipped"
  const [error, setError] = useState(null);
  const box = useRef(null);
  const open = replay || (!closed && !!ob.data && ob.data.state === "new");
  useEffect(function () {
    OnbReplay.subs.add(setReplay);
    return function () { OnbReplay.subs.delete(setReplay); };
  }, []);
  useEffect(function () { if (open && !OnbDialog && box.current) box.current.focus(); }, [open]);
  if (!open) return null;

  function hide() { setReplay(false); setClosed(true); setError(null); }
  function answer(state) {
    if (saving) return;
    if (replay) { hide(); if (state === "seen") navigate(viewHref("setup")); return; }
    setSaving(state);
    setError(null);
    OnbSave({ state: state }).then(function () {
      setSaving(null);
      hide();
      if (state === "seen") navigate(viewHref("setup"));
    }, function (e) { setSaving(null); setError(problem(e)); });
  }
  function dismiss() { if (error) hide(); else answer("skipped"); }  // Escape and the close button count as Later

  const subtitle = h("p", { className: "poly-onb-eyebrow" }, "Greek for “of many ways”");
  const lines = OnbLines.map(function (line, i) { return h("span", { key: i, className: "poly-onb-line", style: { "--poly-i": i } }, line); });
  const after = [
    h("p", { key: "note", className: "poly-muted poly-onb-note" }, "The checklist stays under Setup in the Polytropos tab."),
    error ? h("p", { key: "error", className: "poly-onb-error", role: "alert" }, "Could not save your answer: " + error + ". Close hides this until the page loads again.") : null];
  const buttons = [
    h(Button, { key: "setup", variant: "primary", disabled: !!saving, onClick: function () { answer("seen"); } }, saving === "seen" ? "Saving…" : "Set up"),
    h(Button, { key: "later", variant: "ghost", disabled: !!saving, onClick: function () { answer("skipped"); } }, saving === "skipped" ? "Saving…" : "Later"),
    error ? h(Button, { key: "close", variant: "ghost", onClick: hide }, "Close") : null];

  if (OnbDialog) {
    return h(C.Dialog, { open: true, onOpenChange: function (next) { if (!next) dismiss(); } },
      h(C.DialogContent, { className: "poly poly-onb-dialog" },
        h(C.DialogHeader || "div", { className: "poly-onb-head" }, h(C.DialogTitle, { className: "poly-onb-title" }, "Welcome to Polytropos"), subtitle),
        h("div", { className: "poly-onb-welcome-body" }, h(OnbFan), h(C.DialogDescription, { className: "poly-onb-lines" }, lines), after),
        h(C.DialogFooter || "div", { className: "poly-onb-foot" }, buttons)));
  }
  return h("div", { ref: box, className: "poly poly-onb-welcome poly-onb-floating", role: "dialog", "aria-modal": "false",
    "aria-labelledby": "poly-onb-title", "aria-describedby": "poly-onb-lines", tabIndex: -1,
    onKeyDown: function (e) { if (e.key === "Escape") { e.preventDefault(); dismiss(); } } },
    h("div", { className: "poly-onb-head" },
      h("h2", { id: "poly-onb-title", className: "poly-onb-title" }, "Welcome to Polytropos"), subtitle,
      h("button", { type: "button", className: "poly-icon-btn poly-onb-close", "aria-label": "Close", onClick: dismiss }, "×")),
    h("div", { className: "poly-onb-welcome-body" }, h(OnbFan), h("div", { id: "poly-onb-lines", className: "poly-onb-lines" }, lines), after),
    h("div", { className: "poly-onb-foot" }, buttons));
}

POLY.slots.push({ slot: "overlay", Component: OnbWelcome });
