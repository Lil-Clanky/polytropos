/* The half's own CSS: POLY.styles in one <style> element while the plugin is on. Only the Desktop's theme variables,
   so light and dark themes and accents follow; every animation stops under reduced motion. Local is the Desktop's
   green and cloud its accent, as the web dashboard's route map draws them. */

POLY.styles.push(`
.poly-dk-strip { display: flex; align-items: center; gap: 0; overflow-x: auto; scrollbar-width: none; padding: 4px 12px 2px;
  font-size: 0.72rem; line-height: 1.3; color: var(--ui-text-secondary); }
.poly-dk-strip::-webkit-scrollbar { display: none; }
.poly-dk-node { display: inline-flex; align-items: center; gap: 5px; flex: none; white-space: nowrap; padding: 2px 8px;
  border: 1px solid var(--ui-stroke-secondary, rgba(127, 127, 127, 0.35)); border-radius: 6px;
  background: var(--ui-bg-elevated, transparent); color: var(--ui-text-primary);
  animation: poly-dk-in 0.25s cubic-bezier(0.22, 1, 0.36, 1) both; }
.poly-dk-node-sub { color: var(--ui-text-tertiary); }
.poly-dk-node-skip { border-style: dashed; color: var(--ui-text-tertiary); background: transparent; }
.poly-dk-node-bad { border-color: color-mix(in srgb, var(--ui-red, #e5484d) 65%, transparent); }
.poly-dk-node-local.poly-dk-node-answer { border-color: var(--ui-green, #3fb950); }
.poly-dk-node-cloud.poly-dk-node-answer { border-color: var(--ui-accent, var(--color-primary, #6e56cf)); }
.poly-dk-node-now { animation: poly-dk-in 0.25s cubic-bezier(0.22, 1, 0.36, 1) both, poly-dk-pulse 1.6s ease-in-out 0.3s infinite; }
.poly-dk-node-local.poly-dk-node-answer.poly-dk-node-now { animation: poly-dk-in 0.25s both, poly-dk-glow 1.4s ease-out 0.2s; }
.poly-dk-link { flex: none; width: 14px; height: 1px; background: var(--ui-stroke-secondary, rgba(127, 127, 127, 0.35)); }
.poly-dk-link-skip { background: repeating-linear-gradient(to right, var(--ui-text-tertiary) 0 3px, transparent 3px 6px); }
.poly-dk-dot { display: inline-block; flex: none; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.poly-dk-local { color: var(--ui-green, #3fb950); }
.poly-dk-cloud { color: var(--ui-accent, var(--color-primary, #6e56cf)); }
.poly-dk-mixed { color: var(--ui-yellow, #d29922); }
.poly-dk-bad { color: var(--ui-red, #e5484d); }
.poly-dk-summary { display: flex; align-items: center; gap: 6px; padding: 2px 12px; font-size: 0.72rem;
  color: var(--ui-text-tertiary); animation: poly-dk-fade 0.5s ease both; }
.poly-dk-summary button { all: unset; cursor: pointer; padding: 0 4px; border-radius: 4px; color: var(--ui-text-tertiary); }
.poly-dk-summary button:focus-visible, .poly-dk-toggle:focus-visible, .poly-dk-tab:focus-visible,
.poly-dk-row:focus-visible { outline: 2px solid var(--color-ring, var(--ui-accent)); outline-offset: 1px; }
.poly-dk-badge { display: inline-flex; align-items: center; gap: 4px; font-size: 0.68rem; color: var(--ui-text-tertiary); }
.poly-dk-toggle { all: unset; display: inline-flex; align-items: center; gap: 5px; height: 24px; padding: 0 8px;
  border-radius: 6px; font-size: 0.72rem; cursor: pointer; color: var(--ui-text-tertiary); }
.poly-dk-toggle:hover { background: var(--ui-control-hover-background, rgba(127, 127, 127, 0.12)); }
.poly-dk-toggle[aria-pressed="true"] { color: var(--ui-green, #3fb950); }
.poly-dk-toggle[disabled], .poly-dk-toggle[aria-disabled="true"] { opacity: 0.5; cursor: default; }
.poly-dk-top { display: flex; align-items: center; gap: 4px; padding-right: 8px; }
.poly-dk-top-route { flex: 1 1 auto; min-width: 0; }
.poly-dk-top > .poly-dk-toggle { flex: none; }
.poly-dk-number { width: 6em; }
.poly-dk-tabs { display: flex; flex-wrap: wrap; gap: 2px; border-bottom: 1px solid var(--ui-stroke-tertiary, rgba(127, 127, 127, 0.25)); }
.poly-dk-tab { all: unset; cursor: pointer; padding: 6px 10px; font-size: 0.8125rem; color: var(--ui-text-secondary);
  border-bottom: 2px solid transparent; margin-bottom: -1px; }
.poly-dk-tab[aria-selected="true"] { color: var(--ui-text-primary); border-bottom-color: var(--ui-accent, currentColor); }
.poly-dk-row { all: unset; display: grid; grid-template-columns: 4.5em 1fr auto; gap: 10px; align-items: baseline;
  width: 100%; box-sizing: border-box; padding: 7px 8px; border-radius: 6px; cursor: pointer; font-size: 0.8125rem; }
.poly-dk-row:hover, .poly-dk-row[aria-expanded="true"] { background: var(--ui-row-hover-background, rgba(127, 127, 127, 0.08)); }
.poly-dk-muted { color: var(--ui-text-tertiary); }
.poly-dk-mono { font-family: var(--theme-font-mono, ui-monospace, monospace); font-size: 0.72rem; }
.poly-dk-bar { height: 4px; border-radius: 2px; overflow: hidden; background: var(--ui-stroke-tertiary, rgba(127, 127, 127, 0.25)); }
.poly-dk-bar > span { display: block; height: 100%; background: var(--ui-green, #3fb950); transition: width 0.4s ease; }
.poly-dk-bar-low > span { background: var(--ui-yellow, #d29922); }
.poly-dk-code { display: flex; align-items: center; gap: 6px; margin-top: 4px; }
.poly-dk-code code { font-family: var(--theme-font-mono, ui-monospace, monospace); font-size: 0.72rem; padding: 2px 6px;
  border-radius: 4px; background: var(--ui-inline-code-background, rgba(127, 127, 127, 0.15)); overflow-wrap: anywhere; }
.poly-dk-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@keyframes poly-dk-in { from { opacity: 0; transform: translateX(-4px); } to { opacity: 1; transform: none; } }
@keyframes poly-dk-pulse { 50% { opacity: 0.55; } }
@keyframes poly-dk-glow { from { box-shadow: 0 0 0 3px color-mix(in srgb, var(--ui-green, #3fb950) 45%, transparent); }
  to { box-shadow: 0 0 0 0 transparent; } }
@keyframes poly-dk-fade { from { opacity: 0; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  [class*="poly-dk-"] { animation: none !important; transition: none !important; }
}
`);

POLY.setup.push((ctx) => {
  if (typeof document === "undefined" || !document.createElement || !document.head) return;
  const el = document.createElement("style");
  el.textContent = POLY.styles.join("\n");
  document.head.appendChild(el);
  ctx.onDispose(() => el.remove());
});
