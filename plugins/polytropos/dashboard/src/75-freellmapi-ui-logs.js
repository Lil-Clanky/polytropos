// --- FreeLLMAPI's service card where people look when something broke (freellmapi-ui) [119]: on Hermes's Logs page
// (slot logs:top), and on the Overview while FreeLLMAPI is down or unhealthy. How it runs, its last log lines, and
// Start or Restart; on Windows, the desktop app instead of a log. The card itself is FlService (58).

const FlBroken = ["not_running", "unhealthy"];  // the states its log explains

/** The card on Hermes's Logs page. Nothing until /status answers, as Hermes's own cards. */
function FlLogsCard() {
  const st = usePoll("/status", 30000), fl = st.data && st.data.freellmapi;
  const actions = FlUseActions(!fl);
  if (!fl) return null;
  return h("div", { className: "poly poly-slot" },
    h(FlService, { health: FlHealthOf(fl), version: fl.version, actions: actions, standalone: true, fixShown: false }));
}

/** The same card on the Overview, under the tiles, while FreeLLMAPI is down or unhealthy, so its log says why. */
function FlOverviewService(props) {
  const att = useAttention();
  const fl = props.status && props.status.freellmapi, health = fl ? FlHealthOf(fl) : null;
  const broken = !!health && FlBroken.indexOf(health.state) >= 0;
  const actions = FlUseActions(!broken);
  if (!broken) return null;
  // the attention list above offers the state's fix; on a server without that list this card does
  return h(FlService, { health: health, version: fl.version, actions: actions, standalone: true, fixShown: att.supported });
}

POLY.slots.push({ slot: "logs:top", Component: FlLogsCard });
POLY.overviewCards.push({ id: "freellmapi-service", order: 25, Component: FlOverviewService });
