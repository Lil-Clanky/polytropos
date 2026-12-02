// --- Models: local models with their fit and tool check, and FreeLLMAPI's free cloud models

function Models() {
  const m = usePoll("/models", 30000);
  const local = (m.data && m.data.local) || [], cloud = (m.data && m.data.cloud) || {};
  return h("div", { className: "poly-stack" },
    h(Problem, { text: m.error }),
    h(Card, { title: "Local models", extra: h("span", { className: "poly-muted" }, "fits: the model plus its context, next to what is loaded and a 4 GB reserve") },
      local.length ? h("div", { className: "poly-table-wrap" }, h("table", { className: "poly-table" },
        h("thead", null, h("tr", null, ["Model", "Size", "Context memory", "Fits", "Loaded", "Tool check", "In routes"].map(function (c) { return h("th", { key: c, scope: "col" }, c); }))),
        h("tbody", null, local.map(function (x) {
          return h("tr", { key: x.upstream + "/" + x.name },
            h("td", null, h("strong", null, x.name), h("div", { className: "poly-muted" }, [x.params, x.quantization, x.family].filter(Boolean).join(" · ")), x.cloud ? h(Pill, { tone: "cloud" }, "runs in the cloud") : null),
            h("td", { className: "poly-mono" }, bytes(x.size)),
            h("td", { className: "poly-mono" }, x.kv != null ? bytes(x.kv) + " at " + tokens(x.window) : "unknown"),
            h("td", null, x.fits === true ? h(Pill, { tone: "ok" }, "fits") : x.fits === false ? h(Pill, { tone: "bad" }, "too big") : h("span", { className: "poly-muted" }, "unknown")),
            h("td", null, x.loaded ? h("span", null, h(Dot, { state: "ok" }), " loaded") : h("span", { className: "poly-muted" }, "no")),
            h("td", null, x.tools === "pass" ? h(Pill, { tone: "ok" }, "pass") : x.tools === "fail" ? h(Pill, { tone: "bad" }, "fail") : h("span", { className: "poly-muted" }, "not tested")),
            h("td", null, x.routes.length ? x.routes.map(function (r) { return h(Pill, { key: r, tone: "plain" }, r); }) : h("span", { className: "poly-muted" }, "none")));
        })))) : h(Empty, null, m.loading ? "Loading…" : "No local Ollama upstream in the router's settings, or Ollama is not running.")),
    h(Card, { title: "Free cloud models (FreeLLMAPI)" },
      cloud.available === false ? h(Empty, null, cloud.reason) :
      (cloud.models || []).length ? h("ul", { className: "poly-cloud" }, cloud.models.map(function (x) {
        const tone = x.status === "ready" || x.ready === true ? "ok" : x.status === "needsKey" || x.status === "no_key" ? "warn" : "bad";
        return h("li", { key: x.id }, h("span", { className: "poly-mono" }, x.id),
          h(Pill, { tone: tone }, x.status === "needsKey" ? "needs a key" : x.status || (x.ready ? "ready" : "unavailable")),
          x.tools ? h(Pill, { tone: x.tools === "pass" ? "ok" : "bad" }, "tools " + x.tools) : null);
      })) : h(Empty, null, m.loading ? "Loading…" : "FreeLLMAPI lists no models.")));
}

POLY.views.push({ id: "models", label: "Models", order: 30, Component: Models });
