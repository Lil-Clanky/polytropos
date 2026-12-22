// --- the page: its header, the nav of the registered views, and the view the URL names

function Page() {
  const [, setSeen] = useState(location.search);  // the address seen last: a new one renders the page again
  const [focus, setFocus] = useState(null);  // a request opened from the Overview, for the routing log
  useEffect(function () {
    // Back, Forward and the tab's own links send popstate. Hermes's router sends no event for its own pushes (its
    // sidebar link to this tab) and does not render the tab again for them, but the Navigation API sees them.
    const nav = window.navigation;
    function follow() { setSeen(location.search); }
    window.addEventListener("popstate", follow);
    if (nav && nav.addEventListener) nav.addEventListener("currententrychange", follow);
    return function () {
      window.removeEventListener("popstate", follow);
      if (nav && nav.removeEventListener) nav.removeEventListener("currententrychange", follow);
    };
  }, []);
  const views = ordered(POLY.views);
  const asked = viewOf(location.search);  // read on every render: the address decides, whatever renders the page
  const current = views.filter(function (v) { return v.id === asked; })[0] || views.filter(function (v) { return v.id === "overview"; })[0] || views[0];
  useEffect(function () { if (current.id !== "log") setFocus(null); }, [current.id]);  // it opens in the log once, not on every visit
  useEffect(function () {  // the nav scrolls sideways on a narrow window: keep the open view's tab in sight
    const el = document.querySelector && document.querySelector('.poly-nav [data-view="' + current.id + '"]');
    if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [current.id]);
  const status = usePoll("/status", 15000);
  const drafts = useDrafts();
  const s = status.data, router = (s && s.router) || {};
  function openRow(row) { setFocus(row); navigate(viewHref("log")); }
  const shown = views.filter(function (v) { return !v.hidden; });
  function unsaved(v) { return v.id === "settings" && drafts.length > 0; }
  const props = { status: s, reload: status.reload, openRow: openRow, focus: focus };
  return h("div", { className: "poly poly-page" },
    h("div", { className: "poly-head" },
      h("p", { className: "poly-sub" },  // Hermes shows the tab's label as the page title
        s ? [router.version ? "router " + router.version : "no router", s.versions && s.versions.polytropos ? "pack " + s.versions.polytropos : null,
          router.memory_mode ? "memory: " + router.memory_mode : null, "updated " + ago(s.time)].filter(Boolean).join(" · ") : "Loading…"),
      h("nav", { className: "poly-nav-wrap", "aria-label": "Polytropos views" },
        h(TabsList, { className: "poly-nav" }, shown.map(function (v) {
          const on = v.id === current.id;
          return h(TabsTrigger, { key: v.id, value: v.id, active: on, className: "poly-nav-item", "data-view": v.id,
            "aria-current": on ? "page" : undefined, onClick: function () { navigate(viewHref(v.id)); } },
            v.label,
            unsaved(v) ? h("span", { className: "poly-nav-mark", "aria-hidden": "true" }, "•") : null,
            unsaved(v) ? h("span", { className: "poly-sr" }, " (unsaved changes)") : null);
        }))),
      h("div", { className: "poly-nav-pick" },  // a phone: every view in one list, where the strip would hide most
        h(Select, { id: "poly-nav-pick", label: "View", value: current.id,
          options: shown.map(function (v) { return [v.id, v.label + (unsaved(v) ? ", unsaved changes" : "")]; }),
          onChange: function (id) { navigate(viewHref(id)); } }))),
    h(RestartBanner, { status: s }),
    h(ErrorState, { error: status.error, title: "Could not read the status", onRetry: status.reload }),
    current.id !== "settings" && drafts.length ? h(DraftNote, { drafts: drafts }) : null,
    h("div", { className: "poly-view", key: current.id },
      h(ErrorBoundary, { inline: true }, h(current.Component, props))),
    h(HelpList, { view: current.id }),
    h(ToastHost));
}

/** After an update the browser runs the new page while the dashboard still serves the API it imported at its start:
    it says how to finish. /status names the version of the API it runs (api_version); an older one names none. */
function RestartBanner(props) {
  const s = props.status;
  if (!s || s.api_version === POLY_VERSION) return null;
  return h("div", { className: "poly-banner", role: "status" },
    h(StatusDot, { state: "warn" }),
    h("div", null,
      h("strong", null, "Restart hermes dashboard to finish the update"),
      h("p", null, "This page is Polytropos " + POLY_VERSION + ", and the dashboard still runs " +
        (s.api_version ? "Polytropos " + s.api_version : "an older Polytropos") + " until it starts again. Stop hermes dashboard and start it again.")));
}

/** Settings edits that are not saved yet stay as a draft while you look at other views: a reminder with the way back. */
function DraftNote(props) {
  return h("div", { className: "poly-notes", role: "status" },
    h("p", null, "Unsaved changes in " + props.drafts.join(", ") + " stay as a draft until you save or revert them. ",
      h(ViewLink, { view: "settings" }, "Back to Settings")));
}

/** The terms of a view, from the help registry, folded under it. */
function HelpList(props) {
  const items = POLY.help.filter(function (e) { return !e.view || e.view === props.view; });
  if (!items.length) return null;
  return h("details", { className: "poly-help" },
    h("summary", null, "What the words on this page mean"),
    h(KeyValue, { items: items.map(function (e) { return [e.term, e.text]; }) }));
}
