// --- ?view=quota, the old Quota view's address, opens the FreeLLMAPI view that replaced it (freellmapi-ui). The
// address is replaced, not pushed, so Back does not come here again.

function FlQuotaRedirect() {
  useEffect(function () {
    const href = viewHref("freellmapi");
    if (typeof history.replaceState !== "function") { navigate(href); return; }
    history.replaceState(history.state, "", href);  // React Router's entry keeps its key and index
    window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
  }, []);
  return h(Skeleton, { lines: 2, label: "Opening FreeLLMAPI" });
}

POLY.views.push({ id: "quota", label: "Quota", order: 40, hidden: true, Component: FlQuotaRedirect });
