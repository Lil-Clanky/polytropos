/* p2-onboarding in Hermes Desktop. This half running is the checklist's Desktop step, so it marks that step done in the
   profile the Desktop shows; the first time it does so as it starts, it opens the Polytropos page once, at Setup. The
   page has a Setup tab with the first-run checklist (GET /onboarding/checklist), each step with its action, and, while
   the profile's welcome is not answered, a welcome above the tabs with Set up and Later. While setup is unfinished and
   the welcome was not answered yet or answered with Later, a line above the composer says how far setup is and what is
   next, and opens Setup. The answers live on the server (GET and PUT /onboarding), so an answer here holds in the web
   dashboard too. No interval or listener of its own: it asks a tick after it starts and when a composer or the page
   shows, at most every five minutes per profile. */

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
    if (start) DkOpen(list.state === "done" ? "overview" : "setup");
    const marked = await ctx.rest("/onboarding/checklist");
    if (onbHere(ctx, scope)) onbView.set({ scope: scope, list: marked, at: Date.now() });
  } catch (error) {
    // nothing to show: the line stays away, and the next composer asks again
  } finally {
    if (onbAsking === scope) onbAsking = null;
  }
}

/** Ask for the checklist when the one kept is for another profile or older than five minutes. */
function onbFresh(scope) {
  const now = onbView.get();
  if (live && (now.scope !== scope || Date.now() - now.at > ONB_FRESH_MS)) onbCheck(live);
}

/** Save the welcome's answer or a step's mark (PUT /onboarding), then keep the checklist that follows: the one write
    path. Fails only when the save fails; a checklist that cannot be read after it waits for the next check. */
async function onbSave(change) {
  const ctx = live, scope = scopeKey();
  if (!ctx) throw new Error("Polytropos is off");
  await ctx.rest("/onboarding", { method: "PUT", body: change });
  const list = await ctx.rest("/onboarding/checklist").catch(() => null);
  if (list && onbHere(ctx, scope)) onbView.set({ scope: scope, list: list, at: Date.now() });
}

const ONB_WORD = { ok: "Done", todo: "To do", wait: "Waits", skipped: "Skipped", unknown: "Not checked", na: "Not for this machine" };
const ONB_TONE = { ok: "good", unknown: "warn" };  // every other state is muted
// The web dashboard's welcome lines (73-slot-onboarding.js OnbLines); tests/test_p2_onboarding_desktop.py keeps them equal.
const ONB_LINES = [
  "Polytropos picks a model for every turn: a local one on this machine, or a free cloud model through FreeLLMAPI.",
  "When a model fails or runs out of free quota, the next one in its route takes over.",
  "Recalled memories stay on this machine, and the Polytropos tab shows where each turn went.",
];

const ONB_STYLE = {
  band: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 8px", padding: "4px 8px", borderRadius: 6,
          border: "1px solid var(--ui-stroke-tertiary)", background: "var(--ui-bg-secondary)", fontSize: "0.75rem",
          color: "var(--ui-text-secondary)" },
  text: { flex: "1 1 16rem", minWidth: 0 },
  strong: { fontWeight: 600, color: "var(--ui-text-primary)" },
  line: { flexBasis: "100%", margin: 0 },
  row: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 },
  word: { display: "inline-flex", alignItems: "center", gap: 6, color: "var(--ui-text-secondary)" },
};

/** The line above the composer: steps done, the next one, the way to Setup, and Don't remind me, which saves the same
    answer as the web dashboard's Finish setup. */
function OnbBanner() {
  SDK.useValue(SDK.host.state.profile);  // render again, and ask again, when the Desktop shows another profile
  SDK.useValue(SDK.host.state.connectionId);
  const v = SDK.useValue(onbView), scope = scopeKey();
  const [saving, setSaving] = useState(false);
  useEffect(() => { onbFresh(scope); }, [scope]);
  const list = v.scope === scope ? v.list : null, c = list && list.counts;
  if (!c || (list.state !== "new" && list.state !== "skipped") || !(c.ready < c.total)) return null;
  const next = (list.steps || []).find((s) => s && s.id !== "done" && ONB_SETTLED.indexOf(s.state) < 0);

  function quiet() {
    if (saving) return;
    setSaving(true);
    onbSave({ state: "done" }).catch((error) => {
      SDK.host.notify({ kind: "error", title: "Polytropos setup", message: "Could not save: " + problemOf(error).text });
    }).then(() => setSaving(false));
  }

  return h("section", { "aria-label": "Polytropos setup", style: ONB_STYLE.band },
    h("span", { style: ONB_STYLE.text }, h("strong", { style: ONB_STYLE.strong }, "Polytropos setup: "),
      c.ready + " of " + c.total + " steps done." + (next ? " Next: " + next.title + "." : "")),
    h(SDK.Button, { variant: "outline", size: "xs", onClick: () => DkOpen("setup") }, "Open Setup"),
    h(SDK.Button, { variant: "ghost", size: "xs", disabled: saving, "aria-label": "Don't remind me about Polytropos setup",
                    onClick: quiet }, saving ? "Saving..." : "Don't remind me"));
}

POLY.composer.push({ id: "onboarding", area: "composer.top", order: 0, render: () => h(OnbBanner) });

/** The welcome above the page's tabs while this profile's welcome is not answered: the web dashboard's lines, Set up,
    which opens Setup, and Later. They save what the web dashboard's welcome saves, so whichever place answers first,
    the other stops asking. */
function DkOnbWelcome() {
  SDK.useValue(SDK.host.state.profile);
  SDK.useValue(SDK.host.state.connectionId);
  const v = SDK.useValue(onbView), scope = scopeKey();
  const [state, setState] = useState({ saving: false, error: "" });
  useEffect(() => { onbFresh(scope); }, [scope]);
  if (v.scope !== scope || !v.list || v.list.state !== "new") return null;
  const answer = async (to) => {
    setState({ saving: true, error: "" });
    try {
      await onbSave({ state: to });
      setState({ saving: false, error: "" });
      if (to === "seen") DkTab.set("setup");
    } catch (error) {
      setState({ saving: false, error: problemOf(error).text });
    }
  };
  return h("section", { "aria-label": "Welcome to Polytropos", style: Object.assign({}, ONB_STYLE.band, { padding: "12px 14px",
                                                                                                     fontSize: "0.8125rem" }) },
    h("strong", { style: Object.assign({}, ONB_STYLE.strong, ONB_STYLE.line) }, "Welcome to Polytropos"),
    ONB_LINES.map((line, i) => h("p", { key: i, style: ONB_STYLE.line }, line)),
    h(SDK.Button, { size: "sm", disabled: state.saving, onClick: () => answer("seen") }, "Set up"),
    h(SDK.Button, { variant: "ghost", size: "sm", disabled: state.saving, onClick: () => answer("skipped") }, "Later"),
    state.error ? h("p", { role: "alert", style: ONB_STYLE.line }, "Could not save: " + state.error) : null);
}

/** The Setup tab: this profile's first-run checklist, each step with its state and the action that completes it, as
    the web dashboard's Setup view has them. ponytail's level picker and the providers table stay there. */
function DkSetupView() {
  const r = DkUseRest("/onboarding/checklist", 15000), acts = DkUseRest("/actions", 15000);
  const [change, setChange] = useState({ busy: null, error: "" });  // a mark or Finish setup on its way, or what failed
  if (!r.data) return DkState(r);
  const d = r.data, c = d.counts || { ready: 0, total: 0 };
  const save = async (key, body) => {
    setChange({ busy: key, error: "" });
    try {
      await onbSave(body);
      setChange({ busy: null, error: "" });
    } catch (error) {
      setChange({ busy: null, error: problemOf(error).text });
    }
    r.reload();
  };
  return h(Section, { title: "Setup", side: h("span", { style: STYLE.note }, c.ready + " of " + c.total + " steps done") },
    h("p", { style: STYLE.note }, d.state === "done" ? "Setup is finished. Steps that need a look show their fix."
      : "Each step checks this profile as it is now and offers the action that completes it."),
    (d.steps || []).map((s) => h(DkOnbStep, { key: s.id, step: s, acts: acts, busy: change.busy, save: save, reload: r.reload })),
    change.error ? h("p", { role: "alert", style: STYLE.note }, "Could not save: " + change.error) : null);
}

/** What completes a step: Finish setup, else its action (the first one GET /actions lets run here) or its command. */
function onbDo(s, acts, save, busy, onDone) {
  if (s.id === "done") {
    return s.state === "ok" ? [] : [h(SDK.Button, { key: "finish", size: "sm", disabled: busy === "done",
                                                     onClick: () => save("done", { state: "done" }) }, "Finish setup")];
  }
  if (s.state === "skipped" || s.state === "na") return [];
  const listed = acts.data && Array.isArray(acts.data.actions) ? acts.data.actions : [];
  const wanted = s.actions || [];
  const a = wanted.find((x) => listed.some((e) => e.id === x.id && e.available === true)) || wanted[0];
  if (a) return [h(DkFix, { key: "fix", fix: { action: a.id, label: a.label, command: s.command }, acts: acts, onDone: () => onDone(a) })];
  return s.command ? [h(DkCommand, { key: "command", command: s.command })] : [];
}

/** A step's link: FreeLLMAPI's own page, a tab of this page, else the web dashboard's view. */
function onbLink(l) {
  if (!l) return [];
  if (l.href && /^https?:\/\//.test(l.href)) {
    return [h(SDK.Button, { key: "link", variant: "ghost", size: "sm",
                           onClick: () => live && live.os && live.os.openExternal && live.os.openExternal(l.href) }, l.label),
      l.loopback_only ? h("span", { key: "loopback", style: STYLE.note },
        "It opens only in a browser on the machine that runs FreeLLMAPI.") : null];
  }
  if (DkTabDefs.some(([id]) => id === l.view)) {
    return [h(SDK.Button, { key: "link", variant: "ghost", size: "sm", onClick: () => DkTab.set(l.view) }, l.label)];
  }
  return [h(DkOpenDashboard, { key: "link", view: l.view, label: l.label })];
}

/** Skip an optional step, or mark one only the user can check as done; and the way back. */
function onbMarks(s, save, busy) {
  if (!s.optional) return [];
  const mark = (value) => save(s.id, { marks: { [s.id]: value } });
  const off = busy === s.id;
  if (s.mark && (s.state === "skipped" || s.mark === "done")) {
    const undo = s.mark === "done" ? "Undo" : "Undo skip";
    return [h(SDK.Button, { key: "undo", variant: "ghost", size: "sm", disabled: off, "aria-label": undo + ": " + s.title,
                            onClick: () => mark(null) }, undo)];
  }
  if (s.state === "ok" || s.state === "na") return [];
  const skip = s.skip_label || "Skip";
  return [s.by_hand ? h(SDK.Button, { key: "done", variant: "outline", size: "sm", disabled: off, "aria-label": "Mark as done: " + s.title,
                                      onClick: () => mark("done") }, "Mark as done") : null,
    h(SDK.Button, { key: "skip", variant: "ghost", size: "sm", disabled: off, "aria-label": skip + ": " + s.title,
                    onClick: () => mark("skipped") }, skip)];
}

/** One step of the checklist, or one of the token savers under it (`nested`: no marks of its own). */
function DkOnbStep(props) {
  const s = props.step, [restart, setRestart] = useState(false);  // an action ran whose change the gateway loads at start
  const said = [s.detail, s.warning ? "Warning: " + s.warning : null, s.level ? "Level: " + s.level + "." : null]
    .filter(Boolean).join(" ");
  const done = (a) => { if (a.restart) setRestart(true); props.reload(); };
  const out = onbDo(s, props.acts, props.save, props.busy, done).concat(
    restart ? [h("span", { key: "restart", style: STYLE.note }, "Takes effect when the gateway starts again: ",
                 h(DkCommand, { command: "hermes gateway restart" }))] : [],
    onbLink(s.link),
    s.levels ? [h(DkOpenDashboard, { key: "level", view: "setup", label: "Change the level in dashboard" })] : [],
    props.nested ? [] : onbMarks(s, props.save, props.busy)).filter(Boolean);
  const items = Array.isArray(s.items) && s.items.length ? h("div", { style: { paddingLeft: 12 } }, s.items.map((it) =>
    h(DkOnbStep, { key: it.id, step: it, acts: props.acts, busy: props.busy, save: props.save, reload: props.reload, nested: true }))) : null;
  return h(SDK.ListRow, { title: s.title + (s.optional ? " (optional)" : ""), description: said,
    hint: h("span", { style: ONB_STYLE.word }, h(SDK.StatusDot, { tone: ONB_TONE[s.state] || "muted" }), ONB_WORD[s.state] || s.state),
    below: out.length || items ? h("div", { style: { display: "grid", gap: 8 } },
      out.length ? h("div", { style: ONB_STYLE.row }, out) : null, items) : null });
}
