/* Notifications when something needs the user: FreeLLMAPI went down, a free quota pool runs low, or the memory guard
   paused local turns. Read from /status, which the half polls anyway. Said when it starts, at most once per kind per
   10 minutes; a system notification while the window is in the background, the Desktop's own toast otherwise. */

const DkNoteMs = 600000;
const DkNoted = {};  // kind -> when it last went out, ms; module scope, so turning the plugin off and on repeats nothing
let DkHeld = {};     // kind -> its condition held at the last /status

function DkConditions(s) {
  const fl = s.freellmapi || {}, hl = fl.health || {}, g = s.guard || {}, out = {};
  if (fl.running === false || hl.state === "not_running") {
    out.freellmapi = { title: "FreeLLMAPI is down", tab: "freellmapi",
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

function DkSay(ctx, kind, note) {
  const away = document.hidden || (typeof document.hasFocus === "function" && !document.hasFocus());
  if (away && ctx.os && typeof ctx.os.notify === "function") {
    Promise.resolve(ctx.os.notify({ title: note.title, body: note.body, onActivate: () => DkOpen(note.tab) })).catch(() => {});
  } else {
    SDK.host.notify({ kind: "warning", id: "polytropos-" + kind, title: note.title, message: note.body });
  }
}

function DkNotify(ctx, s) {
  if (!s) return;
  const now = DkConditions(s);
  Object.keys(now).forEach((kind) => {
    if (DkHeld[kind] || Date.now() - (DkNoted[kind] || 0) < DkNoteMs) return;
    DkNoted[kind] = Date.now();
    DkSay(ctx, kind, now[kind]);
  });
  DkHeld = {};
  Object.keys(now).forEach((kind) => { DkHeld[kind] = true; });
}

POLY.setup.push((ctx) => {
  DkHeld = {};
  ctx.onDispose(view.listen((v) => { if (live === ctx) DkNotify(ctx, v.status); }));
  ctx.onDispose(SDK.host.state.profile.listen(() => { DkHeld = {}; }));
});
