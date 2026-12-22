// Polytropos in Hermes's TUI [180]: an ambient card with the last route, today's local and cloud split and the lowest
// free quota pool. `hermes polytropos install` puts this file in $HERMES_HOME/tui-widgets and uninstall removes it;
// open and close it with /polytropos-glance; as an ambient card it takes no keys. It reads the router's files next to
// its traces (docs/dev/live.md, docs/dev/tally.md) and the lowest free quota pools that a turn or Hermes Desktop last
// saved (docs/dev/desktop.md). It reads no key and asks no server. Plain ESM without JSX: Hermes passes React and its
// widgets in `sdk`.
import { createHash } from "node:crypto";
import { closeSync, existsSync, openSync, readdirSync, readFileSync, readSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, normalize, sep } from "node:path";
import { fileURLToPath } from "node:url";

const KEEP_S = 600, STALE_S = 1800;  // as livefiles.py: a finished turn counts 10 minutes, a running one 30
const TAIL = 65536;  // bytes of the trace file read from its end for the last route
const WORDS = { started: "starting", classifying: "classifying", decided: "routing", skip: "skipping", trying: "trying",
                routed: "trying", failed: "retrying", waiting: "waiting", thinking: "thinking on",
                answering: "answering on" };

const trim = (p) => (p.length > 1 && p.endsWith(sep) ? p.slice(0, -1) : p);

/** The profile's Hermes home as the router writes it into its files: HERMES_HOME, else the folder above this file. */
export function homes(env = process.env, here = fileURLToPath(import.meta.url)) {
  const set = (env.HERMES_HOME || "").trim();
  return [...new Set([set && trim(normalize(set)), dirname(dirname(here))].filter(Boolean))];
}

/** Polytropos's state folder, as _shared/paths.py finds it. */
export function stateDir(env = process.env, platform = process.platform) {
  if (env.XDG_STATE_HOME) return join(env.XDG_STATE_HOME, "polytropos");
  return platform === "win32" ? join(env.LOCALAPPDATA || join(homedir(), "AppData", "Local"), "polytropos")
    : join(homedir(), ".local", "state", "polytropos");
}

export const prefix = (profile) => createHash("sha256").update(profile, "utf8").digest("hex").slice(0, 12);

function json(path) {
  try { const data = JSON.parse(readFileSync(path, "utf8")); return data && typeof data === "object" ? data : null; }
  catch { return null; }
}

function turns(state, pre, now) {
  let names = [];
  try { names = readdirSync(join(state, "live")).filter((n) => n.startsWith(pre + "-") && n.endsWith(".json")); }
  catch { return []; }
  return names.map((n) => json(join(state, "live", n))).filter((t) => t && typeof t.updated === "number"
    && now - t.updated < (t.running === true ? STALE_S : KEEP_S)).sort((a, b) => b.updated - a.updated);
}

function lastTrace(state, profile) {
  const path = join(state, "router-traces.jsonl");
  let text = "";
  try {
    const size = statSync(path).size, fd = openSync(path, "r"), buf = Buffer.alloc(Math.min(TAIL, size));
    try { readSync(fd, buf, 0, buf.length, size - buf.length); } finally { closeSync(fd); }
    text = buf.toString("utf8");
  } catch { return null; }
  const lines = text.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    let r;
    try { r = JSON.parse(lines[i]); } catch { continue; }  // the first line can be cut
    if (r && (r.profile == null || r.profile === profile) && typeof r.time === "number") return r;
  }
  return null;
}

const day = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");

/** Everything the card shows, read now. Exported for the tests. */
export function read({ env = process.env, here, now = Date.now() / 1000, platform } = {}) {
  const state = stateDir(env, platform);
  const all = homes(env, here);
  // of the candidate homes, the one the router wrote files for
  const profile = all.find((p) => existsSync(join(state, "tally", prefix(p) + ".json"))) || all[0];
  const pre = prefix(profile);
  const live = turns(state, pre, now);
  const tally = json(join(state, "tally", pre + ".json"));
  const today = tally && tally.days && typeof tally.days === "object" ? tally.days[day(new Date(now * 1000))] : null;
  const glance = json(join(state, "glance", pre + ".json"));
  return { now, running: live.find((t) => t.running === true) || null, turn: live[0] || null,
           trace: live.length ? null : lastTrace(state, profile), today: today || null,
           pools: glance && Array.isArray(glance.pools) ? glance.pools : null, glancedAt: glance && glance.time };
}

const short = (slot) => (slot ? String(slot).slice(String(slot).indexOf("/") + 1) : "");
const ago = (s) => (s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400
  ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " d ago");

/** The card's three lines as [text, tone]: tone is a theme colour name. Exported for the tests. */
export function lines(d) {
  const out = [];
  const t = d.running || d.turn;
  if (d.running) {
    const model = short(t.via || t.slot);
    out.push(["● " + (WORDS[t.phase] || t.phase) + (model && !["classifying", "decided", "waiting", "started"]
      .includes(t.phase) ? " " + model : ""), "warn"]);
  } else if (t && t.slot) {
    out.push(["last: " + short(t.via || t.slot) + " · " + (t.local ? "local" : "cloud") + " · " + ago(d.now - t.updated),
              t.local ? "ok" : "label"]);
  } else if (t) {
    out.push(["last: no model answered · " + ago(d.now - t.updated), "error"]);
  } else if (d.trace) {
    const r = d.trace;
    out.push(r.slot ? ["last: " + short(r.served_by && r.served_by.includes("/") ? r.served_by : r.slot) + " · "
      + (r.local ? "local" : "cloud") + " · " + ago(d.now - r.time), r.local ? "ok" : "label"]
      : ["last: no model answered · " + ago(d.now - r.time), "error"]);
  } else {
    out.push(["no route yet", "muted"]);
  }
  const td = d.today;
  out.push(td && (td.local || td.cloud) ? ["today: " + td.local + " local · " + td.cloud + " cloud"
    + (td.failed ? " · " + td.failed + " failed" : ""), "text"] : ["today: no requests yet", "muted"]);
  const p = d.pools && d.pools[0];
  if (p) {
    const old = d.glancedAt && d.now - d.glancedAt > 900 ? " (" + ago(d.now - d.glancedAt) + ")" : "";
    out.push(["lowest pool: " + (p.name || p.platform) + " " + Math.round(p.remaining_pct) + "% " + (p.metric || "")
      + " left" + old, p.low_balance || p.runs_out_soon ? "warn" : "muted"]);
  } else {
    out.push(["lowest pool: not known yet", "muted"]);
  }
  return out;
}

export default function register(sdk) {
  const { React, h, Box, Text, Dialog, gauge } = sdk;

  function Card({ t }) {
    const [data, setData] = React.useState(() => read());
    React.useEffect(() => {
      // faster while a turn runs; the component owns its timer, so closing the card stops it
      const id = setTimeout(() => setData(read()), data.running ? 1000 : 3000);
      return () => clearTimeout(id);
    }, [data]);
    const td = data.today, total = td ? (td.local || 0) + (td.cloud || 0) : 0;
    return h(Box, { flexDirection: "column" },
      lines(data).map(([text, tone], i) => h(Text, { key: i, color: t.color[tone] || t.color.text, wrap: "truncate-end" },
        text)),
      // 26 cells and " 100% local" fit the dialog's 38 columns inside its border and padding
      total > 0 && gauge ? h(Text, { color: t.color.ok, wrap: "truncate-end" }, gauge(td.local / total, 26) + " "
        + Math.round(100 * td.local / total) + "% local") : null);
  }

  sdk.defineWidgetApp({
    id: "polytropos-glance",
    help: "Polytropos: the last route, today's local and cloud split and the lowest free quota pool",
    mode: "ambient",
    width: 44,
    init: () => ({}),
    reduce: (state) => state,  // an ambient app gets no keys: /polytropos-glance again closes it
    render: ({ t }) => h(Dialog, { title: "Polytropos", width: 44 }, h(Card, { t })),
  });
}
