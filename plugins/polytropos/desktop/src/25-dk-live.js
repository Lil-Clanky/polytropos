/* What changes from turn to turn. The live turns (docs/dev/live.md) come from the router's session events, with
   GET /live as the fallback: every second while a turn runs, every 10 seconds otherwise, and only while the window is
   visible. Today's counts and the lowest free quota pools come from GET /desktop/glance at most once a minute, and
   where each of the router's models runs from GET /desktop/models. All of it empties when the plugin stops or the
   Desktop switches profile or connection. */

const DkKeepSec = 600, DkStaleSec = 1800;  // as livefiles.py: a finished turn counts 10 minutes, a running one 30
const DkEnds = ["done", "cut", "stopped", "failed"];
const DkNone = { turns: [], skew: 0 };
const DkLive = SDK.atom(DkNone);  // turns, running first, then newest started; skew: the server's clock minus ours, s
const DkGlance = SDK.atom(null);   // { today, pools } from /desktop/glance, null until it answers
const DkMarks = SDK.atom({});      // router model -> "local" | "cloud" | "mixed" | "none"
let DkCtx = null;                  // ctx these stores belong to, null while the plugin is off
let DkGen = 0;                     // the live poll's generation: a newer schedule retires the older one
const DkAsked = { live: 0, glance: 0, marks: 0 };  // request numbers: an older answer never replaces a newer one
let DkGlanceAt = 0;                // when /desktop/glance was asked, ms
const DkNoAtom = SDK.atom(null);

/** A store of the Desktop's host state by name; an older Desktop lacks some, which then read as null. */
function DkHostAtom(name) {
  const state = SDK.host && SDK.host.state;
  return (state && state[name]) || DkNoAtom;
}

function DkNow() { return Date.now() / 1000 + DkLive.get().skew; }
function DkKey(t) { return (t.session || "") + "\u0000" + t.turn; }
function DkCounts(t, now) {
  return typeof t.updated === "number" && now - t.updated < (t.running === true ? DkStaleSec : DkKeepSec);
}
function DkEnded(t) { return !!t && t.running !== true && DkEnds.indexOf(t.phase) >= 0; }

/** Put turns into the store. Per turn the newest `updated` wins: events can come replayed, polls late. A turn keeps
    the session id its event came under (`desk`), which can differ from the router's after a compaction. */
function DkMerge(list, skew) {
  const cur = DkLive.get(), next = skew === undefined ? cur.skew : skew;
  const byKey = new Map(cur.turns.map((t) => [DkKey(t), t]));
  let changed = next !== cur.skew;
  list.forEach((t) => {
    if (!t || typeof t !== "object" || typeof t.turn !== "string" || typeof t.updated !== "number") return;
    const old = byKey.get(DkKey(t));
    if (old && old.updated > t.updated) return;
    if (old && old.updated === t.updated && old.phase === t.phase && (old.desk || !t.desk)) return;  // the same state
    byKey.set(DkKey(t), old && old.desk && !t.desk ? Object.assign({}, t, { desk: old.desk }) : t);
    changed = true;
  });
  const now = Date.now() / 1000 + next;
  const turns = Array.from(byKey.values()).filter((t) => DkCounts(t, now))
    .sort((a, b) => (b.running === true) - (a.running === true) || (b.started || 0) - (a.started || 0)).slice(0, 50);
  if (changed || turns.length !== cur.turns.length) DkLive.set({ turns: turns, skew: next });
}

/** The turns of a chat, newest first: its ids as the composer or a row knows them. */
function DkTurnsOf(lv, ids) {
  return lv.turns.filter((t) => ids.indexOf(t.session) >= 0 || (t.desk && ids.indexOf(t.desk) >= 0))
    .sort((a, b) => (b.started || 0) - (a.started || 0));
}

function DkRunningOf(lv) {
  const now = Date.now() / 1000 + lv.skew;
  return lv.turns.find((t) => t.running === true && DkCounts(t, now)) || null;
}

async function DkAsk(ctx, kind, path, take) {
  const n = ++DkAsked[kind], scope = scopeKey();
  let data = null;
  try { data = await ctx.rest(path); } catch (error) { return; }  // the status bar says when the API is gone
  if (DkCtx === ctx && n === DkAsked[kind] && scopeKey() === scope && data && typeof data === "object") take(data);
}

function DkPollLive(ctx) {
  return DkAsk(ctx, "live", "/live", (data) => {
    if (Array.isArray(data.turns)) DkMerge(data.turns, typeof data.now === "number" ? data.now - Date.now() / 1000 : undefined);
  });
}

function DkPollGlance(ctx) {
  DkGlanceAt = Date.now();
  return DkAsk(ctx, "glance", "/desktop/glance", (data) => DkGlance.set(data));
}

function DkPollMarks(ctx) {
  return DkAsk(ctx, "marks", "/desktop/models", (data) => { if (data.marks && typeof data.marks === "object") DkMarks.set(data.marks); });
}

/** The next live poll in `ms`; with it the glance, once its minute is up. */
function DkSchedule(ctx, ms) {
  const gen = ++DkGen;
  ctx.setTimeout(async () => {
    if (gen !== DkGen || DkCtx !== ctx) return;
    if (!document.hidden) {
      if (Date.now() - DkGlanceAt >= 60000) DkPollGlance(ctx);
      await DkPollLive(ctx);
    }
    if (gen === DkGen && DkCtx === ctx) DkSchedule(ctx, DkRunningOf(DkLive.get()) ? 1000 : 10000);
  }, ms);
}

/** Poll at once: the window came back into view. */
function DkWake() { if (DkCtx) DkSchedule(DkCtx, 0); }

POLY.setup.push((ctx) => {
  const reset = () => { DkLive.set(DkNone); DkGlance.set(null); DkMarks.set({}); DkGlanceAt = 0; };
  DkCtx = ctx;
  reset();
  ctx.onDispose(() => { if (DkCtx === ctx) { DkCtx = null; DkGen += 1; reset(); } });
  if (typeof ctx.onEvent === "function") {
    ctx.onEvent("plugin.polytropos.route", (event) => {
      const t = event && event.payload;
      if (DkCtx === ctx && t && typeof t === "object") DkMerge([Object.assign({}, t, { desk: event.session_id || null })]);
    });
  }
  // a tick later, as 20-api.js does, once Hermes points ctx.rest at the profile now shown
  const start = () => { ctx.setTimeout(() => { if (DkCtx === ctx) DkPollMarks(ctx); }, 0); DkSchedule(ctx, 0); };
  const restart = () => { reset(); start(); };
  ctx.onDispose(SDK.host.state.profile.listen(restart));
  ctx.onDispose(SDK.host.state.connectionId.listen(restart));
  start();
});
