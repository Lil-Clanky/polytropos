"use strict";
/* P2-memory-ui: the Memory view as Polytropos 0.4 serves it, in tests/dashboard_smoke.js. The fixtures add the graph,
   a fact's card and a note's text, so every run of the foundation renders the graph too (as its list: the smoke has no
   canvas). The checks load the view with a whole week of Holographic (contradictions, the nightly review's questions,
   MEMORY.md with a secret) and answer, forget, merge, mask, search and filter through it; then its empty, error and
   loading states, the Settings switch for graph_expansion, and the same without Hermes's components. */

function day(NOW, back) { return new Date((NOW - (back || 0) * 86400) * 1000).toISOString().slice(0, 10); }

const STORE = "memory_store.db";

function graphOf(NOW) {
  const today = day(NOW);
  function fact(id, text, more) {
    return Object.assign({ id: "f:" + id, kind: "fact", fact: id, text: text, cut: false, cat: "work", trust: 0.5, trust_level: "normal",
      status: "current", origin: "said", first: day(NOW, 12), rec: day(NOW, 12), recalls: 2, dup_of: null, weak: [], merged: 0, questions: [] }, more);
  }
  return {
    store: STORE, stores: [STORE, "work.db"], problem: null, made: today + "T08:00:00Z", hub_degree: 40, hidden: 1,
    hidden_why: { credential: 1 }, counts: { current: 239, ended: 1 },
    limits: { entities: { shown: 3, total: 3 }, facts: { shown: 6, exported: 6, total: 240 },
      notes: { shown: 2, total: 2, truncated: false }, ghosts: { shown: 1, total: 1 }, tags: { shown: 2, total: 2 } },
    nodes: [
      { id: "e:1", kind: "entity", entity: 1, name: "Ana", type: "person", standing: "settled", stale: false, aliases: ["Ana P."], facts: 4, degree: 3, hub: false },
      { id: "e:2", kind: "entity", entity: 2, name: "Project Lisbon", type: "topic", standing: "provisional", stale: false, aliases: [], facts: 3, degree: 45, hub: true },
      { id: "e:3", kind: "entity", entity: 3, name: "Bruno", type: "person", standing: "settled", stale: true, aliases: [], facts: 1, degree: 1, hub: false },
      fact(1, "Ana lives in Porto", { cat: "personal", trust: 0.72, trust_level: "strong", recalls: 5 }),
      fact(2, "Ana leads Project Lisbon", { questions: ["C1", "D-1"], merged: 1 }),
      fact(3, "Bruno leads Project Lisbon", { trust: 0.3, trust_level: "weak", origin: "inferred", weak: ["low_trust", "unconfirmed_inference"], questions: ["C1"] }),
      fact(4, "Ana runs Project Lisbon every week", { dup_of: 2, questions: ["D-1"] }),
      fact(5, "Ana moved to Lisbon", { first: today, rec: today, recalls: 0 }),
      fact(7, "Ana lived in Braga", { status: "ended", rec: day(NOW, 1) }),
      { id: "n:people/Ana.md", kind: "note", name: "Ana", path: "people/Ana.md", tags: ["people"], aliases: [], links: 2, backlinks: 1, large: false },
      { id: "n:projects/Project Lisbon.md", kind: "note", name: "Project Lisbon", path: "projects/Project Lisbon.md", tags: ["project"],
        aliases: ["Lisbon"], links: 1, backlinks: 1, large: false },
      { id: "g:porto trip", kind: "ghost", name: "Porto trip", backlinks: 1 },
      { id: "t:people", kind: "tag", name: "people", notes: 1 },
      { id: "t:project", kind: "tag", name: "project", notes: 1 },
    ],
    edges: [
      { source: "f:1", target: "e:1", kind: "about" }, { source: "f:2", target: "e:1", kind: "about" }, { source: "f:2", target: "e:2", kind: "about" },
      { source: "f:3", target: "e:3", kind: "about" }, { source: "f:3", target: "e:2", kind: "about" }, { source: "f:4", target: "e:1", kind: "about" },
      { source: "f:4", target: "e:2", kind: "about" }, { source: "f:5", target: "e:1", kind: "about" }, { source: "f:7", target: "e:1", kind: "about" },
      { source: "f:4", target: "f:2", kind: "duplicate" },
      { source: "f:2", target: "f:3", kind: "contradicts", id: "C1", score: 0.82, relies: "f:2", why: "weight" },
      { source: "f:2", target: "f:4", kind: "merge_question", id: "D-1", current: true },
      { source: "e:1", target: "e:2", kind: "co", weight: 2 }, { source: "e:2", target: "e:3", kind: "co", weight: 1 },
      { source: "n:people/Ana.md", target: "n:projects/Project Lisbon.md", kind: "link", weight: 1 },
      { source: "n:people/Ana.md", target: "g:porto trip", kind: "link", weight: 1 },
      { source: "n:projects/Project Lisbon.md", target: "n:people/Ana.md", kind: "link", weight: 1 },
      { source: "n:people/Ana.md", target: "t:people", kind: "tag" }, { source: "n:projects/Project Lisbon.md", target: "t:project", kind: "tag" },
      { source: "e:1", target: "n:people/Ana.md", kind: "bridge", by: "name" },
      { source: "e:2", target: "n:projects/Project Lisbon.md", kind: "bridge", by: "alias" },
    ],
    notes: { exists: true, count: 2, truncated: false },
  };
}

const BRIEF = {
  1: { id: 1, text: "Ana lives in Porto", status: "current", trust_level: "strong" },
  2: { id: 2, text: "Ana leads Project Lisbon", status: "current", trust_level: "normal" },
  3: { id: 3, text: "Bruno leads Project Lisbon", status: "current", trust_level: "weak" },
  4: { id: 4, text: "Ana runs Project Lisbon every week", status: "current", trust_level: "normal" },
};

function conflictOf(NOW) {
  return { id: "C1", score: 0.82, since: day(NOW, 2), differ: ["Ana", "Bruno"], relies: { on: 2, why: "weight" },
    a: BRIEF[2], b: BRIEF[3], shared: ["Project Lisbon"] };
}

function builtinOf() {
  const memory = [
    { key: "k1", text: "Likes short answers.", lines: [1, 1], secret_lines: [] },
    { key: "k2", text: "Lives in Lisbon, works on Project Lisbon.", lines: [3, 3], secret_lines: [] },
    { key: "k3", text: "Deploy key for the lab server:\n[REDACTED]", lines: [5, 6], secret_lines: [6] },
  ];
  return [
    { name: "MEMORY.md", path: "memories/MEMORY.md", entries: memory.map(function (i) { return i.text; }), items: memory, chars: 990, limit: 2200, checked: true },
    { name: "USER.md", path: "memories/USER.md", entries: [], items: [], chars: 0, limit: 1375, checked: true },
  ];
}

/** GET /memory of Polytropos 0.4 for a store with a week behind it. */
function memoryOf(NOW) {
  const g = graphOf(NOW);
  const facts = g.nodes.filter(function (n) { return n.kind === "fact"; }).map(function (n) {
    return { id: n.fact, text: n.text, cat: n.cat, origin: n.origin, trust: n.trust, trust_level: n.trust_level, status: n.status, from: null, to: null,
      first: n.first, rec: n.rec, recalls: n.recalls, dup_of: n.dup_of, weak: n.weak, merged: n.merged, questions: n.questions, ents: ["Ana"] };
  }).reverse();
  return {
    provider: "holographic", holographic: "0.4.0", embeddings: true, embedding_model: "nomic-embed-text", budget: 800,
    meaning: { on: true, model: "nomic-embed-text", where: "http://127.0.0.1:11434", answers: true, has_model: true, last_error: null },
    builtin: builtinOf(), stores: [STORE, "work.db"], store: STORE, total: 240, matched: facts.length, searched: 6,
    vault: { path: "~/notes", exists: true, notes: 2, truncated: false, newest: NOW - 600, index: "polytropos-abc", indexed: NOW - 7200, age: 7200, stale: true, qmd: true },
    hidden: 1, hidden_why: { credential: 1 }, counts: { current: 239, ended: 1 }, made: day(NOW) + "T08:00:00Z", facts: facts,
    conflicts: [conflictOf(NOW)],
    questions: [
      { id: "D-1", kind: "merge", keep: BRIEF[2], copy: BRIEF[4], covered: false, extra: ["runs", "every", "week"], current: true, status: "open" },
      { id: "D-2", kind: "memory_conflict", fact: BRIEF[1], entry: "Lives in Lisbon, works on Project Lisbon.", key: "k2",
        fact_numbers: [], memory_numbers: [], status: "open" },
      { id: "D-3", kind: "relevant", text: "Likes short answers.", key: "k1", last_mention_days: 45, status: "open" },
      { id: "D-4", kind: "queue", records: 2, writes: 2, unreadable: 0, oldest: day(NOW, 3), status: "open" },
    ],
    week: [
      { d: day(NOW), k: "new", f: 5, text: "Ana moved to Lisbon" },
      { d: day(NOW), k: "chg", how: "corrected", f: 2, text: "Ana leads Project Lisbon" },
      { d: day(NOW), k: "night", at: day(NOW) + "T03:00:00Z", alerts: ["low_recall"], stats: { merged: 1, ended: 0 } },
      { d: day(NOW, 1), k: "del", id: 9 },
      { d: day(NOW, 1), k: "mrg", from: 6, into: 2 },
      { d: day(NOW, 1), k: "conf", f: 1, text: "Ana lives in Porto", by: "you" },
      { d: day(NOW, 1), k: "end", f: 7, text: "Ana lived in Braga" },
    ],
  };
}

/** GET /memory/fact for one fact of the graph, with its history, names, questions and contradictions. */
function factOf(NOW, id) {
  const n = graphOf(NOW).nodes.filter(function (x) { return x.id === "f:" + id; })[0];
  if (!n) return null;
  const out = { id: id, text: n.text, cat: n.cat, origin: n.origin, trust: n.trust, trust_level: n.trust_level, status: n.status,
    first: n.first, rec: n.rec, recalls: n.recalls, last: n.recalls ? day(NOW, 1) : null, via: "memory tool", by: "assistant",
    conf: [], mergedFrom: [], weak: n.weak, versions: [{ seq: 1, status: n.status, rec: n.rec, text: n.text }],
    ents: [{ id: 1, name: "Ana" }], questions: n.questions, conflicts: [], merges: [] };
  if (id === 2) {
    out.ents.push({ id: 2, name: "Project Lisbon" });
    out.conf = [{ at: day(NOW, 5) }];
    out.mergedFrom = [{ id: 6 }];
    out.versions = [{ seq: 1, status: "corrected", rec: day(NOW, 12), text: null }, { seq: 2, status: "current", rec: day(NOW), text: n.text }];
    out.conflicts = [conflictOf(NOW)];
  }
  return out;
}

const ACTIONS = [{ id: "memory.reindex", label: "Index the notes again", part: "qmd", confirm: null, available: true, why: null }];

module.exports = {
  fixtures: function (o, NOW) {
    return {
      "GET /memory/graph": graphOf(NOW),
      "GET /memory/fact": function (rest) { return factOf(NOW, Number(new URLSearchParams(rest.split("?")[1]).get("id"))) || factOf(NOW, 1); },
      "GET /memory/note": { path: "people/Ana.md", text: "# Ana\n\nLeads [[Project Lisbon]]. See [[Porto trip]].", size: 52 },
    };
  },

  checks: async function (H) {
    const assert = H.assert, NOW = H.NOW;
    function says(tree, where, parts) {
      const text = H.textOf(tree);
      parts.forEach(function (p) { assert(text.indexOf(p) >= 0, where + ": shows " + JSON.stringify(p)); });
    }
    function lacks(tree, where, parts) {
      const text = H.textOf(tree);
      parts.forEach(function (p) { assert(text.indexOf(p) < 0, where + ": does not show " + JSON.stringify(p)); });
    }
    function labelled(label) { return function (n) { return n.props["aria-label"] === label; }; }
    function dialog(tree, title) { return H.findOne(tree, function (n) { return n.props.role === "alertdialog" && n.props["aria-label"] === title; }, "the dialog " + title); }
    function sent(env, method) {
      return env.calls.filter(function (c) { return c.method === (method || "POST"); }).map(function (c) { return [c.url.slice(H.API.length), c.body]; });
    }
    function rows(tree) { return H.findAll(tree, H.hasClass("poly-mem-row")).map(function (n) { return H.textOf(n); }); }
    function memoryRoutes(extra) {
      return Object.assign({
        "GET /memory": function (rest) {
          const q = new URLSearchParams(rest.split("?")[1] || "").get("q"), m = memoryOf(NOW);
          if (q) {
            m.facts = m.facts.filter(function (f) { return f.text.toLowerCase().indexOf(q.toLowerCase()) >= 0; });
            m.matched = m.facts.length;
          }
          return m;
        },
        "GET /actions": { actions: H.fixtures()["GET /actions"].actions.concat(ACTIONS) },
        "POST /actions/memory.reindex": { job: "j-index" },
        "GET /jobs/j-index": { id: "j-index", action: "memory.reindex", state: "done", started: NOW, ended: NOW,
          lines: ["$ qmd --index polytropos-abc update", "Indexed 2 notes"], result: { index: "polytropos-abc" }, error: null },
        "POST /memory/end": { status: "ended", to: day(NOW) },
        "POST /memory/merge": { into: 2, merged: [4] },
        "POST /memory/forget": { forgotten: true, scrub: null },
        "POST /memory/correct": { status: "corrected" },
        "POST /memory/confirm": { confirmed: true, confirmations: 1, trust: 0.55, origin: "confirmed" },
        "POST /memory/builtin": function (rest, body) { return { file: body.file, done: body.action }; },
      }, extra || {});
    }
    async function open(options) {
      const env = H.load(Object.assign({ url: "/polytropos?view=memory" }, options));
      if (options.lang) env.window.document.documentElement.lang = options.lang;  // Hermes's language, not the browser's
      const root = env.root(), roots = [env.h(env.registered.page)];
      const tree = await root.settle(roots);
      return { env: env, root: root, roots: roots, tree: tree };
    }
    async function press(page, test, what) {
      H.click(H.findOne(page.tree, test, what));
      page.tree = await page.root.settle(page.roots);
      return page.tree;
    }

    // --- the whole view, with Hermes's components
    let page = await open({ components: true, routes: memoryRoutes() });
    let tree = page.tree;
    H.clean(page.root, tree, "memory, a full week");
    says(tree, "status", ["Holographic 0.4.0", "240 facts, 1 of them ended", "The router keeps recalled memory away from them.",
      "On, with nomic-embed-text at http://127.0.0.1:11434.", "1 fact is not shown because it looks like a secret or an instruction"]);
    says(tree, "questions", ["Needs your answer", "5 questions", "Contradictions (1)", "Ana leads Project Lisbon", "Bruno leads Project Lisbon",
      "recall puts it first", "Recall puts A first: with its trust and age it weighs more.", "From the nightly review (4)",
      "These two facts look the same. Merge them?", "Only the second says: runs, every, week.", "A fact and a MEMORY.md entry disagree.",
      "Still relevant? No chat mentioned this MEMORY.md entry for 45 days.", "2 writes to long-term memory wait for your approval", "/memory pending"]);
    says(tree, "week", ["This week", "New:", "Corrected:", "Nightly review: it ran, with 1 alert (low recall). merged 1, ended 0.",
      "Forgotten: fact #9. Its text went with it.", "Merged: fact #6 into fact #2", "Confirmed:", " by you", "Ended:"]);
    says(tree, "MEMORY.md and USER.md", ["Always in the prompt", "990 of 2,200 characters (45%)", "MEMORY.md, lines 5–6",
      "MEMORY.md line 6 looks like a secret, so the page shows the entry masked.", "0 of 1,375 characters (0%)", "No entries."]);
    lacks(tree, "a secret entry", ["Edit the entry: Deploy key"]);
    says(tree, "graph", ["Memory graph", "This browser draws no graph here, so the list shows every item.", "11 of 248 shown",
      "facts 5 of 240", "Facts (5)", "People (2)", "Topics and names (1)", "Notes (2)", "Missing notes (1)", "Load up to 1,000 of each"]);
    lacks(tree, "graph", ["Ana lived in Braga" + "ended"]);  // ended facts wait for their filter
    says(tree, "notes folder", ["Notes folder", "Notes changed since the last index.", "Index the notes again"]);
    assert(rows(tree).indexOf("Bruno leads Project Lisbonweak trust") >= 0, "a weak fact says so in its row");
    assert(rows(tree).indexOf("Project Lisbonhub · 3 facts") >= 0, "a hub says so in its row");
    assert(rows(tree).indexOf("Ana lives in Portostrong trust") >= 0, "a strong fact says so in its row");
    assert(!rows(tree).some(function (r) { return r.indexOf("normal trust") >= 0; }), "the usual trust goes unsaid in the rows");
    H.ok("memory: status, questions, week, MEMORY.md with a secret, the graph as a list, the notes folder");

    // dates and trust follow Hermes's language (<html lang>), as every other view does
    const german = await open({ components: true, lang: "de", routes: memoryRoutes() });
    const weekDe = H.textOf(H.findOne(german.tree, H.hasClass("poly-mem-week"), "the week"));
    assert(/Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag/.test(weekDe), "the week names its days in German");
    assert(!/Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday/.test(weekDe), "and not in the browser's language");
    says(await press(german, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana leads Project Lisbon") === 0; },
      "the row of fact #2"), "a fact in German", ["0,50"]);
    H.ok("memory: dates and trust in Hermes's language");

    // a fact: its card, its contradictions, then Forget with its warning
    tree = await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana leads Project Lisbon") === 0; }, "the row of fact #2");
    H.clean(page.root, tree, "memory, a fact");
    assert.strictEqual(page.env.asked("/memory/fact?store=" + STORE + "&id=2"), 1, "the card asks for the fact once");
    says(tree, "a fact", ["Fact #2", "current", "normal trust", "your own words", "0.50", "2 times, last on", "through memory tool by assistant",
      "#6", "Names in it", "Holographic asks about it: C1, D-1.", "History, 2 versions", "the text before a correction, never shown",
      "Show contradictions (1)"]);
    tree = await press(page, H.button("Show contradictions (1)"), "Show contradictions");
    H.clean(page.root, tree, "memory, a fact's contradictions");
    assert(H.findOne(tree, H.button("Hide contradictions (1)"), "Hide").props["aria-expanded"] === true, "the toggle says it is open");
    tree = await press(page, H.button("Confirm it holds"), "Confirm it holds");
    says(tree, "confirmed", ["Confirmed. Its trust is now 0.55."]);
    tree = await press(page, H.button("Correct"), "Correct");
    const box = H.findOne(tree, function (n) { return n.tag === "textarea" && n.props.id === "poly-mem-correct"; }, "the correction");
    box.props.onChange({ target: { value: "Ana leads Project Lisbon since November" } });
    tree = page.tree = await page.root.settle(page.roots);
    tree = await press(page, H.button("Save the correction"), "Save the correction");
    H.clean(page.root, tree, "memory, a correction");
    tree = await press(page, H.button("Forget"), "Forget");
    const ask = dialog(tree, "Forget this fact?");
    says(ask, "the forget dialog", ["That stops future recall of it"]);
    H.click(H.findOne(ask, H.button("Forget"), "the dialog's Forget"));
    tree = page.tree = await page.root.settle(page.roots);
    H.clean(page.root, tree, "memory, a fact forgotten");
    assert.deepStrictEqual(sent(page.env).slice(-3), [["/memory/confirm", { store: STORE, id: 2 }],
      ["/memory/correct", { store: STORE, id: 2, text: "Ana leads Project Lisbon since November" }], ["/memory/forget", { store: STORE, id: 2 }]],
      "confirm, correct and forget post the fact by store and id");
    assert(!rows(tree).some(function (r) { return r.indexOf("Ana leads Project Lisbon") === 0; }), "a forgotten fact leaves the list at once");
    says(tree, "after forget", ["Select an item in the graph or the list to see it here."]);
    H.ok("memory: a fact's card, its contradictions, confirm, correct, and forget after its warning");

    // the answers: a contradiction, a merge, a MEMORY.md entry; and the entries themselves
    page = await open({ components: true, routes: memoryRoutes() });
    await press(page, labelled("A no longer holds: Ana leads Project Lisbon"), "A no longer holds");
    const ending = dialog(page.tree, "End fact #2?");
    says(ending, "the end dialog", ["“Ana leads Project Lisbon” no longer holds", "Ended facts", "This cannot be undone here."]);
    assert.deepStrictEqual(sent(page.env), [], "ending a fact asks first");
    H.click(H.findOne(ending, H.button("End it"), "the dialog's End it"));
    page.tree = await page.root.settle(page.roots);
    says(page.tree, "ended", ["Ended fact #2. Recall leaves it out; its history stays."]);
    await press(page, H.button("Merge them"), "Merge them");
    let merge = dialog(page.tree, "Merge fact #4 into #2?");
    says(merge, "the merge dialog", ["Keep both"]);
    H.click(H.findOne(merge, H.button("Merge"), "the dialog's Merge"));
    page.tree = await page.root.settle(page.roots);
    await press(page, H.button("The entry holds: end the fact"), "The entry holds");
    H.click(H.findOne(dialog(page.tree, "End fact #1?"), H.button("End it"), "the dialog's End it"));
    page.tree = await page.root.settle(page.roots);
    await press(page, labelled("Remove the entry: Likes short answers."), "Remove an entry");
    H.click(H.findOne(dialog(page.tree, "Remove this entry from MEMORY.md?"), H.button("Remove"), "the dialog's Remove"));
    page.tree = await page.root.settle(page.roots);
    await press(page, H.button("Mask the secret"), "Mask the secret");
    says(dialog(page.tree, "Mask the secret in MEMORY.md?"), "the mask dialog", ["the secret on line 6"]);
    H.click(H.findOne(dialog(page.tree, "Mask the secret in MEMORY.md?"), H.button("Mask"), "the dialog's Mask"));
    page.tree = await page.root.settle(page.roots);
    await press(page, labelled("Edit the entry: Lives in Lisbon, works on Project Lisbon."), "Edit an entry");
    const edit = H.findOne(page.tree, function (n) { return n.tag === "textarea" && n.props.id === "poly-mem-edit-MEMORYmd-k2"; }, "the entry's text");
    edit.props.onChange({ target: { value: "Lives in Porto, works on Project Lisbon." } });
    page.tree = await page.root.settle(page.roots);
    H.clean(page.root, page.tree, "memory, an entry in edit");
    await press(page, H.button("Save"), "Save the entry");
    H.click(H.findOne(dialog(page.tree, "Save this entry in MEMORY.md?"), H.button("Save"), "the dialog's Save"));
    page.tree = await page.root.settle(page.roots);
    H.clean(page.root, page.tree, "memory, after the answers");
    assert.deepStrictEqual(sent(page.env), [
      ["/memory/end", { store: STORE, id: 2 }],
      ["/memory/merge", { store: STORE, question: "D-1", keep: 2, copy: 4 }],
      ["/memory/end", { store: STORE, id: 1 }],
      ["/memory/builtin", { file: "MEMORY.md", key: "k1", action: "remove" }],
      ["/memory/builtin", { file: "MEMORY.md", key: "k3", action: "mask" }],
      ["/memory/builtin", { file: "MEMORY.md", key: "k2", action: "edit", text: "Lives in Porto, works on Project Lisbon." }],
    ], "every answer posts what it names, and only after its confirmation where it asks one");
    H.ok("memory: a contradiction ended, a merge, a MEMORY.md entry removed, masked and edited after their confirmation");

    // search: typing filters what is loaded; only a sent search asks the server, once
    const search = function () { return H.findOne(page.tree, function (n) { return n.props.id === "poly-mem-search"; }, "the search box"); };
    const asked = function () { return page.env.calls.filter(function (c) { return c.url.indexOf("&q=") >= 0; }).length; };
    search().props.onChange({ target: { value: "Bruno" } });
    page.tree = await page.root.settle(page.roots);
    search().props.onChange({ target: { value: "Lisbon" } });
    page.tree = await page.root.settle(page.roots);
    assert.strictEqual(asked(), 0, "typing asks the server nothing");
    assert(rows(page.tree).every(function (r) { return r.toLowerCase().indexOf("lisbon") >= 0; }), "typing filters the list");
    H.findOne(page.tree, function (n) { return n.tag === "form" && n.props.role === "search"; }, "the search form").props.onSubmit({ preventDefault: function () {} });
    page.tree = await page.root.settle(page.roots);
    H.clean(page.root, page.tree, "memory, a search");
    assert.strictEqual(page.env.asked("/memory?store=" + STORE + "&q=Lisbon"), 1, "a sent search asks once");
    says(page.tree, "a search", ["4 facts match “Lisbon”", "The search looks in the newest 6 of 240 facts."]);
    lacks(H.findOne(page.tree, labelled("Search results"), "the results"), "a search", ["normal trust"]);
    await press(page, H.button("Clear the search"), "Clear the search");
    lacks(page.tree, "a cleared search", ["match “Lisbon”"]);

    // the notes: a note's text on request, the store's other names, and qmd's index again
    search().props.onChange({ target: { value: "" } });
    page.tree = await page.root.settle(page.roots);
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana") === 0 && H.textOf(n).indexOf("1 backlink") >= 0; }, "the note Ana");
    says(page.tree, "a note", ["people/Ana.md", "#people", "2 out, 1 in", "Names it is about", "Links to", "Porto trip", "no such note"]);
    await press(page, H.button("Show the text"), "Show the text");
    H.clean(page.root, page.tree, "memory, a note's text");
    says(page.tree, "a note's text", ["Leads [[Project Lisbon]]."]);
    await press(page, function (n) { return H.hasClass("poly-mem-link")(n) && H.textOf(n) === "Porto trip"; }, "the missing note");
    says(page.tree, "a missing note", ["No note is called “Porto trip”, yet 1 note link to it."]);
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Project Lisbon") === 0 && H.textOf(n).indexOf("hub") >= 0; }, "the hub");
    H.clean(page.root, page.tree, "memory, a hub");
    says(page.tree, "a hub", ["Topic", "not settled", "A hub: in more than 40 links.", "Named together with", "Notes about it", "by an alias"]);
    await press(page, H.button("Index the notes again"), "Index the notes again");
    H.clean(page.root, page.tree, "memory, notes indexed");
    assert.deepStrictEqual(sent(page.env).slice(-1), [["/actions/memory.reindex", { args: {} }]], "Index again runs memory.reindex");
    says(page.tree, "indexed", ["Index the notes again: done"]);
    await press(page, H.button("Load up to 1,000 of each"), "Load more");
    assert.strictEqual(page.env.asked("/memory/graph?store=&limit=1000"), 1, "Load more asks for up to 1,000 of each");
    H.clean(page.root, page.tree, "memory, up to 1,000 of each");
    says(page.tree, "up to 1,000 of each", ["The graph loads at most 1,000 of each kind.", "A hub: in more than 40 links."]);
    H.ok("memory: search sent once, notes, a missing note, a hub, Index again, Load more with the details kept");

    // --- without Hermes's components: the same view, and the filters
    page = await open({ components: false, routes: memoryRoutes() });
    H.clean(page.root, page.tree, "memory without components");
    const check = function (id) { return H.findOne(page.tree, function (n) { return n.tag === "input" && n.props.id === id; }, id); };
    check("poly-mem-ended").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    assert(rows(page.tree).some(function (r) { return r.indexOf("Ana lived in Bragaended") === 0; }), "Ended facts shows them, marked ended");
    check("poly-mem-weak").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    assert.deepStrictEqual(H.findAll(page.tree, H.hasClass("poly-mem-row-text")).map(H.textOf).sort(),
      ["Bruno", "Bruno leads Project Lisbon", "Project Lisbon"], "weak trust keeps those facts and the names they are about");
    check("poly-mem-weak").props.onChange({ target: { checked: false } });
    check("poly-mem-kind-tag").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    says(page.tree, "tags", ["Tags (2)", "#people"]);
    H.clean(page.root, page.tree, "memory without components, filtered");
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana moved to Lisbon") === 0; }, "a fact, without components");
    await press(page, H.button("Forget"), "Forget, without components");
    H.clean(page.root, page.tree, "memory without components, the forget dialog");
    H.click(H.findOne(dialog(page.tree, "Forget this fact?"), H.button("Forget"), "the dialog's Forget"));
    page.tree = await page.root.settle(page.roots);
    assert.deepStrictEqual(sent(page.env).slice(-1), [["/memory/forget", { store: STORE, id: 5 }]], "Forget asks first without components too");
    H.ok("memory without components: filters by ended, weak trust and kind; forget asks first");

    // --- merged copies: a filter of their own, faded beside the fact they became part of, with their details
    page = await open({ components: false, routes: memoryRoutes({ "GET /memory/merges": { store: STORE, problem: null, merges: [
      { from: 6, into: 2, d: day(NOW, 1), text: "Ana leads the Lisbon project", cut: false }, { from: 12, into: 99, d: day(NOW, 2), text: null, cut: false }] } }) });
    assert.strictEqual(page.env.calls.filter(function (c) { return c.url.indexOf("/memory/merges") >= 0; }).length, 0, "copies are asked for only when shown");
    check("poly-mem-kind-copy").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    H.clean(page.root, page.tree, "memory, merged copies");
    assert.strictEqual(page.env.asked("/memory/merges?store=" + STORE), 1, "the filter asks for the store's copies once");
    says(page.tree, "merged copies", ["Merged copies (1)", "merged copies 1 of 2"]);
    assert(rows(page.tree).indexOf("Ana leads the Lisbon projectmerged · into fact #2") >= 0, "a copy says what it became part of");
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana leads the Lisbon project") === 0; }, "the copy");
    H.clean(page.root, page.tree, "memory, a merged copy");
    says(H.findOne(page.tree, labelled("Details"), "the details"), "a merged copy", ["Fact #6, merged", "Ana leads the Lisbon project", "Merged into",
      "Ana leads Project Lisbon", "Recall brings only the fact it became part of."]);
    check("poly-mem-weak").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    says(page.tree, "copies under a fact filter", ["Merged copies show only without Only weak trust and Only this week."]);
    page = await open({ components: false, routes: memoryRoutes() });
    check("poly-mem-kind-copy").props.onChange({ target: { checked: true } });
    page.tree = await page.root.settle(page.roots);
    says(page.tree, "copies from an older server", ["The dashboard still runs an older Polytropos that lists no merged copies."]);
    H.ok("memory: merged copies on their filter, with their details; a fact filter and an older server say why none show");

    // --- another store: while it loads, the page keeps its frame, the filters and the search; then shows that store
    const WORK = { id: "f:21", kind: "fact", fact: 21, text: "Ana plans the Porto office", cut: false, cat: "work", trust: 0.5, trust_level: "normal",
      status: "current", origin: "said", first: day(NOW, 3), rec: day(NOW, 3), recalls: 0, dup_of: null, weak: [], merged: 0, questions: [] };
    const storeOf = function (rest) { return new URLSearchParams(rest.split("?")[1] || "").get("store") || STORE; };
    const stores = function (answers) {  // answers false: every store gets the first store's answer, as a poll still holds it
      return memoryRoutes({
        "GET /memory": function (rest) { const m = memoryOf(NOW); return answers ? Object.assign(m, { store: storeOf(rest) }) : m; },
        "GET /memory/graph": function (rest) {
          const g = graphOf(NOW), want = storeOf(rest);
          return answers && want !== STORE ? Object.assign(g, { store: want, nodes: g.nodes.concat([WORK]) }) : g;
        } });
    };
    const pickStore = async function (name) {
      H.findOne(page.tree, function (n) { return n.props.id === "poly-mem-store"; }, "the store").props.onChange({ target: { value: name } });
      page.tree = await page.root.settle(page.roots);
    };
    for (const answers of [false, true]) {
      page = await open({ components: false, routes: stores(answers) });
      check("poly-mem-ended").props.onChange({ target: { checked: true } });
      search().props.onChange({ target: { value: "Ana" } });
      page.tree = await page.root.settle(page.roots);
      await pickStore("work.db");
      H.clean(page.root, page.tree, "memory, another store" + (answers ? "" : " that loads"));
      assert.strictEqual(page.env.asked("/memory/graph?store=work.db&limit=300"), 1, "the graph of the store picked");
      assert.strictEqual(search().props.value, "Ana", "the search stays");
      assert.strictEqual(H.findOne(page.tree, function (n) { return n.props.id === "poly-mem-store"; }, "the store").props.value, "work.db", "the store picked shows");
      if (!answers) {
        assert.strictEqual(H.findAll(page.tree, labelled("Loading the memory of work.db")).length, 1, "the cards wait for the store picked");
        assert.strictEqual(H.findAll(page.tree, labelled("Loading the memory graph of work.db")).length, 1, "the graph waits for the store picked");
        lacks(page.tree, "another store that loads", ["Needs your answer", "Ana leads Project Lisbon"]);  // never another store's facts under its name
      } else {
        assert.strictEqual(check("poly-mem-ended").props.checked, true, "the filters stay");
        assert(rows(page.tree).indexOf("Ana plans the Porto office") >= 0, "the store picked shows");
        assert(rows(page.tree).indexOf("Ana lived in Bragaended") >= 0, "with the filters as they were");
        assert(rows(page.tree).every(function (r) { return r.toLowerCase().indexOf("ana") >= 0; }), "and the search as it was");
        says(page.tree, "another store", ["Needs your answer"]);
      }
    }
    H.ok("memory: another store keeps the filters and the search, and shows nothing of the last store under its name");

    // --- a name whose facts the graph did not load, and one with none
    const names = function () {
      const g = graphOf(NOW);
      g.nodes = g.nodes.concat([
        { id: "e:4", kind: "entity", entity: 4, name: "Carla", type: "person", standing: "settled", stale: false, aliases: [], facts: 2, degree: 0, hub: false },
        { id: "e:5", kind: "entity", entity: 5, name: "Dora", type: "person", standing: "settled", stale: false, aliases: [], facts: 0, degree: 0, hub: false }]);
      return g;
    };
    page = await open({ components: true, routes: memoryRoutes({ "GET /memory/graph": names }) });
    const side = function () { return H.findOne(page.tree, labelled("Details"), "the details"); };
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Dora") === 0; }, "a name without facts");
    says(side(), "a name without facts", ["No fact names it."]);
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Carla") === 0; }, "a name whose facts are not loaded");
    H.clean(page.root, page.tree, "memory, a name whose facts are not loaded");
    says(side(), "a name whose facts are not loaded", ["None of its facts is loaded here: the graph holds at most 300 facts", "Hidden facts never show."]);
    lacks(side(), "a name whose facts are not loaded", ["as filtered"]);
    H.click(H.findOne(side(), H.button("Search all facts for “Carla”"), "Search all facts for Carla"));
    page.tree = await page.root.settle(page.roots);
    assert.strictEqual(page.env.asked("/memory?store=" + STORE + "&q=Carla"), 1, "a name's search asks the server once");
    assert.strictEqual(search().props.value, "Carla", "the search box shows what was asked");
    says(page.tree, "a name's search", ["0 facts match “Carla”", "No fact holds all of these words"]);
    H.click(H.findOne(side(), H.button("Load up to 1,000 of each"), "Load more, from the details"));
    page.tree = await page.root.settle(page.roots);
    H.clean(page.root, page.tree, "memory, a name after Load more");
    assert.strictEqual(page.env.asked("/memory/graph?store=&limit=1000"), 1, "the details' Load more asks for up to 1,000 of each");
    says(side(), "a name after Load more", ["Carla", "None of its facts is loaded here: the graph holds at most 1,000 facts"]);
    H.ok("memory: a name says why it lists no facts, and offers Load more and Search");

    // --- the honest states
    const bare = { "GET /memory": { provider: null, holographic: null, embeddings: false, embedding_model: null, budget: 0,
        meaning: { on: false, model: null, where: null, answers: null, has_model: null, last_error: null },
        builtin: builtinOf().map(function (f) { return Object.assign({}, f, { items: [], entries: [], chars: 0 }); }), vault: null, stores: [], facts: [], total: 0, hidden: 0 },
      "GET /memory/graph": { store: null, stores: [], problem: null, nodes: [], edges: [], limits: {}, hub_degree: 40, hidden: 0, notes: null } };
    const setUp = { id: "install.memory", label: "Set up memory", part: "holographic", confirm: "This makes Holographic this profile's memory provider.", available: true, why: null };
    const states = [
      ["no provider", bare, ["None. Hermes keeps only MEMORY.md and USER.md", "hermes polytropos install --only memory", "This server does not offer this action.",
        "No notes folder yet.", "hermes polytropos vault <folder>"], ["Needs your answer", "Memory graph", "Set up memory", "The list holds the vaults"]],
      ["no provider, with Set up memory", Object.assign({}, bare, { "GET /actions": { actions: H.fixtures()["GET /actions"].actions.concat(ACTIONS, [setUp]) } }),
        ["None. Hermes keeps only MEMORY.md and USER.md", "Set up memory"], ["hermes polytropos install --only memory", "Memory graph"]],
      ["an empty store", { "GET /memory": Object.assign(memoryOf(NOW), { total: 0, facts: [], conflicts: [], questions: [], week: [], hidden: 0, counts: {},
          meaning: { on: true, model: "nomic-embed-text", where: "http://127.0.0.1:11434", answers: true, has_model: false, last_error: null } }),
        "GET /memory/graph": { store: STORE, stores: [STORE], problem: null, nodes: [], edges: [], limits: { facts: { shown: 0, total: 0 } }, hub_degree: 40, hidden: 0, notes: null } },
        ["Holographic asks nothing now.", "Nothing changed this week.", "Holographic holds no facts yet.", "ollama pull nomic-embed-text"], ["Contradictions ("]],
      ["a busy store", { "GET /memory": Object.assign(memoryOf(NOW), { problem: "The memory store is busy. Try again in a moment.", facts: [], conflicts: [], questions: [], week: [],
          meaning: { on: true, model: "text-embedding-3-small", where: "https://api.openai.com/v1", answers: null, has_model: null, last_error: null } }),
        "GET /memory/graph": Object.assign(graphOf(NOW), { problem: "The memory store is busy. Try again in a moment.",
          nodes: graphOf(NOW).nodes.filter(function (n) { return n.kind !== "fact" && n.kind !== "entity"; }) }) },
        ["The memory store is busy. Try again in a moment.", "Holographic cannot answer now, so what it asks is not known.",
          "the text of your facts goes there"], []],
      ["memory fails", { "GET /memory": 500 }, ["Could not read the memory", "The server failed (500)", "Try again"], ["Memory graph"]],
      ["memory loads", { "GET /memory": "pending" }, ["Always in the prompt"], []],
      ["the graph fails", { "GET /memory/graph": 500 }, ["Could not read the memory graph", "Always in the prompt"], []],
      ["the graph loads", { "GET /memory/graph": "pending" }, ["Memory graph", "Needs your answer"], ["of 248 shown"]],
      ["an older server", { "GET /memory/graph": undefined }, ["The dashboard still runs an older Polytropos without the memory graph."], []],
    ];
    for (const s of states) {
      for (const components of [true, false]) {
        const p = await open({ components: components, routes: memoryRoutes(s[1]) });
        H.clean(p.root, p.tree, "memory, " + s[0] + (components ? "" : " without components"));
        says(p.tree, s[0], s[2]);
        lacks(p.tree, s[0], s[3]);
      }
    }
    page = await open({ components: true, routes: memoryRoutes({ "GET /memory/fact": 404 }) });
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana moved to Lisbon") === 0; }, "a fact");
    H.clean(page.root, page.tree, "memory, a fact that fails");
    says(page.tree, "a fact that fails", ["Fact #5", "Ana moved to Lisbon", "Could not read this fact"]);
    page = await open({ components: true, routes: memoryRoutes({ "GET /memory/fact": "pending" }) });
    await press(page, function (n) { return H.hasClass("poly-mem-row")(n) && H.textOf(n).indexOf("Ana moved to Lisbon") === 0; }, "a fact");
    H.clean(page.root, page.tree, "memory, a fact that loads");
    assert(H.findAll(page.tree, labelled("Loading the fact")).length === 1, "a fact that loads shows its skeleton");
    H.ok("memory: no provider, an empty store, a busy store, errors, loading, an older server, a fact that fails or loads");

    // --- the notes folder from the page: a vault Obsidian lists, sent by its id; the folder in use is not offered again
    const vaults = [{ id: "0123456789ab", path: "/Users/me/Obsidian/Life", name: "Life" }, { id: "ba9876543210", path: "/Users/me/Work notes", name: "Work notes" }];
    const useFolder = { id: "memory.vault", label: "Use this notes folder", part: "qmd", confirm: "The agent then searches the Markdown notes in this folder.", available: true, why: null };
    const folderRoutes = function (memory) {
      return memoryRoutes(Object.assign({}, bare, { "GET /memory": Object.assign({}, bare["GET /memory"], memory),
        "GET /actions": { actions: H.fixtures()["GET /actions"].actions.concat(ACTIONS, [useFolder]) },
        "POST /actions/memory.vault": { job: "j-vault" },
        "GET /jobs/j-vault": { id: "j-vault", action: "memory.vault", state: "done", started: NOW, ended: NOW,
          lines: ["$ hermes polytropos vault '/Users/me/Work notes' --yes"], result: { folder: "/Users/me/Work notes" }, error: null } }));
    };
    page = await open({ components: true, routes: folderRoutes({ notes_folders: vaults }) });
    H.clean(page.root, page.tree, "memory, a notes folder to choose");
    says(page.tree, "a notes folder to choose", ["No notes folder yet.", "The list holds the vaults Obsidian knows on this machine.", "Life (/Users/me/Obsidian/Life)"]);
    const picker = function () { return H.findOne(page.tree, function (n) { return n.tag === "select" && n.props["aria-label"] === "Notes folder"; }, "the notes folder picker"); };
    assert.strictEqual(picker().props.value, "0123456789ab", "the first vault is picked at first");
    picker().props.onChange({ target: { value: "ba9876543210" } });
    page.tree = await page.root.settle(page.roots);
    await press(page, H.button("Use this notes folder"), "Use this notes folder");
    H.click(H.findOne(dialog(page.tree, "Use this notes folder?"), H.button("Use this notes folder"), "the dialog's Use this notes folder"));
    page.tree = await page.root.settle(page.roots);
    assert.deepStrictEqual(sent(page.env).slice(-1), [["/actions/memory.vault", { args: { folder: "ba9876543210" } }]], "the page sends the vault's id, never its path");
    says(page.tree, "a notes folder chosen", ["Use this notes folder: done"]);
    page = await open({ components: true, routes: folderRoutes({ notes_folders: vaults, vault: Object.assign({}, memoryOf(NOW).vault, { path: "/Users/me/Obsidian/Life" }) }) });
    H.clean(page.root, page.tree, "memory, another notes folder");
    says(page.tree, "another notes folder", ["/Users/me/Obsidian/Life", "Work notes (/Users/me/Work notes)"]);
    lacks(page.tree, "another notes folder", ["Life (/Users/me/Obsidian/Life)", "No notes folder yet."]);
    assert(H.findAll(page.tree, function (n) { return n.tag === "select" && n.props["aria-label"] === "Another notes folder"; }).length === 1, "the picker offers another folder");
    H.ok("memory: a notes folder chosen from the vaults Obsidian lists, by its id");

    // --- Settings: recall along shared names (graph_expansion)
    const settings = H.fixtures()["GET /settings"];
    page = await open({ components: true, url: "/polytropos?view=settings", routes: {
      "GET /settings": function () { const s = settings(); s.memory.values.graph_expansion = false; return s; },
      "PUT /settings/memory": function (rest, body) {
        const s = settings();
        s.memory.values.graph_expansion = false;
        Object.assign(s.memory.values, body);
        return { saved: Object.keys(body), view: s };
      } } });
    const swatch = function () { return H.findOne(page.tree, function (n) { return n.props.role === "switch" && n.props.id === "poly-memory-expansion"; }, "the expansion switch"); };
    assert.strictEqual(swatch().props["aria-checked"], false, "graph_expansion starts off");
    says(page.tree, "settings", ["Recall along shared names", "never through a hub"]);
    H.click(swatch());
    page.tree = await page.root.settle(page.roots);
    await press(page, function (n) { return n.tag === "button" && H.textOf(n) === "Save" && !n.props.disabled; }, "Save");
    H.clean(page.root, page.tree, "settings, graph_expansion saved");
    assert.deepStrictEqual(sent(page.env, "PUT"), [["/settings/memory", { graph_expansion: true }]], "the switch saves graph_expansion alone");
    assert.strictEqual(swatch().props["aria-checked"], true, "the saved value shows");
    H.ok("memory: Settings switches graph_expansion");
  },
};
