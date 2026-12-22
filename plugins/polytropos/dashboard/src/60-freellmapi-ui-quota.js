// --- FreeLLMAPI's quota outlook and this month's usage (freellmapi-ui). The outlook reuses FreeLLMAPI's wording, its
// low-balance threshold (server/src/services/quota-forecast.ts) and its rule for which balances to rate
// (client/src/components/keys/quota-balance.ts); MIT, notice in 58-freellmapi-ui-view.js. A balance FreeLLMAPI did
// not report stays "unknown", never 0.

const FlUnits = { requests: "requests", tokens: "tokens", credits: "credits", neurons: "neurons" };
const FlWindows = { fixed_calendar: "resets on a fixed schedule", rolling_window: "rolling window",
  token_bucket: "refills steadily", provider_reported: "reset time from the provider" };
const FlHour = 3600e3;  // quota-balance.ts's BALANCE_MIN_WINDOW_MS: a balance that refills sooner is not rated

/** FreeLLMAPI's low-balance threshold (quota-forecast.ts): under 10 % left, or 20 or fewer left of a limit of 200 or
    more. A pool of the forecast brings FreeLLMAPI's own verdict; token, credit and Neuron pools get the rule here. */
function FlLow(p, threshold) {
  if (typeof p.low_balance === "boolean") return p.low_balance;
  if (typeof p.remaining !== "number" || typeof p.limit !== "number" || p.limit <= 0) return false;
  const t = threshold || {}, share = typeof t.pct === "number" ? t.pct : 0.1;
  const few = typeof t.absolute === "number" ? t.absolute : 20, big = typeof t.absolute_min_limit === "number" ? t.absolute_min_limit : 200;
  return p.remaining / p.limit < share || (p.limit >= big && p.remaining <= few);
}

/** Whether a pool refills within the hour: a token bucket, or a window whose reset is that close (quota-balance.ts).
    A per-minute window would otherwise flash low on every burst. */
function FlRefillsSoon(p) {
  return p.window === "token_bucket" || (!!p.reset_at && Date.parse(p.reset_at) - Date.now() < FlHour);
}

/** A pool's state, worst first, in FreeLLMAPI's words. Only rank 0 to 2 needs attention. An empty pool without a
    reset time may have reset already (the server drops a reset that passed): its balance is old, not exhausted. */
function FlPoolState(p, threshold) {
  if (FlRefillsSoon(p)) return { rank: 3, tone: "plain", word: "Refills within the hour" };
  if (p.remaining <= 0) return p.reset_at ? { rank: 0, tone: "bad", word: "Already exhausted" } : { rank: 3, tone: "plain", word: "Needs fresh data", stale: true };
  if (FlLow(p, threshold)) return { rank: 1, tone: "warn", word: "Low balance" };
  if (p.runs_out_soon) return { rank: 2, tone: "warn", word: "Running low soon" };
  return { rank: 3, tone: "ok", word: "Within quota" };
}

/** "in 42 minutes", in the dashboard's language. */
function FlIn(iso) {
  const s = (Date.parse(iso) - Date.now()) / 1000;
  if (!isFinite(s)) return "unknown";
  const unit = s < 3600 ? "minute" : s < 86400 ? "hour" : "day";
  const n = Math.max(1, Math.round(s / (unit === "minute" ? 60 : unit === "hour" ? 3600 : 86400)));
  try { return new Intl.RelativeTimeFormat(FlLocale(), { numeric: "auto" }).format(n, unit); }
  catch (e) { return "in " + n + " " + unit + (n === 1 ? "" : "s"); }
}

function FlPoolName(p) {
  const part = String(p.pool || "").split("::")[1];
  return p.name + (part && part !== "default" && part !== p.metric ? " · " + part : "");
}

/** When the pool may run dry, in FreeLLMAPI's words. Only pools of the forecast have a rate. */
function FlRunsOut(p, st) {
  if (st.rank === 0) return "Already exhausted";
  if (p.estimated_exhaustion_at) return FlIn(p.estimated_exhaustion_at) + " (" + FlWhen(p.estimated_exhaustion_at) + ")";
  if (p.rate_per_min > 0 && p.reset_at) return "Not before reset";
  return "Not enough data";
}

function FlPool(props) {
  const p = props.pool, st = props.state, unit = FlUnits[p.metric] || "units", said = st.stale ? " last reported" : " left";
  const left = typeof p.limit === "number" ? FlNum(p.remaining) + " of " + FlNum(p.limit) + " " + unit + said
    : FlNum(p.remaining) + " " + unit + said + ", limit unknown";
  const share = typeof p.limit === "number" && p.limit > 0 ? Math.max(0, Math.min(100, (100 * p.remaining) / p.limit)) : null;
  return h("li", { className: "poly-fl-pool poly-fl-pool-" + st.tone },
    h("div", { className: "poly-fl-pool-head" },
      h("strong", null, FlPoolName(p)),
      h("span", { className: "poly-muted" }, unit + ", " + (FlWindows[p.window] || "window unknown")),
      h(Badge, { tone: st.tone }, st.word)),
    share != null ? h(Bar, { value: share, tone: st.tone, label: FlPoolName(p) + ": " + left }) : null,
    h(KeyValue, { items: [
      ["Remaining", left],
      p.source === "forecast" ? ["Recent rate", typeof p.rate_per_min === "number" ? FlNum(Math.round(p.rate_per_min * 10) / 10) + " req/min" : "Not enough data"] : ["", null],
      p.source === "forecast" ? ["May run out", FlRunsOut(p, st)] : ["", null],
      ["Reset", p.reset_at ? FlIn(p.reset_at) + " (" + FlWhen(p.reset_at) + ")" : "Not reported"],
    ] }),
    st.stale ? h("p", { className: "poly-muted poly-fl-note" }, "This balance is old or its window has expired. A fresh provider reading is needed.") : null);
}

/** Why the token, credit and Neuron pools are missing, when they are. */
const FlMorePools = {
  sign_in_needed: "Token, credit and Neuron pools need FreeLLMAPI's dashboard: sign in under Providers to see them too.",
  setup_needed: "Token, credit and Neuron pools need FreeLLMAPI's dashboard account. Create it to see them too.",
};

function FlQuota() {
  const q = usePoll("/freellmapi/quota", 30000), d = q.data;
  const card = function (body, extra) { return h(Card, { title: "Quota outlook", className: "poly-fl-quota", label: "FreeLLMAPI quota outlook", extra: extra }, body); };
  if (!d) {
    return card(q.error ? h(ErrorState, { error: q.error, title: "Could not read the quota", onRetry: q.reload })
      : h(Skeleton, { lines: 4, label: "Reading the quota" }));
  }
  if (!d.available) return card(h(EmptyState, null, d.reason || "FreeLLMAPI did not report its quota."));
  const pools = d.pools || [], known = [], unknown = [];
  pools.forEach(function (p) { (p.balance === "known" && typeof p.remaining === "number" ? known : unknown).push(p); });
  const rated = known.map(function (p) { return { pool: p, state: FlPoolState(p, d.threshold) }; }).sort(function (a, b) {
    return a.state.rank - b.state.rank || (a.pool.remaining_pct == null ? 101 : a.pool.remaining_pct) - (b.pool.remaining_pct == null ? 101 : b.pool.remaining_pct);
  });
  const needy = rated.filter(function (r) { return r.state.rank < 3; }).length;
  const requestPools = pools.filter(function (p) { return p.source === "forecast"; });
  const forecasts = requestPools.filter(function (p) { return typeof p.rate_per_min === "number"; }).length;
  const limited = (d.providers || []).filter(function (p) { return p.status === "rate_limited"; });
  const counts = d.counts || {}, states = ["healthy", "rate_limited", "invalid", "unknown"].filter(function (k) { return counts[k] > 0; });
  // the tightest request pool of each provider, as FreeLLMAPI's /v1/providers reports it
  const shares = (d.providers || []).filter(function (p) { return typeof p.requests_remaining_pct === "number"; })
    .sort(function (a, b) { return a.requests_remaining_pct - b.requests_remaining_pct; });
  const t = d.threshold || {};
  return card(h("div", { className: "poly-fl-quota-body" },
    pools.length ? h("p", { className: "poly-fl-outlook" + (needy ? " poly-fl-outlook-warn" : ""), role: "status" },
      needy ? "Quota pools needing attention: " + FlNum(needy)
        : forecasts ? "No forecast warnings. Pools with insufficient data may still be limited."
          : "Forecast unavailable. More recent traffic or reliable quota readings are needed.") : null,
    requestPools.length ? h("p", { className: "poly-muted poly-fl-note" }, "Forecasts available for " + FlNum(forecasts) + " of " + FlNum(requestPools.length) + " pools.") : null,
    states.length ? h("p", { className: "poly-muted poly-fl-note" }, "Providers: " + states.map(function (k) { return FlNum(counts[k]) + " " + FlKeyWord[k]; }).join(", ") + ".") : null,
    shares.length ? h("p", { className: "poly-muted poly-fl-note" }, "Requests left per provider: " + shares.map(function (p) {
      return p.name + " " + FlNum(Math.round(p.requests_remaining_pct)) + "%";
    }).join(", ") + ".") : null,
    rated.length ? h("ul", { className: "poly-fl-pools" }, rated.map(function (r) {
      return h(FlPool, { key: r.pool.source + ":" + r.pool.pool + ":" + r.pool.metric, pool: r.pool, state: r.state });
    })) : null,
    !pools.length ? h(EmptyState, null, "No quota readings yet. This fills in after providers return rate-limit headers, quota errors, or validation signals.") : null,
    unknown.length ? h(Section, { title: "Unavailable quota pools (" + FlNum(unknown.length) + ")", className: "poly-fl-unknown" },
      h("p", { className: "poly-muted poly-fl-note" }, "The provider has not reported a usable request balance and limit. Local usage is shown; remaining quota is unavailable."),
      h("ul", { className: "poly-fl-plain-list" }, unknown.map(function (p) {
        return h("li", { key: p.source + ":" + p.pool + ":" + p.metric }, h("strong", null, FlPoolName(p)), " ",
          h("span", { className: "poly-muted" }, (FlUnits[p.metric] || "units") + ": remaining unknown" +
            (typeof p.used === "number" ? ", " + FlNum(p.used) + " used" : "")));
      }))) : null,
    limited.length ? h(Section, { title: "Rate-limited now", className: "poly-fl-limited" },
      h("ul", { className: "poly-fl-plain-list" }, limited.map(function (p) {
        return h("li", { key: p.platform }, h(StatusDot, { state: "warn" }), " ", h("strong", null, p.name), " ",
          h("span", { className: "poly-muted" }, p.resume_at ? "resumes " + FlIn(p.resume_at) : "resume time not reported"),
          p.last_error ? h("span", { className: "poly-muted poly-fl-key-error" }, " · " + p.last_error) : null);
      }))) : null,
    d.more_pools && d.more_pools !== "ok" ? h("p", { className: "poly-muted poly-fl-note" },
      FlMorePools[d.more_pools] || "Token, credit and Neuron pools are not shown: FreeLLMAPI's dashboard did not answer.") : null,
    known.length ? h("p", { className: "poly-muted poly-fl-note" }, "Low balance: under " +
      FlNum(Math.round((typeof t.pct === "number" ? t.pct : 0.1) * 100)) + "% left, or " + FlNum(typeof t.absolute === "number" ? t.absolute : 20) +
      " or fewer left of a limit of " + FlNum(typeof t.absolute_min_limit === "number" ? t.absolute_min_limit : 200) + " or more." +
      " A balance that refills within the hour is not rated.") : null),
    d.generated_at ? h("span", { className: "poly-muted" }, "As of " + FlWhen(d.generated_at)) : null);
}

/** "December 2026" from FreeLLMAPI's "2026-12". */
function FlMonth(month) {
  const m = /^(\d{4})-(\d{2})$/.exec(month || "");
  if (!m) return month || "This month";
  const date = new Date(Date.UTC(+m[1], +m[2] - 1, 1)), how = { month: "long", year: "numeric", timeZone: "UTC" };
  try { return date.toLocaleString(FlLocale(), how); } catch (e) { return date.toLocaleString("en-US", how); }
}

function FlUsage(props) {
  const u = props.usage, d = u.data;
  const card = function (body, extra) { return h(Card, { title: "This month", className: "poly-fl-usage", label: "FreeLLMAPI usage this month", extra: extra }, body); };
  if (!d) {
    return card(u.error ? h(ErrorState, { error: u.error, title: "Could not read the usage", onRetry: u.reload })
      : h(Skeleton, { lines: 3, label: "Reading the usage" }));
  }
  if (!d.available) return card(h(EmptyState, null, d.reason || "FreeLLMAPI did not report its usage."));
  const rows = (d.by_provider || []).slice().sort(function (a, b) { return (b.requests || 0) - (a.requests || 0); });
  const capped = (d.by_key || []).filter(function (k) { return typeof k.request_cap === "number" || typeof k.token_cap === "number"; });
  const total = typeof d.requests === "number" ? d.requests : 0;
  return card(h("div", { className: "poly-fl-usage-body" },
    h("div", { className: "poly-fl-stats" },
      h(Stat, { value: FlNum(d.requests), label: "Requests" }),
      h(Stat, { value: FlNum(d.tokens), label: "Tokens" })),
    d.resets_at ? h("p", { className: "poly-muted poly-fl-note" }, "Counts start again " + FlWhen(d.resets_at) + ".") : null,
    rows.length && total > 0 ? h(Table, { columns: ["Provider", "Requests", "Tokens", "Share"], caption: "Requests and tokens per provider this month", className: "poly-fl-table" },
      rows.map(function (r) {
        const share = total ? Math.round((100 * (r.requests || 0)) / total) : 0;
        return h("tr", { key: r.platform },
          h("td", null, r.name),
          h("td", { className: "poly-fl-num" }, FlNum(r.requests)),
          h("td", { className: "poly-fl-num" }, FlNum(r.tokens)),
          h("td", { className: "poly-fl-share" }, h(Bar, { value: share }), h("span", { className: "poly-muted" }, FlNum(share) + "%")));
      })) : h(EmptyState, null, "No requests through FreeLLMAPI this month yet."),
    capped.length ? h(Section, { title: "Key caps" },
      h("ul", { className: "poly-fl-plain-list" }, capped.map(function (k) {
        const parts = [];
        if (typeof k.request_cap === "number") parts.push(FlNum(k.requests) + " of " + FlNum(k.request_cap) + " requests");
        if (typeof k.token_cap === "number") parts.push(FlNum(k.tokens) + " of " + FlNum(k.token_cap) + " tokens");
        return h("li", { key: k.key_id }, h("strong", null, k.name + (k.label ? " · " + k.label : "")), " ",
          h("span", { className: "poly-muted" }, parts.join(", ") + (k.enabled === false ? " (off)" : "")));
      }))) : null),
    h("span", { className: "poly-muted" }, FlMonth(d.month)));
}
