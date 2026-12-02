// --- p2-memory-ui: what Holographic asks (its contradictions and the nightly review's questions) with the buttons that
// answer them, the week's changes, and MEMORY.md and USER.md with how much of their limit they use. An answer that
// cannot be taken back, or that changes the files every prompt carries, asks first. docs/dev/memory-ui.md.

/** A fact another item names, as a link to its details. A fact the export does not show is named by its number. */
function MemFactLink(props) {
  const f = props.fact || {};
  const words = props.label || (f.text == null ? "fact #" + f.id + " (its text is not shown)" : f.text);
  return h("button", { type: "button", className: "poly-link poly-mem-link", onClick: function () { props.onShow("f:" + f.id, true); } },
    words, f.status === "ended" ? " (ended)" : "");
}

/** Which of two contradicting facts recall puts first, and why (Holographic's relies.why). */
const MemRelies = {
  weight: "with its trust and age it weighs more",
  floor: "the other's trust is below the floor search uses, so recall never finds that one",
};
const MemReliesNone = {
  tie: "Recall weighs both the same, so either can come first.",
  neither_found: "Recall finds neither: both are below the trust floor search uses.",
  rerank: "The reranker orders them by each question's words, so either can come first.",
  settings_unknown: "Holographic's settings could not be read, so which one recall puts first is not known.",
};

function MemQuestionsCard(props) {
  const d = props.data, conflicts = d.conflicts || [], questions = d.questions || [];
  const [all, setAll] = useState(false);
  const n = conflicts.length + questions.length, cap = all ? n : 10;
  return h(Card, { title: "Needs your answer", label: "Needs your answer", className: "poly-mem-asks",
    extra: n ? h(Badge, { tone: "warn" }, plural(n, "question")) : null },
    !n ? h(EmptyState, null, d.problem ? "Holographic cannot answer now, so what it asks is not known." :
      "Holographic asks nothing now. Contradictions between facts and the nightly review's questions show up here.") : null,
    conflicts.length ? h(Section, { title: "Contradictions (" + num(conflicts.length) + ")" },
      h("ul", { className: "poly-mem-asklist" }, conflicts.slice(0, cap).map(function (c) {
        return h("li", { key: c.id, className: "poly-mem-ask" }, h(MemConflict, { conflict: c, store: props.store, onShow: props.onShow, onChanged: props.onChanged }));
      }))) : null,
    questions.length && conflicts.length < cap ? h(Section, { title: "From the nightly review (" + num(questions.length) + ")" },
      h("ul", { className: "poly-mem-asklist" }, questions.slice(0, cap - conflicts.length).map(function (q) {
        return h("li", { key: q.id, className: "poly-mem-ask" }, h(MemQuestion, { question: q, store: props.store, onShow: props.onShow, onChanged: props.onChanged }));
      }))) : null,
    n > cap ? h(Button, { variant: "ghost", onClick: function () { setAll(true); } }, "Show all " + num(n)) : null);
}

/** Asks before a fact ends. Holographic can take an end back only together with the last correction of other facts,
    so the page offers no undo and asks first instead. */
function MemEndDialog(props) {
  const f = props.fact || {};
  return h(ConfirmDialog, { open: !!props.open, title: "End fact #" + f.id + "?",
    description: (f.text == null ? "Fact #" + f.id : "“" + f.text + "”") + " no longer holds, and recall leaves it out from now on. " +
      "Its history stays, and the graph shows it under Ended facts. This cannot be undone here.",
    confirmLabel: props.busy ? "Ending…" : "End it", cancelLabel: "Keep it", loading: !!props.busy,
    onConfirm: function () { if (!props.busy) props.onConfirm(); }, onCancel: function () { if (!props.busy) props.onCancel(); } });
}

/** One contradiction: the two facts, which one recall relies on, and the side that no longer holds. Holographic ends
    that fact, once asked: recall leaves it out and its history stays. */
function MemConflict(props) {
  const c = props.conflict, change = MemUseChange();
  const [asking, setAsking] = useState(null);  // the fact to end, while the page asks
  const sides = [["A", c.a || {}], ["B", c.b || {}]], on = c.relies ? c.relies.on : null, why = c.relies ? c.relies.why : null;
  function end(f) {
    change.run(f.id, "/memory/end", { store: props.store, id: f.id }, function () {
      setAsking(null);
      notify("Ended fact #" + f.id + ". Recall leaves it out; its history stays.");
      props.onChanged();
    }, function () { setAsking(null); });
  }
  const first = sides.filter(function (s) { return s[1].id === on; })[0];
  return h("div", { className: "poly-mem-conflict" },
    h("ol", { className: "poly-mem-pair" }, sides.map(function (s) {
      return h("li", { key: s[0] }, h("span", { className: "poly-mem-label" }, s[0] + ":"), " ", h(MemFactLink, { fact: s[1], onShow: props.onShow }),
        s[1].id === on ? h(Badge, { tone: "plain" }, "recall puts it first") : null);
    })),
    h("p", { className: "poly-muted poly-small" }, first && MemRelies[why] ? "Recall puts " + first[0] + " first: " + MemRelies[why] + "."
      : MemReliesNone[why] || "Which one recall puts first is not known."),
    h("div", { className: "poly-inline poly-mem-answers" }, sides.map(function (s) {
      const f = s[1];
      if (f.status === "ended") return null;
      return h(Button, { key: s[0], disabled: !!change.busy, "aria-label": s[0] + " no longer holds: " + (f.text == null ? "fact #" + f.id : f.text),
        onClick: function () { setAsking(f); } }, change.busy === f.id ? "Ending…" : s[0] + " no longer holds");
    })),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(MemEndDialog, { open: !!asking, fact: asking, busy: !!change.busy, onConfirm: function () { end(asking); }, onCancel: function () { setAsking(null); } }));
}

/** One of the nightly review's questions, by its kind. */
function MemQuestion(props) {
  const q = props.question;
  if (q.kind === "merge") return h(MemMergeQuestion, props);
  if (q.kind === "memory_conflict") return h(MemEntryQuestion, props);
  if (q.kind === "relevant") return h(MemRelevantQuestion, props);
  if (q.kind === "queue") return h(MemQueueQuestion, props);
  return h("p", { className: "poly-small" }, "Holographic asks something this page does not know (" + String(q.kind) + "). Update Polytropos to answer it here.");
}

function MemMergeQuestion(props) {
  const q = props.question, keep = q.keep || {}, copy = q.copy || {}, change = MemUseChange();
  const [asking, setAsking] = useState(false);
  function merge() {
    change.run("merge", "/memory/merge", { store: props.store, question: q.id, keep: keep.id, copy: copy.id }, function () {
      setAsking(false);
      notify("Merged fact #" + copy.id + " into #" + keep.id + ".");
      props.onChanged();
    }, function () { setAsking(false); });
  }
  const extra = q.extra || [];
  return h("div", null,
    h("p", { className: "poly-mem-q" }, "These two facts look the same. Merge them?"),
    h("ol", { className: "poly-mem-pair" },
      h("li", null, h("span", { className: "poly-mem-label" }, "Keep:"), " ", h(MemFactLink, { fact: keep, onShow: props.onShow })),
      h("li", null, h("span", { className: "poly-mem-label" }, "Merge in:"), " ", h(MemFactLink, { fact: copy, onShow: props.onShow }))),
    q.covered ? h("p", { className: "poly-muted poly-small" }, "Every word of the second is in the first.")
      : extra.length ? h("p", { className: "poly-muted poly-small" }, "Only the second says: " + extra.join(", ") + ". Merging keeps the first one's text, so recall no longer brings those words.") : null,
    q.current === false ? h("p", { className: "poly-small" }, "One of the two changed since Holographic asked, so this question no longer applies. The nightly review asks again if they still look the same.")
      : h("div", { className: "poly-inline poly-mem-answers" },
        h(Button, { disabled: !!change.busy, "aria-label": "Merge them: keep fact #" + keep.id + ", merge in fact #" + copy.id, onClick: function () { setAsking(true); } }, "Merge them")),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: asking, title: "Merge fact #" + copy.id + " into #" + keep.id + "?",
      description: "Holographic keeps #" + keep.id + " and recall stops bringing #" + copy.id + ". The second's history stays under its own number. This cannot be undone here.",
      confirmLabel: change.busy ? "Merging…" : "Merge", cancelLabel: "Keep both", loading: !!change.busy,
      onConfirm: function () { if (!change.busy) merge(); }, onCancel: function () { if (!change.busy) setAsking(false); } }));
}

/** A MEMORY.md entry quoted by a question, masked as the server masks the file. */
function MemQuote(props) {
  return h("blockquote", { className: "poly-mem-quote" }, props.text == null ? "(the entry is not shown)" : props.text);
}

const MemStale = "The entry is no longer in MEMORY.md as written, so this question is out of date.";

/** A fact against a MEMORY.md entry: the fact holds (the entry goes) or the entry holds (the fact ends). */
function MemEntryQuestion(props) {
  const q = props.question, fact = q.fact || {}, change = MemUseChange();
  const [asking, setAsking] = useState(null);  // "remove" or "end", while the page asks
  function remove() {
    change.run("remove", "/memory/builtin", { file: "MEMORY.md", key: q.key, action: "remove" }, function () {
      setAsking(null);
      notify("Removed the entry from MEMORY.md.");
      props.onChanged();
    }, function () { setAsking(null); });
  }
  function end() {
    change.run("end", "/memory/end", { store: props.store, id: fact.id }, function () {
      setAsking(null);
      notify("Ended fact #" + fact.id + ". Recall leaves it out; its history stays.");
      props.onChanged();
    }, function () { setAsking(null); });
  }
  return h("div", null,
    h("p", { className: "poly-mem-q" }, "A fact and a MEMORY.md entry disagree. Which one holds?"),
    h("p", { className: "poly-small" }, h("span", { className: "poly-mem-label" }, "Fact:"), " ", h(MemFactLink, { fact: fact, onShow: props.onShow })),
    h("div", { className: "poly-small" }, h("span", { className: "poly-mem-label" }, "MEMORY.md:"), h(MemQuote, { text: q.entry })),
    q.key == null ? h("p", { className: "poly-muted poly-small" }, MemStale) : h("div", { className: "poly-inline poly-mem-answers" },
      h(Button, { disabled: !!change.busy, onClick: function () { setAsking("remove"); } }, "The fact holds: remove the entry"),
      fact.status === "ended" ? null : h(Button, { disabled: !!change.busy, onClick: function () { setAsking("end"); } },
        change.busy === "end" ? "Ending…" : "The entry holds: end the fact")),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: asking === "remove", destructive: true, title: "Remove this entry from MEMORY.md?",
      description: "“" + (q.entry || "") + "” goes from the file for good. Hermes puts MEMORY.md in every prompt, so no model reads it again.",
      confirmLabel: change.busy ? "Removing…" : "Remove", cancelLabel: "Keep it", loading: !!change.busy,
      onConfirm: function () { if (!change.busy) remove(); }, onCancel: function () { if (!change.busy) setAsking(null); } }),
    h(MemEndDialog, { open: asking === "end", fact: fact, busy: !!change.busy, onConfirm: end, onCancel: function () { setAsking(null); } }));
}

/** A MEMORY.md entry nobody mentioned for a while: still relevant? */
function MemRelevantQuestion(props) {
  const q = props.question, change = MemUseChange();
  const [asking, setAsking] = useState(false);
  function remove() {
    change.run("remove", "/memory/builtin", { file: "MEMORY.md", key: q.key, action: "remove" }, function () {
      setAsking(false);
      notify("Removed the entry from MEMORY.md.");
      props.onChanged();
    }, function () { setAsking(false); });
  }
  return h("div", null,
    h("p", { className: "poly-mem-q" }, "Still relevant? " + (typeof q.last_mention_days === "number"
      ? "No chat mentioned this MEMORY.md entry for " + plural(q.last_mention_days, "day") + "." : "No chat mentioned this MEMORY.md entry for a while.")),
    h(MemQuote, { text: q.text }),
    q.key == null ? h("p", { className: "poly-muted poly-small" }, MemStale) : h("div", { className: "poly-inline poly-mem-answers" },
      h(Button, { variant: "danger", disabled: !!change.busy, onClick: function () { setAsking(true); } }, "Remove it from MEMORY.md"),
      h("span", { className: "poly-muted poly-small" }, "To keep it, leave it: nothing changes.")),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: asking, destructive: true, title: "Remove this entry from MEMORY.md?",
      description: "“" + (q.text || "") + "” goes from the file for good. Hermes puts MEMORY.md in every prompt, so no model reads it again.",
      confirmLabel: change.busy ? "Removing…" : "Remove", cancelLabel: "Keep it", loading: !!change.busy,
      onConfirm: function () { if (!change.busy) remove(); }, onCancel: function () { if (!change.busy) setAsking(false); } }));
}

/** Writes to long-term memory that Hermes holds until the person approves them: counts only, never their text. */
function MemQueueQuestion(props) {
  const q = props.question;
  return h("div", null,
    h("p", { className: "poly-mem-q" }, plural(q.writes || 0, "write") + " to long-term memory " + ((q.writes || 0) === 1 ? "waits" : "wait") +
      " for your approval" + (q.oldest ? ", the oldest since " + MemDay(q.oldest) : "") + "." +
      (q.unreadable ? " " + plural(q.unreadable, "file") + " of them could not be read." : "")),
    h(CopyCommand, { command: "/memory pending", note: "Type it in a chat with Hermes, then /memory approve or /memory reject with an id, or all." }));
}

const MemWeekWords = { new: "New", chg: "Changed", end: "Ended", conf: "Confirmed", del: "Forgotten", mrg: "Merged", night: "Nightly review" };

/** Holographic's week: what changed, day by day, newest first. */
function MemWeekCard(props) {
  const [all, setAll] = useState(false);
  const week = props.data.week || [], shown = all ? week : week.slice(0, 30);
  const days = [];
  shown.forEach(function (e, i) {
    const d = String(e.d || "");
    if (!days.length || days[days.length - 1].d !== d) days.push({ d: d, items: [], key: d + "/" + days.length });
    days[days.length - 1].items.push({ e: e, key: d + "/" + i });
  });
  return h(Card, { title: "This week", className: "poly-mem-week" },
    !week.length ? h(EmptyState, null, props.data.problem ? "Holographic cannot answer now, so its week is not known." : "Nothing changed this week.")
      : h("ol", { className: "poly-mem-days" }, days.map(function (day) {
        return h("li", { key: day.key },
          h("h4", { className: "poly-section-title" }, MemDay(day.d, true)),
          h("ul", { className: "poly-mem-changes" }, day.items.map(function (it) {
            return h("li", { key: it.key }, h(MemChange, { e: it.e, onShow: props.onShow }));
          })));
      })),
    week.length > shown.length ? h(Button, { variant: "ghost", onClick: function () { setAll(true); } }, "Show all " + num(week.length)) : null);
}

/** One line of the week. */
function MemChange(props) {
  const e = props.e, word = h("span", { className: "poly-mem-label" }, (e.k === "chg" && e.how === "corrected" ? "Corrected" : MemWeekWords[e.k] || e.k) + ":");
  const fact = function (id, text) { return h(MemFactLink, { fact: { id: id, text: text }, onShow: props.onShow }); };
  if (e.k === "new" || e.k === "chg" || e.k === "end") return h("span", null, word, " ", fact(e.f, e.text));
  if (e.k === "conf") return h("span", null, word, " ", fact(e.f, e.text), e.by ? " by " + e.by : null);
  if (e.k === "del") return h("span", null, word, " fact #" + e.id + ". Its text went with it.");
  if (e.k === "mrg") return h("span", null, word, " fact #" + e.from + " into ", h(MemFactLink, { fact: { id: e.into }, label: "fact #" + e.into, onShow: props.onShow }));
  if (e.k === "night") {
    const alerts = e.alerts || [], stats = e.stats || {};
    const told = Object.keys(stats).map(function (k) { return k.replace(/_/g, " ") + " " + num(stats[k]); });
    return h("span", null, word, " it ran" + (alerts.length ? ", with " + plural(alerts.length, "alert") + " (" + alerts.join(", ").replace(/_/g, " ") + ")" : "") +
      (told.length ? ". " + told.join(", ") : "") + ".");
  }
  return h("span", null, word);
}

/** MEMORY.md and USER.md: how much of its limit each uses, its entries, and a warning by file and line where an entry
    looks like a secret (the page shows such an entry masked, never the secret). */
function MemBuiltinCard(props) {
  const files = props.data.builtin || [];
  return h(Card, { title: "Always in the prompt", className: "poly-mem-builtin" },
    h("p", { className: "poly-muted poly-small poly-mem-lead" }, "Hermes puts MEMORY.md and USER.md in every system prompt, so every model reads them, cloud models too."),
    files.length ? files.map(function (f) { return h(MemBuiltinFile, { key: f.name, file: f, onChanged: props.onChanged }); })
      : h(EmptyState, null, "This profile has neither MEMORY.md nor USER.md yet. Hermes writes them when the agent saves something there."));
}

function MemBuiltinFile(props) {
  const f = props.file, items = f.items, chars = f.chars || 0, limit = f.limit;
  const pct = limit ? Math.round((chars / limit) * 100) : null;
  const tone = pct == null ? undefined : pct > 100 ? "bad" : pct >= 90 ? "warn" : "ok";
  return h(Section, { title: f.name, className: "poly-mem-file" },
    h("div", { className: "poly-mem-use" },
      pct != null ? h(Bar, { value: Math.min(100, pct), tone: tone }) : null,
      h("span", { className: "poly-small poly-mem-use-text" }, num(chars) + (limit ? " of " + num(limit) + " characters (" + num(pct) + "%)" : " characters"))),
    limit && chars > limit ? h(Problem, { text: f.name + " is over its limit of " + num(limit) + " characters. Remove or shorten entries." }) : null,
    f.checked === false ? h("p", { className: "poly-muted poly-small" }, "No secret check ran: Hermes's redaction is not available here, so entries show as written.") : null,
    !items ? MemPlainEntries(f.entries || [])
      : !items.length ? h("p", { className: "poly-muted poly-small" }, "No entries.")
      : h("ul", { className: "poly-mem-entries" }, items.map(function (it) {
        return h("li", { key: it.key }, h(MemEntry, { file: f, item: it, onChanged: props.onChanged }));
      })));
}

/** Entries from a server that sends no items: the text only, nothing to act on. */
function MemPlainEntries(entries) {
  if (!entries.length) return h("p", { className: "poly-muted poly-small" }, "No entries.");
  return h("ul", { className: "poly-mem-entries" }, entries.map(function (text, i) { return h("li", { key: i }, h("p", { className: "poly-mem-text" }, text)); }));
}

const MemLines = function (l) { return l && l.length ? (l[0] === l[l.length - 1] ? "line " + l[0] : "lines " + l[0] + "–" + l[l.length - 1]) : null; };

/** One entry: its text, its lines, a secret warning, and Edit, Mask and Remove. Every change asks first: these files
    go to every model with each turn. */
function MemEntry(props) {
  const f = props.file, it = props.item, change = MemUseChange();
  const [text, setText] = useState(null);  // the edit being written
  const [asking, setAsking] = useState(null);  // "remove", "mask" or "edit"
  const secret = (it.secret_lines || []).length > 0;
  function run(action) {
    const body = { file: f.name, key: it.key, action: action };
    if (action === "edit") body.text = text.trim();
    change.run(action, "/memory/builtin", body, function () {
      setAsking(null);
      setText(null);
      notify(action === "remove" ? "Removed the entry from " + f.name + "." : action === "mask" ? "Masked the secret in " + f.name + "." : "Saved the entry in " + f.name + ".");
      props.onChanged();
    }, function () { setAsking(null); });
  }
  const asks = {
    remove: { title: "Remove this entry from " + f.name + "?", description: "“" + it.text + "” goes from the file for good, and no model reads it again.", label: "Remove", busy: "Removing…" },
    mask: { title: "Mask the secret in " + f.name + "?", description: "Hermes replaces the secret on " + MemLines(it.secret_lines) + " with its redaction mark, in the file itself. The secret is gone from it for good.", label: "Mask", busy: "Masking…" },
    edit: { title: "Save this entry in " + f.name + "?", description: "Every model reads the new text with each turn from now on.", label: "Save", busy: "Saving…" },
  };
  const ask = asking ? asks[asking] : null;
  const editId = "poly-mem-edit-" + f.name.replace(/\W/g, "") + "-" + it.key;
  return h("div", { className: "poly-mem-entry" },
    h("p", { className: "poly-mem-text" }, it.text),
    h("p", { className: "poly-muted poly-small" }, f.name + ", " + MemLines(it.lines)),
    secret ? h("p", { className: "poly-mem-secret", role: "note" }, h(StatusDot, { state: "warn" }),
      " " + f.name + " " + MemLines(it.secret_lines) + (it.secret_lines.length === 1 ? " looks" : " look") + " like a secret, so the page shows the entry masked. " +
      "Every model reads the file as it is.") : null,
    text !== null ? h("div", { className: "poly-mem-edit" },
      h("label", { htmlFor: editId, className: "poly-field-label" }, "New text"),
      h("textarea", { id: editId, className: "poly-input poly-mem-textarea", rows: 3, maxLength: 5000, value: text, onChange: function (e) { setText(e.target.value); } }),
      h("div", { className: "poly-save-row" },
        h(Button, { variant: "primary", disabled: !!change.busy || !text.trim() || text.trim() === it.text, onClick: function () { setAsking("edit"); } }, "Save"),
        h(Button, { variant: "ghost", disabled: !!change.busy, onClick: function () { setText(null); } }, "Cancel")))
      : h("div", { className: "poly-inline poly-mem-answers" },
        secret ? null : h(Button, { variant: "ghost", disabled: !!change.busy, "aria-label": "Edit the entry: " + it.text, onClick: function () { setText(it.text); } }, "Edit"),
        secret && f.checked ? h(Button, { disabled: !!change.busy, "aria-label": "Mask the secret in the entry on " + MemLines(it.lines), onClick: function () { setAsking("mask"); } }, "Mask the secret") : null,
        h(Button, { variant: "ghost", disabled: !!change.busy, "aria-label": "Remove the entry: " + it.text, onClick: function () { setAsking("remove"); } }, "Remove")),
    change.error ? h(Problem, { text: change.error.text }) : null,
    h(ConfirmDialog, { open: !!ask, destructive: asking !== "edit", title: ask ? ask.title : "", description: ask ? ask.description : "",
      confirmLabel: ask ? (change.busy ? ask.busy : ask.label) : "", cancelLabel: "Cancel", loading: !!change.busy,
      onConfirm: function () { if (!change.busy && asking) run(asking); }, onCancel: function () { if (!change.busy) setAsking(null); } }));
}
