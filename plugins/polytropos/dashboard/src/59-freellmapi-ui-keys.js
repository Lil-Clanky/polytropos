// --- FreeLLMAPI's providers and the key helper (freellmapi-ui). The provider checklist and the key words reuse
// FreeLLMAPI's wording and logic (its MIT notice is in 58-freellmapi-ui-view.js). A key goes from the field to
// plugin_api.py and on to FreeLLMAPI only: the field clears as it is sent, and no answer, toast or row holds a key.

const FlPicks = ["google", "groq", "openrouter", "cloudflare", "zhipu", "cohere", "nvidia"];  // good first providers [68]
const FlKeyTone = { healthy: "ok", rate_limited: "warn", invalid: "bad", error: "bad" };
const FlKeyWord = { healthy: "healthy", rate_limited: "rate-limited", invalid: "invalid", error: "error", unknown: "unchecked" };

/** What a provider may do with prompts, as words: logs, trains, human review. `note` adds its own sentence. */
function FlPrivacy(props) {
  const pr = props.privacy;
  if (!pr) return null;
  const marks = [pr.logs ? "logs" : null, pr.trains ? "trains" : null, pr.human_review ? "human review" : null].filter(Boolean);
  if (!marks.length && !props.note) return null;
  return h("span", { className: "poly-fl-privacy" },
    h("span", { className: "poly-sr" }, "Privacy: "),
    marks.map(function (m) { return h(Badge, { key: m, tone: "warn", title: pr.note }, m); }),
    props.note && pr.note ? h("span", { className: "poly-fl-privacy-note" }, pr.note) : null);
}

/** A provider's switch: all its keys on or off in FreeLLMAPI. Turning on one that logs, trains on or lets people
    read prompts asks first, in its own words. */
function FlToggle(props) {
  const x = props.provider;
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const pr = x.privacy, risky = !!(pr && (pr.logs || pr.trains || pr.human_review));
  function run(on) {
    setAsking(false);
    setBusy(true);
    FlSend("POST", "/freellmapi/providers/" + encodeURIComponent(x.platform), { enabled: on }).then(function () {
      setBusy(false);
      notify(x.name + (on ? " is on" : " is off"), "success");
      FlReload();
    }, function (e) { setBusy(false); notify(x.name + ": " + FlProblem(e), "error"); });
  }
  return h("span", { className: "poly-fl-toggle" },
    h(Switch, { id: props.id, on: !!x.enabled, disabled: busy || props.disabled, label: "Use " + x.name,
      onChange: function (on) { if (on && risky) setAsking(true); else run(on); } }),
    h("span", { className: "poly-muted", "aria-hidden": "true" }, x.enabled ? "on" : "off"),
    h(ConfirmDialog, { open: asking, title: "Turn on " + x.name + "?", description: pr ? pr.note : "",
      confirmLabel: "Turn on", cancelLabel: "Cancel", onConfirm: function () { run(true); }, onCancel: function () { setAsking(false); } }));
}

const FlFocusable = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";

/** The panel's keys: Escape closes it, unless it comes from a question inside it (its Cancel answers that), and Tab
    stays inside it. */
function FlPanelKey(e, box, onClose) {
  const asked = e.target && e.target.closest && e.target.closest(".poly-ask, [role='alertdialog']");
  if (e.key === "Escape" && !asked) { e.stopPropagation(); onClose(); return; }
  if (e.key !== "Tab" || !box || !box.querySelectorAll) return;
  const items = Array.prototype.slice.call(box.querySelectorAll(FlFocusable));
  const first = items[0], last = items[items.length - 1], at = document.activeElement;
  if (!items.length) e.preventDefault();
  else if (e.shiftKey && (at === first || at === box)) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
}

/** Hermes's dialog when this Hermes hands it to plugins (read at render time), else a panel in the page with the same
    props: open, title, description, footer, onClose. Both close on Escape; the panel keeps Tab inside, takes the
    focus and gives it back, to the providers when its opener is gone. */
function FlDialog(props) {
  const panel = useRef(null);
  useEffect(function () {
    if (!props.open || C.Dialog || !panel.current) return undefined;
    const before = document.activeElement;
    if (panel.current.focus) panel.current.focus();
    return function () {
      const back = before && before.isConnected ? before : document.getElementById && document.getElementById("poly-fl-providers");
      if (back && back.focus) back.focus();
    };
  }, [props.open]);
  if (!props.open) return null;
  const body = h("div", { className: "poly-fl-dialog-body" }, props.children);
  if (C.Dialog && C.DialogContent && C.DialogTitle) {
    const Header = C.DialogHeader || "div", Footer = C.DialogFooter || "div", Description = C.DialogDescription || "p";
    return h(C.Dialog, { open: true, onOpenChange: function (on) { if (!on) props.onClose(); } },
      h(C.DialogContent, { className: "poly-fl-dialog" },
        h("div", { className: "poly poly-fl-dialog-inner" },
          h(Header, { className: "poly-fl-dialog-head" }, h(C.DialogTitle, null, props.title), h(Description, null, props.description)),
          body,
          h(Footer, { className: "poly-fl-dialog-foot" }, props.footer))));
  }
  return h("div", { ref: panel, className: "poly-fl-panel", role: "dialog", "aria-labelledby": "poly-fl-dialog-title",
    "aria-describedby": "poly-fl-dialog-desc", tabIndex: -1, onKeyDown: function (e) { FlPanelKey(e, panel.current, props.onClose); } },
    h("div", { className: "poly-fl-dialog-head" },
      h("h3", { id: "poly-fl-dialog-title", className: "poly-fl-dialog-title" }, props.title),
      h("p", { id: "poly-fl-dialog-desc", className: "poly-muted" }, props.description)),
    body,
    h("div", { className: "poly-fl-dialog-foot" }, props.footer));
}

/** The sign-in to FreeLLMAPI's dashboard, for the key helper. The password goes to FreeLLMAPI through the server and
    leaves the field as it is sent; Polytropos keeps the session, never the password. */
function FlSignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  function submit(e) {
    if (e && e.preventDefault) e.preventDefault();
    if (busy || !email.trim() || !password) return;
    const secret = password;
    setPassword("");
    setBusy(true);
    setError(null);
    FlSend("POST", "/freellmapi/sign-in", { email: email.trim(), password: secret }).then(function () {
      setBusy(false);
      notify("Signed in to FreeLLMAPI", "success");
      FlReload();
    }, function (err) { setBusy(false); setError(FlProblem(err)); });
  }
  return h("form", { className: "poly-fl-signin", onSubmit: submit, "aria-label": "Sign in to FreeLLMAPI's dashboard" },
    h("div", { className: "poly-fl-field" }, h(Label, { htmlFor: "poly-fl-email" }, "Email"),
      h(Input, { id: "poly-fl-email", type: "email", autoComplete: "username", value: email, disabled: busy,
        onChange: function (e) { setEmail(e.target.value); } })),
    h("div", { className: "poly-fl-field" }, h(Label, { htmlFor: "poly-fl-password" }, "Password"),
      h(Input, { id: "poly-fl-password", type: "password", autoComplete: "current-password", value: password, disabled: busy,
        onChange: function (e) { setPassword(e.target.value); } })),
    h("div", { className: "poly-fl-form-row" },
      h(Button, { type: "submit", variant: "primary", disabled: busy || !email.trim() || !password, "aria-busy": busy },
        busy ? "Signing in…" : "Sign in")),
    error ? h("p", { className: "poly-action-error", role: "alert" }, error) : null);
}

/** Why the key helper cannot reach FreeLLMAPI's dashboard API, and the way on. */
function FlSession(props) {
  const d = props.data, links = props.links;
  return h("div", { className: "poly-notes poly-fl-session", role: "status" },
    h("p", null, d.reason || "FreeLLMAPI's dashboard did not answer."),
    d.session === "sign_in_needed" ? h(FlSignIn) : null,
    d.session === "setup_needed" && links ? (links.away ? h(FlAway)
      : h("p", null, h(FlOut, { href: links.dashboard, label: "Create the account in FreeLLMAPI's dashboard (opens in a new tab)" }, "Create the account in FreeLLMAPI's dashboard"))) : null);
}

/** The key helper of one provider: where to sign up, what is free and what trips people up, what it does with
    prompts, its keys with a test each, its switch, and a field for a new key. */
function FlKeyDialog(props) {
  const x = props.provider, d = props.data, ready = d.available === true;
  const [key, setKey] = useState("");
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(null);  // "add", "added" (testing the new key) or "test:<id>"
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [asking, setAsking] = useState(false);  // the privacy question before a no-key use
  const pr = x.privacy, risky = !!(pr && (pr.logs || pr.trains || pr.human_review));
  function add(e) {
    if (e && e.preventDefault) e.preventDefault();
    const typed = key.trim();
    if (busy || (!typed && !x.keyless)) return;
    if (!typed && risky) setAsking(true);  // as the switch: turning on a provider that logs prompts asks first
    else send(typed);
  }
  function send(typed) {
    const name = label.trim();
    setAsking(false);
    setKey("");  // the key leaves the field as it is sent
    setBusy("add");
    setError(null);
    setNotice(null);
    const body = Object.assign({ platform: x.platform }, typed ? { key: typed } : {}, name ? { label: name } : {});
    FlSend("POST", "/freellmapi/keys", body).then(function (res) {
      setLabel("");
      setNotice(res && res.notice ? res.notice : null);
      FlReload();
      if (typed && res && res.id != null) { test({ id: res.id }, true); return; }  // paste, then FreeLLMAPI's own test
      setBusy(null);
      notify(typed ? "Key added" : x.name + " works without a key now", "success");
    }, function (err) { setBusy(null); setError(FlProblem(err)); });
  }
  function test(k, added) {
    setBusy(added ? "added" : "test:" + k.id);
    setError(null);
    FlSend("POST", "/freellmapi/keys/" + encodeURIComponent(k.id) + "/test").then(function (res) {
      setBusy(null);
      const word = FlKeyWord[res.status] || res.status || "tested";
      notify((added ? "Key added" : k.label || "Key " + k.id) + ": " + word, res.status === "healthy" ? "success" : "error");
      FlReload();
    }, function (err) { setBusy(null); setError((added ? "Key added, but its test failed: " : "") + FlProblem(err)); });
  }
  const keyId = "poly-fl-key-" + x.platform, labelId = "poly-fl-label-" + x.platform, hintId = "poly-fl-key-hint-" + x.platform;
  const keys = x.keys || [];
  const description = x.free_tier ? "Free tier: " + x.free_tier + "." : x.keyless ? "Works without a key." : x.configured ? plural(x.key_count, "key") + " in FreeLLMAPI." : "No key added yet.";
  return h(FlDialog, { open: true, title: x.name, description: description, onClose: props.onClose,
    footer: h(Button, { variant: "ghost", onClick: props.onClose }, "Close") },
    h("div", { className: "poly-fl-badges" },
      x.keyless ? h(Badge, { tone: "ok" }, "no key needed") : null,
      x.free === false ? h(Badge, { tone: "warn" }, x.retired ? "retired" : "no free use") : null,
      x.off_by_default ? h(Badge, { tone: "plain" }, "off by default") : null,
      h(FlPrivacy, { privacy: x.privacy })),
    x.key_help ? h("p", { className: "poly-fl-help" }, x.key_help) : null,
    x.privacy && x.privacy.note ? h("p", { className: "poly-notes poly-fl-privacy-text" }, x.privacy.note) : null,
    x.signup_url ? h("p", { className: "poly-fl-links" },
      h(FlOut, { href: x.signup_url, label: "Open " + x.name + " to create an account and get a key (opens in a new tab)" },
        "Open " + x.name + " to create an account and get a key")) : null,
    !ready ? h("p", { className: "poly-muted poly-fl-note" }, d.session === "sign_in_needed"
      ? "To add or test keys here, close this and sign in to FreeLLMAPI under Providers first."
      : "Adding and testing keys needs FreeLLMAPI's dashboard. " + (d.reason || "It did not answer.")) : null,
    ready && keys.length ? h(Section, { title: "Keys", extra: x.configured ? h(FlToggle, { provider: x, id: "poly-fl-dialog-switch" }) : null },
      h("ul", { className: "poly-fl-keys" }, keys.map(function (k) {
        const word = FlKeyWord[k.status] || k.status || "unchecked", testing = busy === "test:" + k.id;
        return h("li", { key: k.id, className: "poly-fl-key" },
          h("span", { className: "poly-fl-key-name" }, k.label || (k.keyless ? "No key" : "Key " + k.id)),
          h(Badge, { tone: FlKeyTone[k.status] || "plain" }, word),
          k.enabled === false ? h(Badge, { tone: "plain" }, "off") : null,
          h("span", { className: "poly-muted poly-fl-key-when" }, k.last_checked_at ? "checked " + FlWhen(k.last_checked_at) : "never checked"),
          h(Button, { onClick: function () { test(k); }, disabled: !!busy, "aria-busy": testing,
            "aria-label": (testing ? "Testing " : "Test ") + (k.label || "key " + k.id) }, testing ? "Testing…" : "Test"),
          k.last_error ? h("p", { className: "poly-fl-key-error" }, k.last_error) : null);
      }))) : null,
    ready ? h("form", { className: "poly-fl-add", onSubmit: add, "aria-label": "Add a key for " + x.name },
      h("div", { className: "poly-fl-field" }, h(Label, { htmlFor: keyId }, x.keyless ? "Key (optional)" : "Key"),
        h(Input, { id: keyId, type: "password", value: key, placeholder: "paste key here", autoComplete: "off", spellCheck: false,
          autoCapitalize: "off", "data-1p-ignore": "true", "data-lpignore": "true", "aria-describedby": hintId, disabled: busy === "add",
          onChange: function (e) { setKey(e.target.value); } })),
      h("p", { id: hintId, className: "poly-muted poly-fl-note" }, x.keyless
        ? "Optional: leave blank for the anonymous free tier (rate-limited per IP), or paste your own key to use your account."
        : "The key goes to FreeLLMAPI only. This page never shows it again."),
      h("div", { className: "poly-fl-field" }, h(Label, { htmlFor: labelId }, "Label"),
        h(Input, { id: labelId, value: label, maxLength: 80, autoComplete: "off", disabled: busy === "add",
          onChange: function (e) { setLabel(e.target.value); } })),
      h("div", { className: "poly-fl-form-row" },
        h(Button, { type: "submit", variant: "primary", disabled: !!busy || (!key.trim() && !x.keyless), "aria-busy": busy === "add" || busy === "added" },
          busy === "add" ? "Adding…" : busy === "added" ? "Testing…" : !key.trim() && x.keyless ? "Use without a key" : "Add key"))) : null,
    h(ConfirmDialog, { open: asking, title: "Use " + x.name + " without a key?", description: pr ? pr.note : "",
      confirmLabel: "Use without a key", cancelLabel: "Cancel", onConfirm: function () { send(""); }, onCancel: function () { setAsking(false); } }),
    notice ? h("p", { className: "poly-notes poly-notes-calm poly-fl-notice", role: "status" }, notice) : null,
    error ? h("p", { className: "poly-action-error", role: "alert" }, error) : null);
}

/** FreeLLMAPI's offer of the providers that need no key: accept them all, or dismiss the offer. Accepting providers
    that log or train on prompts asks first. */
function FlKeyless(props) {
  const offer = props.offer;
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const risky = offer.filter(function (x) { return x.privacy && (x.privacy.logs || x.privacy.trains || x.privacy.human_review); });
  function choose(choice) {
    setAsking(false);
    setBusy(true);
    FlSend("POST", "/freellmapi/keyless/" + choice).then(function (res) {
      setBusy(false);
      notify(choice === "enable" ? "No-key providers on: " + ((res && res.enabled) || []).length : "Offer dismissed", "success");
      FlReload();
    }, function (e) { setBusy(false); notify(FlProblem(e), "error"); });
  }
  return h(Section, { title: "No-key providers available (" + FlNum(offer.length) + ")", className: "poly-fl-keyless" },
    h("ul", { className: "poly-fl-offer" }, offer.map(function (x) {
      return h("li", { key: x.platform }, h("strong", null, x.name), " ", h("span", { className: "poly-muted" }, "no key needed"),
        " ", h(FlPrivacy, { privacy: x.privacy }));
    })),
    h("div", { className: "poly-fl-form-row" },
      h(Button, { variant: "primary", disabled: busy, onClick: function () { if (risky.length) setAsking(true); else choose("enable"); } }, "Enable all"),
      h(Button, { variant: "ghost", disabled: busy, onClick: function () { choose("dismiss"); } }, "Dismiss")),
    h(ConfirmDialog, { open: asking, title: "Enable all no-key providers?",
      description: risky.map(function (x) { return x.privacy.note || x.name + " logs prompts."; }).join(" "),
      confirmLabel: "Enable all", cancelLabel: "Cancel", onConfirm: function () { choose("enable"); }, onCancel: function () { setAsking(false); } }));
}

/** The worst key status of a provider, for its row. */
function FlWorst(keys) {
  const order = ["invalid", "error", "rate_limited", "unknown", "healthy"];
  return (keys || []).map(function (k) { return k.status; }).sort(function (a, b) { return order.indexOf(a) - order.indexOf(b); })[0] || null;
}

function FlProviders(props) {
  const p = props.providers, d = p.data, links = FlLinks(props.health);
  const frame = function (body, extra) {
    return h("div", { id: "poly-fl-providers", className: "poly-fl-anchor", tabIndex: -1 },
      h(Card, { title: "Providers", className: "poly-fl-providers", label: "FreeLLMAPI providers", extra: extra }, body));
  };
  if (!d) {
    return frame(p.error ? h(ErrorState, { error: p.error, title: "Could not read the providers", onRetry: p.reload })
      : h(Skeleton, { lines: 3, label: "Reading the providers" }));
  }
  const all = (d.providers || []).filter(function (x) { return !x.hidden; });
  const configured = all.filter(function (x) { return x.configured; });
  const rank = function (x) { const i = FlPicks.indexOf(x.platform); return i >= 0 ? i : x.free === false ? 1000 : 100; };
  const missing = all.filter(function (x) { return !x.configured && !x.retired; })
    .sort(function (a, b) { return rank(a) - rank(b) || a.name.localeCompare(b.name); });
  const summary = d.summary ? FlNum(d.summary.configured) + " of " + FlNum(d.summary.total) + " providers configured"
    : FlNum(missing.length) + " providers FreeLLMAPI can use";
  const shown = props.open && (all.concat(d.keyless_available || [])).filter(function (x) { return x.platform === props.open; })[0];
  return frame(h("div", { className: "poly-fl-providers-body" },
    !d.available ? h(FlSession, { data: d, links: links }) : null,
    d.available && (d.keyless_available || []).length ? h(FlKeyless, { offer: d.keyless_available }) : null,
    configured.length ? h("ul", { className: "poly-fl-rows" }, configured.map(function (x) {
      const worst = FlWorst(x.keys);
      return h("li", { key: x.platform, className: "poly-fl-row" },
        h(StatusDot, { state: !x.enabled ? "off" : worst === "healthy" ? "ok" : worst === "rate_limited" ? "warn" : worst === "invalid" || worst === "error" ? "bad" : "off" }),
        h("button", { type: "button", className: "poly-link poly-fl-row-name", onClick: function () { props.onOpen(x.platform); },
          "aria-label": "Keys of " + x.name }, x.name),
        h("span", { className: "poly-muted" }, plural(x.key_count, "key")),
        worst ? h(Badge, { tone: FlKeyTone[worst] || "plain" }, FlKeyWord[worst] || worst) : null,
        h(FlPrivacy, { privacy: x.privacy }),
        h(FlToggle, { provider: x, id: "poly-fl-switch-" + x.platform }));
    })) : d.available ? h(EmptyState, null, "No provider keys yet. Add one below to start routing.") : null,
    missing.length ? h("div", { className: "poly-fl-checklist" },
      h(Button, { variant: "ghost", className: "poly-fl-summary", "aria-expanded": !!props.expanded, "aria-controls": "poly-fl-chips",
        onClick: function () { props.onExpand(!props.expanded); } },
        summary, h("span", { className: "poly-fl-chevron" + (props.expanded ? " poly-fl-chevron-open" : ""), "aria-hidden": "true" }, "›")),
      props.expanded ? h("ul", { id: "poly-fl-chips", className: "poly-fl-chips" }, missing.map(function (x) {
        // without FreeLLMAPI's answer the list is Polytropos's own, so a chip cannot say whether a key is there
        const mark = x.keyless ? "no key needed" : x.free === false ? "no free use" : d.available ? "no key" : null;
        return h("li", { key: x.platform, className: "poly-fl-chip-wrap" },
          h("button", { type: "button", className: "poly-chip poly-fl-chip", onClick: function () { props.onOpen(x.platform); },
            title: x.keyless ? "Works without a key." : d.available ? "No key added yet. Click to add one." : "Where to get a key" },
            (d.available ? "+ " : "") + x.name,
            mark ? h("span", { className: "poly-fl-chip-mark" }, mark) : null),
          x.signup_url && !x.keyless ? h("a", { className: "poly-fl-chip-link", href: x.signup_url, target: "_blank", rel: "noopener noreferrer",
            title: "Open " + x.name + " to create an account and get a key", "aria-label": "Open " + x.name + " to create an account and get a key (opens in a new tab)" },
            h(Icon, { name: "external" })) : null);
      })) : null) : h("p", { className: "poly-muted poly-fl-note" }, summary),
    shown ? h(FlKeyDialog, { key: shown.platform, provider: shown, data: d, onClose: function () { props.onOpen(null); } }) : null),
    d.summary ? h("span", { className: "poly-muted" }, FlNum(d.summary.configured) + " of " + FlNum(d.summary.total)) : null);
}
