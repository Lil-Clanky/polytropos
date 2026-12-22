// --- safety nets. Hermes's dashboard has no error boundary of its own, so one render error in a plugin unmounts all
// of it. Polytropos catches its own, and says so plainly when the SDK is a version it does not know.

/** Catches a render error below it. The page (`page`) shows what broke and Reload; inside the page (`inline`) only
    the part that broke says so; a slot (`quiet`) shows nothing, so a broken card never takes Hermes's page down. */
class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) {
    return { error: error };
  }
  render() {
    if (!this.state.error) return this.props.children;
    if (this.props.quiet) return null;
    const box = h("div", { className: "poly-crash", role: "alert" },
      h("h2", { className: "poly-crash-title" }, this.props.inline ? "This part hit an error" : "Polytropos hit an error"),
      h("p", { className: "poly-mono poly-crash-text" }, message(this.state.error)),
      h(Button, { variant: "primary", onClick: function () { location.reload(); } }, "Reload"));
    return this.props.inline ? box : h("div", { className: "poly poly-page" }, box);
  }
}

/** `Component` inside an ErrorBoundary: the page's form, or a quiet one for a slot. */
function guarded(Component, quiet) {
  return function Guarded(props) { return h(ErrorBoundary, { quiet: quiet }, h(Component, props)); };
}

const SDK_MAJOR = "1";  // Hermes's plugin SDK this tab is written for: 1.1.0 in Hermes 0.23

/** The SDK version when its major is not the one this tab knows, else null. A Hermes before sdkVersion counts as 1. */
function sdkMismatch() {
  const version = String(SDK.sdkVersion || SDK_MAJOR + ".0.0");
  return version.split(".")[0] === SDK_MAJOR ? null : version;
}

/** The tab on an SDK it does not know: plain elements only, since the SDK's components may have changed. */
function SdkMismatch() {
  return h("div", { className: "poly poly-page" },
    h("div", { className: "poly-crash", role: "alert" },
      h("h2", { className: "poly-crash-title" }, "This Polytropos does not know this Hermes"),
      h("p", null, "Polytropos " + POLY_VERSION + " is written for version " + SDK_MAJOR + " of Hermes's plugin SDK, and this Hermes has " +
        sdkMismatch() + ". Install the newest Polytropos pack, then restart hermes dashboard. Until then the tab stays off, and " +
        "its cards on Hermes's own pages too.")));
}
