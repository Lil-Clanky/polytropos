/* p2-ponytail: the ponytail band above the chat input, as ponytail's band in Claude Code: the chat's level with a
   button per level, the tokens of the profile's chats active today, the chat's last test run and the calls it left
   open to a definition it removed, and Review and Audit. A button sends its
   command to this chat as if the user typed it (/ponytail <level>), through the Desktop's composer. ponytail keeps a
   level picked so in a global of the Hermes process, so it holds for every chat of that process until it restarts. Each composer, a tile's too, shows its own chat. Nothing shows
   while ponytail is not installed or the Polytropos API is not loaded (the status bar item says so already); while
   it is installed but turned off in the profile, one line says so.
   GET /ponytail/band; docs/dev/ponytail.md. */

const PtBandStore = SDK.atom({});  // "<connection> <profile> <session>" -> { data, problem }: the newest answer per chat
const PtBandShown = {};            // the same keys -> the number of the request whose answer shows
let PtBandAsked = 0;
// Hooks and host parts that an older Desktop lacks, looked up once, so that every render calls the same hooks.
const PtComposerSession = typeof SDK.useComposerSession === "function" ? SDK.useComposerSession : null;
const PtFocusedSession = (SDK.host && SDK.host.state && SDK.host.state.focusedStoredSessionId) || null;
const PtBandLevels = ["off", "lite", "full", "ultra"];
const PtBandTone = { pass: "good", fail: "bad", stale: "warn" };
const PtBandStyle = {
  band: { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "4px 12px", padding: "4px 8px",
          fontSize: "0.6875rem", lineHeight: "1rem", color: "var(--ui-text-secondary)" },
  name: { fontWeight: 600, color: "var(--ui-text-primary)" },
  levels: { display: "inline-flex", alignItems: "center", gap: 2 },
  fact: { display: "inline-flex", alignItems: "center", gap: 6, fontVariantNumeric: "tabular-nums" },
  end: { display: "inline-flex", gap: 4, marginLeft: "auto" },
};

POLY.setup.push((ctx) => {
  // A plugin turned off forgets its numbers; a newer ctx that is live already keeps its own.
  ctx.onDispose(() => { if (live === ctx || live === null) PtBandStore.set({}); });
});

/** Ask for one chat's band. The newest answer per chat shows; a failure keeps the last good numbers on show. */
async function PtAskBand(key, session) {
  const ctx = live;
  if (!ctx) return;
  const n = ++PtBandAsked;
  let next;
  try {
    next = { data: await ctx.rest("/ponytail/band" + (session ? "?session=" + encodeURIComponent(session) : "")),
             problem: null };
  } catch (error) {
    next = { data: null, problem: problemOf(error) };
  }
  if (live !== ctx || n < (PtBandShown[key] || 0)) return;
  PtBandShown[key] = n;
  const all = Object.assign({}, PtBandStore.get());
  if (next.problem && all[key] && all[key].data) next.data = all[key].data;
  all[key] = next;
  PtBandStore.set(all);
}

/** Send a command to the chat as if the user typed it. When no chat input on screen takes it (or this Desktop has no
    composer host), the user is told what to type instead. Returns the text when it was sent. */
function PtBandSend(address, text) {
  const composer = SDK.host.composer;
  let taken = false;
  try {
    taken = Boolean(composer && typeof composer.submit === "function" && composer.submit(address, text));
  } catch (error) {
    taken = false;
  }
  if (!taken) {
    SDK.host.notify({ kind: "info", title: "ponytail",
                      message: "Type " + text + " in the chat. This Desktop could not send it from the band." });
  }
  return taken ? text : null;
}

function PtBandCount(n) {
  try {
    return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(n || 0);
  } catch (error) {
    return String(n || 0);
  }
}

/** The chat's last test run after its last change, in the words of the web dashboard's board. */
function PtBandTests(t) {
  if (!t || t.state === "none") return "not run";
  if (t.state === "pass") return (t.passed != null ? PtBandCount(t.passed) + " " : "") + "passed";
  if (t.state === "fail") return (t.failed != null ? PtBandCount(t.failed) + " " : "") + "failed";
  return "stale, code changed after the last run";
}

function PtBandView() {
  const own = PtComposerSession ? PtComposerSession() : null;
  const focused = PtFocusedSession ? SDK.useValue(PtFocusedSession) : null;
  SDK.useValue(SDK.host.state.profile);  // a switch of profile or connection renders again, for its own key
  SDK.useValue(SDK.host.state.connectionId);
  const session = String((own ? own.storedSessionId || own.sessionId : focused) || "");
  const key = scopeKey() + " " + session;
  const entry = SDK.useValue(PtBandStore)[key];
  const [sent, setSent] = useState(null);
  useEffect(() => {
    const ask = () => { if (!document.hidden) PtAskBand(key, session); };
    ask();
    const stop = live ? live.setInterval(ask, POLL_MS) : null;
    return () => { if (typeof stop === "function") stop(); };
  }, [key]);
  if (!entry) return null;  // the first answer is on its way
  const d = entry.data, p = entry.problem;
  if (!d) {
    // 404 and no backend: the status bar item names those. Anything else shows here, without the buttons, since
    // whether ponytail is installed is unknown.
    if (!p || p.code === 404 || p.code === 0) return null;
    return h("div", { role: "status", style: PtBandStyle.band },
      h("span", { style: PtBandStyle.name }, "ponytail"), "Could not read this chat's numbers: " + p.text);
  }
  if (!d.installed) return null;
  if (d.enabled === false) {  // installed but not loaded: its buttons would do nothing
    return h("div", { role: "status", style: PtBandStyle.band },
      h("span", { style: PtBandStyle.name }, "ponytail"),
      "Turned off in this profile, so its chats get no rules. Turn it on in the dashboard's Ponytail view, or with hermes plugins enable ponytail.");
  }
  const address = own ? own.sessionId || "new" : null;  // without the composer's own session: the active composer
  const marked = Boolean(d.level && d.level !== "none");
  const level = marked ? d.level : d.default;
  const run = (text) => {
    const done = PtBandSend(address, text);
    setSent(done ? { key: key, text: done, level: text.startsWith("/ponytail ") } : null);
  };
  return h("div", { role: "group", "aria-label": "ponytail", style: PtBandStyle.band },
    h("span", { style: PtBandStyle.name }, "ponytail"),
    h("span", { role: "group", "aria-label": "ponytail's level in this chat", style: PtBandStyle.levels },
      PtBandLevels.map((lv) => h(SDK.Button, { key: lv, size: "xs", variant: lv === level ? "secondary" : "ghost",
        "aria-pressed": lv === level, onClick: () => run("/ponytail " + lv) }, lv)),
      // a level picked here is the Hermes process's, so the hint says so before a click, not on hover
      h("span", { style: { marginLeft: 4 } }, marked ? "(all chats)" : level ? "(the default, all chats)" : "(no level read)")),
    h("span", { role: "status" }, sent && sent.key === key ? "Sent " + sent.text + "."
      + (sent.level ? " It applies to every chat of this Hermes process until it restarts." : "") : ""),
    d.problem ? h("span", null, "Could not read the session store: " + d.problem)
      : !d.found ? h("span", null, "No session store yet")
      : h("span", { style: PtBandStyle.fact },
          "Chats active today: " + PtBandCount(d.tokens_today.in) + " tokens in, " + PtBandCount(d.tokens_today.out) + " out"),
    d.session ? h("span", { style: PtBandStyle.fact },
      h(SDK.StatusDot, { tone: PtBandTone[d.tests && d.tests.state] || "muted" }), "Tests: " + PtBandTests(d.tests)) : null,
    d.open > 0 ? h("span", { style: PtBandStyle.fact }, h(SDK.StatusDot, { tone: "warn" }),
      PtBandCount(d.open) + (d.open === 1 ? " caller open" : " callers open")) : null,
    h("span", { style: PtBandStyle.end },
      h(SDK.Button, { size: "xs", variant: "outline", onClick: () => run("/ponytail-review") }, "Review"),
      h(SDK.Button, { size: "xs", variant: "outline", onClick: () => run("/ponytail-audit") }, "Audit")));
}

// composer.top stacks by order: the setup banner (0), this band (5), then the route (10)
POLY.composer.push({ id: "ponytail-band", area: "composer.top", order: 5, render: () => h(Guard, { fallback: null }, h(PtBandView)) });
