// --- the status dot in Hermes's sidebar (slot header-right): the worst level of the attention list, a link to the
// Overview. In a collapsed sidebar, or where the footer leaves no room for the whole name, it shrinks to the dot, the
// size of Hermes's own icon buttons there. While a turn
// runs, a ring around the dot beats (still under reduced motion) and its name says what the turn does.

const COMPACT_BELOW = 120;  // px of sidebar: Hermes's collapsed sidebar is 56 px wide, the open one 256 px

/** The dot's state and words: from /attention, or from /status on a server without it (as before attention). */
function headerState(att, status) {
  if (att.supported) {
    if (!att.loaded) return att.error ? { state: "warn", text: "Polytropos: could not check what needs attention" } : null;
    const worst = worstLevel(att.items);
    if (!worst || worst === "info") return { state: "ok", text: "Polytropos: nothing needs your attention" };
    return { state: worst === "fail" ? "bad" : "warn",
      text: "Polytropos: " + att.items[0].title + (att.items.length > 1 ? ", and " + plural(att.items.length - 1, "more item") : "") };
  }
  if (!status) return null;
  const fl = status.freellmapi || {}, g = status.guard || {};
  const state = !fl.running ? "bad" : !fl.healthy || g.allowed === false ? "warn" : "ok";
  return { state: state, text: state === "ok" ? "Polytropos: FreeLLMAPI healthy, local models may run"
    : !fl.running ? "Polytropos: FreeLLMAPI is not running" : "Polytropos: " + (!fl.healthy ? "FreeLLMAPI is not ready" : "local turns paused, " + g.reason) };
}

/** What the running turns do, after the dot's words: "; a turn runs: thinking on qwen3:8b locally". */
function LiveHeaderWords(running) {
  if (!running.length) return "";
  const doing = LiveLower(LivePhaseWords(LiveModelOfTurn(running[0])));
  return running.length > 1 ? "; " + plural(running.length, "turn") + " run, the newest: " + doing : "; a turn runs: " + doing;
}

/** The width the sidebar footer leaves for the pill: the footer's content width less the switchers beside the pill in
    its row and the gaps between them. Infinity where that cannot be read. */
function headerRoom(el) {
  const row = el.parentElement, foot = row && row.parentElement;
  if (!foot || !window.getComputedStyle) return Infinity;
  const fs = window.getComputedStyle(foot), gap = parseFloat(window.getComputedStyle(row).columnGap) || 0;
  let room = foot.clientWidth - (parseFloat(fs.paddingLeft) || 0) - (parseFloat(fs.paddingRight) || 0);
  Array.prototype.forEach.call(row.children, function (c) { if (c !== el) room -= c.getBoundingClientRect().width + gap; });
  return room;
}

function HeaderStatus() {
  const att = useAttention();
  const status = usePoll(att.supported ? null : "/status", 60000);
  const running = LiveRunningTurns(LiveUseFeed());
  const box = useRef(null);
  const full = useRef(0);  // the pill's width with its whole name, measured while the name shows
  const [compact, setCompact] = useState(false);
  const shown = headerState(att, status.data);
  const ready = !!shown;
  useEffect(function () {
    const el = box.current;
    const side = el && (el.closest("aside") || el.parentElement);
    if (!side || typeof ResizeObserver === "undefined") return undefined;
    const watch = new ResizeObserver(function () {
      const name = el.querySelector && el.querySelector(".poly-header-name");
      if (name) full.current = el.getBoundingClientRect().width + name.scrollWidth - name.clientWidth;
      setCompact(side.getBoundingClientRect().width < COMPACT_BELOW || headerRoom(el) + 1 < full.current);  // 1 px: rounding
    });
    [side, el.parentElement, el].forEach(function (n) { if (n) watch.observe(n); });  // the sidebar, the footer row, the pill
    return function () { watch.disconnect(); };
  }, [ready]);
  if (!shown) return null;
  const text = shown.text + LiveHeaderWords(running);
  return h("span", { ref: box, className: "poly poly-header-slot" },
    h(ViewLink, { view: "overview", className: "poly-header-pill" + (compact ? " poly-header-compact" : "") + (running.length ? " poly-live-header-running" : ""), label: text, title: text },
      h("span", { className: "poly-live-dot" }, h(StatusDot, { state: shown.state })),
      compact ? null : h("span", { className: "poly-header-name" }, "Polytropos")));
}

POLY.slots.push({ slot: "header-right", Component: HeaderStatus });
