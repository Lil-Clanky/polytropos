/* p2-onboarding in Hermes Desktop. This half running is the checklist's Desktop step, so it marks that step done in the
   profile the Desktop shows; the first time it does so as it starts, it opens the Polytropos page once. While setup is
   unfinished and the welcome was not answered yet or answered with Later, a line above the composer says how far setup
   is and what is next; the checklist itself is under Setup in the web dashboard's Polytropos tab. The answers live on
   the server (GET and PUT /onboarding), so Don't remind me holds in the web dashboard too. No interval or listener of
   its own: it asks a tick after it starts and when a composer shows, at most every five minutes per profile. */

const ONB_FRESH_MS = 300000;
const ONB_SETTLED = ["ok", "skipped", "na"];  // a step that needs nothing more (READY in onboarding.py)
const ONB_EMPTY = { scope: null, list: null, at: 0 };
const onbView = SDK.atom(ONB_EMPTY);  // the newest GET /onboarding/checklist, and the profile it is for
let onbAsking = null;  // the scope whose checklist is on its way
let onbOpen = false;  // the half has just started: the first check may open the Polytropos page

POLY.setup.push((ctx) => {
  onbView.set(ONB_EMPTY);
  onbAsking = null;
  onbOpen = true;
  ctx.onDispose(() => { onbView.set(ONB_EMPTY); onbAsking = null; onbOpen = false; });
  ctx.setTimeout(() => onbCheck(ctx), 0);  // a tick later: the status goes first
});

/** True while ctx runs and the Desktop still shows the profile and connection of `scope`. */
function onbHere(ctx, scope) {
  return live === ctx && scopeKey() === scope;
}

function onbStep(list, id) {
  return list && Array.isArray(list.steps) ? list.steps.find((s) => s && s.id === id) || null : null;
}

/** Ask for this profile's checklist and keep it. While the Desktop step lacks its done mark, mark it; when the first
    check after the half starts does that, open the Polytropos page, once. A checklist that cannot be read shows no
    line: the status bar already says when Polytropos cannot be reached. */
async function onbCheck(ctx) {
  const scope = scopeKey();
  if (onbAsking === scope) return;
  onbAsking = scope;
  const start = onbOpen;
  onbOpen = false;
  try {
    const list = await ctx.rest("/onboarding/checklist");
    if (!onbHere(ctx, scope)) return;
    onbView.set({ scope: scope, list: list, at: Date.now() });
    const desktop = onbStep(list, "desktop");
    if (!desktop || desktop.mark === "done") return;
    await ctx.rest("/onboarding", { method: "PUT", body: { marks: { desktop: "done" } } });
    if (!onbHere(ctx, scope)) return;
    if (start) SDK.host.navigate(PAGE);
    const marked = await ctx.rest("/onboarding/checklist");
    if (onbHere(ctx, scope)) onbView.set({ scope: scope, list: marked, at: Date.now() });
  } catch (error) {
    // nothing to show: the line stays away, and the next composer asks again
  } finally {
    if (onbAsking === scope) onbAsking = null;
  }
}

const ONB_STYLE = {
  band: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 8px", padding: "4px 8px", borderRadius: 6,
          border: "1px solid var(--ui-stroke-tertiary)", background: "var(--ui-bg-secondary)", fontSize: "0.75rem",
          color: "var(--ui-text-secondary)" },
  text: { flex: "1 1 16rem", minWidth: 0 },
  strong: { fontWeight: 600, color: "var(--ui-text-primary)" },
  note: { flexBasis: "100%", color: "var(--ui-text-tertiary)" },
};

/** The line above the composer: steps done, the next one, the way to the Polytropos page, and Don't remind me, which
    saves the same answer as the web dashboard's Finish setup. */
function OnbBanner() {
  SDK.useValue(SDK.host.state.profile);  // render again, and ask again, when the Desktop shows another profile
  SDK.useValue(SDK.host.state.connectionId);
  const v = SDK.useValue(onbView), scope = scopeKey();
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    const now = onbView.get();
    if (live && (now.scope !== scope || Date.now() - now.at > ONB_FRESH_MS)) onbCheck(live);
  }, [scope]);
  const list = v.scope === scope ? v.list : null, c = list && list.counts;
  if (!c || (list.state !== "new" && list.state !== "skipped") || !(c.ready < c.total)) return null;
  const next = (list.steps || []).find((s) => s && s.id !== "done" && ONB_SETTLED.indexOf(s.state) < 0);

  function quiet() {
    const ctx = live;
    if (!ctx || saving) return;
    setSaving(true);
    ctx.rest("/onboarding", { method: "PUT", body: { state: "done" } }).then(() => {
      const now = onbView.get();
      if (now.scope === scope && now.list) onbView.set(Object.assign({}, now, { list: Object.assign({}, now.list, { state: "done" }) }));
    }, (error) => {
      SDK.host.notify({ kind: "error", title: "Polytropos setup", message: "Could not save: " + problemOf(error).text });
    }).then(() => setSaving(false));
  }

  return h("section", { "aria-label": "Polytropos setup", style: ONB_STYLE.band },
    h("span", { style: ONB_STYLE.text }, h("strong", { style: ONB_STYLE.strong }, "Polytropos setup: "),
      c.ready + " of " + c.total + " steps done." + (next ? " Next: " + next.title + "." : "")),
    h(SDK.Button, { variant: "outline", size: "xs", onClick: () => SDK.host.navigate(PAGE) }, "Open Polytropos"),
    h(SDK.Button, { variant: "ghost", size: "xs", disabled: saving, "aria-label": "Don't remind me about Polytropos setup",
                    onClick: quiet }, saving ? "Saving..." : "Don't remind me"),
    h("span", { style: ONB_STYLE.note }, "The checklist is under Setup in the Polytropos tab of Hermes's web dashboard."));
}

POLY.composer.push({ id: "onboarding", area: "composer.top", order: 0, render: () => h(OnbBanner) });
