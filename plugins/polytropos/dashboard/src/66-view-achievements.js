// --- p2-achievements: the Achievements view. The level and its XP, the days with requests, the badges by category in
// Hermes's five tiers, and the recent unlocks, all from GET /achievements (docs/dev/achievements.md). A badge's share
// card is in 67-ach-share.js; the moment of an unlock and the section on Hermes's own Achievements page are in
// 76-slot-achievements.js. Every top-level name here starts with Ach.

const AchPollMs = 60000;  // the server counts again at most every 20 s; news can wait a minute

/** The badges' line icons, by the names GET /achievements sends: Lucide's shapes (ISC, see THIRD_PARTY_NOTICES), as
 *  Hermes's own badges draw them. */
const AchIcons = {
  terminal: "M4 17l6-6-6-6M12 19h8",
  prism: "M6 3h12l4 6-10 13L2 9ZM11 3 8 9l4 13 4-13-3-6M2 9h20",
  swap: "m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3",
  cpu: ICONS.cpu,
  sprout: "M7 20h10M10 20c5.5-2.5.8-6.4 3-10M9.5 9.4c1.1.8 1.8 2.2 2.3 3.7-2 .4-3.5.4-4.8-.3-1.2-.6-2.3-1.9-3-4.2 2.8-.5 4.4 0 5.5.8zM14.1 6a7 7 0 0 0-1.1 4c1.9-.1 3.3-.6 4.3-1.4 1-1 1.6-2.3 1.7-4.6-2.7.1-4 1-4.9 2z",
  flame: "M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z",
  calendar: "M8 2v4M16 2v4M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM3 10h18",
  cloud: ICONS.cloud,
  compass: "m16.24 7.76-1.804 5.411a2 2 0 0 1-1.265 1.265L7.76 16.24l1.804-5.411a2 2 0 0 1 1.265-1.265zM22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
  buoy: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM4.93 4.93l4.24 4.24M14.83 9.17l4.24-4.24M14.83 14.83l4.24 4.24M9.17 14.83l-4.24 4.24",
  ship: "M12 10.189V14M12 2v3M19 13V7a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v6M19.38 20A11.6 11.6 0 0 0 21 14l-8.188-3.639a2 2 0 0 0-1.624 0L3 14a11.6 11.6 0 0 0 2.81 7.76M2 21c.6.5 1.2 1 2.5 1 2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1s1.2 1 2.5 1c2.5 0 2.5-2 5-2 1.3 0 1.9.5 2.5 1",
  shield: ICONS.shield,
  feather: "M12.67 19a2 2 0 0 0 1.416-.588l6.154-6.172a6 6 0 0 0-8.49-8.49L5.586 9.914A2 2 0 0 0 5 11.328V18a1 1 0 0 0 1 1zM16 8 2 22M17.5 15H9",
  zap: "M13 2 3 14h9l-1 8 10-12h-9l1-8z",
  anchor: "M12 22V8M5 12H2a10 10 0 0 0 20 0h-3M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  map: "M14.106 5.553a2 2 0 0 0 1.788 0l3.659-1.83A1 1 0 0 1 21 4.619v12.764a1 1 0 0 1-.553.894l-4.553 2.277a2 2 0 0 1-1.788 0l-4.212-2.106a2 2 0 0 0-1.788 0l-3.659 1.83A1 1 0 0 1 3 19.381V6.618a1 1 0 0 1 .553-.894l4.553-2.277a2 2 0 0 1 1.788 0zM15 5.764v15M9 3.236v15",
  trophy: "M6 9H4.5a2.5 2.5 0 0 1 0-5H6M18 9h1.5a2.5 2.5 0 0 0 0-5H18M4 22h16M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22M18 2H6v7a6 6 0 0 0 12 0V2Z",
};

/** The dashboard's language, for numbers and dates: Hermes mirrors the one chosen onto <html lang>. */
function AchLocale() {
  const lang = document.documentElement && document.documentElement.lang;
  try { return lang && Intl.NumberFormat.supportedLocalesOf([lang]).length ? lang : undefined; } catch (e) { return undefined; }
}

/** A count in the dashboard's language, "unknown" when the server has none. */
function AchNum(n) { return typeof n === "number" ? n.toLocaleString(AchLocale()) : "unknown"; }

/** A count with its unit: "1 chat", "3 chats". */
function AchHow(n, one, many) { return AchNum(n) + " " + (n === 1 ? one : many); }

/** The day of an unlock in the dashboard's language. A count carried over from days the tally no longer holds has none. */
function AchDay(iso) {
  const t = Date.parse(iso || "");
  return isFinite(t) ? new Date(t).toLocaleDateString(AchLocale(), { day: "numeric", month: "short", year: "numeric" }) : "date not recorded";
}

/** The class that colours a badge, chip or moment: a tier's colour, the level colour, or grey for none. */
function AchTierClass(tier) { return "poly-ach-tier-" + (tier ? String(tier).toLowerCase() : "none"); }

/** A badge's line icon, hidden from screen readers: the name beside it says what it is. */
function AchGlyph(props) {
  return h("svg", { className: "poly-ach-glyph", viewBox: "0 0 24 24", "aria-hidden": "true" },
    h("path", { d: AchIcons[props.name] || AchIcons.trophy }));
}

/** An unlock in words: "Quota Saver, Silver" or "Level 4, Rigger". */
function AchUnlockName(u) { return u.kind === "level" ? "Level " + AchNum(u.level) + ", " + u.rank : u.name + ", " + u.tier; }

/** The highest tier any badge reached, or null. */
function AchBest(d) {
  const tiers = d.tiers || [];
  const best = Math.max.apply(null, [-1].concat((d.achievements || []).map(function (a) { return tiers.indexOf(a.tier); })));
  return best >= 0 ? tiers[best] : null;
}

/** A badge's five tiers: each one's count, and when it was unlocked or that it is still locked. */
function AchLadder(props) {
  const a = props.a;
  return h("ol", { className: "poly-ach-ladder" }, (a.tiers || []).map(function (t) {
    return h("li", { key: t.name, className: "poly-ach-rung " + AchTierClass(t.name) + (t.unlocked ? "" : " poly-ach-rung-locked") },
      h("span", { className: "poly-ach-swatch", "aria-hidden": "true" }),
      h("span", { className: "poly-ach-rung-tier" }, t.name),
      h("span", { className: "poly-ach-rung-count" }, AchHow(t.threshold, a.one, a.unit)),
      h("span", { className: "poly-ach-rung-when" }, t.unlocked ? (t.at ? "unlocked " + AchDay(t.at) : "unlocked") : "locked"));
  }));
}

/** One badge as a card in the style of Hermes's own: its icon in its tier's colour, the tier it reached (or, while
    locked, the one it aims at), what counts, and the way to the next tier. `heading` is its name's element; with
    `onShare(id, button)` an unlocked badge offers its share card. */
function AchBadge(props) {
  const a = props.a, got = a.tier, top = !!got && !a.next_tier;
  const value = typeof a.value === "number" ? a.value : null;
  const shown = value == null ? "unknown" : top ? AchNum(value) : AchNum(value) + " / " + AchNum(a.next_threshold);
  const said = value == null ? a.name + ": no count" : top ? a.name + ": every tier, " + AchHow(value, a.one, a.unit)
    : a.name + ": " + AchNum(value) + " of " + AchHow(a.next_threshold, a.one, a.unit) + " for " + a.next_tier;
  // the routing log's badges share one reason when they count nothing (the view says it once); others have their own
  const own = !a.available && a.note && a.source !== "tally" && a.source !== "trace";
  return h("li", { className: "poly-ach-badge " + AchTierClass(got || a.next_tier) + (got ? "" : " poly-ach-locked") + (a.available ? "" : " poly-ach-off") },
    h("div", { className: "poly-ach-head" },
      h("span", { className: "poly-ach-icon" }, h(AchGlyph, { name: a.icon })),
      h("div", { className: "poly-ach-title" },
        h(props.heading || "h4", { className: "poly-ach-name" }, a.name),
        h("p", { className: "poly-ach-category" }, a.category)),
      h("p", { className: "poly-ach-marks" },
        h("span", { className: "poly-ach-mark" }, got ? "Unlocked" : "Locked"),
        h("span", { className: "poly-ach-mark" }, got || "Target " + a.next_tier))),
    h("p", { className: "poly-ach-desc" }, a.description),
    own ? h("p", { className: "poly-ach-note" }, a.note) : null,
    h("details", { className: "poly-ach-counts" },
      h("summary", null, "What counts"),
      h("p", null, "Counts " + a.counts + "."),
      h(AchLadder, { a: a }),
      a.note && !own ? h("p", { className: "poly-muted" }, a.note) : null),
    h("div", { className: "poly-ach-progress" },
      h(Bar, { value: a.pct, className: "poly-ach-track", label: said }),
      h("span", { className: "poly-ach-progress-text", "aria-hidden": "true" }, shown)),
    h("p", { className: "poly-ach-next" }, top ? "All five tiers unlocked."
      : "Next: " + a.next_tier + " at " + AchHow(a.next_threshold, a.one, a.unit) + "."),
    got && props.onShare ? h(Button, { variant: "ghost", className: "poly-ach-share-open", "aria-label": "Share " + a.name + ", " + got,
      onClick: function (e) { props.onShare(a.id, e.currentTarget); } }, "Share") : null);
}

/** Hermes's five tiers, lowest first, in their colours. */
function AchTierLegend(props) {
  return h("ol", { className: "poly-ach-legend", "aria-label": "Tiers, lowest first" }, (props.tiers || []).map(function (t) {
    return h("li", { key: t, className: "poly-ach-step " + AchTierClass(t) }, h("span", { className: "poly-ach-swatch", "aria-hidden": "true" }), t);
  }));
}

/** The level: its rank, the XP bar to the next level, the totals, the days with requests as ponytail's board counts
    them (the streak up to today, which a quiet today does not end yet), and how XP is earned. */
function AchLevel(props) {
  const d = props.data, lv = d.level || {}, act = d.activity || {};
  return h(Card, { title: "Level", className: "poly-ach-level-card" },
    h("div", { className: "poly-ach-level" },
      h("span", { className: "poly-ach-level-mark", "aria-hidden": "true" }, AchNum(lv.level)),
      h("div", { className: "poly-ach-level-main" },
        h("p", { className: "poly-ach-kicker" }, "Level " + AchNum(lv.level)),
        h("p", { className: "poly-ach-rank" }, lv.rank),
        h(Bar, { value: lv.pct, className: "poly-ach-xp", label: "XP toward level " + AchNum(lv.level + 1) + ": " + lv.pct + "%" }),
        h("p", { className: "poly-ach-xp-text" }, AchNum(lv.xp) + " XP. " + AchNum(lv.to_next) + " XP more for level " +
          AchNum(lv.level + 1) + ", " + lv.next_rank + "."))),
    h("div", { className: "poly-stats poly-ach-stats" },
      h(Stat, { value: AchNum(d.unlocked) + " of " + AchNum(d.total), label: "badge tiers unlocked" }),
      h(Stat, { value: AchBest(d) || "none yet", label: "highest tier" }),
      h(Stat, { value: AchHow(act.streak, "day", "days"), label: "streak, longest " + AchHow(act.longest, "day", "days") }),
      h(Stat, { value: AchNum(act.active), label: "active days of the last " + AchNum(act.days) })),
    h("p", { className: "poly-muted poly-ach-since" }, d.since ? "Counting since " + AchDay(d.since) + "." : "Counting since the first request: none yet."),
    h(AchTierLegend, { tiers: d.tiers }),
    h("details", { className: "poly-ach-rules" },
      h("summary", null, "How XP is earned"),
      h("ul", null, (lv.rules || []).map(function (r) { return h("li", { key: r.what }, "+" + AchNum(r.xp) + " XP for " + r.what + "."); })),
      h("p", { className: "poly-muted" }, "Each level needs more XP than the one before. The ranks run from Deckhand to Polytropos.")));
}

/** The latest unlocks, newest first, each with its day. */
function AchRecent(props) {
  const d = props.data, recent = d.recent || [];
  return h(Card, { title: "Recent unlocks" },
    recent.length ? h("ul", { className: "poly-ach-recent" }, recent.map(function (u) {
      return h("li", { key: u.n, className: "poly-ach-chip " + AchTierClass(u.kind === "level" ? "level" : u.tier) },
        h(AchGlyph, { name: u.kind === "level" ? "trophy" : u.icon }),
        h("span", { className: "poly-ach-chip-name" }, AchUnlockName(u)),
        h("span", { className: "poly-ach-chip-day" }, AchDay(u.at)));
    })) : h(EmptyState, null, d.recording ? "Nothing unlocked yet. The first request the router answers unlocks Long Voyage, Copper."
      : "Nothing unlocked yet."));
}

/** Why nothing new counts, when that is so: the router is missing in this profile, or its routing log is off. */
function AchNotice(props) {
  const d = props.data;
  if (d.recording) return null;
  return h("div", { className: "poly-notes", role: "status" }, d.router
    ? h("p", null, "The routing log is off in this profile (save_traces: false), so the router counts nothing new. The unlocks so far stay. ",
      h(ViewLink, { view: "settings" }, "Turn it on under Settings, Router"))
    : h("p", null, "The Polytropos router is not installed in this profile, so nothing new counts. The unlocks so far stay. ",
      h(ViewLink, { view: "overview" }, "See what needs attention")));
}

/** The badges of one category: how many of their tiers are unlocked, and each badge. */
function AchCategory(props) {
  const items = props.items;
  const got = items.reduce(function (n, a) { return n + (a.tiers || []).filter(function (t) { return t.unlocked; }).length; }, 0);
  return h(Card, { title: props.name, label: props.name + " badges",
    extra: h("span", { className: "poly-muted" }, AchNum(got) + " of " + AchNum(items.length * 5) + " tiers") },
    h("ul", { className: "poly-ach-grid" }, items.map(function (a) { return h(AchBadge, { key: a.id, a: a, onShare: props.onShare }); })));
}

function AchView() {
  const q = usePoll("/achievements", AchPollMs);
  const [share, setShare] = useState(null);  // the badge whose share card is open
  const opener = useRef(null);  // its Share button, which has the focus back when the card closes
  const d = q.data;
  if (q.missing) {
    return h(Card, { title: "Achievements" }, h(EmptyState, null,
      "This dashboard still runs a Polytropos without achievements. Restart hermes dashboard to finish the update."));
  }
  if (!d) {
    return q.error ? h(ErrorState, { error: q.error, title: "Could not count the achievements", onRetry: q.reload })
      : h(Card, { title: "Achievements" }, h(Skeleton, { lines: 4, label: "Counting the achievements" }));
  }
  const shared = (d.achievements || []).filter(function (a) { return a.id === share && a.tier; })[0];
  function open(id, button) { opener.current = button; setShare(id); }
  function close() {
    setShare(null);
    if (opener.current && opener.current.focus) opener.current.focus();
  }
  return h("div", { className: "poly-stack poly-ach" },
    h(ErrorState, { error: q.error, title: "Could not count the achievements again", onRetry: q.reload }),
    h(AchNotice, { data: d }),
    shared ? h(AchShare, { a: shared, level: d.level, onClose: close }) : null,
    h("div", { className: "poly-grid poly-grid-2" }, h(AchLevel, { data: d }), h(AchRecent, { data: d })),
    (d.categories || []).map(function (c) {
      return h(AchCategory, { key: c, name: c, onShare: open, items: (d.achievements || []).filter(function (a) { return a.category === c; }) });
    }));
}

POLY.views.push({ id: "achievements", label: "Achievements", order: 80, Component: AchView });
POLY.help.push(
  { view: "achievements", term: "Badge", text: "A goal counted from what was recorded for this profile: the router's daily counts and routing log, rtk's ledger and the graphify graphs of its projects. What the records cannot show is not counted." },
  { view: "achievements", term: "Tier", text: "A badge's five steps, as on Hermes's own Achievements page: Copper, Silver, Gold, Diamond and Olympian. Each needs a larger count than the one before." },
  { view: "achievements", term: "Locked", text: "No tier of the badge is unlocked yet. Its card shows the tier it aims at and the count that unlocks it." },
  { view: "achievements", term: "XP", text: "Points for the requests the router answered. How XP is earned, under the level, lists them." },
  { view: "achievements", term: "Level and rank", text: "XP adds up to levels, each with a rank of its own. A level needs more XP than the one before it." },
  { view: "achievements", term: "Unlock day", text: "The day a count reached the tier: the last request of that day for a daily count, the request itself for a count from the routing log, and the first look for rtk's ledger and the graphs. An unlock stays, also after the router prunes its old days and logs." },
  { view: "achievements", term: "Streak", text: "Days in a row, up to today, on which the router answered at least one request. A day without one ends it; today counts once it has a request. Active days counts such days among the last 84, as ponytail's board does." },
  { view: "achievements", term: "Share card", text: "An unlocked badge as an image of 1200 by 630 pixels, the size social sites show whole. It is drawn in this browser and goes nowhere until you save or copy it." });
