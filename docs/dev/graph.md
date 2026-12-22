# The graph component

One canvas graph for every graph in the dashboard: the memory graph (facts and the names in them) and graphify's code graphs. It lives in `plugins/polytropos/dashboard/src/20-graph.js` and `src/20-graph.css`, and the dashboard build (`scripts/build_dashboard.py`) puts the `src/` files together into `dist/`. The file uses only `React`, `h` and the hooks from `src/00-head.js`: no other dependency, no CDN, no bundler.

It has three parts:

- `PolyGraph(props)`: the React component. Use this one.
- `polyGraphView(canvas, probe, callbacks)`: draws a layout on a canvas and turns the pointer into pan, zoom, drag and select.
- `PolyGraphLayout`: the force layout, with no DOM, so node tests can run it. `create(nodes, edges, options, previous)` makes a layout, `tick(t, n)` runs n steps and returns the energy, `energy(t)`, `fit(t, width, height, pad, into)` gives the view `{k, x, y}` (screen = layout × k + x) that shows every node whole, and `reheat(t, alpha)` wakes it up.

Nothing in the dashboard uses the component yet. The memory graph and the code graph views come in later work.

## Props

| Prop | Default | What it does |
|---|---|---|
| `nodes` | `[]` | The items, as below |
| `edges` | `[]` | The links between them, as below |
| `kinds` | none | The style and legend label of each node kind and edge kind, as below |
| `selected` | none | The selected node, by id or as the node itself. It gets a ring, and the view brings it into sight |
| `onSelect(node)` | none | A click on a node, or Enter in the list. `null` for a click on the background or Escape |
| `onOpen(node)` | none | A double click on a node that is not pinned, or Enter on the selected node |
| `search` | `""` | Lights the nodes whose label or id holds this text, even with a node selected, and centres the best match |
| `height` | `480` | Pixels, or any CSS length |
| `emptyText` | `"Nothing to show yet."` | Shown instead of the graph when there are no nodes |
| `hubDegree` | `40` | A node with more links than this is a hub |
| `label` | `"Graph"` | Names the graph for screen readers |

`onSelect` and `onOpen` get the very object from `nodes`, so a field of your own, such as a file path, comes back with it.

Keep `nodes`, `edges` and `kinds` the same objects from render to render (`useMemo` on the data, a constant for the kinds). A new array builds a new layout. That is a warm start, so nothing jumps, but it costs a `create()` and wakes the simulation for a moment.

A node is `{id, label, kind, size, group, badge, dim}`:

| Field | What it does |
|---|---|
| `id` | Required and unique, a string or a number |
| `label` | The text on the canvas and in the list, cut at 48 characters. Defaults to the id |
| `kind` | A key of `kinds`: picks the shape and colour |
| `size` | A number from 0. The radius grows with its square root. Defaults to the number of links |
| `group` | Colours the node with a theme colour in place of its kind's colour, the same colour for the same group as long as the same kinds go without a group. Its kind then shows by shape alone, see [Kinds](#kinds). The list and the status line name the group, so it is never told by colour alone |
| `badge` | A short text, up to 12 characters, drawn at the node and read out with it |
| `dim` | Draws the node faint, and the list and the status line say "faded". Say why in its label or badge |

An edge is `{source, target, kind, weight}`. `source` and `target` are node ids. A link to an unknown id or to the node itself is left out. A `weight` above 1 draws the line twice as thick and pulls a little harder.

## Kinds

`kinds` maps a kind to `{style, label}`. Node kinds and edge kinds share the map, so give them different names. A kind without an entry gets the first style below, and its own name in the legend ("Other" for no kind at all). The legend lists the kinds in the order of the map, each with how many there are, then the hubs and the number of groups.

| Node style | Looks like | Colour token |
|---|---|---|
| `circle` | Filled circle (the default) | `--pg-primary` |
| `square` | Filled square | `--pg-success` |
| `diamond` | Filled diamond | `--pg-warning` |
| `triangle` | Filled triangle | `--pg-danger` |
| `ring` | Hollow circle | `--pg-muted` |
| `box` | Hollow square | `--pg-muted` |

| Edge style | Looks like | Colour token |
|---|---|---|
| `line` | 1 px line (the default) | `--pg-edge` |
| `faint` | 0.8 px, lighter | `--pg-line` |
| `strong` | 1.4 px | `--pg-primary` |
| `dashed` | 1 px, dashed | `--pg-muted` |
| `alert` | 1.5 px, long dashes | `--pg-danger` |

Every node style has its own shape. A node's `group` replaces its kind's colour, so where nodes have groups, the shape is what tells kinds apart: give each kind a different style. The legend then draws a grouped kind in the foreground colour, its shape only. The group colours leave out the colour of every kind shown without a group, so a group never looks like such a kind. The list and the status line name every node's kind, so a kind is never told by colour or shape alone.

## Hubs

A node with more than `hubDegree` links is a hub. It is drawn a little larger with an outer ring, the list calls it a hub, and it stays out of the springs: a hub's link moves the hub toward its neighbours but does not pull them in. A node whose only links go to hubs is kept near its hub instead, as a satellite. Without this, the user's own entity, which most facts name, would pull the whole memory graph into one ball.

## What people can do

| To | With a mouse or touch | With the keyboard |
|---|---|---|
| Zoom | Wheel, pinch, or the + and − buttons | The buttons |
| Pan | Drag the background | |
| Pin a node in place | Drag it. A small square marks it, and the list says "pinned" | |
| Free a pinned node | Double click it | "Unpin all" |
| Select | Click a node. A click on the background clears it | Enter in the list. Escape clears it |
| Open | Double click a node | Enter on the selected node |
| Show everything | "Fit" | "Fit" |
| Stop the layout | "Freeze layout", a toggle | "Freeze layout" |

The list is visually hidden but reachable with Tab, right after the toolbar. Arrows, Home, End, Page Up and Page Down move through the nodes in alphabetical order, and typing jumps to a label. The active node gets a dashed ring, the graph gets a focus outline, and the view brings the node into sight. "Unpin all" stays in the toolbar, turned off (`aria-disabled`) while nothing is pinned, so pressing it never drops the keyboard's focus.

The hovered node, else the list's active node, lights up with its neighbours, and the rest fade. Else a search lights its matches, each with a ring in the warning colour, and centres the best one: an exact label first, then a label that starts with the text, then a word that does, then anywhere, the bigger node winning a tie. Else the selected node lights up with its neighbours. The selected node keeps its ring in every case.

What the canvas shows by colour, opacity, rings or lines is also said in words. In the list, a node names its kind and group, and says when it is a hub, pinned, faded or matches the search. The line under the graph names the hovered, active or selected node and up to five of its neighbours, the biggest first, with their kinds of link when the graph has more than one ("Linked to Lisbon (Inferred), Porto and 9 more"). A polite live region says how many nodes matched a search and which one is shown, and names the selected node the same way.

Labels go by importance: the lit-up node and the selected node always, then their neighbours or the search matches, then the biggest nodes as zooming in makes them large enough. Faded nodes get none, and a label that would overlap one already placed is skipped, up to 150 at a time.

## Theme

A canvas cannot read CSS variables, so `20-graph.css` sets `--pg-*` tokens on `.poly-graph` from the Hermes theme variables, and the view reads each token through a hidden probe with `getComputedStyle`. It reads them again whenever the `style`, `class` or `data-theme` of `<html>` changes, which is where Hermes writes a theme, so a theme switch, a light theme included, recolours the graph at once.

| Token | From |
|---|---|
| `--pg-fg` | `--color-foreground`, `--color-card-foreground`, `--dt-foreground`, `--midground-base` |
| `--pg-muted` | `--color-muted-foreground`, `--dt-muted-foreground`, or `--pg-fg` at 65% |
| `--pg-bg` | `--color-card`, `--color-background`, `--dt-card`, `--background-base` |
| `--pg-line` | `--color-border`, `--dt-border` |
| `--pg-ring` | `--color-ring`, `--dt-ring` |
| `--pg-primary` | `--color-primary`, `--dt-primary` |
| `--pg-success`, `--pg-warning`, `--pg-danger` | `--color-success`, `--color-warning`, `--color-destructive` and the `--dt-*` names, mixed 40% toward `--pg-ink` |
| `--pg-ink` | A grey of the canvas's opposite lightness: `oklch(from var(--pg-bg) calc(1 - l) 0 0)` |
| `--pg-mix1` to `--pg-mix4` | `color-mix()` of two neighbouring colours above |

What the Hermes sources showed:

- The v0.23.3 dashboard build has no `--color-foreground` or `--color-background` at run time (Tailwind leaves out the theme variables nothing uses), so the chains fall back to `--color-card-foreground`, `--midground-base` and `--background-base`.
- Themes define only two series colours, and `--color-secondary` is a surface colour, not a hue. The eight group colours are therefore primary, success, warning and destructive and the four mixes between them, less the colour of any kind shown without a group.
- The Desktop app uses `--dt-*` names and has no `--dt-warning`, so there the warning colour is the fixed fallback the rest of the pack uses.
- Hermes keeps success, warning and destructive the same on every theme (`#4ade80`, `#ffbd38`, `#fb2c36`). On Nous Blue's canvas (`#DFECFD`) the pure green and amber reach about 1.4:1, under the 3:1 that shapes need. Mixing toward `--pg-fg` does not help there, because Nous Blue's foreground is its blue accent: it muddies their hue and reaches only about 2.3:1. Mixed 40% toward `--pg-ink`, they reach 3.8:1 and 3.7:1 there and on a white Desktop card 4.2:1 and 4.1:1, and every group colour at least 3.6:1. On the dark themes they stay at 4.6:1 or more. These figures are worked out from the theme colours, not measured on a screen. A browser without relative colours (before Chrome 119 or Firefox 128) keeps the pure hues.
- `color-mix()` computes to `color(srgb ...)`, which the view turns into `rgba()` for the canvas.

## Motion and work

- The layout ticks once per frame and stops when its energy falls below a threshold. Its heat cools over about 300 ticks, and a layout usually rests after 170 to 220. Then no frames run until something changes.
- "Freeze layout" stops the layout at once. Panning and zooming still work.
- While the page is hidden, nothing ticks and no frames run. Unmounting stops everything and removes every listener.
- With reduced motion, the layout first runs to rest in slices of 12 ms per frame and the graph is drawn only once it is still. Zoom, fit and search jump instead of gliding, and there is no entrance. Without it, the graph grows out of its centre over 0.7 seconds and view changes glide for 0.32 seconds.
- A warm start keeps the place and pin of every id already shown. A new node starts next to a placed neighbour, and a mostly known graph starts cool, so a refresh hardly moves.

## Example: the memory graph

The Memory view already gets Holographic's newest facts from `recall.view()`, each `{id, text, cat, trust_level, status, ents}` with `ents` as names. As a graph, every fact and every name is a node:

```js
const MEMORY_KINDS = {
  name: { style: "diamond", label: "Name" },  // a fact has a group, so the two kinds differ in shape
  fact: { style: "circle", label: "Fact" },
  names: { style: "line", label: "Named in a fact" },
};

function memoryGraph(facts) {
  const nodes = [], edges = [], seen = new Set();
  facts.forEach(function (f) {
    nodes.push({ id: "fact:" + f.id, label: f.text, kind: "fact", group: f.cat || null });
    (f.ents || []).forEach(function (name) {
      if (!seen.has(name)) { seen.add(name); nodes.push({ id: "name:" + name, label: name, kind: "name" }); }
      edges.push({ source: "fact:" + f.id, target: "name:" + name, kind: "names" });
    });
  });
  return { nodes: nodes, edges: edges };
}

function MemoryGraph(props) {
  const g = useMemo(function () { return memoryGraph(props.facts); }, [props.facts]);
  return h(PolyGraph, {
    nodes: g.nodes, edges: g.edges, kinds: MEMORY_KINDS, label: "Memory", height: 520,
    selected: props.selected, onSelect: props.onSelect, search: props.query,
    emptyText: "Holographic holds no facts yet.",
  });
}
```

Names are diamonds in the warning colour and facts are circles in their category's colour; the category colours leave out the names' colour, so a fact never looks like a name, also when zoomed out too far to see shapes. The user's own name is in most facts, so it becomes a hub: its facts gather around it without pulling the other names in. The graph shows personal data, so it stays on the page. Give it no share or export button.

## Example: a code graph

graphify writes `graphify-out/graph.json`: `nodes` with `id`, `label`, `file_type` (code, document, paper, image, rationale or concept), `source_file` and `community`, and `links` (or `edges`) with `source`, `target`, `relation`, `confidence` (EXTRACTED, INFERRED or AMBIGUOUS) and `weight`. Its graphs can hold thousands of nodes, so keep the best-linked ones:

```js
const CODE_KINDS = {
  code: { style: "circle", label: "Code" },
  document: { style: "square", label: "Document" },
  paper: { style: "triangle", label: "Paper" },
  image: { style: "box", label: "Image" },
  rationale: { style: "diamond", label: "Rationale" },
  concept: { style: "ring", label: "Concept" },
  EXTRACTED: { style: "line", label: "Found in the source" },
  INFERRED: { style: "dashed", label: "Inferred" },
  AMBIGUOUS: { style: "alert", label: "Uncertain" },
};

function codeGraph(json, limit) {
  const links = json.links || json.edges || [], degree = new Map();
  links.forEach(function (l) {
    degree.set(l.source, (degree.get(l.source) || 0) + 1);
    degree.set(l.target, (degree.get(l.target) || 0) + 1);
  });
  const kept = json.nodes.slice()
    .sort(function (a, b) { return (degree.get(b.id) || 0) - (degree.get(a.id) || 0); })
    .slice(0, limit || 1500);
  const ids = new Set(kept.map(function (n) { return n.id; }));
  return {
    nodes: kept.map(function (n) {
      return { id: n.id, label: n.label, kind: n.file_type, group: n.community, file: n.source_file };
    }),
    edges: links.filter(function (l) { return ids.has(l.source) && ids.has(l.target); }).map(function (l) {
      return { source: l.source, target: l.target, kind: l.confidence, weight: l.weight };
    }),
  };
}

// h(PolyGraph, { nodes: g.nodes, edges: g.edges, kinds: CODE_KINDS, label: "Code graph",
//   onOpen: function (node) { showFile(node.file); } })
```

The communities colour the nodes, so the six file types differ by shape, one style each; the list names each node's group.

## Performance

Measured with node v22.23.4 in WSL2 on an Intel Core Ultra 9 285H, one thread, on random graphs where 60% of the links attach by preference, which gives the long tail of real knowledge graphs. A tick is the median of three runs of 10 ticks after 10 warm-up ticks.

| Graph | `create()` | One tick | Rests after |
|---|---|---|---|
| 300 nodes, 600 links | 1.0 ms | 0.5 ms | 168 ticks |
| 1,500 nodes, 4,000 links | 2.6 ms | 2.9 ms | 197 ticks |
| 3,000 nodes, 8,000 links | 2.5 ms | 5.3 ms | 204 ticks |
| 5,000 nodes, 12,000 links | 4.3 ms | 9.2 ms (13.6 ms at worst) | 216 ticks |

With other work running on the machine, the ticks took about twice as long (5.4 ms at 1,500 nodes, 16.6 ms at 5,000), and the very first `create()` of a run, before the JIT, took up to 19 ms. A warm start of a resting 1,500-node layout took 1.2 to 3.7 ms. At one tick per frame, a 1,500-node graph comes to rest in about 3.3 seconds at 60 frames per second. Above about 3,000 nodes, cut or group the graph first: graphify's own HTML export switches to a community view above 5,000.

The layout stays fast with Barnes-Hut repulsion on a quadtree in typed arrays that are allocated once and reused, collision on the same tree using each cell's largest radius, springs in flat arrays, and no allocation in the frame loop.

Not measured: drawing, which needs a browser, and none ran for this work. Drawing makes one canvas path per colour and pass, skips what is off screen, caches label widths and places at most 150 labels.

## Tests

`tests/js/graph_layout.test.mjs` runs with `node tests/js/graph_layout.test.mjs`, and `tests/test_graph_js.py` runs it under pytest when node is on the PATH, skipping it otherwise. It loads `20-graph.js` the way the build scopes it, inside one function with a stub `00-head.js` and stub DOM globals. The stub head carries a small hook runtime (state that renders again, memos and effects with their deps, refs filled before the effects), so `PolyGraph` runs mounted, with its view. It checks that:

- the layout comes to rest with every position a number, also from nodes that all start on one spot;
- hubs do not pull everything in, and a node linked only to a hub stays near it;
- `fit()` shows every node whole inside the padding, also for one node and for none;
- 1,500 nodes with 4,000 links tick in under 16 ms (it prints the numbers);
- a warm start keeps places and pins;
- computed colours become `rgba()`, and search ranks its matches;
- a group never takes the colour of a kind shown without one, every node style has its own shape, and the neighbours are named with their kinds of link;
- the view stops its frames at rest and while hidden, draws, selects, pins, frees, opens, zooms and centres a search, and removes its listeners;
- a node drag that turns into a pinch ends, so the layout rests again and the pin is counted;
- new data keeps the hovered node by id; a search lights its matches over the selection;
- with reduced motion nothing is drawn before the layout rests;
- `PolyGraph` renders the canvas, the toolbar, the legend and a list naming every node, its group and whether it is faded;
- mounted, `PolyGraph` answers arrows, Home, End, type-ahead, Enter (select, then open) and Escape, announces the selection with its links and the search result, marks matches and pins in the list, keeps "Unpin all" in place, and keeps every place on new data.
