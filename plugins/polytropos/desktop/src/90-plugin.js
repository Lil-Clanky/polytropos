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
  description: "Routing health, today's local and cloud split and the doctor of the Polytropos plugin.",
  register: activate,
};
