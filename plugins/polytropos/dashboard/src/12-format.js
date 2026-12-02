// --- formatting. A value the server did not send shows as "unknown": a word, which a screen reader says as one.

/** The dashboard's language: Hermes keeps it on <html lang>, and its switcher changes it at any time. */
// shared with the Desktop half (build_desktop.py), so no document is taken for granted
function locale() { const root = typeof document !== "undefined" && document.documentElement; return (root && root.lang) || undefined; }
/** The locale's thousands separator, which a Count's counters draw between groups of three. */
function groupSep() {
  const group = new Intl.NumberFormat(locale()).formatToParts(1e6).filter(function (p) { return p.type === "group"; })[0];
  return group ? group.value : "";
}
function num(n) { return typeof n === "number" ? n.toLocaleString(locale()) : "unknown"; }
function plural(n, one, many) { return num(n) + " " + (n === 1 ? one : many || one + "s"); }
function tokens(n) {
  if (typeof n !== "number") return "unknown";
  return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e4 ? Math.round(n / 1e3) + "k" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n);
}
function bytes(n) {
  if (typeof n !== "number") return "unknown";
  return n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.round(n / 1e6) + " MB";
}
function seconds(ms) { return typeof ms !== "number" ? "unknown" : ms < 100 ? Math.round(ms) + " ms" : ms >= 10000 ? Math.round(ms / 1000) + " s" : (ms / 1000).toFixed(1) + " s"; }
function clock(t) {
  const d = new Date(t * 1000), today = new Date();
  const hm = d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === today.toDateString() ? hm : d.toLocaleDateString(locale(), { day: "numeric", month: "short" }) + " " + hm;
}
function ago(t) {
  if (!t) return "never";
  const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " d ago";
}
function until(iso, now) {
  if (!iso) return null;
  const s = Math.round((Date.parse(iso) - now) / 1000);
  if (!(s > 0)) return "now";
  const hh = Math.floor(s / 3600), mm = Math.floor((s % 3600) / 60);
  return hh ? hh + " h " + mm + " min" : mm ? mm + " min " + (s % 60) + " s" : (s % 60) + " s";
}
function modelOf(slot) { return slot ? slot.slice(slot.indexOf("/") + 1) : ""; }
function upstreamOf(slot) { return slot ? slot.slice(0, slot.indexOf("/")) : ""; }
function pct(part, whole) { return whole ? Math.round((100 * part) / whole) : 0; }

const SKIP = {
  window: function (s) { return s && s.need ? "too big for its window: needs " + tokens(s.need) + ", window " + tokens(s.window) : "too big for its window"; },
  guard: function () { return "the memory guard paused local models"; },
  fit: function () { return "does not fit in free memory"; },
  canary: function () { return "failed its tool check, so it went last"; },
};
const SKIP_LONG = {
  window: "The request was larger than the local model's context window.",
  guard: "Memory pressure was too high to run a local model safely.",
  fit: "The model and its context would not fit next to what was loaded.",
  canary: "The model failed stack-canary's tool-calling checks.",
};
function skipText(s) { return (SKIP[s.why] || function () { return s.why; })(s); }
function routeReason(row) {
  const r = row.reason || "";
  if (r === "classifier") return "classifier" + (row.classifier_ms != null ? " · " + seconds(row.classifier_ms) : "");
  if (r === "classifier_error") return "classifier gave no answer";
  if (r.indexOf("hint:") === 0) return "channel hint: " + r.slice(5);
  return "default route";
}
