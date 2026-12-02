// --- Settings: the registered settings sections, top to bottom. Each gets { data, onSaved }: data is GET /settings,
// onSaved takes the view a save returns. A section that does not apply to this profile renders nothing.

function Settings() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(function () {
    setError(null);
    api("/settings").then(setData, function (e) { setError(problem(e)); });
  }, []);
  useEffect(function () { load(); }, [load]);
  if (!data) {
    return error ? h(ErrorState, { error: error, title: "Could not read the settings", onRetry: load })
      : h(Card, { title: "Settings" }, h(Skeleton, { lines: 4, label: "Loading the settings" }));
  }
  const r = data.router || {};
  return h("div", { className: "poly-stack" },
    !r.values ? h(Problem, { text: r.problem }) : r.problem ? h(Problem, { text: "The router's settings have an error, so it runs on its defaults: " + r.problem }) : null,
    // each card gets only the keys it edits: a save sends those that changed, so cards never undo each other
    ordered(POLY.settingsSections).map(function (s) {
      return h(ErrorBoundary, { key: s.id, inline: true }, h(s.Component, { data: data, onSaved: setData }));
    }));
}

POLY.views.push({ id: "settings", label: "Settings", order: 90, Component: Settings });
POLY.help.push({ view: "settings", term: "Draft", text: "Changes you have not saved yet. They stay while you look at other views, until you save or revert them; a reload drops them, so the browser asks first." });
