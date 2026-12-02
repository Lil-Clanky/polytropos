/* Settings, Plugins, Polytropos: for now it says where each setting lives. Hermes puts the plugin.yaml settings (the
   memory guard and keep awake) under this page by itself, as Agent settings. */

const WHERE = [
  ["Routes, classifier, routing log and memory for cloud models",
   "The Settings section of the Polytropos tab in Hermes's web dashboard. Kept in config.yaml under "
   + "plugins.entries.polytropos-router."],
  ["Memory guard and keep awake",
   "Agent settings, under this page, or the web dashboard. Kept under plugins.entries.polytropos.settings."],
  ["Polymetis skill tips",
   "The Settings section of the web dashboard's Polytropos tab. Kept under plugins.entries.polymetis.settings."],
  ["FreeLLMAPI key",
   "In a terminal: hermes config set FREELLMAPI_API_KEY followed by the key. Polytropos only shows whether it is set."],
  ["Installing, updating and removing", "In a terminal: hermes polytropos install, update, doctor or uninstall."],
];

function SettingsPage() {
  return h("div", null,
    h("p", { style: STYLE.lead }, "Hermes Desktop cannot change these settings yet. This is where each one lives."),
    WHERE.map(([title, where]) => h(SDK.ListRow, { key: title, title: title, description: where })));
}

POLY.settings.push({ id: "settings", title: "Polytropos", icon: "pulse", render: SettingsPage });
