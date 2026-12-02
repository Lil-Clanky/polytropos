  // --- the graph: one canvas component for every graph in the pack, the memory graph (facts, names, notes and their
  // links) and graphify's code graphs alike. PolyGraphLayout is a pure force layout with no DOM, so node tests run it;
  // polyGraphView draws it and turns the pointer into pan, zoom, drag and select; PolyGraph is the React part, with
  // the toolbar, the legend and a hidden list of the nodes for the keyboard and screen readers. It uses only React, h
  // and the hooks from 00-head.js. Props and examples: docs/dev/graph.md.

  const POLY_GRAPH = {
    // CSS tokens on .poly-graph (20-graph.css), read as canvas colours; the numbers below index this list
    TOKENS: ["fg", "muted", "bg", "line", "edge", "ring", "primary", "success", "warning", "danger", "mix1", "mix2", "mix3", "mix4"],
    FG: 0, BG: 2, RING: 5, WARNING: 8,
    GROUPS: [6, 7, 8, 9, 10, 11, 12, 13],
    // node styles: [shape, colour], every one its own shape, since a group takes the colour's place; shapes 0 circle,
    // 1 square, 2 diamond, 3 triangle, 4 ring (a hollow circle), 5 box (a hollow square)
    NODES: { circle: [0, 6], square: [1, 7], diamond: [2, 8], triangle: [3, 9], ring: [4, 1], box: [5, 1] },
    // edge styles: [name, colour, width in px, opacity, dash in px]
    EDGES: [["line", 4, 1, 0.8, null], ["faint", 3, 0.8, 0.6, null], ["strong", 6, 1.4, 0.9, null],
      ["dashed", 1, 1, 0.8, [4, 3]], ["alert", 9, 1.5, 0.95, [6, 3]]],
    LABELS: 150, NODASH: [], LIT: [0, 2], PLAIN: [3, 1], PASS: [0.14, 0.45, 1], KMIN: 0.02, KMAX: 8, seq: 0,
  };

  const PolyGraphLayout = (function () {
    const DEPTH = 24;  // quadtree levels; bodies closer than the deepest cell share a leaf
    const THETA2 = 0.81;  // Barnes-Hut: a cell seen under less than 0.9 rad pushes as one body
    const ALPHA_MIN = 0.001, DECAY = 1 - Math.pow(ALPHA_MIN, 1 / 300), FRICTION = 0.6;
    const GRAVITY = 0.04, COLLIDE = 0.7, PAD = 3, REST = 0.004, GOLDEN = Math.PI * (3 - Math.sqrt(5));

    /** A layout of nodes [{id, size}] and edges [{source, target, weight}] by id. Ids the previous layout had keep
     *  their place and pin (a warm start); a new node starts next to its placed neighbours, or on a spiral. */
    function create(nodes, edges, options, previous) {
      const list = nodes || [], links = edges || [], n = list.length;
      const hubDegree = options && options.hubDegree > 0 ? options.hubDegree : 40;
      const t = {
        n: n, m: 0, nodes: list, links: links, ids: new Array(n), index: new Map(), hubDegree: hubDegree,
        x: new Float64Array(n), y: new Float64Array(n), vx: new Float64Array(n), vy: new Float64Array(n),
        r: new Float64Array(n), q: new Float64Array(n), deg: new Int32Array(n), hub: new Uint8Array(n), pinned: new Uint8Array(n),
        alpha: 1, alphaTarget: 0, done: n === 0, cap: 0, cells: 0, next: new Int32Array(n), stack: new Int32Array(4 * DEPTH + 8),
      };
      for (let i = 0; i < n; i++) { const id = String(list[i].id); t.ids[i] = id; t.index.set(id, i); }
      const src = [], dst = [], weight = [], from = [];
      for (let e = 0; e < links.length; e++) {
        const a = t.index.get(String(links[e].source)), b = t.index.get(String(links[e].target));
        if (a === undefined || b === undefined || a === b) continue;  // a link to an unknown node, or to itself
        src.push(a); dst.push(b); from.push(e); weight.push(links[e].weight > 0 ? +links[e].weight : 1);
        t.deg[a]++; t.deg[b]++;
      }
      t.m = src.length; t.src = Int32Array.from(src); t.dst = Int32Array.from(dst); t.edge = Int32Array.from(from);
      for (let i = 0; i < n; i++) {
        const size = list[i].size, base = typeof size === "number" && size >= 0 ? size : t.deg[i];
        t.hub[i] = t.deg[i] > hubDegree ? 1 : 0;
        t.r[i] = Math.min(22, 4 + 2.2 * Math.sqrt(base)) + (t.hub[i] ? 4 : 0);
        t.q[i] = 20 + 3 * t.r[i];
      }
      springs(t, weight);
      neighbours(t);
      place(t, previous);
      grow(t, 2 * n + 16);
      return t;
    }

    /** Spring length, strength and which end moves (bias 1: only the target). Hubs stay out of the springs, so a
     *  node linked to everything cannot drag the graph into one ball: a hub's link moves only the hub, toward its
     *  neighbours, except to a node with no other links, which it keeps near as a satellite. */
    function springs(t, weight) {
      const m = t.m, own = new Int32Array(t.n);
      for (let e = 0; e < m; e++) if (!t.hub[t.src[e]] && !t.hub[t.dst[e]]) { own[t.src[e]]++; own[t.dst[e]]++; }
      t.len = new Float64Array(m); t.str = new Float64Array(m); t.bias = new Float64Array(m);
      for (let e = 0; e < m; e++) {
        const a = t.src[e], b = t.dst[e];
        t.len[e] = 24 + t.r[a] + t.r[b];
        if (t.hub[a] && t.hub[b]) continue;
        if (t.hub[a] || t.hub[b]) {
          const hub = t.hub[b] ? b : a, other = hub === b ? a : b, satellite = own[other] === 0;
          t.bias[e] = (satellite ? other : hub) === b ? 1 : 0;
          t.str[e] = satellite ? 1 / t.deg[other] : 0.5 / t.deg[hub];
          continue;
        }
        t.str[e] = Math.min(1, (0.7 + 0.3 * Math.log2(1 + weight[e])) / Math.min(own[a], own[b]));
        t.bias[e] = own[a] / (own[a] + own[b]);
      }
    }

    /** Neighbours as one flat list: those of node i are adj[adj0[i]] up to adj[adj0[i + 1] - 1]. */
    function neighbours(t) {
      const n = t.n, m = t.m, start = new Int32Array(n + 1), adj = new Int32Array(2 * m);
      for (let e = 0; e < m; e++) { start[t.src[e] + 1]++; start[t.dst[e] + 1]++; }
      for (let i = 0; i < n; i++) start[i + 1] += start[i];
      const at = start.slice(0, n);
      for (let e = 0; e < m; e++) { adj[at[t.src[e]]++] = t.dst[e]; adj[at[t.dst[e]]++] = t.src[e]; }
      t.adj0 = start; t.adj = adj;
    }

    function place(t, previous) {
      const n = t.n, placed = new Uint8Array(n);
      let known = 0;
      for (let i = 0; previous && previous.index && i < n; i++) {
        const j = previous.index.get(t.ids[i]);
        if (j === undefined) continue;
        t.x[i] = previous.x[j]; t.y[i] = previous.y[j]; t.pinned[i] = previous.pinned[j]; placed[i] = 1; known++;
      }
      for (let i = 0; i < n; i++) {
        if (placed[i]) continue;
        let sx = 0, sy = 0, c = 0;
        for (let p = t.adj0[i]; p < t.adj0[i + 1]; p++) if (placed[t.adj[p]]) { sx += t.x[t.adj[p]]; sy += t.y[t.adj[p]]; c++; }
        const a = i * GOLDEN, d = c ? 10 + t.r[i] : 10 * Math.sqrt(0.5 + i);
        t.x[i] = (c ? sx / c : 0) + d * Math.cos(a); t.y[i] = (c ? sy / c : 0) + d * Math.sin(a);
        placed[i] = 1;
      }
      if (known && known >= n / 2) t.alpha = 0.3;  // mostly known: settle the newcomers, do not shake the rest
    }

    // The quadtree lives in typed arrays that grow only when a layout needs more cells, so ticks do not allocate.
    function grow(t, want) {
      const cap = Math.max(want, 2 * t.cap), keep = t.cells;
      function f64(a) { const b = new Float64Array(cap); if (a) b.set(a.subarray(0, keep)); return b; }
      function i32(a, per) { const b = new Int32Array(cap * per); if (a) b.set(a.subarray(0, keep * per)); return b; }
      t.cx = f64(t.cx); t.cy = f64(t.cy); t.cs = f64(t.cs); t.cm = f64(t.cm); t.cmx = f64(t.cmx); t.cmy = f64(t.cmy); t.cr = f64(t.cr);
      t.cb = i32(t.cb, 1); t.ck = i32(t.ck, 4); t.cap = cap;
    }
    function cell(t, x0, y0, size) {
      if (t.cells === t.cap) grow(t, 0);
      const c = t.cells++, k = 4 * c;
      t.cx[c] = x0; t.cy[c] = y0; t.cs[c] = size; t.cm[c] = 0; t.cmx[c] = 0; t.cmy[c] = 0; t.cr[c] = 0; t.cb[c] = -1;
      t.ck[k] = t.ck[k + 1] = t.ck[k + 2] = t.ck[k + 3] = -1;
      return c;
    }
    function quad(t, c, x, y) { const half = t.cs[c] / 2; return (x >= t.cx[c] + half ? 1 : 0) + (y >= t.cy[c] + half ? 2 : 0); }
    function child(t, c, q) {
      const half = t.cs[c] / 2, k = cell(t, t.cx[c] + (q & 1) * half, t.cy[c] + (q >> 1) * half, half);
      t.ck[4 * c + q] = k;
      return k;
    }
    function add(t, c, i) {
      const q = t.q[i];
      t.cm[c] += q; t.cmx[c] += q * t.x[i]; t.cmy[c] += q * t.y[i];
      if (t.r[i] > t.cr[c]) t.cr[c] = t.r[i];  // the biggest body inside, for the collision reach
    }
    /** Adds body i to every cell on its way down. A leaf holds one body, or a chain of them at the deepest level. */
    function insert(t, i) {
      for (let c = 0, depth = 0; ; depth++) {
        add(t, c, i);
        const b = t.cb[c];
        if (b === -1) { t.cb[c] = i; t.next[i] = -1; return; }
        if (b >= 0) {
          if (depth >= DEPTH) { t.next[i] = b; t.cb[c] = i; return; }
          const k = child(t, c, quad(t, c, t.x[b], t.y[b]));
          t.cb[k] = b; add(t, k, b); t.cb[c] = -2;
        }
        const q = quad(t, c, t.x[i], t.y[i]);
        c = t.ck[4 * c + q] >= 0 ? t.ck[4 * c + q] : child(t, c, q);
      }
    }
    function build(t) {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (let i = 0; i < t.n; i++) {
        const x = t.x[i], y = t.y[i];
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        if (y > y1) y1 = y;
      }
      t.cells = 0;
      cell(t, x0, y0, Math.max(x1 - x0, y1 - y0, 1) * 1.001);
      for (let i = 0; i < t.n; i++) insert(t, i);
    }

    /** Repulsion (Barnes-Hut), collision and a pull to the centre, added to the velocities. A cell that may hold a
     *  body touching i is always opened, so collisions are exact. */
    function repel(t) {
      build(t);
      const n = t.n, x = t.x, y = t.y, vx = t.vx, vy = t.vy, r = t.r, q = t.q, next = t.next, stack = t.stack, pinned = t.pinned;
      const cx = t.cx, cy = t.cy, cs = t.cs, cm = t.cm, cmx = t.cmx, cmy = t.cmy, cr = t.cr, cb = t.cb, ck = t.ck, alpha = t.alpha;
      for (let i = 0; i < n; i++) {
        if (pinned[i]) continue;
        const xi = x[i], yi = y[i], ri = r[i] + PAD;
        let fx = 0, fy = 0, sp = 1;
        stack[0] = 0;
        while (sp > 0) {
          const c = stack[--sp], b = cb[c];
          if (b >= 0) {
            for (let j = b; j !== -1; j = next[j]) {
              if (j === i) continue;
              let dx = x[j] - xi, dy = y[j] - yi, d2 = dx * dx + dy * dy;
              if (d2 < 1e-9) { dx = i < j ? 0.1 : -0.1; dy = 0; d2 = 0.01; }  // same spot: part them along x
              const l = d2 < 1 ? 1 : d2, rr = ri + r[j];
              fx -= dx * q[j] / l; fy -= dy * q[j] / l;
              if (d2 < rr * rr) { const d = Math.sqrt(d2), s = (rr - d) / d * COLLIDE * 0.5; vx[i] -= dx * s; vy[i] -= dy * s; }
            }
            continue;
          }
          const mass = cm[c], gx = cmx[c] / mass - xi, gy = cmy[c] / mass - yi, d2 = gx * gx + gy * gy, s = cs[c];
          const ex = Math.max(cx[c] - xi, xi - cx[c] - s, 0), ey = Math.max(cy[c] - yi, yi - cy[c] - s, 0), reach = ri + cr[c];
          if (s * s < THETA2 * d2 && ex * ex + ey * ey > reach * reach) { fx -= gx * mass / d2; fy -= gy * mass / d2; continue; }
          for (let k = 4 * c; k < 4 * c + 4; k++) if (ck[k] >= 0) stack[sp++] = ck[k];
        }
        vx[i] += (fx - xi * GRAVITY) * alpha; vy[i] += (fy - yi * GRAVITY) * alpha;
      }
    }

    function pull(t) {
      const x = t.x, y = t.y, vx = t.vx, vy = t.vy, src = t.src, dst = t.dst, len = t.len, str = t.str, bias = t.bias, alpha = t.alpha;
      for (let e = 0; e < t.m; e++) {
        if (str[e] === 0) continue;
        const a = src[e], b = dst[e];
        let dx = x[b] + vx[b] - x[a] - vx[a], dy = y[b] + vy[b] - y[a] - vy[a], l = Math.sqrt(dx * dx + dy * dy);
        if (l < 1e-6) { dx = 0.01; dy = 0; l = 0.01; }
        const f = (l - len[e]) / l * alpha * str[e], w = bias[e];
        dx *= f; dy *= f;
        vx[b] -= dx * w; vy[b] -= dy * w; vx[a] += dx * (1 - w); vy[a] += dy * (1 - w);
      }
    }

    function move(t) {
      let e = 0, c = 0;
      for (let i = 0; i < t.n; i++) {
        if (t.pinned[i]) { t.vx[i] = 0; t.vy[i] = 0; continue; }
        const vx = (t.vx[i] *= FRICTION), vy = (t.vy[i] *= FRICTION);
        t.x[i] += vx; t.y[i] += vy; e += vx * vx + vy * vy; c++;
      }
      return c ? e / c : 0;
    }

    /** Mean squared speed of the free nodes, in layout units per tick. */
    function energy(t) {
      let e = 0, c = 0;
      for (let i = 0; i < t.n; i++) if (!t.pinned[i]) { e += t.vx[i] * t.vx[i] + t.vy[i] * t.vy[i]; c++; }
      return c ? e / c : 0;
    }

    /** Up to `steps` ticks (default one). Cools as it goes; sets done once the energy or the heat is spent. */
    function tick(t, steps) {
      let e = energy(t);
      for (let s = 0; s < (steps || 1) && !t.done; s++) {
        t.alpha += (t.alphaTarget - t.alpha) * DECAY;
        repel(t); pull(t); e = move(t);
        t.done = t.alphaTarget === 0 && (t.alpha < ALPHA_MIN || e < REST);
      }
      return e;
    }

    function reheat(t, alpha) { t.alpha = Math.max(t.alpha, alpha); t.done = t.n === 0; }

    /** The view {k, x, y} (screen = layout * k + x) that shows every node whole inside width x height, `pad` from
     *  the edge, zoomed in no more than 2x. Fills `into` when given. */
    function fit(t, width, height, pad, into) {
      const p = pad == null ? 24 : pad, out = into || {};
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (let i = 0; i < t.n; i++) {
        const r = t.r[i];
        x0 = Math.min(x0, t.x[i] - r); x1 = Math.max(x1, t.x[i] + r); y0 = Math.min(y0, t.y[i] - r); y1 = Math.max(y1, t.y[i] + r);
      }
      if (!t.n) { x0 = y0 = -1; x1 = y1 = 1; }
      let k = Math.min(2, (width - 2 * p) / (x1 - x0), (height - 2 * p) / (y1 - y0));
      if (!(k > 0)) k = 0.01;
      out.k = k; out.x = width / 2 - k * (x0 + x1) / 2; out.y = height / 2 - k * (y0 + y1) / 2;
      return out;
    }

    return { create: create, tick: tick, energy: energy, fit: fit, reheat: reheat };
  })();

  /** What each node and edge looks like, from the kinds map: shapes, colours, labels, badges, the legend, and the
   *  nodes in order of importance for labels. */
  function polyGraphLook(t, kinds) {
    const P = POLY_GRAPH, k = kinds || {}, n = t.n, m = t.m;
    const look = { shape: new Uint8Array(n), color: new Uint8Array(n), dim: new Uint8Array(n), near: new Int32Array(n),
      label: new Array(n), lower: new Array(n), badge: new Array(n), badged: [], ekey: new Uint8Array(m), elabel: new Array(m),
      colors: [], ekeys: [], ekinds: 0, legend: [], groups: 0, hubs: 0, order: null };
    const count = new Map(), groups = new Set(), seen = new Int32Array(n), group = new Array(n), claimed = new Uint8Array(P.TOKENS.length);
    function tally(kind, edge, style, grouped) {
      const key = (edge ? "e:" : "n:") + kind;
      let c = count.get(key);
      if (!c) count.set(key, c = { kind: kind, edge: edge, style: style, label: (k[kind] && k[kind].label) || kind || "Other", count: 0, grouped: false });
      c.count++;
      if (grouped) c.grouped = true;
      return c.label;
    }
    for (let i = 0; i < n; i++) {
      const d = t.nodes[i], kind = d.kind == null ? "" : String(d.kind), name = k[kind] && k[kind].style;
      const style = P.NODES[name] ? name : "circle", s = P.NODES[style];
      group[i] = d.group == null || d.group === "" ? null : String(d.group);
      look.shape[i] = s[0]; look.color[i] = s[1];
      if (group[i] === null) claimed[s[1]] = 1; else groups.add(group[i]);
      const text = String(d.label != null && d.label !== "" ? d.label : d.id);
      look.label[i] = text.length > 48 ? text.slice(0, 47) + "…" : text;
      look.lower[i] = text.toLowerCase();
      look.badge[i] = d.badge != null && d.badge !== "" ? String(d.badge).slice(0, 12) : "";
      if (look.badge[i]) look.badged.push(i);
      look.dim[i] = d.dim ? 1 : 0;
      if (t.hub[i]) look.hubs++;
      for (let p = t.adj0[i]; p < t.adj0[i + 1]; p++) if (seen[t.adj[p]] !== i + 1) { seen[t.adj[p]] = i + 1; look.near[i]++; }
      tally(kind, false, style, group[i] !== null);
    }
    // A group's colour takes the place of its kind's colour. The palette leaves out the colours of the kinds shown
    // without a group, so a group never looks like one of them; no kind owns a mix, so the palette is never empty.
    const palette = P.GROUPS.filter(function (c) { return !claimed[c]; });
    for (let i = 0; i < n; i++) if (group[i] !== null) look.color[i] = palette[polyGraphHash(group[i]) % palette.length];
    for (let e = 0; e < m; e++) {
      const d = t.links[t.edge[e]], kind = d.kind == null ? "" : String(d.kind), name = k[kind] && k[kind].style;
      const s = Math.max(0, P.EDGES.findIndex(function (x) { return x[0] === name; }));
      look.ekey[e] = 2 * s + (d.weight > 1 ? 1 : 0);
      look.elabel[e] = tally(kind, true, P.EDGES[s][0], false);
    }
    look.colors = Array.from(new Set(look.color));
    look.ekeys = Array.from(new Set(look.ekey));
    look.groups = groups.size;
    const known = Object.keys(k);
    look.legend = Array.from(count.values()).sort(function (a, b) {
      const ia = known.indexOf(a.kind), ib = known.indexOf(b.kind);
      return (a.edge - b.edge) || ((ia < 0 ? 1e9 : ia) - (ib < 0 ? 1e9 : ib));
    });
    look.ekinds = look.legend.filter(function (it) { return it.edge; }).length;
    look.order = Int32Array.from(t.ids.keys()).sort(function (a, b) { return (t.r[b] - t.r[a]) || (t.deg[b] - t.deg[a]); });
    return look;
  }

  function polyGraphHash(s) {
    let x = 0;
    for (let i = 0; i < s.length; i++) x = (x * 31 + s.charCodeAt(i)) | 0;
    return Math.abs(x);
  }

  /** Computed colours as rgba() for the canvas: rgb(), rgba() and color(srgb ...) (what color-mix computes to). Other
   *  forms come back null, and the canvas gets them as they are. */
  function polyGraphColor(s) {
    let m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)\s*(?:[,/]\s*([\d.]+)(%?)\s*)?\)$/.exec(s);
    const scale = m ? 1 : 255;
    if (!m) m = /^color\(srgb\s+([\d.e-]+)\s+([\d.e-]+)\s+([\d.e-]+)\s*(?:\/\s*([\d.]+)(%?)\s*)?\)$/.exec(s);
    if (!m) return null;
    const a = m[4] === undefined ? 1 : m[5] ? m[4] / 100 : +m[4];
    function c(v) { return Math.max(0, Math.min(255, Math.round(v * scale))); }
    return "rgba(" + c(m[1]) + "," + c(m[2]) + "," + c(m[3]) + "," + Math.max(0, Math.min(1, a)) + ")";
  }

  /** Nodes whose label or id holds the query: exact, then starts with it, then a word that does, then anywhere;
   *  the biggest node wins a tie. Marks them in `into`. */
  function polyGraphMatch(t, look, query, into) {
    const s = String(query || "").trim().toLowerCase();
    let count = 0, best = -1, top = -1;
    into.fill(0);
    if (!s) return { count: 0, best: -1 };
    for (let i = 0; i < t.n; i++) {
      const text = look.lower[i];
      const tier = text === s ? 4 : text.startsWith(s) ? 3 : text.indexOf(" " + s) >= 0 ? 2 :
        text.indexOf(s) >= 0 || t.ids[i].toLowerCase().indexOf(s) >= 0 ? 1 : 0;
      if (!tier) continue;
      into[i] = 1; count++;
      const score = tier * 1e9 + t.r[i] * 1e6 + t.deg[i];
      if (score > top) { top = score; best = i; }
    }
    return { count: count, best: best };
  }

  /** Up to five neighbours of node i, the biggest first, each with its kinds of link when the graph has more than
   *  one: "Lisbon (Inferred), Porto and 9 more". The canvas shows links only as lines, so the text names them. */
  function polyGraphLinks(t, look, i) {
    const near = new Map();
    for (let e = 0; e < t.m; e++) {
      const j = t.src[e] === i ? t.dst[e] : t.dst[e] === i ? t.src[e] : -1;
      if (j < 0) continue;
      const kinds = near.get(j) || [];
      if (kinds.indexOf(look.elabel[e]) < 0) kinds.push(look.elabel[e]);
      near.set(j, kinds);
    }
    const names = Array.from(near.keys()).sort(function (a, b) { return (t.r[b] - t.r[a]) || (t.deg[b] - t.deg[a]); }).slice(0, 5)
      .map(function (j) { return look.label[j] + (look.ekinds > 1 ? " (" + near.get(j).join(", ") + ")" : ""); });
    if (near.size > names.length) names.push((near.size - names.length) + " more");
    return names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names.join("");
  }

  function polyGraphShape(ctx, shape, x, y, r) {
    if (shape === 1 || shape === 5) { ctx.rect(x - 0.88 * r, y - 0.88 * r, 1.76 * r, 1.76 * r); return; }
    if (shape === 2) { ctx.moveTo(x, y - 1.25 * r); ctx.lineTo(x + 1.25 * r, y); ctx.lineTo(x, y + 1.25 * r); ctx.lineTo(x - 1.25 * r, y); ctx.closePath(); return; }
    if (shape === 3) { ctx.moveTo(x, y - 1.2 * r); ctx.lineTo(x + 1.1 * r, y + 0.85 * r); ctx.lineTo(x - 1.1 * r, y + 0.85 * r); ctx.closePath(); return; }
    ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, 2 * Math.PI);
  }

  /** Draws a layout on a canvas and turns the pointer into pan, zoom, drag to pin and select. cb gets select(node or
   *  null), open(node), hover(index) and pins(count). Colours and the font come from the probe's CSS tokens. */
  function polyGraphView(canvas, probe, cb) {
    const P = POLY_GRAPH, G = PolyGraphLayout, ctx = canvas.getContext("2d");
    const E = {
      t: null, look: null, w: 0, h: 0, dpr: 1, view: { k: 1, x: 0, y: 0 }, aim: { k: 1, x: 0, y: 0 }, tween: null, follow: true,
      colors: P.TOKENS.map(function () { return "rgba(128,128,128,1)"; }), font: "12px sans-serif", small: "600 10px sans-serif",
      mark: new Uint8Array(0), match: new Uint8Array(0), lw: new Float32Array(0), bw: new Float32Array(0), matches: 0, query: "",
      selId: null, hover: -1, active: -1, sel: -1, focus: -1, frozen: false, hidden: false, dead: false, raf: 0, born: 0,
      reduced: typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches,
      rects: new Float32Array(4 * P.LABELS), placed: 0, dash: P.EDGES.map(function () { return [0, 0]; }), box: new Float64Array(4),
      drag: null, pinch: null, pointers: new Map(),
    };
    const listeners = [["pointerdown", down], ["pointermove", over], ["pointerup", up], ["pointercancel", up],
      ["pointerleave", leave], ["dblclick", twice], ["wheel", wheel]];
    listeners.forEach(function (l) { canvas.addEventListener(l[0], l[1], l[0] === "wheel" ? { passive: false } : false); });

    function invalidate() { if (!E.raf && !E.hidden && !E.dead) E.raf = requestAnimationFrame(frame); }

    function frame(now) {
      E.raf = 0;
      if (E.dead || E.hidden) return;
      const t = E.t;
      let busy = false;
      if (t && !E.frozen && !t.done) {
        if (E.reduced) {  // no motion: lay out to rest first, a slice per frame, and draw only the still result
          const until = performance.now() + 12;
          do G.tick(t, 1); while (!t.done && performance.now() < until);
          if (!t.done) { E.raf = requestAnimationFrame(frame); return; }
          if (E.follow) G.fit(t, E.w, E.h, 24, E.view);
        } else {
          G.tick(t, 1);
          busy = !t.done;
          if (E.follow && !E.tween) ease(G.fit(t, E.w, E.h, 24, E.aim), t.done ? 1 : 0.15);
        }
      }
      if (E.tween) busy = step(now) || busy;
      const grow = E.reduced ? 1 : Math.min(1, (now - E.born) / 700);
      draw(grow);
      if (busy || grow < 1) E.raf = requestAnimationFrame(frame);
    }

    function ease(to, a) { const v = E.view; v.k += (to.k - v.k) * a; v.x += (to.x - v.x) * a; v.y += (to.y - v.y) * a; }

    function step(now) {
      const T = E.tween, p = Math.min(1, (now - T.t0) / 320), s = 1 - Math.pow(1 - p, 3), v = E.view;
      v.k = T.k0 + (T.k1 - T.k0) * s; v.x = T.x0 + (T.x1 - T.x0) * s; v.y = T.y0 + (T.y1 - T.y0) * s;
      if (p >= 1) E.tween = null;
      return E.tween !== null;
    }

    function animate(to) {
      const v = E.view;
      if (E.reduced) { v.k = to.k; v.x = to.x; v.y = to.y; E.tween = null; }
      else E.tween = { t0: performance.now(), k0: v.k, x0: v.x, y0: v.y, k1: to.k, x1: to.x, y1: to.y };
      invalidate();
    }

    // --- drawing

    function draw(grow) {
      const t = E.t, v = E.view, dpr = E.dpr;
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.globalAlpha = 1;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      if (!t || !E.look || !t.n) return;
      const s = 1 - Math.pow(1 - grow, 3), k = v.k * s;  // the entrance grows the graph out of its centre
      ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * v.x, dpr * v.y);
      const box = E.box;  // what the screen shows, in layout units, to skip what is off it
      box[0] = -v.x / k; box[1] = -v.y / k; box[2] = (E.w - v.x) / k; box[3] = (E.h - v.y) / k;
      edges(1 / k, s, box);
      nodes(1 / k, s, box);
      if (grow >= 1) text();
    }

    function edges(px, s, box) {
      const t = E.t, L = E.look, M = E.mark, f = E.focus, x = t.x, y = t.y, src = t.src, dst = t.dst, hub = t.hub;
      const lit = f >= 0 || E.matches > 0, states = lit ? P.LIT : P.PLAIN;
      ctx.lineCap = "round";
      for (let u = 0; u < L.ekeys.length; u++) {
        const key = L.ekeys[u], st = P.EDGES[key >> 1], dash = st[4] ? E.dash[key >> 1] : P.NODASH;
        if (st[4]) { dash[0] = st[4][0] * px; dash[1] = st[4][1] * px; }
        ctx.setLineDash(dash);
        ctx.strokeStyle = E.colors[st[1]];
        for (let si = 0; si < states.length; si++) {
          const state = states[si];
          ctx.globalAlpha = s * (state === 0 ? 0.08 : state === 3 ? st[3] * 0.35 : state === 2 ? 1 : st[3]);
          ctx.lineWidth = st[2] * (key & 1 ? 2 : 1) * (state === 2 ? 1.6 : 1) * px;
          ctx.beginPath();
          let any = false;
          for (let e = 0; e < t.m; e++) {
            if (L.ekey[e] !== key) continue;
            const a = src[e], b = dst[e];
            const on = !lit ? (hub[a] || hub[b] ? 3 : 1) : f >= 0 ? (a === f || b === f ? 2 : 0) : (M[a] === 2 && M[b] === 2 ? 2 : 0);
            if (on !== state) continue;
            const xa = x[a], ya = y[a], xb = x[b], yb = y[b];
            if ((xa < box[0] && xb < box[0]) || (xa > box[2] && xb > box[2]) || (ya < box[1] && yb < box[1]) || (ya > box[3] && yb > box[3])) continue;
            ctx.moveTo(xa, ya); ctx.lineTo(xb, yb); any = true;
          }
          if (any) ctx.stroke();
        }
      }
      ctx.setLineDash(P.NODASH);
    }

    function nodes(px, s, box) {
      const t = E.t, L = E.look, M = E.mark, x = t.x, y = t.y, r = t.r, rmin = 1.5 * px;
      for (let pass = 0; pass < 3; pass++) {  // faded, dim, then the rest on top
        ctx.globalAlpha = s * P.PASS[pass];
        for (let u = 0; u < L.colors.length; u++) {
          const color = L.colors[u];
          ctx.fillStyle = ctx.strokeStyle = E.colors[color];
          ctx.lineWidth = 1.6 * px;
          for (let hollow = 0; hollow < 2; hollow++) {
            ctx.beginPath();
            let any = false;
            for (let i = 0; i < t.n; i++) {
              if (L.color[i] !== color || (L.shape[i] >= 4 ? 1 : 0) !== hollow || (M[i] === 1 ? 0 : L.dim[i] ? 1 : 2) !== pass) continue;
              const ri = r[i] > rmin ? r[i] : rmin, xi = x[i], yi = y[i];
              if (xi + ri < box[0] || xi - ri > box[2] || yi + ri < box[1] || yi - ri > box[3]) continue;
              polyGraphShape(ctx, L.shape[i], xi, yi, ri);
              any = true;
            }
            if (any) { if (hollow) ctx.stroke(); else ctx.fill(); }
          }
        }
      }
      marks(px, s, rmin);
    }

    // Rings around hubs, search matches, the selection and the keyboard's place; a small square on pinned nodes.
    function marks(px, s, rmin) {
      const t = E.t, L = E.look, M = E.mark, x = t.x, y = t.y, r = t.r;
      ctx.globalAlpha = s;
      for (let i = 0; i < t.n; i++) {
        if (!t.hub[i] || M[i] === 1) continue;
        ctx.strokeStyle = E.colors[L.color[i]]; ctx.lineWidth = 1.5 * px;
        ctx.beginPath(); ctx.arc(x[i], y[i], Math.max(r[i], rmin) + 4 * px, 0, 2 * Math.PI); ctx.stroke();
      }
      ctx.strokeStyle = E.colors[P.WARNING]; ctx.lineWidth = 2 * px;
      ctx.beginPath();
      for (let i = 0; E.matches && i < t.n; i++) {
        if (!E.match[i]) continue;
        const rr = Math.max(r[i], rmin) + 3 * px;
        ctx.moveTo(x[i] + rr, y[i]); ctx.arc(x[i], y[i], rr, 0, 2 * Math.PI);
      }
      ctx.stroke();
      ctx.fillStyle = E.colors[P.FG];
      for (let i = 0; i < t.n; i++) {
        if (!t.pinned[i]) continue;
        const rr = Math.max(r[i], rmin);
        ctx.fillRect(x[i] - rr - 3 * px, y[i] - rr - 3 * px, 4 * px, 4 * px);
      }
      if (E.sel >= 0) ring(E.sel, 6, P.FG, null, px, rmin);
      if (E.active >= 0) ring(E.active, 9, P.RING, P.EDGES[3][4], px, rmin);
    }

    function ring(i, gap, color, dash, px, rmin) {
      const t = E.t, d = E.dash[3];
      if (dash) { d[0] = dash[0] * px; d[1] = dash[1] * px; }
      ctx.setLineDash(dash ? d : P.NODASH);
      ctx.strokeStyle = E.colors[color]; ctx.lineWidth = 2 * px;
      ctx.beginPath(); ctx.arc(t.x[i], t.y[i], Math.max(t.r[i], rmin) + gap * px, 0, 2 * Math.PI); ctx.stroke();
      ctx.setLineDash(P.NODASH);
    }

    // Labels by importance: the focused and the selected node always, then lit nodes, then whatever is big enough
    // on screen at this zoom, skipping any that would overlap one already placed.
    function text() {
      const t = E.t, L = E.look, M = E.mark, k = E.view.k;
      ctx.setTransform(E.dpr, 0, 0, E.dpr, 0, 0);
      ctx.globalAlpha = 1;
      ctx.font = E.font; ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.lineJoin = "round"; ctx.lineWidth = 3;
      ctx.strokeStyle = E.colors[P.BG]; ctx.fillStyle = E.colors[P.FG];
      E.placed = 0;
      if (E.focus >= 0) label(E.focus, true);
      if (E.sel >= 0 && E.sel !== E.focus) label(E.sel, true);
      for (let pass = 0; pass < 2; pass++) {
        for (let o = 0; o < t.n && E.placed < P.LABELS; o++) {
          const i = L.order[o];
          if (i === E.focus || i === E.sel || (pass === 0 ? M[i] !== 2 : M[i] !== 0 || t.r[i] * k < 7)) continue;
          label(i, false);
        }
      }
      badges();
    }

    function label(i, force) {
      const t = E.t, v = E.view, k = v.k, R = E.rects;
      const sx = t.x[i] * k + v.x, sy = t.y[i] * k + v.y + Math.max(t.r[i] * k, 1.5) + 3;
      if (sx < -200 || sx > E.w + 200 || sy < -20 || sy > E.h + 20) return;
      let w = E.lw[i];
      if (w < 0) w = E.lw[i] = ctx.measureText(E.look.label[i]).width;
      const x0 = sx - w / 2 - 2, x1 = sx + w / 2 + 2, y0 = sy - 1, y1 = sy + 15;
      for (let j = 0; !force && j < 4 * E.placed; j += 4) if (x0 < R[j + 2] && x1 > R[j] && y0 < R[j + 3] && y1 > R[j + 1]) return;
      if (E.placed < P.LABELS) { const j = 4 * E.placed++; R[j] = x0; R[j + 1] = y0; R[j + 2] = x1; R[j + 3] = y1; }
      ctx.strokeText(E.look.label[i], sx, sy);
      ctx.fillText(E.look.label[i], sx, sy);
    }

    function badges() {
      const t = E.t, L = E.look, M = E.mark, v = E.view, k = v.k;
      ctx.font = E.small; ctx.textBaseline = "middle";
      for (let b = 0; b < L.badged.length; b++) {
        const i = L.badged[b], rs = Math.max(t.r[i] * k, 1.5);
        if (M[i] === 1 || (rs < 5 && M[i] !== 2)) continue;
        const sx = t.x[i] * k + v.x + 0.8 * rs, sy = t.y[i] * k + v.y - 0.8 * rs;
        if (sx < -40 || sx > E.w + 40 || sy < -20 || sy > E.h + 20) continue;
        let w = E.bw[i];
        if (w < 0) w = E.bw[i] = ctx.measureText(L.badge[i]).width;
        ctx.fillStyle = E.colors[P.FG]; ctx.fillRect(sx - w / 2 - 3, sy - 7, w + 6, 14);
        ctx.fillStyle = E.colors[P.BG]; ctx.fillText(L.badge[i], sx, sy + 0.5);
      }
    }

    // --- highlight

    /** Lit: the focused node (hover, then the keyboard, then the selection unless a search is on) and its
     *  neighbours, or else the search matches; the rest fade. The selection keeps its ring. 0 plain, 1 faded, 2 lit. */
    function remark() {
      const t = E.t, M = E.mark;
      if (!t) return;
      const f = E.hover >= 0 ? E.hover : E.active >= 0 ? E.active : E.matches ? -1 : E.sel;
      E.focus = f;
      if (f >= 0) {
        M.fill(1); M[f] = 2;
        for (let p = t.adj0[f]; p < t.adj0[f + 1]; p++) M[t.adj[p]] = 2;
      } else if (E.matches) {
        for (let i = 0; i < t.n; i++) M[i] = E.match[i] ? 2 : 1;
      } else M.fill(0);
      invalidate();
    }

    function centre(i, zoomIn) {
      const t = E.t, k = zoomIn ? Math.max(E.view.k, 1) : E.view.k;
      E.follow = false;
      animate({ k: k, x: E.w / 2 - t.x[i] * k, y: E.h / 2 - t.y[i] * k });
    }

    function reveal(i) {
      const t = E.t, v = E.view, sx = t.x[i] * v.k + v.x, sy = t.y[i] * v.k + v.y, m = 40;
      if (sx < m || sx > E.w - m || sy < m || sy > E.h - m) centre(i, false);
    }

    // --- pointer

    function at(e) { const b = canvas.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; }

    function hit(sx, sy) {
      const t = E.t;
      if (!t) return -1;
      const v = E.view, wx = (sx - v.x) / v.k, wy = (sy - v.y) / v.k, pad = 4 / v.k, rmin = 1.5 / v.k;
      let best = -1, bd = Infinity;
      for (let i = 0; i < t.n; i++) {
        const dx = t.x[i] - wx, dy = t.y[i] - wy, d2 = dx * dx + dy * dy, rr = Math.max(t.r[i], rmin) + pad;
        if (d2 <= rr * rr && d2 < bd) { bd = d2; best = i; }
      }
      return best;
    }

    function hoverOn(i) {
      if (i === E.hover) return;
      E.hover = i;
      canvas.style.cursor = i >= 0 ? "pointer" : "";
      remark();
      cb.hover(i);
    }

    function pins() { let c = 0; for (let i = 0; i < E.t.n; i++) c += E.t.pinned[i]; return c; }

    function zoomAt(sx, sy, f) {
      const v = E.view, k = Math.min(P.KMAX, Math.max(P.KMIN, v.k * f)), s = k / v.k;
      v.x = sx - (sx - v.x) * s; v.y = sy - (sy - v.y) * s; v.k = k;
      invalidate();
    }

    function down(e) {
      if (!E.t || (e.pointerType === "mouse" && e.button !== 0)) return;
      const p = at(e);
      E.pointers.set(e.pointerId, p);
      try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is already gone */ }
      E.tween = null;
      if (E.pointers.size === 2) {  // two fingers: pinch to zoom and pan; a drag the first finger began ends here
        const q = Array.from(E.pointers.values()), v = E.view;
        E.pinch = { d: Math.hypot(q[0][0] - q[1][0], q[0][1] - q[1][1]) || 1, k: v.k, x: v.x, y: v.y,
          mx: (q[0][0] + q[1][0]) / 2, my: (q[0][1] + q[1][1]) / 2 };
        release();
        return;
      }
      E.drag = { i: hit(p[0], p[1]), x: p[0], y: p[1], vx: E.view.x, vy: E.view.y, moved: false };
    }

    /** Ends a drag: the layout cools again, and a node that was moved stays pinned and is counted. */
    function release() {
      const d = E.drag;
      E.drag = null;
      if (!d || !E.t) return null;
      E.t.alphaTarget = 0;
      if (d.moved && d.i >= 0) cb.pins(pins());
      return d;
    }

    function over(e) {
      const p = at(e);
      if (E.pointers.has(e.pointerId)) E.pointers.set(e.pointerId, p);
      if (E.pinch) { if (E.pointers.size === 2) pinch(); return; }
      const d = E.drag, t = E.t;
      if (!d) { if (e.pointerType === "mouse") hoverOn(hit(p[0], p[1])); return; }
      if (!d.moved && Math.abs(p[0] - d.x) + Math.abs(p[1] - d.y) < 4) return;
      d.moved = true;
      E.follow = false;
      if (d.i >= 0) {  // dragging a node pins it where it is dropped
        const v = E.view;
        t.pinned[d.i] = 1; t.x[d.i] = (p[0] - v.x) / v.k; t.y[d.i] = (p[1] - v.y) / v.k; t.vx[d.i] = 0; t.vy[d.i] = 0;
        if (!E.frozen && !E.reduced) { t.alphaTarget = 0.3; G.reheat(t, 0.3); }
      } else {
        E.view.x = d.vx + p[0] - d.x; E.view.y = d.vy + p[1] - d.y;
        canvas.style.cursor = "grabbing";
      }
      invalidate();
    }

    function pinch() {
      const q = Array.from(E.pointers.values()), P0 = E.pinch, v = E.view;
      const k = Math.min(P.KMAX, Math.max(P.KMIN, P0.k * (Math.hypot(q[0][0] - q[1][0], q[0][1] - q[1][1]) || 1) / P0.d));
      const wx = (P0.mx - P0.x) / P0.k, wy = (P0.my - P0.y) / P0.k;
      v.k = k; v.x = (q[0][0] + q[1][0]) / 2 - wx * k; v.y = (q[0][1] + q[1][1]) / 2 - wy * k;
      E.follow = false;
      invalidate();
    }

    function up(e) {
      E.pointers.delete(e.pointerId);
      if (E.pinch) { if (E.pointers.size < 2) E.pinch = null; return; }
      const d = release();
      if (!d) return;
      canvas.style.cursor = E.hover >= 0 ? "pointer" : "";
      if (!d.moved && e.type !== "pointercancel") cb.select(d.i >= 0 ? E.t.nodes[d.i] : null);  // a click: the node, or nothing on the background
    }

    function leave() { if (!E.drag) hoverOn(-1); }

    function twice(e) {
      const p = at(e), i = hit(p[0], p[1]), t = E.t;
      if (i < 0) return;
      if (t.pinned[i]) {  // double click frees a pinned node; on a free one it opens it
        t.pinned[i] = 0;
        if (!E.frozen && !E.reduced) G.reheat(t, 0.1);
        cb.pins(pins());
        invalidate();
      } else cb.open(t.nodes[i]);
    }

    function wheel(e) {
      if (!E.t) return;
      e.preventDefault();
      const p = at(e), dy = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1);
      E.follow = false; E.tween = null;
      zoomAt(p[0], p[1], Math.exp(-dy * 0.0015));
    }

    // --- what PolyGraph calls

    return {
      setLayout: function (t, look) {
        if (t === E.t && look === E.look) return;
        if (t !== E.t) {
          const first = !E.t, hoverId = E.hover >= 0 ? E.t.ids[E.hover] : null;
          E.t = t; E.mark = new Uint8Array(t.n); E.match = new Uint8Array(t.n);
          E.active = -1; E.drag = null;
          E.sel = E.selId !== null && t.index.has(E.selId) ? t.index.get(E.selId) : -1;
          const hover = hoverId !== null && t.index.has(hoverId) ? t.index.get(hoverId) : -1;  // kept by id, as the selection is
          if (hover !== E.hover) { E.hover = hover; canvas.style.cursor = hover >= 0 ? "pointer" : ""; cb.hover(hover); }
          if (first) { E.born = performance.now(); G.fit(t, E.w, E.h, 24, E.view); }
        }
        E.look = look;
        E.lw = new Float32Array(t.n).fill(-1); E.bw = new Float32Array(t.n).fill(-1);
        E.matches = polyGraphMatch(t, look, E.query, E.match).count;
        remark();
      },
      setSelected: function (id) {
        const key = id == null ? null : String(id);
        if (key === E.selId) return;
        E.selId = key;
        E.sel = key !== null && E.t && E.t.index.has(key) ? E.t.index.get(key) : -1;
        if (E.sel >= 0 && E.hover < 0) reveal(E.sel);
        remark();
      },
      /** A new query marks its matches and centres the best one; returns {count, best} then, else null. */
      setSearch: function (query) {
        const s = String(query || "").trim().toLowerCase();
        if (s === E.query || !E.t) return null;
        E.query = s;
        const found = polyGraphMatch(E.t, E.look, s, E.match);
        E.matches = found.count;
        if (found.best >= 0) centre(found.best, true);
        remark();
        return s ? found : null;
      },
      setActive: function (i, show) {
        const next = E.t && i >= 0 && i < E.t.n ? i : -1;
        if (next === E.active && !show) return;
        E.active = next;
        if (show && E.active >= 0) reveal(E.active);
        remark();
      },
      setFrozen: function (on) { if (E.frozen !== !!on) { E.frozen = !!on; invalidate(); } },
      setHidden: function (hidden) {  // no ticks and no frames while the page is hidden
        E.hidden = !!hidden;
        if (E.hidden && E.raf) { cancelAnimationFrame(E.raf); E.raf = 0; }
        if (!E.hidden) invalidate();
      },
      resize: function (w, h) {
        const dpr = Math.min(3, (typeof devicePixelRatio === "number" && devicePixelRatio) || 1);
        if (w === E.w && h === E.h && dpr === E.dpr) return;
        if (E.w) { E.view.x += (w - E.w) / 2; E.view.y += (h - E.h) / 2; }
        E.w = w; E.h = h; E.dpr = dpr;
        canvas.width = Math.max(1, Math.round(w * dpr)); canvas.height = Math.max(1, Math.round(h * dpr));
        if (E.follow && E.t) G.fit(E.t, w, h, 24, E.view);
        invalidate();
      },
      /** Reads the theme again: Hermes rewrites its colour variables on <html> when the theme changes. */
      theme: function () {
        const cs = getComputedStyle(probe);
        for (let i = 0; i < P.TOKENS.length; i++) {
          probe.style.color = "var(--pg-" + P.TOKENS[i] + ")";
          const c = cs.color;
          E.colors[i] = polyGraphColor(c) || c;
        }
        probe.style.color = "";
        const family = getComputedStyle(canvas).fontFamily || "sans-serif";
        E.font = "12px " + family; E.small = "600 10px " + family;
        E.lw.fill(-1); E.bw.fill(-1);
        invalidate();
      },
      zoomBy: function (f) {
        const v = E.view, k = Math.min(P.KMAX, Math.max(P.KMIN, v.k * f)), s = k / v.k;
        E.follow = false;
        animate({ k: k, x: E.w / 2 - (E.w / 2 - v.x) * s, y: E.h / 2 - (E.h / 2 - v.y) * s });
      },
      fit: function () { if (E.t) { E.follow = true; animate(G.fit(E.t, E.w, E.h, 24)); } },
      unpinAll: function () {
        if (!E.t) return;
        E.t.pinned.fill(0);
        if (!E.frozen && !E.reduced) G.reheat(E.t, 0.3);
        cb.pins(0);
        invalidate();
      },
      destroy: function () {
        E.dead = true;
        if (E.raf) cancelAnimationFrame(E.raf);
        listeners.forEach(function (l) { canvas.removeEventListener(l[0], l[1], l[0] === "wheel" ? { passive: false } : false); });
      },
      state: E,  // for the node tests
    };
  }

  /** The legend's little picture of a kind, in the same colour token and shape as on the canvas. */
  function polyGraphSwatch(item) {
    const P = POLY_GRAPH;
    if (item.hub) {
      return h("svg", { className: "poly-graph-sw poly-graph-c-fg", viewBox: "0 0 16 16", "aria-hidden": "true" },
        h("circle", { cx: 8, cy: 8, r: 3.5, fill: "currentColor" }), h("circle", { cx: 8, cy: 8, r: 6.5, fill: "none", stroke: "currentColor", strokeWidth: 1.4 }));
    }
    if (item.edge) {
      const st = P.EDGES.find(function (x) { return x[0] === item.style; }) || P.EDGES[0];
      return h("svg", { className: "poly-graph-sw poly-graph-c-" + P.TOKENS[st[1]], viewBox: "0 0 16 16", "aria-hidden": "true" },
        h("line", { x1: 1, y1: 8, x2: 15, y2: 8, stroke: "currentColor", strokeWidth: Math.max(1.4, st[2] * 1.5), strokeDasharray: st[4] ? st[4].join(" ") : undefined }));
    }
    const s = P.NODES[item.style] || P.NODES.circle, hollow = { fill: "none", stroke: "currentColor", strokeWidth: 1.6 };
    const shape = s[0] === 1 ? h("rect", { x: 3, y: 3, width: 10, height: 10, fill: "currentColor" }) :
      s[0] === 2 ? h("polygon", { points: "8,1.5 14.5,8 8,14.5 1.5,8", fill: "currentColor" }) :
      s[0] === 3 ? h("polygon", { points: "8,2 14,13 2,13", fill: "currentColor" }) :
      s[0] === 4 ? h("circle", Object.assign({ cx: 8, cy: 8, r: 5 }, hollow)) :
      s[0] === 5 ? h("rect", Object.assign({ x: 3.5, y: 3.5, width: 9, height: 9 }, hollow)) :
      h("circle", { cx: 8, cy: 8, r: 5, fill: "currentColor" });
    const token = item.grouped ? "fg" : P.TOKENS[s[1]];  // a grouped kind takes its colour from the group: show the shape only
    return h("svg", { className: "poly-graph-sw poly-graph-c-" + token, viewBox: "0 0 16 16", "aria-hidden": "true" }, shape);
  }

  /** A graph on a canvas. Props: nodes [{id, label, kind, size, group, badge, dim}], edges [{source, target, kind,
   *  weight}], kinds {kind: {style, label}}, selected (an id), onSelect(node or null), onOpen(node), search, height,
   *  emptyText, hubDegree (default 40), label (names the graph for screen readers). */
  function PolyGraph(props) {
    const nodes = props.nodes || [], edges = props.edges || [], kinds = props.kinds || null;
    const hubDegree = props.hubDegree > 0 ? props.hubDegree : 40;
    const height = props.height || 480;
    const selected = props.selected == null ? null : String(typeof props.selected === "object" ? props.selected.id : props.selected);
    const rootRef = useRef(null), canvasRef = useRef(null), probeRef = useRef(null), viewRef = useRef(null), prevRef = useRef(null);
    const propsRef = useRef(props), seen = useRef({ selected: null, layout: null }), typed = useRef({ text: "", at: 0 }), idRef = useRef("");
    propsRef.current = props;
    if (!idRef.current) idRef.current = "poly-graph-" + (++POLY_GRAPH.seq);
    const [frozen, setFrozen] = useState(false);
    const [activeId, setActiveId] = useState(null);
    const [hover, setHover] = useState(-1);
    const [pinned, setPinned] = useState(0);
    const [focused, setFocused] = useState(false);
    const [say, setSay] = useState("");

    const layout = useMemo(function () { return PolyGraphLayout.create(nodes, edges, { hubDegree: hubDegree }, prevRef.current); }, [nodes, edges, hubDegree]);
    const look = useMemo(function () { return polyGraphLook(layout, kinds); }, [layout, kinds]);
    const order = useMemo(function () {  // the list goes alphabetically, which is what type-ahead expects
      return Array.from(layout.ids.keys()).sort(function (a, b) { return look.lower[a] < look.lower[b] ? -1 : look.lower[a] > look.lower[b] ? 1 : 0; });
    }, [layout, look]);
    const position = useMemo(function () { const p = new Int32Array(layout.n); order.forEach(function (i, at) { p[i] = at; }); return p; }, [order]);
    const matched = useMemo(function () { const into = new Uint8Array(layout.n); polyGraphMatch(layout, look, props.search, into); return into; }, [layout, look, props.search]);
    const has = layout.n > 0;
    const activeIndex = activeId !== null && layout.index.has(activeId) ? layout.index.get(activeId) : -1;
    const selIndex = selected !== null && layout.index.has(selected) ? layout.index.get(selected) : -1;

    /** Says in words what the canvas shows only by colour, opacity, rings and lines; `links` adds the neighbours. */
    function describe(i, links) {
      const d = layout.nodes[i], kind = d.kind, near = look.near[i];
      const name = kinds && kinds[kind] && kinds[kind].label ? kinds[kind].label : kind;
      const group = d.group == null || d.group === "" ? "" : "group " + d.group;
      const text = [look.label[i], name, group, near + (near === 1 ? " neighbour" : " neighbours"), layout.hub[i] ? "hub" : "",
        layout.pinned[i] ? "pinned" : "", look.dim[i] ? "faded" : "", matched[i] ? "matches the search" : "", look.badge[i]].filter(Boolean).join(", ");
      return links && near ? text + ". Linked to " + polyGraphLinks(layout, look, i) : text;
    }

    useLayoutEffect(function () {
      if (!has) return undefined;
      const canvas = canvasRef.current;
      const v = polyGraphView(canvas, probeRef.current, {
        select: function (node) { const p = propsRef.current; if (p.onSelect) p.onSelect(node); },
        open: function (node) { const p = propsRef.current; if (p.onOpen) p.onOpen(node); },
        hover: setHover,
        pins: setPinned,
      });
      viewRef.current = v;
      function size() { v.resize(canvas.clientWidth, canvas.clientHeight); }
      function visible() { v.setHidden(document.hidden); }
      const ro = typeof ResizeObserver === "function" ? new ResizeObserver(size) : null;
      const mo = typeof MutationObserver === "function" ? new MutationObserver(function () { v.theme(); }) : null;
      // device pixels change with a screen of another scale too, the CSS box does not; Safari knows only the CSS box
      if (ro) { try { ro.observe(canvas, { box: "device-pixel-content-box" }); } catch (e) { ro.observe(canvas); } } else window.addEventListener("resize", size);
      if (mo) mo.observe(document.documentElement, { attributes: true, attributeFilter: ["style", "class", "data-theme"] });
      document.addEventListener("visibilitychange", visible);
      size(); v.theme(); visible();
      return function () {
        if (ro) ro.disconnect(); else window.removeEventListener("resize", size);
        if (mo) mo.disconnect();
        document.removeEventListener("visibilitychange", visible);
        v.destroy();
        viewRef.current = null;
      };
    }, [has]);

    useEffect(function () {  // hands every render's props to the view; it ignores what did not change
      prevRef.current = layout;
      const v = viewRef.current;
      if (v) {
        v.setLayout(layout, look); v.setSelected(selected); v.setFrozen(frozen); v.setActive(focused ? activeIndex : -1, false);
        const found = v.setSearch(props.search);
        if (found) {
          const q = "“" + String(props.search).trim() + "”";
          setSay(found.count ? found.count + (found.count === 1 ? " match for " : " matches for ") + q + ", showing " + look.label[found.best] + "." : "Nothing matches " + q + ".");
        }
      }
      const s = seen.current;
      if (selected !== s.selected) {
        s.selected = selected;
        if (selIndex >= 0) setSay(describe(selIndex, true) + ". Selected.");
      }
      if (layout !== s.layout) { s.layout = layout; setPinned(Array.prototype.reduce.call(layout.pinned, function (a, b) { return a + b; }, 0)); }
    });

    const options = useMemo(function () {
      return order.map(function (i) {
        return h("li", { key: layout.ids[i], id: idRef.current + "-" + i, role: "option", "aria-selected": i === selIndex }, describe(i));
      });
    }, [order, look, selIndex, pinned, matched]);

    const lang = document.documentElement.lang || undefined;  // the dashboard's language; this file stands alone, so no locale()
    const legend = useMemo(function () {
      const items = look.legend.map(function (it) {
        return h("li", { key: (it.edge ? "e:" : "n:") + it.kind }, polyGraphSwatch(it), it.label + " " + it.count.toLocaleString(lang));
      });
      if (look.hubs) items.push(h("li", { key: "hub" }, polyGraphSwatch({ hub: true }), "Hub, more than " + hubDegree + " links: " + look.hubs));
      if (look.groups > 1) items.push(h("li", { key: "groups" }, "Colours mark " + look.groups + " groups"));
      return items;
    }, [look, hubDegree, lang]);

    function go(at) {
      const i = order[at];
      setActiveId(layout.ids[i]);
      if (viewRef.current) viewRef.current.setActive(i, true);
    }

    function find(ch, from) {
      const T = typed.current, now = Date.now();
      T.text = now - T.at < 700 ? T.text + ch.toLowerCase() : ch.toLowerCase();
      T.at = now;
      const start = T.text.length > 1 ? Math.max(from, 0) : from + 1;
      for (let s = 0; s < order.length; s++) { const at = (start + s) % order.length; if (look.lower[order[at]].startsWith(T.text)) return at; }
      return -1;
    }

    function onKey(e) {
      const n = order.length, here = activeIndex >= 0 ? position[activeIndex] : -1;
      let at = -1;
      if (e.key === "ArrowDown") at = Math.min(n - 1, here + 1);
      else if (e.key === "ArrowUp") at = Math.max(0, here - 1);
      else if (e.key === "Home") at = 0;
      else if (e.key === "End") at = n - 1;
      else if (e.key === "PageDown") at = Math.min(n - 1, Math.max(here, 0) + 10);
      else if (e.key === "PageUp") at = Math.max(0, here - 10);
      else if (e.key === "Enter" && here >= 0) {  // Enter selects; on the selected node it opens it
        e.preventDefault();
        const i = order[here], node = layout.nodes[i];
        if (i === selIndex) { if (props.onOpen) props.onOpen(node); }
        else if (props.onSelect) props.onSelect(node);
        return;
      } else if (e.key === "Escape" && selected !== null && props.onSelect) { e.preventDefault(); props.onSelect(null); return; }
      else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) at = find(e.key, here);
      else return;
      e.preventDefault();
      if (at >= 0) go(at);
    }

    function onFocus() {
      setFocused(true);
      const i = activeIndex >= 0 ? activeIndex : selIndex >= 0 ? selIndex : order.length ? order[0] : -1;
      if (i >= 0) { setActiveId(layout.ids[i]); if (viewRef.current) viewRef.current.setActive(i, false); }
    }

    function onBlur() { setFocused(false); if (viewRef.current) viewRef.current.setActive(-1, false); }

    const style = { height: typeof height === "number" ? height + "px" : height };
    if (!has) return h("div", { className: "poly-graph poly-graph-empty", style: style }, h("p", null, props.emptyText || "Nothing to show yet."));
    const shown = hover >= 0 && hover < layout.n ? hover : focused && activeIndex >= 0 ? activeIndex : selIndex;
    const summary = (props.label ? props.label + ": " : "") + "a graph of " + layout.n.toLocaleString(lang) + (layout.n === 1 ? " item" : " items") +
      " and " + layout.m.toLocaleString(lang) + (layout.m === 1 ? " link" : " links") + (look.hubs ? ", " + look.hubs + " of them hubs" : "") +
      ". The list after it names every item.";
    function tool(label, text, onClick, extra) {
      return h("button", Object.assign({ type: "button", className: "poly-graph-btn", "aria-label": label, title: label, onClick: onClick }, extra), text);
    }
    function call(name, arg) { return function () { if (viewRef.current) viewRef.current[name](arg); }; }
    return h("div", { ref: rootRef, className: "poly-graph" + (focused ? " poly-graph-focus" : "") },
      h("span", { ref: probeRef, hidden: true }),
      h("div", { className: "poly-graph-stage", style: style },
        h("canvas", { ref: canvasRef, className: "poly-graph-canvas", role: "img", "aria-label": summary }),
        h("div", { className: "poly-graph-tools", role: "group", "aria-label": "Graph view" },
          tool("Zoom in", "+", call("zoomBy", 1.5)),
          tool("Zoom out", "−", call("zoomBy", 1 / 1.5)),
          tool("Fit to view", "Fit", call("fit")),
          tool("Freeze layout", "Freeze layout", function () { setFrozen(!frozen); }, { "aria-pressed": frozen }),
          // always there, so pressing it does not drop the keyboard's focus with the button
          tool("Unpin all", "Unpin all", function () { if (pinned) call("unpinAll")(); }, { "aria-disabled": !pinned }))),
      h("ul", { className: "poly-graph-list", role: "listbox", tabIndex: 0, "aria-label": (props.label || "Graph") + ", every item",
        "aria-activedescendant": focused && activeIndex >= 0 ? idRef.current + "-" + activeIndex : undefined,
        onKeyDown: onKey, onFocus: onFocus, onBlur: onBlur }, options),
      h("div", { className: "poly-graph-foot" },
        legend.length ? h("ul", { className: "poly-graph-legend", "aria-label": "Legend" }, legend) : null,
        h("p", { className: "poly-graph-status" }, shown >= 0 ? describe(shown, true) :
          "Scroll or pinch to zoom, drag to pan. Drag an item to pin it; double click frees it again.")),
      h("p", { className: "poly-graph-hidden", "aria-live": "polite" }, say));
  }
