/* The plugin Hermes Desktop loads; the build makes it the module's default export. */

/** Register every part through ctx. Turning the plugin off or reloading it disposes all of it, timers included. */
function activate(ctx) {
  POLY.setup.forEach((start) => start(ctx));
  ctx.registerMany(contributions(ctx));
  POLY.settings.forEach((page) => ctx.registerSettingsPage?.(page));  // an older Desktop without it shows no page
}

const plugin = {
  id: ID,
  name: "Polytropos",
  description: "Where each turn goes, live above the input; routing health, today's local share, the routing log, "
    + "FreeLLMAPI's quota and the router's main settings.",
  register: activate,
};
