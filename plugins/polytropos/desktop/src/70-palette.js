/* The command palette rows. */

POLY.palette.push(
  { id: "open", label: "Open Polytropos", keywords: ["polytropos", "router", "routing", "local", "cloud", "health"],
    run: () => SDK.host.navigate(PAGE) },
  { id: "doctor", label: "Run Polytropos doctor", keywords: ["polytropos", "doctor", "check", "setup"],
    run: runDoctor },
);
