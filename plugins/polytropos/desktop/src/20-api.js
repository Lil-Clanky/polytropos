/* The Polytropos API through ctx.rest, and one shared view of it that the status bar, its menu and the page read. */

// The answers. today (/summary) and log (/traces) are null until asked for and false when asked for but never answered
// well; status keeps its last good answer beside a problem.
const EMPTY = { status: null, today: null, log: null, problem: null, checked: 0 };
const view = SDK.atom(EMPTY);
let live = null;  // ctx of the running plugin, null while it is off; answers that arrive for an older ctx are dropped
let asked = 0;  // refreshes started, numbered so that an older answer arriving last cannot replace a newer one
const shown = { status: 0, parts: 0 };  // the number of the refresh that each part of the view comes from
let watching = 0;  // pages and menus on screen: while there are any, every poll asks for today's numbers too

POLY.setup.push((ctx) => {
  live = ctx;
  view.set(EMPTY);
  ctx.onDispose(() => {
    if (live === ctx) { live = null; view.set(EMPTY); }
  });
  // The health also while the window is hidden, so the notifications (75-dk-notify.js) reach a minimized Desktop;
  // today's numbers and the last route only while they can be seen.
  const poll = () => refresh(watching > 0 && !document.hidden);
  ctx.setInterval(poll, POLL_MS);
  // back in view: the health, and the live turns at once (25-dk-live.js) instead of at their next tick
  ctx.addEventListener(document, "visibilitychange", () => { if (!document.hidden) { poll(); DkWake(); } });
  // The half lives on when the Desktop switches profile or connection, and ctx.rest asks the one shown at each call:
  // start over, a tick later, once Hermes points its requests there.
  const restart = () => { view.set(EMPTY); ctx.setTimeout(poll, 0); };
  ctx.onDispose(SDK.host.state.profile.listen(restart));
  ctx.onDispose(SDK.host.state.connectionId.listen(restart));
  refresh(false);
});

/** Ask for the health, and with `full` for today's numbers and the last route too. Each part shows the newest answer
    it got, and only while the Desktop still shows the profile and connection that it was asked for. */
async function refresh(full) {
  const ctx = live;
  if (!ctx) return;
  const n = ++asked, scope = scopeKey();
  const asks = [ctx.rest("/status")];
  if (full) asks.push(ctx.rest("/summary"), ctx.rest("/traces?limit=1"));
  const [status, today, log] = await Promise.allSettled(asks);
  if (live !== ctx || scopeKey() !== scope) return;
  const next = Object.assign({}, view.get());
  if (n > shown.status) {
    shown.status = n;
    Object.assign(next, status.status === "fulfilled" ? { status: status.value, problem: null }
      : { problem: problemOf(status.reason) }, { checked: Date.now() });  // the last good status stays on show
  }
  if (full && n > shown.parts) {
    shown.parts = n;
    next.today = settled(today, next.today);
    next.log = settled(log, next.log);
  }
  view.set(next);
}

/** A part's new answer, else its last good one, else false. */
function settled(result, last) {
  return result.status === "fulfilled" ? result.value : last || false;
}

/** The profile the Desktop shows, as the hermes command names it. */
function profileName() {
  return String(SDK.host.state.profile.get() || "").trim() || "default";
}

function scopeKey() {
  return SDK.host.state.connectionId.get() + " " + profileName();
}

/** Start the doctor for this profile. It runs in its own process and saves its results where /status reads them. */
async function runDoctor(ctx) {
  const title = "Polytropos doctor";
  try {
    await ctx.rest("/doctor", { method: "POST" });
    SDK.host.notify({ kind: "info", title: title,
                      message: "The doctor is running. Its results show on the Polytropos page when it is done." });
  } catch (error) {
    const problem = problemOf(error);
    SDK.host.notify({ kind: problem.code === 409 ? "info" : "error", title: title, message: problem.text });
  }
}

/** What went wrong, in words for the user. ctx.rest fails with "<status>: <body>", at times inside a wrapper's text,
    or with no status at all when Hermes's backend does not answer. */
function problemOf(error) {
  const found = /(?:^|\D)([45]\d\d): ([\s\S]*)$/.exec(String((error && error.message) || error));
  if (!found) return { code: 0, text: "Hermes's backend is not answering, so Polytropos cannot be reached. It tries again every 30 seconds." };
  const code = Number(found[1]), said = detailOf(found[2]);
  if (code === 404) {
    // A plain "Not Found" means no such route; the plugin host says more, such as "not enabled in this profile".
    const profile = profileName();
    return { code: code, text: "The Polytropos API is not loaded in profile " + profile
      + (said && said !== "Not Found" ? " (" + said + ")" : "") + ". Run hermes -p " + profile
      + " plugins enable polytropos, then restart Hermes." };
  }
  return { code: code, text: said || "Polytropos answered with error " + code + "." };
}

/** The message in an error body: {"detail": "..."} from FastAPI, {"detail": {"message": "..."}} or {"error": "..."}. */
function detailOf(body) {
  let data;
  try { data = JSON.parse(body); } catch (e) { return ""; }
  const said = data && (data.error || data.detail);
  return typeof said === "string" ? said : said && typeof said.message === "string" ? said.message : "";
}
