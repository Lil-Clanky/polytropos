// --- p2-memory-ui: the memory graph's model, shared with the Desktop pane (scripts/build_desktop.py, SHARED). It turns
// GET /memory/graph into PolyGraph's nodes and edges under the view's filters. Functions and consts only, plus one hook:
// nothing that only the dashboard has.

/** PolyGraph's kinds, nodes first. Node and edge kinds share the map, so the graph's "tag" edge is "tagged" here. Every
    node kind but the merged copy has its own shape; a copy is a fact that was, drawn faded with the badge "merged" as an
    ended fact is. The list and the status line name the kind too, so it never rests on colour. */
const MemKinds = {
  fact: { style: "circle", label: "Fact" },
  copy: { style: "circle", label: "Merged copy" },
  person: { style: "diamond", label: "Person" },
  name: { style: "square", label: "Topic or other name" },
  note: { style: "box", label: "Note" },
  ghost: { style: "triangle", label: "Missing note" },
  tag: { style: "ring", label: "Tag" },
  about: { style: "faint", label: "Fact names it" },
  co: { style: "line", label: "Named together" },
  contradicts: { style: "alert", label: "Contradicts" },
  duplicate: { style: "dashed", label: "Nearly repeats" },
  merge_question: { style: "dashed", label: "Merge asked" },
  merged: { style: "faint", label: "Merged into" },
  link: { style: "line", label: "Links to" },
  tagged: { style: "faint", label: "Tagged" },
  bridge: { style: "strong", label: "Note about a name" },
};

/** The kinds a filter shows or hides, in the order of the legend, with their names in the filter. */
const MemKindNames = [["fact", "Facts"], ["copy", "Merged copies"], ["person", "People"], ["name", "Topics and names"],
  ["note", "Notes"], ["ghost", "Missing notes"], ["tag", "Tags"]];

/** A new filter: every kind but merged copies and tags, current facts only. */
function MemFilterStart() {
  return { kinds: { fact: true, copy: false, person: true, name: true, note: true, ghost: true, tag: false }, ended: false, weak: false,
    week: false };
}

/** The legend kind of a node of GET /memory/graph, or null for a kind this view does not know. */
function MemKindOf(n) {
  if (!n) return null;
  if (n.kind === "entity") return n.type === "person" ? "person" : "name";
  return n.kind === "fact" || n.kind === "note" || n.kind === "ghost" || n.kind === "tag" ? n.kind : null;
}

/** The words a node goes by. */
function MemLabelOf(n) {
  if (n.kind === "fact" || n.kind === "copy") return String(n.text || "fact #" + n.fact);
  if (n.kind === "tag") return "#" + n.name;
  return String(n.name || n.id);
}

/** The short mark drawn at a node and read out with it (PolyGraph takes 12 characters). */
function MemBadgeOf(n, fresh) {
  if (n.kind === "fact") {
    if (n.status === "ended") return "ended";
    if (fresh) return "new";
    if (n.trust_level === "weak") return "weak trust";
    if (n.merged > 0) return "+" + n.merged + " merged";
    return undefined;
  }
  if (n.kind === "entity" && n.hub) return "hub";
  if (n.kind === "note" && n.large) return "over 1 MB";
  return undefined;
}

/** The first day of "this week": the export's day and the six before it, as YYYY-MM-DD. */
function MemWeekStart(made) {
  const day = typeof made === "string" && /^\d{4}-\d\d-\d\d/.test(made) ? made.slice(0, 10) : new Date().toISOString().slice(0, 10);
  const t = Date.parse(day + "T00:00:00Z");
  return isFinite(t) ? new Date(t - 6 * 864e5).toISOString().slice(0, 10) : day;
}

/** A fact first stored, or changed, this week. */
function MemThisWeek(n, since) {
  return (typeof n.first === "string" && n.first >= since) || (typeof n.rec === "string" && n.rec >= since);
}

/** The newest fact in a graph answer: Holographic numbers facts in order, so a bigger number is a newer fact. */
function MemNewestFact(graph) {
  let top = 0;
  ((graph && graph.nodes) || []).forEach(function (n) { if (n.kind === "fact" && n.fact > top) top = n.fact; });
  return top;
}

/** A copy Holographic merged into a fact (an item of GET /memory/merges) as a node of the graph: m:<the copy's id>. */
function MemCopyNode(m) {
  if (!m || typeof m.from !== "number" || typeof m.into !== "number") return null;
  return { id: "m:" + m.from, kind: "copy", fact: m.from, into: m.into, d: m.d || null, text: m.text == null ? null : String(m.text), cut: !!m.cut };
}

/** PolyGraph's nodes and edges for a graph answer under filter `f`, and how many of each kind show. A fact's own
    filters (weak trust, this week) keep only the names those facts are about: notes, tags and merged copies go.
    `fresh(n)` marks a fact that arrived since the pane last looked. `merges` (GET /memory/merges) adds each copy of a
    shown fact with a line to it, while the filter shows copies. Each node keeps the server's node as `raw`. */
function MemGraphModel(graph, f, gone, fresh, merges) {
  const nodes = (graph && graph.nodes) || [], edges = (graph && graph.edges) || [];
  const since = MemWeekStart(graph && graph.made), narrow = f.weak || f.week, keep = new Map();
  nodes.forEach(function (n) {
    const kind = MemKindOf(n);
    if (!kind || !f.kinds[kind] || (gone && gone(n))) return;
    if (kind === "fact") {
      if (n.status === "ended" && !f.ended) return;
      if (f.weak && n.trust_level !== "weak") return;
      if (f.week && !MemThisWeek(n, since)) return;
    } else if (narrow && kind !== "person" && kind !== "name") return;
    const isNew = kind === "fact" && !!fresh && fresh(n);
    keep.set(n.id, { id: n.id, label: MemLabelOf(n), kind: kind, size: n.kind === "entity" ? n.facts : undefined,
      badge: MemBadgeOf(n, isNew), dim: n.kind === "fact" && n.status === "ended", fresh: isNew, raw: n });
  });
  if (narrow) {
    const named = new Set();
    edges.forEach(function (e) { if (e.kind === "about" && keep.has(e.source)) named.add(e.target); });
    Array.from(keep.keys()).forEach(function (id) { if (keep.get(id).kind !== "fact" && !named.has(id)) keep.delete(id); });
  }
  const shownEdges = [];
  edges.forEach(function (e) {
    if (keep.has(e.source) && keep.has(e.target)) {
      shownEdges.push({ source: e.source, target: e.target, kind: e.kind === "tag" ? "tagged" : e.kind, weight: e.weight, raw: e });
    }
  });
  if (f.kinds.copy && !narrow) {
    (merges || []).forEach(function (m) {
      const n = MemCopyNode(m), into = n ? "f:" + n.into : null;
      if (!n || !keep.has(into) || keep.has(n.id)) return;
      keep.set(n.id, { id: n.id, label: MemLabelOf(n), kind: "copy", badge: "merged", dim: true, raw: n });
      shownEdges.push({ source: n.id, target: into, kind: "merged", raw: m });
    });
  }
  const counts = {};
  keep.forEach(function (n) { counts[n.kind] = (counts[n.kind] || 0) + 1; });
  return { nodes: Array.from(keep.values()), edges: shownEdges, counts: counts };
}

/** What the server holds of each kind, from the answer's limits and the merged copies when they are loaded:
    [{kind, label, sent, total}]. */
function MemTotals(graph, merges) {
  const l = (graph && graph.limits) || {};
  const part = function (kind, label, it) { return it && typeof it.total === "number" ? { kind: kind, label: label, sent: it.shown, total: it.total } : null; };
  return [part("fact", "facts", l.facts), merges ? part("copy", "merged copies", { shown: merges.length, total: merges.length }) : null,
    part("entity", "names", l.entities), part("note", "notes", l.notes), part("ghost", "missing notes", l.ghosts),
    part("tag", "tags", l.tags)].filter(Boolean);
}

/** The same object for an answer that did not change, so a poll leaves the graph's layout at rest. `key` names what
    the answers are of (a store, a profile): while the next answer for the same key loads, `data` is null and the last
    answer stays, as when a bigger graph of the same store is on its way. Another key starts with nothing. */
function MemUseSteady(data, key) {
  const ref = useRef({ key: undefined, seen: null, json: null, kept: null });
  const r = ref.current;
  if (key !== r.key) { r.key = key; r.seen = null; r.json = null; r.kept = null; }
  if (data != null && data !== r.seen) {
    r.seen = data;
    const json = JSON.stringify(data);
    if (json !== r.json) { r.json = json; r.kept = data; }
  }
  return r.kept;
}
