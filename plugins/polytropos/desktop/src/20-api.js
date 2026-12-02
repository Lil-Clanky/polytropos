/* The Polytropos API through ctx.rest, and one shared view of it that the status bar, its menu and the page read. */

const EMPTY = { status: null, today: null, last: null, problem: null, checked: 0 };
const view = SDK.atom(EMPTY);
let live = null;  // ctx of the running plugin, null while it is off; answers that arrive for an older ctx are dropped

POLY.setup.push((ctx) => {
  live = ctx;
  view.set(EMPTY);
  ctx.onDispose(() => {
    if (live === ctx) { live = null; view.set(EMPTY); }
  });
  ctx.setInterval(() => { if (!document.hidden) refresh(false); }, POLL_MS);
  ctx.addEventListener(document, "visibilitychange", () => { if (!document.hidden) refresh(false); });
  refresh(false);
});

/** Ask for the health, and with `full` for today's numbers and the last route too. */
async function refresh(full) {
  const ctx = live;
  if (!ctx) return;
  const asks = [ctx.rest("/status")];
  if (full) asks.push(ctx.rest("/summary"), ctx.rest("/traces?limit=1"));
  let next;
  try {
    const [status, today, log] = await Promise.all(asks);
    next = { status: status, problem: null };
    if (full) Object.assign(next, { today: today, last: (log && log.rows && log.rows[0]) || null });
  } catch (error) {
    next = { problem: problemOf(error) };  // the last good answer stays on show beside the problem
  }
  if (live === ctx) view.set(Object.assign({}, view.get(), next, { checked: Date.now() }));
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
  const code = Number(found[1]);
  if (code === 404) return { code: code, text: "The Polytropos API is not loaded. Run hermes plugins enable polytropos, then restart Hermes." };
  return { code: code, text: detailOf(found[2]) || "Polytropos answered with error " + code + "." };
}

/** The message in an error body: {"detail": "..."} from FastAPI, {"detail": {"message": "..."}} or {"error": "..."}. */
function detailOf(body) {
  let data;
  try { data = JSON.parse(body); } catch (e) { return ""; }
  const said = data && (data.error || data.detail);
  return typeof said === "string" ? said : said && typeof said.message === "string" ? said.message : "";
}
