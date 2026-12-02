// --- the status dot in Hermes's sidebar (slot header-right): the worst level of the attention list, a link to the
// Overview. In a collapsed sidebar it shrinks to the dot, the size of Hermes's own icon buttons there.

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

function HeaderStatus() {
  const att = useAttention();
  const status = usePoll(att.supported ? null : "/status", 60000);
  const box = useRef(null);
  const [compact, setCompact] = useState(false);
  const shown = headerState(att, status.data);
  const ready = !!shown;
  useEffect(function () {
    const el = box.current;
    const side = el && (el.closest("aside") || el.parentElement);
    if (!side || typeof ResizeObserver === "undefined") return undefined;
    const watch = new ResizeObserver(function () { setCompact(side.getBoundingClientRect().width < COMPACT_BELOW); });
    watch.observe(side);
    return function () { watch.disconnect(); };
  }, [ready]);
  if (!shown) return null;
  return h("span", { ref: box, className: "poly poly-header-slot" },
    h(ViewLink, { view: "overview", className: "poly-header-pill" + (compact ? " poly-header-compact" : ""), label: shown.text, title: shown.text },
      h(StatusDot, { state: shown.state }),
      compact ? null : h("span", { className: "poly-header-name" }, "Polytropos")));
}

POLY.slots.push({ slot: "header-right", Component: HeaderStatus });
