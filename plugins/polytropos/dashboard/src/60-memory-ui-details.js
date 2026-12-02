// --- p2-memory-ui: the details of the item selected in the memory graph or its list. A fact's card comes from
// GET /memory/fact (its whole text, trust, recalls, dates and history) with Correct, Confirm, Forget and its
// contradictions; a name lists its facts, the names it shares facts with and its notes; a note its links and text; a
// merged copy the fact it became part of.

const MemWeakWords = {
  low_trust: "Its trust is low.",
  never_recalled: "Recall never brought it.",
  unconfirmed_inference: "The model inferred it and nobody confirmed it.",
  near_duplicate: "It nearly repeats another fact.",
  no_source: "Holographic does not know where it came from.",
};

function MemDetails(props) {
  const sel = props.selected;
  if (!sel) return h(EmptyState, null, "Select an item in the graph or the list to see it here.");
  if (sel.id.indexOf("f:") === 0) return h(MemFactDetails, props);
  const n = props.node;
  if (!n) return h(EmptyState, null, "This item is not in the graph any more. Reload, or select another one.");
  if (n.kind === "entity") return h(MemEntityDetails, props);
  if (n.kind === "note") return h(MemNoteDetails, props);
  if (n.kind === "ghost") return h(MemGhostDetails, props);
  if (n.kind === "tag") return h(MemTagDetails, props);
  if (n.kind === "copy") return h(MemCopyDetails, props);
  return h(EmptyState, null, "This kind of item has no details here.");
}

/** The heading of the details. It takes the keyboard's focus when the item was opened from a list or a question.
    `at`: a ref of the caller's, to move the focus here later. */
function MemTitle(props) {
  const own = useRef(null), ref = props.at || own;
  useEffect(function () { if (props.focus && ref.current && ref.current.focus) ref.current.focus(); }, [props.focus]);
  return h("h3", { ref: ref, tabIndex: -1, className: "poly-mem-h" }, props.children);
}

/** A link to another item of the graph, by its node id. */
function MemNodeLink(props) {
  const n = props.node;
  return h("button", { type: "button", className: "poly-link poly-mem-link", onClick: function () { props.onSelect(n.id, true); } },
    MemLabelOf(n));
}

/** The nodes at the other end of the edges of `kind` that leave (`from`) or reach this node. */
function MemNear(props, kind, from) {
  const id = props.node.id, out = [];
  ((props.data && props.data.edges) || []).forEach(function (e) {
    if (e.kind !== kind) return;
    const other = from === "out" ? (e.source === id ? e.target : null) : from === "in" ? (e.target === id ? e.source : null)
      : e.source === id ? e.target : e.target === id ? e.source : null;
    if (other != null && props.index[other]) out.push({ node: props.index[other], edge: e });
  });
  return out;
}

/** A titled list of links, or nothing when it is empty. */
function MemLinks(props) {
  if (!props.items.length) return null;
  return h(Section, { title: props.title },
    h("ul", { className: "poly-mem-links" }, props.items.slice(0, 50).map(function (it) {
      return h("li", { key: it.node.id }, h(MemNodeLink, { node: it.node, onSelect: props.onSelect }), it.more ? h("span", { className: "poly-muted" }, " · " + it.more) : null);
    })),
    props.items.length > 50 ? h("p", { className: "poly-muted poly-small" }, "And " + num(props.items.length - 50) + " more.") : null);
}

function MemFactDetails(props) {
  const id = Number(props.selected.id.slice(2)), store = props.store;
  const card = usePoll("/memory/fact?store=" + encodeURIComponent(store) + "&id=" + id, MemPollMs);
  const change = MemUseChange();
  const [text, setText] = useState(null);  // the correction being written
  const [asking, setAsking] = useState(false);
  const [open, setOpen] = useState(false);  // its contradictions shown
  const f = card.data, node = props.node;
  function changed() { card.reload(); props.onChanged(); }
  function correct() {
    const t = (text || "").trim();
    if (!t) return;
    change.run("correct", "/memory/correct", { store: store, id: id, text: t }, function (res) {
      setText(null);
      notify(res.status === "unchanged" ? "The text is the same, so nothing changed." : "Corrected. The old text stays in the fact's history and is never recalled again.");
      changed();
    });
  }
  function confirmIt() {
    change.run("confirm", "/memory/confirm", { store: store, id: id }, function (res) {
      notify(res.confirmed ? "Confirmed. Its trust is now " + MemTrust(res.trust) + "." : "You confirmed it today already, so nothing changed.");
      changed();
    });
  }
  function forget() {
    change.run("forget", "/memory/forget", { store: store, id: id }, function () {
      setAsking(false);
      notify("Forgotten. It stops coming back in recall; copies in earlier chats stay where they are.");
      props.onForgot(store, id);
    }, function () { setAsking(false); });
  }
  const title = h(MemTitle, { focus: props.selected.focus }, "Fact #" + id);
  if (!f) {
    return h("div", { className: "poly-mem-detail" }, title,
      node && node.text ? h("p", { className: "poly-mem-text" }, node.text) : null,
      card.error ? h(ErrorState, { title: "Could not read this fact", error: card.error, onRetry: card.reload })
        : h(Skeleton, { lines: 4, label: "Loading the fact" }));
  }
  const current = f.status === "current", conflicts = f.conflicts || [], weak = f.weak || [], versions = f.versions || [];
  return h("div", { className: "poly-mem-detail" }, title,
    h("p", { className: "poly-mem-text" }, f.text == null ? "Hidden: it looks like a secret or an instruction." : f.text),
    h("div", { className: "poly-inline" },
      h(Badge, { tone: current ? "ok" : "plain" }, current ? "current" : "ended"),
      h(Badge, { tone: MemTrustTone[f.trust_level] || "plain" }, (f.trust_level || "unknown") + " trust"),
      f.origin ? h(Badge, { tone: "plain" }, MemOrigins[f.origin] || f.origin) : null),
    h(KeyValue, { items: [
      ["Trust", MemTrust(f.trust)],
      ["Recalled", typeof f.recalls === "number" ? plural(f.recalls, "time") + (f.last ? ", last on " + MemDay(f.last) : "") : "unknown"],
      ["Stored", f.first ? MemDay(f.first) : null],
      ["This version", f.rec && f.rec !== f.first ? MemDay(f.rec) : null],
      ["Holds", f.from || f.to ? [f.from ? "from " + MemDay(f.from) : null, f.to ? "until " + MemDay(f.to) : null].filter(Boolean).join(" ") : null],
      ["Category", f.cat || null],
      ["Written", [f.via ? "through " + f.via : null, f.by ? "by " + f.by : null].filter(Boolean).join(" ") || null],
      ["Confirmations", f.conf && f.conf.length ? num(f.conf.length) : null],
      ["Merged into it", f.mergedFrom && f.mergedFrom.length ? f.mergedFrom.map(function (m) { return "#" + (m && m.id != null ? m.id : m); }).join(", ") : null],
    ] }),
    weak.length ? h(Section, { title: "Why it counts as weak" },
      h("ul", { className: "poly-mem-reasons" }, weak.map(function (w) { return h("li", { key: w }, MemWeakWords[w] || w); }))) : null,
    (f.ents || []).length ? h(Section, { title: "Names in it" },
      h("ul", { className: "poly-mem-links" }, f.ents.map(function (e) {
        return h("li", { key: e.id }, h("button", { type: "button", className: "poly-link poly-mem-link", onClick: function () { props.onSelect("e:" + e.id, true); } }, e.name || "name #" + e.id));
      }))) : null,
    (f.questions || []).length ? h("p", { className: "poly-muted poly-small" }, "Holographic asks about it: " + f.questions.join(", ") + ". The answers are under Needs your answer.") : null,
    conflicts.length ? h("div", { className: "poly-mem-row-gap" },
      h(Button, { variant: "ghost", "aria-expanded": open, onClick: function () { setOpen(!open); } },
        (open ? "Hide" : "Show") + " contradictions (" + num(conflicts.length) + ")"),
      open ? h("ul", { className: "poly-mem-asklist" }, conflicts.map(function (c) {
        return h("li", { key: c.id, className: "poly-mem-ask" }, h(MemConflict, { conflict: c, store: store, onShow: props.onSelect, onChanged: changed }));
      })) : null) : h("p", { className: "poly-muted poly-small" }, "No contradictions known."),
    versions.length > 1 ? h("details", { className: "poly-mem-history" },
      h("summary", null, "History, " + plural(versions.length, "version")),
      h("ol", null, versions.map(function (v) {
        return h("li", { key: v.seq }, h("span", { className: "poly-muted" }, (v.status || "") + (v.rec ? ", " + MemDay(v.rec) : "") + ": "),
          v.text == null ? (v.status === "corrected" ? "the text before a correction, never shown" : "hidden") : v.text);
      }))) : null,
    h("div", { className: "poly-save-row" },
      current && f.text != null ? h(Button, { disabled: !!change.busy || text !== null, onClick: function () { setText(f.text); } }, "Correct") : null,
      current ? h(Button, { disabled: !!change.busy, onClick: confirmIt }, change.busy === "confirm" ? "Confirming…" : "Confirm it holds") : null,
      h(Button, { variant: "danger", disabled: !!change.busy, onClick: function () { setAsking(true); } }, "Forget")),
    current ? null : h("p", { className: "poly-muted poly-small" }, "It ended, so it can be forgotten but not corrected or confirmed."),
    text !== null ? h("div", { className: "poly-mem-edit" },
      h("label", { htmlFor: "poly-mem-correct", className: "poly-field-label" }, "The right text"),
      h("textarea", { id: "poly-mem-correct", className: "poly-input poly-mem-textarea", rows: 3, maxLength: 2000, value: text,
        onChange: function (e) { setText(e.target.value); } }),
      h("p", { className: "poly-muted poly-small" }, "The old text stays in the fact's history as corrected, and recall never brings it again."),
      h("div", { className: "poly-save-row" },
        h(Button, { variant: "primary", disabled: !!change.busy || !text.trim(), onClick: correct }, change.busy === "correct" ? "Saving…" : "Save the correction"),
        h(Button, { variant: "ghost", disabled: !!change.busy, onClick: function () { setText(null); } }, "Cancel"))) : null,
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: asking, destructive: true, title: "Forget this fact?",
      description: "“" + (f.text || "fact #" + id) + "” goes for good, with its history. That stops future recall of it; copies in earlier chats stay where they are.",
      confirmLabel: change.busy === "forget" ? "Forgetting…" : "Forget", cancelLabel: "Keep", loading: change.busy === "forget",
      onConfirm: function () { if (!change.busy) forget(); }, onCancel: function () { if (!change.busy) setAsking(false); } }));
}

function MemEntityDetails(props) {
  const n = props.node, head = useRef(null);
  const facts = MemNear(props, "about", "in").map(function (x) {
    return { node: x.node, more: x.node.status === "ended" ? "ended" : x.node.trust_level === "weak" ? "weak trust" : null };
  });
  const co = MemNear(props, "co", "both").sort(function (a, b) { return (b.edge.weight || 1) - (a.edge.weight || 1); })
    .map(function (x) { return { node: x.node, more: plural(x.edge.weight || 1, "fact") + " together" }; });
  const notes = MemNear(props, "bridge", "out").map(function (x) { return { node: x.node, more: x.edge.by === "alias" ? "by an alias" : null }; });
  const kind = n.type === "person" ? "Person" : n.type === "topic" ? "Topic" : "Name, kind not known";
  return h("div", { className: "poly-mem-detail" },
    h(MemTitle, { focus: props.selected.focus, at: head }, n.name),
    h("div", { className: "poly-inline" }, h(Badge, { tone: "plain" }, kind),
      n.standing === "provisional" ? h(Badge, { tone: "warn" }, "not settled") : null,
      n.stale ? h(Badge, { tone: "plain" }, "not named lately") : null, n.hub ? h(Badge, { tone: "plain" }, "hub") : null),
    h(KeyValue, { items: [
      ["Facts", typeof n.facts === "number" ? plural(n.facts, "fact") + " in the store" : "unknown"],
      ["Also called", (n.aliases || []).length ? n.aliases.join(", ") : null],
      ["Links", typeof n.degree === "number" ? num(n.degree) : null],
    ] }),
    n.standing === "provisional" ? h("p", { className: "poly-muted poly-small" }, "Holographic is not sure yet that this is a name of its own: few facts name it.") : null,
    n.hub ? h("p", { className: "poly-muted poly-small" }, "A hub: in more than " + num((props.data && props.data.hub_degree) || 40) +
      " links. Holographic's graph recall never goes through it.") : null,
    h(MemLinks, { title: "Its facts in the graph", items: facts, onSelect: props.onSelect }),
    h(MemLinks, { title: "Named together with", items: co, onSelect: props.onSelect }),
    h(MemLinks, { title: "Notes about it", items: notes, onSelect: props.onSelect }),
    facts.length ? null : h(MemNoFacts, { node: n, data: props.data, limit: props.limit, onLimit: props.onLimit, onSearch: props.onSearch, head: head }));
}

/** Why a name's details list none of its facts: it has none, or the graph did not load them. The list above takes
    every loaded fact, whatever the filters, so the filters are never the reason. */
function MemNoFacts(props) {
  const n = props.node, limit = props.limit || 0;
  if (n.facts === 0) return h("p", { className: "poly-muted poly-small" }, "No fact names it.");
  const hidden = props.data && props.data.hidden;
  return h("div", { className: "poly-mem-row-gap" },
    h("p", { className: "poly-muted poly-small" }, "None of its facts is loaded here: the graph holds at most " + num(limit) +
      " facts, those with a question and those about the names it shows first." + (hidden ? " Hidden facts never show." : "")),
    h("div", { className: "poly-inline" },
      limit < 1000 && props.onLimit ? h(Button, { variant: "ghost", onClick: function () {
        props.onLimit(1000);
        if (props.head.current && props.head.current.focus) props.head.current.focus();  // the button goes once they load
      } }, "Load up to 1,000 of each") : null,
      props.onSearch ? h(Button, { variant: "ghost", onClick: function () { props.onSearch(String(n.name || "")); } },
        "Search all facts for “" + n.name + "”") : null));
}

/** A copy Holographic merged into a fact: its text as it was, and the fact it became part of. */
function MemCopyDetails(props) {
  const n = props.node, into = props.index["f:" + n.into];
  return h("div", { className: "poly-mem-detail" },
    h(MemTitle, { focus: props.selected.focus }, "Fact #" + n.fact + ", merged"),
    h("p", { className: "poly-mem-text" }, n.text == null ? "Hidden: it looks like a secret or an instruction." : n.text || "No text."),
    h("div", { className: "poly-inline" }, h(Badge, { tone: "plain" }, "merged")),
    h(KeyValue, { items: [
      ["Merged into", into ? h(MemNodeLink, { node: into, onSelect: props.onSelect }) : "fact #" + n.into],
      ["Merged on", n.d ? MemDay(n.d) : null],
    ] }),
    h("p", { className: "poly-muted poly-small" }, "Recall brings only the fact it became part of. Its own history and confirmations stay under its number."));
}

function MemNoteDetails(props) {
  const n = props.node;
  const [read, setRead] = useState(false);
  const note = usePoll(read ? "/memory/note?path=" + encodeURIComponent(n.path) : null, MemPollMs);
  const out = MemNear(props, "link", "out").map(function (x) { return { node: x.node, more: x.node.kind === "ghost" ? "no such note" : null }; });
  const back = MemNear(props, "link", "in").map(function (x) { return { node: x.node }; });
  const names = MemNear(props, "bridge", "in").map(function (x) { return { node: x.node }; });
  return h("div", { className: "poly-mem-detail" },
    h(MemTitle, { focus: props.selected.focus }, n.name),
    h(KeyValue, { items: [
      ["File", n.path],
      ["Tags", (n.tags || []).length ? n.tags.map(function (t) { return "#" + t; }).join(" ") : null],
      ["Also called", (n.aliases || []).length ? n.aliases.join(", ") : null],
      ["Links", typeof n.links === "number" ? num(n.links) + " out, " + num(n.backlinks || 0) + " in" : null],
    ] }),
    h(MemLinks, { title: "Names it is about", items: names, onSelect: props.onSelect }),
    h(MemLinks, { title: "Links to", items: out, onSelect: props.onSelect }),
    h(MemLinks, { title: "Linked from", items: back, onSelect: props.onSelect }),
    n.large ? h("p", { className: "poly-muted poly-small" }, "Over 1 MB: listed, not read.")
      : !read ? h(Button, { onClick: function () { setRead(true); } }, "Show the text")
      : note.data ? h("pre", { className: "poly-mem-note-text", tabIndex: 0, "aria-label": "Text of " + n.name }, note.data.text || "This note is empty.")
      : note.error ? h(ErrorState, { title: "Could not read the note", error: note.error, onRetry: note.reload })
      : h(Skeleton, { lines: 3, label: "Loading the note" }));
}

function MemGhostDetails(props) {
  const n = props.node, from = MemNear(props, "link", "in").map(function (x) { return { node: x.node }; });
  return h("div", { className: "poly-mem-detail" },
    h(MemTitle, { focus: props.selected.focus }, n.name),
    h("p", null, "No note is called “" + n.name + "”, yet " + plural(n.backlinks || from.length, "note") + " link to it. Write it, and the link works."),
    h(MemLinks, { title: "Linked from", items: from, onSelect: props.onSelect }));
}

function MemTagDetails(props) {
  const n = props.node, notes = MemNear(props, "tag", "in").map(function (x) { return { node: x.node }; });
  return h("div", { className: "poly-mem-detail" },
    h(MemTitle, { focus: props.selected.focus }, "#" + n.name),
    h("p", null, plural(n.notes || notes.length, "note") + " in the graph carry this tag."),
    h(MemLinks, { title: "Notes", items: notes, onSelect: props.onSelect }));
}
