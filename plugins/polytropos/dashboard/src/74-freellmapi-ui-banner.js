// --- the banner above Hermes's pages (slot header-banner) while cloud turns cannot run through FreeLLMAPI, red when
// the memory guard has paused local turns as well (freellmapi-ui) [112]. MemoryPressureBanner's look and rule: one
// line, dismissed for this outage only, and never there when all is well. It reads the attention list the sidebar dot
// already polls, and /status (for the guard) only during an outage.

const FlOutages = ["not_installed", "not_running", "port_moved", "unhealthy", "no_key", "key_refused", "no_providers",
  "providers_failing", "providers_limited"];  // the health states in which cloud turns fail
const FlBannerKey = "polytropos.fl-banner";

/** The dismissed outage in sessionStorage: read with no value, write a value, clear with null. Without storage (a
    locked-down browser) a dismissal lasts until the page reloads. */
function FlDismissed(value) {
  try {
    const store = window.sessionStorage;
    if (!store) return null;
    if (value === undefined) return store.getItem(FlBannerKey);
    if (value === null) store.removeItem(FlBannerKey); else store.setItem(FlBannerKey, value);
  } catch (e) { /* storage refused */ }
  return null;
}

/** The outage: { id, level, title }, from the attention list, else from /status on a server without that list. */
function FlOutageOf(att, status) {
  if (att.supported) {
    const item = att.items.filter(function (i) { return FlOutages.indexOf(String(i.id).replace(/^freellmapi\./, "")) >= 0 && /^freellmapi\./.test(i.id); })[0];
    return item ? { id: item.id, level: item.level, title: item.title } : null;
  }
  const fl = status && status.freellmapi;
  if (!fl) return null;
  if (fl.health) return FlOutages.indexOf(fl.health.state) >= 0 ? { id: "freellmapi." + fl.health.state, level: fl.health.level, title: fl.health.title } : null;
  return fl.running === false ? { id: "freellmapi.not_running", level: "fail", title: "FreeLLMAPI is not running" } : null;
}

function FlBanner() {
  const att = useAttention();
  const st = usePoll(!att.supported || FlOutageOf(att, null) ? "/status" : null, 60000);
  const outage = FlOutageOf(att, st.data);
  const known = att.supported ? att.loaded : !!st.data;
  const g = st.data && st.data.guard, paused = !!outage && !!g && g.allowed === false;
  const episode = outage ? outage.id + (paused ? ":paused" : "") : null;
  const [hidden, setHidden] = useState(function () { return FlDismissed(); });
  useEffect(function () {
    if (known && !outage && hidden) { FlDismissed(null); setHidden(null); }  // over: the next outage shows again
  }, [known, episode, hidden]);
  if (!outage || hidden === episode) return null;
  const red = paused || outage.level === "fail";
  return h("div", { className: "poly poly-fl-banner poly-fl-banner-" + (red ? "bad" : "warn"), role: "alert" },
    h(StatusDot, { state: red ? "bad" : "warn" }),
    h("p", { className: "poly-fl-banner-text" },
      h("strong", null, outage.title + ". "),
      paused ? "Local turns are paused too" + (g.reason ? " (" + g.reason + ")" : "") + ", so nothing can answer now. " : "Cloud turns fail for now. ",
      h(ViewLink, { view: "freellmapi" }, "Open FreeLLMAPI")),
    h("button", { type: "button", className: "poly-fl-banner-close", "aria-label": "Dismiss for this session", title: "Dismiss for this session",
      onClick: function () { FlDismissed(episode); setHidden(episode); } }, h("span", { "aria-hidden": "true" }, "×")));
}

POLY.slots.push({ slot: "header-banner", Component: FlBanner });
