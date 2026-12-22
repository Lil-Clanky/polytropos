// --- p2-ponytail: the Ponytail view. ponytail's board for Hermes, then the ponytail card and the shortcut-debt
// ledger. Each part has its own error boundary, so one that breaks leaves the others. docs/dev/ponytail.md.

function PtView() {
  return h("div", { className: "poly-stack poly-pt" },
    h(ErrorBoundary, { inline: true }, h(PtBoard)),
    h("div", { className: "poly-grid poly-grid-2 poly-pt-side" },
      h(ErrorBoundary, { inline: true }, h(PtCard)),
      h(ErrorBoundary, { inline: true }, h(PtProjects))));
}

POLY.views.push({ id: "ponytail", label: "Ponytail", order: 75, Component: PtView });
POLY.help.push(
  { view: "ponytail", term: "Busy time", text: "The agent's time on a turn: from your message to its last reply before your next one, at most two hours a turn. It counts on the day of the message. ponytail's board calls it agent time." },
  { view: "ponytail", term: "Chat", text: "A Hermes session with the sessions that carry it on: a continuation after compression, and the sessions of its subagents and tools. It counts on the day it started." },
  { view: "ponytail", term: "Level", text: "How strict ponytail is in a chat: off, lite, full or ultra. Read from the marker ponytail's hook writes into the messages it changes; no marker means it changed none. The default level is for new turns; /ponytail <level> typed in a chat sets the level of every chat in that Hermes process until it restarts." },
  { view: "ponytail", term: "Tests", text: "The last test run after the last change of code in a chat, counted by Polytropos's ponytail hook: passed, failed, stale when code changed after it, or not run. The hook keeps no command output." },
  { view: "ponytail", term: "Reuse", text: "Of the functions a chat's changes defined or called, the share that already existed, as ponytail's band counts it. It needs at least three names. The hook keeps short hashes of names, no file content." },
  { view: "ponytail", term: "Cost", text: "$0 for turns that FreeLLMAPI or Ollama answered and for turns a plan includes; otherwise the cost Hermes recorded, marked about when Hermes estimated it. A turn without a recorded price has no price: Polytropos never makes one up." },
  { view: "ponytail", term: "Left out on local requests", text: "Requests to a local model today that went without ponytail's rules, because the router's ponytail_local is strip. A turn with tool calls makes several requests. The router counts them only while its routing log is on." },
  { view: "ponytail", term: "Shortcut debt", text: "Comments that mark a deliberate shortcut, such as # shortcut: <the limit>, <when to upgrade>. No trigger means the comment says no when or what to upgrade to." },
  { view: "ponytail", term: "Claude Code lane", text: "Sessions of Claude Code from the files ponytail's band keeps in ~/.config/ponytail/band, read only. Polytropos shows them only when the files exist." },
);
