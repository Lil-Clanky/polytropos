/* Words for what /status, /summary and /traces say, shared by the status bar, its menu and the page. Each state is
   said in words as well as by a dot's colour. */

const TONE_WORD = { good: "ok", warn: "warning", bad: "problem", muted: "off" };
// ago, modelOf, upstreamOf, pct and the skip words come from the dashboard's 12-format.js (SHARED in build_desktop.py)

/** The checks in /status, as the web dashboard's health tiles judge them. `short` is the status bar's text for a fault. */
function checks(s) {
  const r = s.router || {}, fl = s.freellmapi || {}, ol = s.ollama || [], g = s.guard || {}, mem = s.memory || {};
  const flHealth = fl.health || {}, flMissing = flHealth.state === "not_installed";  // not installed is not "down"
  return [
    { title: "Router", tone: !r.installed ? "bad" : r.default ? "good" : "warn",
      short: !r.installed ? "Router not installed" : r.default ? null : "Router not in use",
      line: !r.installed ? "Not installed in this profile"
        : (r.default ? "Hermes sends its requests through it" : "Installed, but Hermes uses another model provider")
          + (r.version ? ", v" + r.version : "") },
    { title: "FreeLLMAPI", tone: !fl.running ? "bad" : fl.healthy ? "good" : "warn",
      short: !fl.running ? (flMissing ? "FreeLLMAPI not installed" : "FreeLLMAPI down") : fl.healthy ? null : "FreeLLMAPI not ready",
      line: !fl.running ? (flMissing ? "Not installed" : flHealth.state === "port_moved" ? flHealth.title || "Moved to another port" : "Not running")
        : fl.healthy ? "Healthy" + (fl.ready != null ? ", " + fl.ready + (fl.ready === 1 ? " provider" : " providers") + " ready" : "")
          : "Answers, but " + (fl.reason || "is not ready") },
    { title: "Ollama", tone: !ol.length ? "muted" : ol.every((o) => o.running) ? "good" : "bad",
      short: ol.some((o) => !o.running) ? "Ollama down" : null,
      line: !ol.length ? "No local upstream in the routes"
        : ol.map((o) => !o.running ? "Not running" : o.loaded && o.loaded.length ? o.loaded.join(", ") + " loaded"
          : "Running, nothing loaded").join("; ") },
    { title: "Memory guard", tone: g.allowed === true ? "good" : g.allowed === false ? "warn" : "muted",
      short: g.allowed === false ? "Local models paused" : null,
      line: g.allowed === true ? "Local models may run"
        : g.allowed === false ? "Local turns paused: " + g.reason : "Could not read memory: " + g.reason },
    { title: "Memory", tone: r.memory_mode === "strip" ? "good" : r.memory_mode === "allow" ? "warn" : "muted",
      short: null,  // a choice, not a fault
      line: (r.memory_mode === "strip" ? "Stored memories stay on this machine"
        : r.memory_mode === "allow" ? "Cloud models get stored memories" : "Router not found")
        + (mem.provider ? ", provider " + mem.provider + (mem.facts != null ? " with " + mem.facts + " facts" : "")
          : ", built-in memory only") },
  ];
}

/** The one state the status bar shows: the worst fault, else ok. */
function overall(v) {
  if (v.problem) {
    return { tone: "bad", text: v.problem.code === 404 ? "Polytropos not loaded"
      : v.problem.code ? "Polytropos error" : "Polytropos unreachable" };
  }
  if (!v.status) return { tone: "muted", text: "Polytropos: checking" };
  const all = checks(v.status);
  const worst = all.find((c) => c.tone === "bad" && c.short) || all.find((c) => c.short);
  return worst ? { tone: worst.tone, text: worst.short } : { tone: "good", text: "Polytropos ok" };
}

function todayText(v) {
  const t = v.today;
  if (t === false) return "Could not be read";
  if (!t) return "Checking";
  if (!t.requests) return "No requests yet";
  return t.local + " local, " + t.cloud + " cloud" + (t.failed ? ", " + t.failed + " failed" : "")
    + " (" + pct(t.local, t.local + t.cloud) + "% local)";
}

function lastText(v) {
  if (v.log === false) return "Could not be read";
  if (!v.log) return "Checking";
  const r = v.log.rows && v.log.rows[0];
  if (!r) return "None yet";
  if (!r.slot) return "No model took it (" + (r.error || "error") + "), " + ago(r.time);
  return modelOf(r.slot) + " on " + upstreamOf(r.slot) + ", " + (r.local ? "local" : "cloud") + ", " + ago(r.time);
}

function doctorText(d) {
  if (!d) return "The doctor has not run in this profile yet";
  const counts = d.counts || {};
  const said = [["fail", "failed"], ["warn", "warned"], ["ok", "passed"]]
    .filter(([key]) => counts[key]).map(([key, word]) => counts[key] + " " + word);
  return (said.join(", ") || "No checks") + ", " + ago(d.time);
}

function versionsText(s) {
  const v = s.versions || {};
  return "Polytropos " + (v.polytropos || "unknown") + ", Hermes " + (v.hermes || "unknown")
    + (v.polymetis ? ", Polymetis " + v.polymetis : "");
}
