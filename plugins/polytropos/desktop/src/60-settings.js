/* Settings, Plugins, Polytropos: which settings Hermes Desktop changes itself, and where the others live for now.
   Hermes puts the plugin.yaml settings (the memory guard and keep awake) under this page by itself, as Agent settings. */

const WHERE = [
  ["Memory guard and keep awake",
   "Agent settings, under this page, or the web dashboard. Kept under plugins.entries.polytropos.settings."],
  ["FreeLLMAPI key",
   "Settings, Providers, API keys: the Polytropos router's card, which keeps it in the profile's .env. Polytropos "
   + "only shows whether it is set."],
  ["Routes, classifier, routing log and memory for cloud models",
   "The Settings section of the Polytropos tab in Hermes's web dashboard. Kept in config.yaml under "
   + "plugins.entries.polytropos-router."],
  ["Polymetis skill tips",
   "The Settings section of the web dashboard's Polytropos tab. Kept under plugins.entries.polymetis.settings."],
  ["Installing, updating and removing", "In a terminal: hermes polytropos install, update, doctor or uninstall."],
];

function SettingsPage() {
  return h("div", null,
    h("p", { style: STYLE.lead }, "Hermes Desktop changes the memory guard, keep awake and the FreeLLMAPI key itself. "
      + "The other settings live in the web dashboard or a terminal for now."),
    WHERE.map(([title, where]) => h(SDK.ListRow, { key: title, title: title, description: where })));
}

POLY.settings.push({ id: "settings", title: "Polytropos", icon: "pulse", render: SettingsPage });
