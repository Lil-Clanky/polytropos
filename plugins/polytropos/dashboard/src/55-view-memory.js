// --- Memory (p2-memory-ui): Holographic's facts and names as a graph beside the notes folder, what Holographic asks,
// its week, what is always in the prompt, and the notes folder. GET /memory (once per store) feeds the cards and
// GET /memory/graph the graph; both refresh every minute while the page shows. A search filters what is loaded and asks
// the server only when it is sent. Fact ids are per store, so whatever the page keeps about a fact it keys by store and
// id. The graph and its list are in 59-memory-ui-graph.js, the details in 60, the answers in 61. docs/dev/memory-ui.md.

const MemPollMs = 60000;

function MemView(props) {
  const [store, setStore] = useState("");  // a store by its name; "" is the server's first
  const [limit, setLimit] = useState(300);
  const [gone, setGone] = useState({});  // store + "\n" + fact id: forgotten here, hidden until the next answer
  const [selected, setSelected] = useState(null);  // { store, id: a node id, focus }
  const mem = usePoll("/memory?store=" + encodeURIComponent(store), MemPollMs);
  const graph = usePoll("/memory/graph?store=" + encodeURIComponent(store) + "&limit=" + limit, MemPollMs);
  const actions = usePoll("/actions", MemPollMs);
  const last = useRef(null);  // the last answer of any store: while another loads, the page keeps its frame
  if (mem.data) last.current = mem.data;
  // The answer for the store picked. Right after a pick the poll still holds the old store's answer: that one waits.
  // A store gone from the list is answered with the first store, as the server does.
  const d = mem.data && (!store || mem.data.store === store || (mem.data.stores || []).indexOf(store) < 0) ? mem.data : null;
  const page = d || last.current;
  const shown = (d && d.store) || store || (graph.data && graph.data.store) || "";
  function reload() { mem.reload(); graph.reload(); if (props.reload) props.reload(); }
  function pick(name) { setStore(name); setSelected(null); }
  function select(id, focus) { setSelected(id == null ? null : { store: shown, id: String(id), focus: !!focus }); }
  function forgot(where, factId) {
    setGone(function (g) { const n = Object.assign({}, g); n[where + "\n" + factId] = true; return n; });
    setSelected(null);
    reload();
  }
  if (!page) {
    if (mem.error) return h(ErrorState, { title: "Could not read the memory", error: mem.error, onRetry: mem.reload });
    return h("div", { className: "poly-grid poly-grid-2" },
      h(Card, { title: "Memory" }, h(Skeleton, { lines: 4, label: "Loading the memory" })),
      h(Card, { title: "Always in the prompt" }, h(Skeleton, { lines: 3, label: "Loading MEMORY.md and USER.md" })));
  }
  const holo = page.provider === "holographic";
  const hasGraph = holo || !!(graph.data && graph.data.nodes && graph.data.nodes.length);
  const cards = [];
  if (!d) {  // another store loads: the graph card below stays, with its filters and the keyboard's place
    cards.push(h(Card, { key: "status", title: "Memory" }, mem.error
      ? h(ErrorState, { title: "Could not read the memory of " + shown, error: mem.error, onRetry: mem.reload })
      : h(Skeleton, { lines: 4, label: "Loading the memory of " + shown })));
  } else {
    cards.push(h(MemStatusCard, { key: "status", data: d, status: props.status, store: shown, actions: actions, onChanged: reload }));
    if (holo) cards.push(h(MemQuestionsCard, { key: "asks", data: d, store: shown, onShow: select, onChanged: reload }));
    if (holo) cards.push(h(MemWeekCard, { key: "week", data: d, onShow: select }));
    cards.push(h(MemBuiltinCard, { key: "builtin", data: d, onChanged: reload }));
  }
  return h("div", { className: "poly-stack poly-mem" },
    d && mem.error ? h(Problem, { text: "Could not refresh the memory: " + mem.error }) : null,
    h("div", { className: "poly-grid poly-grid-2" }, cards),
    hasGraph ? h(MemGraphCard, { graph: graph, store: shown, stores: page.stores || [], onStore: pick, limit: limit, onLimit: setLimit,
      selected: selected && selected.store === shown ? selected : null, onSelect: select, gone: gone, onChanged: reload,
      onForgot: forgot }) : null,
    h(MemNotesCard, { vault: page.vault, folders: page.notes_folders, actions: actions, onDone: reload }));
}

/** A change posted to the server, one at a time: { busy: the key of the change on its way, error: {key, text}, run }.
    run(key, path, body, done, failed) calls done(answer) or failed(error) once the server answered. */
function MemUseChange() {
  const [state, setState] = useState({ busy: null, error: null });
  const alive = useRef(true);
  useEffect(function () { alive.current = true; return function () { alive.current = false; }; }, []);
  function run(key, path, body, done, failed) {
    if (state.busy) return;
    setState({ busy: key, error: null });
    post(path, body).then(function (res) {
      if (!alive.current) return;
      setState({ busy: null, error: null });
      if (done) done(res || {});
    }, function (e) {
      if (!alive.current) return;
      setState({ busy: null, error: { key: key, text: problem(e) } });
      if (failed) failed(e);
    });
  }
  return { busy: state.busy, error: state.error, run: run };
}

/** A day of the export (YYYY-MM-DD) in Hermes's language. */
function MemDay(day, long) {
  const t = typeof day === "string" ? Date.parse(day.slice(0, 10) + "T00:00:00Z") : NaN;
  if (!isFinite(t)) return day ? String(day) : "unknown";
  return new Date(t).toLocaleDateString(locale(), long ? { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }
    : { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** A trust score as two decimals in Hermes's language. */
function MemTrust(t) {
  return typeof t === "number" ? t.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "unknown";
}

const MemTrustTone = { weak: "warn", normal: "plain", strong: "ok" };
const MemOrigins = { said: "your own words", confirmed: "confirmed by you", inferred: "inferred by the model", unknown: "origin unknown" };
const MemHiddenWhy = { credential: "a secret", instruction: "an instruction", markup: "markup" };

/** The provider, its facts, the recall budget, cloud models and search by meaning as they really are. Without a provider,
    Set up memory (install.memory) when the server offers it. */
function MemStatusCard(props) {
  const d = props.data, router = (props.status && props.status.router) || {}, holo = d.provider === "holographic";
  const counts = d.counts || {};
  const setup = ((props.actions && props.actions.data && props.actions.data.actions) || []).filter(function (a) { return a.id === "install.memory"; })[0];
  const items = [
    ["Provider", d.provider ? (holo ? "Holographic" + (d.holographic ? " " + d.holographic : "") : d.provider)
      : "None. Hermes keeps only MEMORY.md and USER.md"],
    holo ? ["Facts", typeof d.total === "number" ? plural(d.total, "fact") + (counts.ended ? ", " + num(counts.ended) + " of them ended" : "") : "unknown"] : null,
    holo ? ["Recall per turn", d.budget ? "at most " + tokens(d.budget) + " tokens" : "no limit"] : null,
    ["Cloud models", h(MemCloud, { mode: router.memory_mode })],
    holo ? ["Search by meaning", h(MemMeaning, { meaning: d.meaning })] : null,
  ].filter(Boolean);
  return h(Card, { title: "Memory", className: "poly-mem-status" },
    d.problem ? h(Problem, { text: d.problem }) : null,
    h(KeyValue, { items: items }),
    holo && d.hidden ? h(MemHidden, { data: d, store: props.store, onChanged: props.onChanged }) : null,
    d.provider ? null : h(EmptyState, { action: setup ? h(ActionButton, { action: setup, onDone: props.onChanged })
      : h(CopyCommand, { command: "hermes polytropos install --only memory", note: props.actions ? noEntry(props.actions) : null }) },
      "Holographic keeps facts from your chats, so the agent remembers them. This sets it up:"));
}

/** What the router lets cloud models have of recalled memory (memory_to_cloud), with the way to change it. */
function MemCloud(props) {
  const change = h(ViewLink, { view: "settings" }, "Change it in Settings");
  if (props.mode === "strip") return h("span", null, h(StatusDot, { state: "ok" }), " The router keeps recalled memory away from them. ", change);
  if (props.mode === "allow") return h("span", null, h(StatusDot, { state: "warn" }), " They get recalled memory with each turn. ", change);
  return h("span", null, h(StatusDot, { state: "off" }), " Unknown: the router did not say.");
}

/** Search by meaning as it really is: off, failing, without its model, or on, and where the text of facts goes. */
function MemMeaning(props) {
  const m = props.meaning || {}, where = m.where ? " at " + m.where : "";
  if (!m.on) return h("span", null, h(StatusDot, { state: "off" }), " Off. Holographic finds facts by their words only.");
  if (m.last_error) {
    return h("span", null, h(StatusDot, { state: "bad" }), " On, but it failed" + (m.last_error.when ? " at " + m.last_error.when : "") +
      (m.last_error.why ? ": " + m.last_error.why : "") + ". Until it works, Holographic finds facts by their words only.");
  }
  if (m.answers === false) return h("span", null, h(StatusDot, { state: "bad" }), " On, but nothing answers" + where + ".");
  if (m.has_model === false) {
    return h("span", { className: "poly-mem-meaning" }, h(StatusDot, { state: "warn" }), " On, but " + m.model + " is not in Ollama" + where + ". This gets it:",
      h(CopyCommand, { command: "ollama pull " + m.model }));
  }
  if (m.answers === true) return h("span", null, h(StatusDot, { state: "ok" }), " On, with " + m.model + where + ".");
  return h("span", null, h(StatusDot, { state: "warn" }), " On, with " + m.model + where +
    ". That is not on this machine or your network: the text of your facts goes there.");
}

/** The facts the view hides because they look like a secret or an instruction: how many, why, and Forget them. */
function MemHidden(props) {
  const d = props.data, why = d.hidden_why || {}, n = d.hidden;
  const [asking, setAsking] = useState(false);
  const change = MemUseChange();
  const reasons = Object.keys(why).map(function (k) { return (MemHiddenWhy[k] || k) + ": " + num(why[k]); }).join(", ");
  function forget() {
    change.run("hidden", "/memory/forget-hidden", { store: props.store, count: n }, function (res) {
      setAsking(false);
      notify("Forgot " + plural(res.forgotten, "hidden fact") + ".");
      props.onChanged();
    }, function () { setAsking(false); });
  }
  return h("div", { className: "poly-mem-hidden" },
    h("p", { className: "poly-muted poly-small" }, plural(n, "fact") + (n === 1 ? " is not shown because it looks" : " are not shown because they look") +
      " like a secret or an instruction to the model" + (reasons ? " (" + reasons + ")" : "") + ". The page never shows " + (n === 1 ? "its" : "their") + " text."),
    h(Button, { variant: "danger", disabled: !!change.busy, onClick: function () { setAsking(true); } }, n === 1 ? "Forget it" : "Forget these " + num(n)),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: asking, destructive: true, title: "Forget " + plural(n, "hidden fact") + "?",
      description: "Holographic deletes " + (n === 1 ? "it" : "them") + " for good, with " + (n === 1 ? "its" : "their") +
        " history. That stops future recall of " + (n === 1 ? "it" : "them") + "; copies in earlier chats stay where they are.",
      confirmLabel: change.busy ? "Forgetting…" : "Forget", cancelLabel: "Keep", loading: !!change.busy,
      onConfirm: function () { if (!change.busy) forget(); },
      onCancel: function () { if (!change.busy) setAsking(false); } }));
}

/** The notes folder: how many notes, when qmd last indexed them, Index again (memory.reindex), and another folder from
    the vaults Obsidian lists (memory.vault). Without a folder it offers one. */
function MemNotesCard(props) {
  const v = props.vault, byId = {};
  ((props.actions.data && props.actions.data.actions) || []).forEach(function (a) { byId[a.id] = a; });
  const reindex = byId["memory.reindex"], qmd = byId["install.qmd"], use = byId["memory.vault"];
  const folders = (props.folders || []).filter(function (f) { return !v || f.path !== v.path; });
  const [pick, setPick] = useState("");
  const chosen = folders.some(function (f) { return f.id === pick; }) ? pick : (folders.length ? folders[0].id : "");
  const noQmd = v ? v.qmd === false : !!use && use.available !== true;  // memory.vault is off only without qmd
  return h(Card, { title: "Notes folder", className: "poly-mem-notes" },
    v && v.exists === false ? h(Problem, { text: "The folder " + v.path + " is gone. Choose another below." }) : null,
    v ? h(KeyValue, { items: [
      ["Folder", v.path],
      ["Notes", typeof v.notes === "number" ? num(v.notes) + (v.truncated ? " (only the first 20,000 are read)" : "") : "unknown"],
      ["Indexed by qmd", v.indexed ? ago(v.indexed) : "never"],
    ] }) : h("p", { className: "poly-small" }, "No notes folder yet. Choose a folder of Markdown notes, such as an Obsidian " +
      "vault: the agent then searches it with notes_search and reads a note with notes_read, and its notes join the graph."),
    v && v.stale ? h("p", { className: "poly-muted poly-small" }, "Notes changed since the last index. notes_search updates the index in the background " +
      "when it next searches; Index again does it now.") : null,
    noQmd ? h("div", { className: "poly-mem-row-gap" },
      h("p", { className: "poly-small" }, "qmd is not installed, so the notes cannot be indexed or searched."),
      qmd ? h(ActionButton, { action: qmd, variant: "outline", onDone: props.onDone }) : h(CopyCommand, { command: "hermes polytropos install --only qmd" })) : null,
    v ? (reindex ? h(ActionButton, { action: reindex, variant: "outline", onDone: props.onDone })
      : h(CopyCommand, { command: "qmd --index " + (v.index || "<index>") + " update", note: noEntry(props.actions) })) : null,
    folders.length && use ? h("div", { className: "poly-mem-row-gap" },
      h(Select, { label: v ? "Another notes folder" : "Notes folder", value: chosen, onChange: setPick,
        options: folders.map(function (f) { return [f.id, f.name + " (" + f.path + ")"]; }) }),
      h(ActionButton, { action: use, args: { folder: chosen }, variant: v ? "outline" : "primary", onDone: props.onDone })) : null,
    h("p", { className: "poly-muted poly-small" }, (folders.length ? "The list holds the vaults Obsidian knows on this machine. " : "") +
      "For another folder, run the command below. Restart the gateway afterwards; the rest of the memory part stays as it is."),
    h(CopyCommand, { command: "hermes polytropos vault <folder>" }));
}

POLY.views.push({ id: "memory", label: "Memory", order: 50, Component: MemView });
POLY.help.push(
  { view: "memory", term: "Trust", text: "How much Holographic trusts a fact, from 0 to 1: weak below 0.45, strong from 0.65. Your own words start higher than what the model inferred, and each confirmation raises it a little." },
  { view: "memory", term: "Weak trust", text: "A fact Holographic doubts: its trust is low, recall never brought it, the model inferred it and nobody confirmed it, it nearly repeats another fact, or its source is unknown. The fact's details say which." },
  { view: "memory", term: "Ended", text: "A fact that no longer holds. It stays in its history, and recall leaves it out. The graph hides ended facts unless the filter shows them." },
  { view: "memory", term: "Forget", text: "Holographic deletes the fact for good, with its history, and it stops coming back in recall. Copies in earlier chats stay where they are." },
  { view: "memory", term: "Contradiction", text: "Two current facts that cannot both hold. Recall puts one of them first. Say which no longer holds, and Holographic ends it." },
  { view: "memory", term: "Merge question", text: "Holographic thinks two facts say the same. Merging keeps the first; the second's history stays under its own number, and recall brings only the first." },
  { view: "memory", term: "Merged copy", text: "A fact merged into another. Recall brings only the fact it became part of. The graph shows copies, faded with a line to that fact, when the filter Merged copies is on." },
  { view: "memory", term: "Hub", text: "A name in more than 40 links, such as your own. Holographic's graph recall never goes through a hub, so one name does not pull in every fact." },
  { view: "memory", term: "Missing note", text: "A [[link]] in a note that no note answers, as Obsidian shows it." },
  { view: "memory", term: "Note about a name", text: "A note whose title or alias is a name Holographic knows: the bridge between your notes and your facts." },
  { view: "memory", term: "Search by meaning", text: "Holographic also finds facts that mean what a question asks without its words, through an embedding model. Off, it finds facts by their words only." },
  { view: "memory", term: "Hidden facts", text: "Facts that look like a secret or an instruction to the model. The page counts them and never shows their text." },
  { view: "memory", term: "MEMORY.md and USER.md", text: "Hermes puts both files in every system prompt, so every model gets them, cloud models too. Keep secrets out of them." });
