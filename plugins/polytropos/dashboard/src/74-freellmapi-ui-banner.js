// --- the header-banner slot above Hermes's pages (freellmapi-ui). The banner [112]: one line while cloud turns
// cannot run through FreeLLMAPI, red when the memory guard has paused local turns as well; MemoryPressureBanner's
// look and rule: dismissed for this outage only, and never there when all is well. The quota notice [178]: one toast
// when a pool runs low or may run out within the hour. Both read the attention list the sidebar dot already polls,
// and /status only while there is something to say.

const FlOutages = ["not_installed", "not_running", "port_moved", "unhealthy", "no_key", "key_refused", "no_providers",
  "providers_failing", "providers_limited"];  // the health states in which cloud turns fail
const FlBannerKey = "polytropos.fl-banner";  // the dismissed outage, in sessionStorage, per profile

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
  const [hidden, setHidden] = useState(function () { return FlKept("sessionStorage", FlBannerKey); });
  useEffect(function () {
    if (known && !outage && hidden) { FlKept("sessionStorage", FlBannerKey, null); setHidden(null); }  // over: the next outage shows again
  }, [known, episode, hidden]);
  if (!outage || hidden === episode) return null;
  const red = paused || outage.level === "fail";
  return h("div", { className: "poly poly-fl-banner poly-fl-banner-" + (red ? "bad" : "warn"), role: "alert" },
    h(StatusDot, { state: red ? "bad" : "warn" }),
    h("p", { className: "poly-fl-banner-text" },
      h("strong", null, outage.title + ". "),
      paused ? "Local turns are paused too" + (g.reason ? " (" + g.reason + ")" : "") + ", so nothing can answer now. " : "Cloud turns fail for now. ",
      h(ViewLink, { view: "freellmapi" }, "Open FreeLLMAPI")),
    h("button", { type: "button", className: "poly-fl-close", "aria-label": "Dismiss for this session", title: "Dismiss for this session",
      onClick: function () { FlKept("sessionStorage", FlBannerKey, episode); setHidden(episode); } }, h("span", { "aria-hidden": "true" }, "×")));
}

const FlNoticeKey = "polytropos.fl-quota-notice";  // { pool: when it was told }, in localStorage, per profile
const FlNoticeGap = 6 * FlHour;  // a pool told about stays quiet this long, also when it recovers in between
const FlNoticed = {};  // this page's copy, which also holds when the browser keeps no storage

/** The pools to tell about, from /status: the server's low pools (low, or running out within the hour), except one
    that refills within the hour and an empty one whose reset may have passed, as the outlook rates them. */
function FlNoticePools(status) {
  const hl = status && status.freellmapi && status.freellmapi.health;
  return ((hl && hl.low_pools) || []).filter(function (p) {
    return p && typeof p.pool === "string" && !FlRefillsSoon(p) && !(typeof p.remaining === "number" && p.remaining <= 0 && !p.reset_at);
  });
}

/** One sentence for one or more pools: "Groq runs low on free quota: 800 requests left, runs out in about 20 minutes." */
function FlNoticeText(pools) {
  const parts = pools.map(function (p) {
    const left = typeof p.remaining === "number" ? FlNum(p.remaining) + " " + (FlUnits[p.metric] || "units") + " left" : null;
    const soon = typeof p.minutes_left === "number" ? "runs out in about " + plural(p.minutes_left, "minute") : null;
    return { name: p.name || p.platform, what: [left, soon].filter(Boolean).join(", ") };
  });
  if (parts.length === 1) return parts[0].name + " runs low on free quota" + (parts[0].what ? ": " + parts[0].what : "") + ".";
  return "Free quota runs low: " + parts.map(function (x) { return x.name + (x.what ? " (" + x.what + ")" : ""); }).join(", ") + ".";
}

/** A toast once per pool and episode, on whatever page is open. It has its own toast, so it shows outside the tab. */
function FlQuotaNotice() {
  const t = useToast();
  const att = useAttention();
  const flagged = att.items.some(function (i) { return /^freellmapi\.quota\./.test(String(i.id)); });
  const st = usePoll(flagged || !att.supported ? "/status" : null, 60000);
  const known = att.supported ? att.loaded && (!flagged || !!st.data) : !!st.data;
  const pools = known && (flagged || !att.supported) ? FlNoticePools(st.data) : [];
  const ids = pools.map(function (p) { return p.pool; }).join("\n");
  useEffect(function () {
    if (!known) return;
    try { Object.assign(FlNoticed, JSON.parse(FlKept("localStorage", FlNoticeKey) || "{}")); } catch (e) { /* not ours */ }
    const now = Date.now(), fresh = pools.filter(function (p) { return !FlNoticed[p.pool]; });
    fresh.forEach(function (p) { FlNoticed[p.pool] = now; });
    Object.keys(FlNoticed).forEach(function (id) {  // recovered and quiet long enough: its next episode is told again
      if (!pools.some(function (p) { return p.pool === id; }) && !(now - FlNoticed[id] < FlNoticeGap)) delete FlNoticed[id];
    });
    FlKept("localStorage", FlNoticeKey, JSON.stringify(FlNoticed));
    if (fresh.length) t.showToast(FlNoticeText(fresh), "error");
  }, [known, ids]);
  if (C.Toast) return h(C.Toast, { toast: t.toast });
  return t.toast ? h("div", { className: "poly" }, h("div", { className: "poly-toast poly-toast-" + t.toast.type, role: "status", "aria-live": "polite" }, t.toast.message)) : null;
}

/** The slot: the outage line, and the quota notice's toast. */
function FlHeaderBanner() {
  return [h(FlBanner, { key: "outage" }), h(FlQuotaNotice, { key: "quota" })];
}

POLY.slots.push({ slot: "header-banner", Component: FlHeaderBanner });
