/* The command palette rows. */

POLY.palette.push(
  { id: "open", label: "Open Polytropos", keywords: ["polytropos", "router", "routing", "local", "cloud", "health"],
    run: () => DkOpen("overview") },
  { id: "doctor", label: "Run Polytropos doctor", keywords: ["polytropos", "doctor", "check", "setup"],
    run: runDoctor },
  { id: "log", label: "Open Polytropos routing log", keywords: ["polytropos", "routing", "log", "traces", "route", "model"],
    run: () => DkOpen("log") },
  { id: "freellmapi", label: "Open FreeLLMAPI in Polytropos", keywords: ["freellmapi", "quota", "pools", "free", "cloud", "polytropos"],
    run: () => DkOpen("freellmapi") },
);
