/* p2-achievements: a small notice in Hermes Desktop when a badge tier or a level is unlocked (docs/dev/achievements.md).
   It rides on the half's own poll: after a status answer it asks GET /achievements, at most once a minute, and sets no
   timer of its own. What it shows it marks seen, so the web dashboard does not show it again. */

const AchEveryMs = 60000;  // the web dashboard's pace
const AchSeen = { scope: null, at: 0, shown: 0 };  // for the profile and connection shown: the last ask, the newest unlock said

POLY.setup.push((ctx) => {
  Object.assign(AchSeen, { scope: null, at: 0, shown: 0 });
  ctx.onDispose(view.listen((value) => { if (value && value.status) AchCheck(ctx); }));
});

/** The notice's words for new unlocks: the newest, and how many more came with it. */
function AchWords(fresh) {
  const last = fresh[fresh.length - 1], more = fresh.length - 1;
  const level = last.kind === "level";
  return { title: level ? "Polytropos: level up" : "Polytropos: achievement unlocked",
           message: (level ? "Level " + last.level + ", " + last.rank : last.name + ", " + last.tier)
             + (more ? ", and " + more + (more === 1 ? " more unlock" : " more unlocks") : "") };
}

/** Ask for unlocks not shown yet and say them once. Quiet when it fails: the status bar already says what is wrong. */
async function AchCheck(ctx) {
  const scope = scopeKey(), now = Date.now();
  if (live !== ctx || document.hidden || (AchSeen.scope === scope && now - AchSeen.at < AchEveryMs)) return;
  if (AchSeen.scope !== scope) Object.assign(AchSeen, { scope: scope, shown: 0 });
  AchSeen.at = now;
  let data;
  try {
    data = await ctx.rest("/achievements");
  } catch (error) {
    return;
  }
  const news = data && Array.isArray(data.news) ? data.news : [];
  if (live !== ctx || scopeKey() !== scope || !news.length) return;
  const fresh = news.filter((u) => u && u.n > AchSeen.shown);
  if (fresh.length) {
    AchSeen.shown = fresh[fresh.length - 1].n;
    SDK.host.notify(Object.assign({ kind: "success", id: "polytropos-achievement" }, AchWords(fresh)));
  }
  try {
    await ctx.rest("/achievements/seen", { method: "POST", body: { n: news[news.length - 1].n } });
  } catch (error) {
    // not kept: the next answer that still lists them tells the server again, without a second notice
  }
}
