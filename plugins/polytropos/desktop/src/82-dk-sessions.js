/* Where each chat went, at the end of its row in the sidebar [123]: local, cloud, or the share that ran on this machine.
   The rows on screen are asked together, at most 100 per request, from GET /desktop/sessions, which also counts the
   sessions a compaction continued each chat in. Asked again when a turn ends. A chat the routing log does not know shows
   nothing: unknown is not cloud. */

const DkRows = SDK.atom({});  // stored session id -> { models, last, local_share, segments }
const DkRowsOn = new Map();   // stored session id -> rows showing it
const DkRowsWant = new Set();
const DkRowsAsked = new Set();
let DkRowsGen = 0;

function DkRowsQueue(id) {
  if (DkRowsAsked.has(id) || !live) return;
  DkRowsWant.add(id);
  const gen = ++DkRowsGen, ctx = live;
  ctx.setTimeout(() => { if (gen === DkRowsGen && live === ctx) DkRowsFetch(ctx); }, 150);  // one request per burst
}

async function DkRowsFetch(ctx) {
  const scope = scopeKey();
  while (DkRowsWant.size) {
    const ids = Array.from(DkRowsWant).slice(0, 100);
    ids.forEach((id) => { DkRowsWant.delete(id); DkRowsAsked.add(id); });
    let data = null;
    try {
      data = await ctx.rest("/desktop/sessions?ids=" + ids.map(encodeURIComponent).join(","));
    } catch (error) {
      ids.forEach((id) => DkRowsAsked.delete(id));  // asked again when the row shows again
      return;
    }
    if (live !== ctx || scopeKey() !== scope) return;
    const found = (data && data.sessions) || {}, next = Object.assign({}, DkRows.get());
    ids.forEach((id) => { if (found[id]) next[id] = found[id]; else delete next[id]; });
    DkRows.set(next);
  }
}

/** Ask again for every row on screen: a turn ended, or the profile changed. */
function DkRowsAgain(clear) {
  DkRowsAsked.clear();
  if (clear) DkRows.set({});
  DkRowsOn.forEach((count, id) => DkRowsQueue(id));
}

function DkSessionBadge(props) {
  const id = props && props.sessionId;
  useEffect(() => {
    if (!id) return undefined;
    DkRowsOn.set(id, (DkRowsOn.get(id) || 0) + 1);
    DkRowsQueue(id);
    return () => {
      const n = (DkRowsOn.get(id) || 1) - 1;
      if (n) DkRowsOn.set(id, n); else DkRowsOn.delete(id);
    };
  }, [id]);
  const info = SDK.useValue(DkRows)[id];
  if (!info || typeof info.local_share !== "number") return null;
  const share = info.local_share, kind = share >= 1 ? "local" : share <= 0 ? "cloud" : "mixed";
  const said = kind === "local" ? "Ran on this machine" : kind === "cloud" ? "Ran on cloud models"
    : Math.round(share * 100) + "% ran on this machine";
  return h("span", { className: "poly-dk-badge", title: said + (info.last ? ". Last: " + modelOf(info.last) : ""),
                     role: "img", "aria-label": "Polytropos: " + said },
    h("span", { className: "poly-dk-dot poly-dk-" + kind }),
    kind === "mixed" ? Math.round(share * 100) + "%" : kind);
}

POLY.areas.push({ id: "session-where", area: "sessionRow.trailing", data: { render: DkSessionBadge } });

POLY.setup.push((ctx) => {
  let ended = new Set();  // the ended turns seen so far, of those the store still has
  DkRowsAgain(true);
  ctx.onDispose(() => { DkRowsWant.clear(); DkRowsAsked.clear(); DkRows.set({}); });
  ctx.onDispose(DkLive.listen((lv) => {
    const keys = lv.turns.filter(DkEnded).map((t) => DkKey(t) + "@" + t.updated);
    const fresh = keys.some((k) => !ended.has(k));
    ended = new Set(keys);
    if (fresh && live === ctx) DkRowsAgain(false);
  }));
  ctx.onDispose(SDK.host.state.profile.listen(() => DkRowsAgain(true)));
  ctx.onDispose(SDK.host.state.connectionId.listen(() => DkRowsAgain(true)));
});
