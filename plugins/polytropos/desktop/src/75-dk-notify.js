/* Notifications when something needs the user: FreeLLMAPI went down, a free quota pool runs low, or the memory guard
   paused local turns. Read from /status, which the half polls anyway. A kind is said when it starts, at most once per
   10 minutes, and again only after it went away. In the foreground each kind is one of the Desktop's own toasts. In
   the background every kind that is due goes out in one system notification, since Hermes lets a plugin's through
   once a second; and none goes out in the first seconds after the plugin starts or a connection opens, which Hermes
   drops unseen. Those kinds stay due for the next /status. */

const DkNoteMs = 600000, DkQuietMs = 5000;
const DkNoted = {};    // kind -> when it was last said, ms; module scope, so turning the plugin off and on repeats nothing
let DkHeld = {};       // kind -> said, and its condition held at every /status since
let DkQuietUntil = 0;  // ms: Hermes holds system notifications back for 4 s after a gateway connection opens

function DkConditions(s) {
  const fl = s.freellmapi || {}, hl = fl.health || {}, g = s.guard || {}, out = {};
  // With its health known, only a FreeLLMAPI that does not answer where it should: not one that is not installed.
  const st = typeof hl.state === "string" ? hl.state : null;
  if (st ? st === "not_running" || st === "port_moved" : fl.running === false && fl.key === true) {
    out.freellmapi = { title: st === "port_moved" ? hl.title || "FreeLLMAPI moved to another port" : "FreeLLMAPI is down",
                       tab: "freellmapi",
                       body: hl.detail || "Turns that need a cloud model fail until it runs again. The Polytropos page has the fix." };
  }
  const low = Array.isArray(hl.low_pools) ? hl.low_pools : [];
  if (low.length) {
    out.quota = { title: (low[0].name || low[0].platform || "A free pool") + " runs low on free quota", tab: "freellmapi",
                  body: DkPoolText(low[0]) + "." + (low.length > 1 ? " " + plural(low.length - 1, "more pool") + " too." : "")
                    + " Turns move to other providers when it is empty." };
  }
  if (g.allowed === false) {
    out.guard = { title: "Local turns paused", tab: "overview",
                  body: "The memory guard paused local models (" + (g.reason || "memory is short")
                    + "). Turns use the other models of their route meanwhile." };
  }
  return out;
}

/** As Hermes decides whether the window is in the background. */
function DkAway() {
  return document.hidden || (typeof document.hasFocus === "function" && !document.hasFocus());
}

function DkNotify(ctx, s) {
  if (!s) return;
  const now = DkConditions(s), at = Date.now();
  Object.keys(DkHeld).forEach((kind) => { if (!now[kind]) delete DkHeld[kind]; });
  const due = Object.keys(now).filter((kind) => !DkHeld[kind] && at - (DkNoted[kind] || 0) >= DkNoteMs);
  if (!due.length) return;
  if (DkAway() && ctx.os && typeof ctx.os.notify === "function") {
    if (at < DkQuietUntil) return;
    const one = due.length === 1 ? now[due[0]] : null, tabs = due.map((kind) => now[kind].tab);
    const tab = tabs.every((t) => t === tabs[0]) ? tabs[0] : "overview";
    Promise.resolve(ctx.os.notify({ title: one ? one.title : "Polytropos: " + due.length + " things need attention",
                                    body: one ? one.body : due.map((kind) => now[kind].title).join(". ") + ".",
                                    onActivate: () => DkOpen(tab) })).catch(() => {});
  } else {
    due.forEach((kind) => SDK.host.notify({ kind: "warning", id: "polytropos-" + kind, title: now[kind].title,
                                            message: now[kind].body }));
  }
  due.forEach((kind) => { DkNoted[kind] = at; DkHeld[kind] = true; });
}

POLY.setup.push((ctx) => {
  const hush = () => { DkQuietUntil = Date.now() + DkQuietMs; };
  const anew = () => { DkHeld = {}; hush(); };
  anew();
  ctx.onDispose(view.listen((v) => { if (live === ctx) DkNotify(ctx, v.status); }));
  ctx.onDispose(SDK.host.state.profile.listen(anew));
  ctx.onDispose(SDK.host.state.connectionId.listen(anew));
  ctx.onDispose(DkHostAtom("gateway").listen((state) => { if (state === "open") hush(); }));
});
