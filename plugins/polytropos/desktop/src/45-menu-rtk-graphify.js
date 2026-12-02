/* p2-rtk-graphify: an rtk line in the status bar item's menu: what rtk cut from the agent's command output in the
   last 7 days, or that it stopped rewriting Hermes's commands. It asks GET /rtk when the menu opens; without rtk, or
   without an answer, the line is not there. */

function RgMenuRow() {
  const [rtk, setRtk] = useState(null);
  useEffect(() => {
    const ctx = live;
    if (!ctx) return undefined;
    let alive = true;
    ctx.rest("/rtk?days=7").then((d) => { if (alive) setRtk(d); }, () => { if (alive) setRtk(false); });
    return () => { alive = false; };
  }, []);
  if (!rtk || !rtk.installed) return null;
  const state = (rtk.live && rtk.live.state) || "";
  const saved = rtk.period && typeof rtk.period.saved === "number" ? rtk.period.saved : null;
  const text = state === "stopped" ? "rtk: not rewriting Hermes's commands"
    : state === "off" ? "rtk: off in this profile"
    : rtk.error || saved == null ? "rtk: no numbers"
    : "rtk: about " + RgMenuTokens(saved) + " tokens saved in 7 days" + (rtk.scope === "profile" ? "" : ", all agents");
  const tone = state === "stopped" ? "bad" : state === "off" ? "warn" : state === "ok" ? "good" : "muted";
  return h("div", { style: ROW }, h(SDK.StatusDot, { tone: tone }), h("span", null, text));
}

function RgMenuTokens(n) {
  return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
}

POLY.menuRows.push({ id: "rtk", order: 50, Component: RgMenuRow });
