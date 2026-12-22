// --- the UI kit, part 1: Hermes's own components from the SDK, so the tab looks like the pages around it. Each one
// falls back to a plain element with a poly class when this Hermes does not hand it to plugins.

const C = SDK.components || {};

/** A plain element that stands in for a missing SDK component, with the fallback's own class. */
function plain(tag, className) {
  return function Plain(props) {
    return h(tag, Object.assign({}, props, { className: className + (props.className ? " " + props.className : "") }));
  };
}

const CardFrame = C.Card || plain("div", "poly-card-plain");
const CardHeader = C.CardHeader || plain("div", "poly-card-head-plain");
const CardTitle = C.CardTitle || plain("h3", "poly-card-title-plain");
const CardContent = C.CardContent || plain("div", "poly-card-content-plain");
const Input = C.Input || plain("input", "poly-input");
const Label = C.Label || plain("label", "poly-label");
const Separator = C.Separator || plain("hr", "poly-separator");
const TabsList = C.TabsList || plain("div", "poly-tabs-plain");

/** Hermes's square card: `title` and `extra` (a control on the right) in its header, `children` in its body. With
    `label` it is a named region. It takes the theme's --component-card-* looks. */
function Card(props) {
  return h(CardFrame, { className: "poly-card" + (props.className ? " " + props.className : ""), style: props.style,
    role: props.label ? "region" : undefined, "aria-label": props.label },
    props.title ? h(CardHeader, { className: "poly-card-head" },
      h(CardTitle, { className: "poly-card-title" }, props.title), props.extra || null) : null,
    h(CardContent, { className: "poly-card-body" }, props.children));
}

const BADGE_TONES = { ok: "success", local: "success", warn: "warning", bad: "destructive", cloud: "secondary", plain: "outline",
  "level-none": "outline", "level-lean": "success", "level-full": "warning" };

/** A short status word. tone: ok, local, warn, bad, cloud or plain. Its text colour is mixed for 4.5:1 on every theme. */
function Badge(props) {
  const tone = props.tone || "plain";
  const className = "poly-badge poly-tone-" + tone + (props.className ? " " + props.className : "");
  if (C.Badge) return h(C.Badge, { tone: BADGE_TONES[tone] || "outline", className: className, title: props.title }, props.children);
  return h("span", { className: "poly-pill poly-pill-" + tone + " " + className, title: props.title }, props.children);
}
const Pill = Badge;  // the older name, kept by the views that keep their code

/** Hermes's button, small. variant: "outline" (the default), "primary", "ghost" or "danger". Every other prop goes to
    the button; a poly-ghost class still means ghost. */
function Button(props) {
  const variant = props.variant || (/\bpoly-ghost\b/.test(props.className || "") ? "ghost" : "outline");
  const rest = Object.assign({ type: "button" }, props);
  delete rest.variant;
  delete rest.size;
  if (C.Button) {
    return h(C.Button, Object.assign(rest, { size: props.size || "sm", outlined: variant === "outline", ghost: variant === "ghost",
      destructive: variant === "danger", className: "poly-button" + (props.className ? " " + props.className : "") }));
  }
  return h("button", Object.assign(rest, { className: "poly-btn poly-btn-" + variant + (props.className ? " " + props.className : "") }));
}

/** One tab of a TabsList: Hermes's underlined tab. `active` marks the current one. */
function TabsTrigger(props) {
  if (C.TabsTrigger) return h(C.TabsTrigger, props);
  const rest = Object.assign({ type: "button" }, props);
  delete rest.active;
  delete rest.value;
  return h("button", Object.assign(rest, { className: "poly-tab" + (props.active ? " poly-tab-on" : "") + (props.className ? " " + props.className : "") }));
}

/** A native select with a name. Hermes's own Select names its button by the chosen value only and takes no
    aria-label, so the kit keeps the native one, styled alike. options: values or [value, text] pairs; `placeholder`
    adds a first option with the value "". */
function Select(props) {
  const options = (props.placeholder != null ? [["", props.placeholder]] : []).concat(props.options || []);
  return h("select", { id: props.id, className: "poly-input poly-select" + (props.className ? " " + props.className : ""),
    value: props.value == null ? "" : props.value, disabled: props.disabled,
    "aria-label": props.label, "aria-describedby": props["aria-describedby"],
    onChange: function (e) { props.onChange(e.target.value); } },
    options.map(function (o) {
      const v = Array.isArray(o) ? o[0] : o, text = Array.isArray(o) ? o[1] : o;
      return h("option", { key: v, value: v }, text);
    }));
}

/** Hermes's checkbox: checked, onChange(boolean), label. */
function Checkbox(props) {
  if (C.Checkbox) {
    return h(C.Checkbox, { id: props.id, checked: !!props.checked, disabled: props.disabled, "aria-label": props.label,
      onCheckedChange: function (v) { props.onChange(v === true); } });
  }
  return h("input", { id: props.id, type: "checkbox", className: "poly-checkbox", checked: !!props.checked, disabled: props.disabled,
    "aria-label": props.label, onChange: function (e) { props.onChange(e.target.checked); } });
}

/** Hermes's confirmation dialog, else an inline alertdialog with the same props: open, title, description,
    confirmLabel, cancelLabel, destructive, onConfirm, onCancel. */
function ConfirmDialog(props) {
  if (!props.open) return null;
  if (C.ConfirmDialog) return h(C.ConfirmDialog, props);
  return h("div", { className: "poly-ask", role: "alertdialog", "aria-label": props.title },
    h("p", null, h("strong", null, props.title), props.description ? " " + props.description : ""),
    h("div", { className: "poly-save-row" },
      h(Button, { variant: props.destructive ? "danger" : "primary", onClick: props.onConfirm }, props.confirmLabel || "Confirm"),
      h(Button, { variant: "ghost", onClick: props.onCancel }, props.cancelLabel || "Cancel")));
}

// Toasts: a ToastHost in the overlay slot on every Hermes page (Page keeps its own, for a page rendered alone);
// notify(text, "success" | "error") shows in the newest one mounted.
const toaster = { hosts: [], pending: null };

function notify(text, type) {
  const show = toaster.hosts[toaster.hosts.length - 1];
  if (show) show(text, type || "success"); else toaster.pending = [text, type || "success"];  // a slot that mounts before the host
}

/** Hermes's useToast, else the same thing here: { toast, showToast(message, type) }, gone after 3 s. */
function useFallbackToast() {
  const [toast, setToast] = useState(null);
  const timer = useRef(null);
  useEffect(function () { return function () { clearTimeout(timer.current); }; }, []);
  const showToast = useCallback(function (text, type) {
    clearTimeout(timer.current);
    setToast({ message: text, type: type });
    timer.current = setTimeout(function () { setToast(null); }, 3000);
  }, []);
  return { toast: toast, showToast: showToast };
}
const useToast = (SDK.hooks && SDK.hooks.useToast) || useFallbackToast;

function ToastHost() {
  const t = useToast();
  useEffect(function () {
    toaster.hosts.push(t.showToast);
    if (toaster.pending) { t.showToast(toaster.pending[0], toaster.pending[1]); toaster.pending = null; }
    return function () { const i = toaster.hosts.indexOf(t.showToast); if (i >= 0) toaster.hosts.splice(i, 1); };
  }, [t.showToast]);
  if (C.Toast) return h(C.Toast, { toast: t.toast });
  return t.toast ? h("div", { className: "poly poly-toast poly-toast-" + t.toast.type, role: "status", "aria-live": "polite" }, t.toast.message) : null;
}
POLY.slots.push({ slot: "overlay", Component: ToastHost });  // every Hermes page, the tab included
