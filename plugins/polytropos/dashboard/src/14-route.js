// --- the tab's address. The view lives in the URL (?view=models on the tab's own path), so reload, Back and Forward
// work. Links into the tab go through React Router's history, so they never load the dashboard again.

const TAB = "/polytropos";

/** Hermes's base path when the dashboard is served under a prefix, read the way Hermes's own lib/api.ts reads it. */
function basePath() {
  const raw = window.__HERMES_BASE_PATH__ || "";
  if (!raw) return "";
  return (raw.charAt(0) === "/" ? raw : "/" + raw).replace(/\/+$/, "");
}

/** The view a query string asks for. */
function viewOf(search) { return new URLSearchParams(search || "").get("view") || "overview"; }

/** The tab's address for a view. It keeps the profile Hermes put in the URL and drops the rest. */
function viewHref(view) {
  const now = new URLSearchParams(location.search), next = new URLSearchParams();
  if (now.get("profile")) next.set("profile", now.get("profile"));
  if (view && view !== "overview") next.set("view", view);
  const query = next.toString();
  return basePath() + TAB + (query ? "?" + query : "");
}

/** Go to an address of the dashboard in-app: push an entry shaped like React Router's own ({ usr, key, idx }), then
    send the popstate event its BrowserRouter listens to. On the address already shown it only sends the event, so a
    page that missed a push of Hermes's router (a browser without the Navigation API) catches up. */
function navigate(href) {
  if (location.pathname + location.search !== href) {
    const state = history.state;
    const idx = state && typeof state.idx === "number" ? state.idx + 1 : 0;
    history.pushState({ usr: null, key: Math.random().toString(36).slice(2, 10), idx: idx }, "", href);
  }
  window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
}

/** A link to a view of the tab: a real link (copy it, open it in a new tab), followed in-app on a plain click. */
function ViewLink(props) {
  const href = viewHref(props.view);
  return h("a", { href: href, className: props.className || "poly-link", title: props.title, "aria-label": props.label,
    onClick: function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      navigate(href);
    } }, props.children);
}
