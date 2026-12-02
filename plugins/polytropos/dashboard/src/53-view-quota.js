// --- Quota: FreeLLMAPI's free quota per pool, and its providers

function Quota() {
  const q = usePoll("/quota", 30000);
  const now = useNow(1000);
  const d = q.data || {};
  if (q.error) return h(Problem, { text: q.error });
  if (!q.data) return h(Card, { title: "Free quota" }, h(Empty, null, "Loading…"));
  if (!d.available) return h(Card, { title: "Free quota" }, h(Empty, null, d.reason));
  const keyLink = function (platform) { return d.add_key + (platform ? "?add=" + encodeURIComponent(platform) : ""); };
  const links = !!d.add_key;  // the server sends it for an http(s) address only
  return h("div", { className: "poly-stack" },
    h(Card, { title: "Free quota", extra: links ? h("a", { className: "poly-link", href: keyLink(""), target: "_blank", rel: "noreferrer" }, "Open FreeLLMAPI ", h(Icon, { name: "external" })) : null },
      (d.pools || []).length ? h("ul", { className: "poly-pools" }, d.pools.map(function (p, i) {
        const left = typeof p.remaining_pct === "number" ? p.remaining_pct : pct(p.remaining, p.limit);
        return h("li", { key: p.pool, className: p.low_balance ? "poly-pool-low" : "", style: { "--poly-i": i } },
          h("div", { className: "poly-pool-head" },
            h("strong", null, p.platform), h("span", { className: "poly-muted" }, p.pool.split("::")[1] || ""),
            p.low_balance ? h(Pill, { tone: "bad", className: "poly-pulse" }, "LOW") : null,
            h("span", { className: "poly-pool-left" }, num(p.remaining) + " of " + num(p.limit) + " left")),
          h(Bar, { value: left, className: left < 10 ? "poly-bar-bad" : left < 30 ? "poly-bar-warn" : "poly-bar-ok", title: left + "% left" }),
          h("div", { className: "poly-pool-foot poly-muted" },
            p.reset_at ? h("span", null, "resets in " + until(p.reset_at, now)) : null,
            p.rate_per_min != null ? h("span", null, p.rate_per_min + " requests/min lately") : null,
            p.estimated_exhaustion_at ? h("span", null, "runs out in " + until(p.estimated_exhaustion_at, now)) : null,
            p.low_balance && links ? h("a", { className: "poly-link", href: keyLink(p.platform), target: "_blank", rel: "noreferrer" }, h(Icon, { name: "key" }), " Add a key") : null));
      })) : h(Empty, null, "FreeLLMAPI reports no quota yet: providers send their limits after the first requests.")),
    (d.providers || []).length ? h(Card, { title: "Providers" },
      h("ul", { className: "poly-providers" }, d.providers.map(function (p) {
        const tone = p.status === "healthy" ? "ok" : p.status === "rate_limited" ? "warn" : p.status === "invalid" ? "bad" : "plain";
        return h("li", { key: p.platform },
          h(Dot, { state: tone === "ok" ? "ok" : tone === "warn" ? "warn" : tone === "bad" ? "bad" : "off" }),
          h("strong", null, p.name || p.platform),
          h(Pill, { tone: tone }, String(p.status).replace("_", " ")),
          h("span", { className: "poly-muted" }, p.keys + (p.keys === 1 ? " key" : " keys") + (p.resume_at ? " · back in " + until(p.resume_at, now) : "") + (p.last_error ? " · " + p.last_error : "")),
          links ? h("a", { className: "poly-link", href: keyLink(p.platform), target: "_blank", rel: "noreferrer" }, "Add a key") : null);
      }))) : null);
}

POLY.views.push({ id: "quota", label: "Quota", order: 40, Component: Quota });
