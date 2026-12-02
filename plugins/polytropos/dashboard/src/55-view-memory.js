// --- Memory: the memory provider's facts, what is always in the prompt, and the notes folder

function Memory() {
  const [store, setStore] = useState("");  // a store by its name, never by its place in the list
  const [query, setQuery] = useState("");
  const [typed, setTyped] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [gone, setGone] = useState({});
  const [asking, setAsking] = useState(null);
  const [note, setNote] = useState(null);
  const load = useCallback(function () {
    return api("/memory?store=" + encodeURIComponent(store) + "&q=" + encodeURIComponent(query)).then(function (d) { setData(d); setError(null); },
      function (e) { setError(message(e)); });
  }, [store, query]);
  useEffect(function () { load(); }, [load]);
  useEffect(function () { const t = setTimeout(function () { setQuery(typed.trim()); }, 300); return function () { clearTimeout(t); }; }, [typed]);
  useEffect(function () {  // while qmd indexes, look again now and then
    if (!data || !data.reindexing) return;
    const t = setTimeout(load, 3000);
    return function () { clearTimeout(t); };
  }, [data, load]);
  function forget(fact) {
    setAsking(null);
    api("/memory/forget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ store: fact.store, id: fact.id }) }).then(function () {
      setGone(function (g) { const n = Object.assign({}, g); n[fact.store + "\n" + fact.id] = true; return n; });  // ids are per store
      setNote("Forgotten. Holographic will not recall it again; copies in earlier sessions stay where they are.");
      setTimeout(load, 450);
    }, function (e) { setNote(null); setError(message(e)); });
  }
  function reindex() {
    post("/memory/reindex").then(load, function (e) { setError(message(e)); });
  }
  if (!data) return h(Card, { title: "Memory" }, error ? h(Problem, { text: error }) : h(Empty, null, "Loading…"));
  const confirm = C_confirm();
  return h("div", { className: "poly-stack" },
    h(Problem, { text: error }),
    h("div", { className: "poly-grid poly-grid-2" },
      h(Card, { title: "Memory provider" },
        data.provider ? h("div", { className: "poly-stats" },
          h(Stat, { value: data.total == null ? "unknown" : data.total, label: "facts in " + (data.provider === "holographic" ? "Holographic" + (data.holographic ? " " + data.holographic : "") : data.provider) }),
          h(Stat, { value: data.embeddings ? "on" : "off", label: data.embeddings ? "search by meaning, with " + (data.embedding_model || "a local model") : "search by meaning (by words only now)" }),
          h(Stat, { value: data.budget ? tokens(data.budget) : "no limit", label: "recall per turn, tokens" }))
          : h(Empty, null, "No memory provider: Hermes keeps only MEMORY.md and USER.md. Set up Holographic with hermes polytropos install --only memory."),
        data.hidden ? h("p", { className: "poly-muted poly-small" }, data.hidden + " facts are not shown, because they look like a secret or an instruction to the model.") : null),
      h(Card, { title: "Always in the prompt" },
        h("p", { className: "poly-muted poly-small" }, "Hermes puts MEMORY.md and USER.md in every system prompt, so every model gets them, cloud models too. Keep secrets out."),
        data.builtin.map(function (b) {
          return h("details", { key: b.name, className: "poly-builtin" },
            h("summary", null, h("strong", null, b.name), h("span", { className: "poly-muted" }, " " + b.entries.length + (b.entries.length === 1 ? " entry" : " entries") + (b.limit ? " · " + pct(b.chars, b.limit) + "% of " + num(b.limit) + " characters" : ""))),
            b.limit ? h(Bar, { value: pct(b.chars, b.limit), className: b.chars > b.limit ? "poly-bar-bad" : b.chars > 0.85 * b.limit ? "poly-bar-warn" : "poly-bar-ok" }) : null,
            b.entries.length ? h("ul", { className: "poly-entries" }, b.entries.map(function (e, i) { return h("li", { key: i }, e); })) : h(Empty, null, "Empty."));
        }))),
    data.provider === "holographic" ? h(Card, { title: "Facts", className: "poly-facts-card",
      extra: h("div", { className: "poly-inline" },
        data.stores.length > 1 ? h("select", { className: "poly-input", value: data.store, "aria-label": "Store", onChange: function (e) { setStore(e.target.value); } },
          data.stores.map(function (s) { return h("option", { key: s, value: s }, s); })) : null,
        h("input", { className: "poly-input", type: "search", placeholder: "Search facts", value: typed, "aria-label": "Search facts", onChange: function (e) { setTyped(e.target.value); } })) },
      note ? h("p", { className: "poly-notes poly-notes-calm", role: "status" }, note) : null,
      data.problem ? h(Problem, { text: data.problem }) : null,
      !query && data.facts.length < data.total ? h("p", { className: "poly-muted poly-small" }, "The " + num(data.facts.length) + " newest of " + num(data.total) + " facts are listed. Search looks in " + (data.searched < data.total ? "the newest " + num(data.searched) + "." : "all of them.")) :
        query && data.searched < data.total ? h("p", { className: "poly-muted poly-small" }, "Search looks in the newest " + num(data.searched) + " of " + num(data.total) + " facts.") : null,
      data.facts.length ? h("ul", { className: "poly-facts" }, data.facts.map(function (f) {
        return h("li", { key: f.id, className: "poly-fact" + (gone[data.store + "\n" + f.id] ? " poly-fact-gone" : "") },
          h("div", { className: "poly-fact-text" }, f.text),
          h("div", { className: "poly-fact-meta" },
            h("span", { className: "poly-mono poly-muted" }, "#" + f.id),
            f.cat ? h(Pill, { tone: "plain" }, f.cat) : null,
            f.trust_level ? h(Pill, { tone: f.trust_level === "low" ? "warn" : "plain" }, "trust " + f.trust_level) : null,
            (f.ents || []).slice(0, 4).map(function (e) { return h(Pill, { key: String(e), tone: "cloud" }, String(e)); }),
            h("button", { type: "button", className: "poly-link poly-forget", "aria-label": "Forget fact #" + f.id, onClick: function () { setAsking(Object.assign({}, f, { store: data.store })); } }, "Forget")));  // the store it was listed from
      })) : h(Empty, null, query ? "No fact matches." : "Holographic holds no facts yet. The agent stores them as you talk."),
      confirm && asking ? h(confirm, { open: true, title: "Forget this fact?", description: "“" + asking.text + "” goes for good, with its history. Holographic will not recall it again.",
        confirmLabel: "Forget", cancelLabel: "Keep", onConfirm: function () { forget(asking); }, onCancel: function () { setAsking(null); } }) : null,
      !confirm && asking ? h("div", { className: "poly-ask", role: "alertdialog", "aria-label": "Forget this fact?" },
        h("p", null, "Forget “" + asking.text + "” for good?"),
        h("div", { className: "poly-save-row" }, h(Button, { onClick: function () { forget(asking); } }, "Forget"), h(Button, { className: "poly-ghost", onClick: function () { setAsking(null); } }, "Keep"))) : null) : null,
    data.vault ? h(Card, { title: "Notes folder", extra: h(Button, { onClick: reindex, disabled: data.reindexing }, data.reindexing ? "Indexing…" : "Index again") },
      h("div", { className: "poly-stats" },
        h(Stat, { value: data.vault.notes, label: "notes in " + data.vault.path }),
        h(Stat, { value: data.vault.indexed ? ago(data.vault.indexed) : "never", label: "last indexed by qmd" })),
      data.vault.exists ? null : h(Problem, { text: "The folder is gone. Set it up again with hermes polytropos install --only memory --vault <folder>." }),
      h("p", { className: "poly-muted poly-small" }, "The agent searches it with notes_search and reads a note with notes_read. Requests to cloud models leave out what those tools return; the reference lists the exceptions, such as a context compression.")) : null);
}
function C_confirm() { return SDK.components && SDK.components.ConfirmDialog; }

POLY.views.push({ id: "memory", label: "Memory", order: 60, Component: Memory });
