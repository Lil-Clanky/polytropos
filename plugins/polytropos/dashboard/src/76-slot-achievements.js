// --- p2-achievements on Hermes's own pages: a Polytropos section on Hermes's Achievements page, in the pre-main slot,
// and on every page the moment of an unlock, in the overlay slot: a toast through Hermes's Toast and a short badge
// animation. Hermes keeps one component per plugin and slot, so when another package takes pre-main or overlay too,
// 99-main.js must put every entry of a slot in one component (docs/dev/achievements.md, On Hermes's pages).

const AchShown = { n: 0 };  // the newest unlock this page announced: each one once, also before the server knows

/** True on Hermes's Achievements page, under any base path. */
function AchOnHermesPage() { return /\/achievements\/?$/.test(location.pathname); }

/** True when the user asks for less motion: the moment is then the toast alone. */
function AchStill() { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); }

/** The toast's words for new unlocks: the newest, and how many more came with it. */
function AchNewsText(news) {
  const last = news[news.length - 1];
  const first = last.kind === "level" ? "Level " + AchNum(last.level) + " reached: " + last.rank : "Unlocked: " + last.name + ", " + last.tier;
  return news.length > 1 ? first + ", and " + AchHow(news.length - 1, "more unlock", "more unlocks") : first;
}

/** The overlay slot: the moment of an unlock, on every page. A toast through Hermes's Toast (the page's own toast
    without it), and the badge rising beside it for 2.4 s, which reduced motion leaves out. Then the page tells the
    server, so that neither this page nor the Desktop shows these unlocks again; while the server still lists them,
    each new answer tells it again. It asks for /achievements at the view's pace, sharing the request with the view. */
function AchMoment() {
  const d = usePoll("/achievements", AchPollMs).data;
  const t = useToast();
  const [moment, setMoment] = useState(null);  // the unlock the badge animation shows
  useEffect(function () {
    const news = (d && d.news) || [];
    if (!news.length) return;
    const fresh = news.filter(function (u) { return u.n > AchShown.n; });
    if (fresh.length) {
      AchShown.n = fresh[fresh.length - 1].n;
      t.showToast(AchNewsText(fresh), "success");
      if (!AchStill()) setMoment(fresh[fresh.length - 1]);
    }
    post("/achievements/seen", { n: news[news.length - 1].n }).catch(function () {});  // a failure: the next answer tries again
  }, [d]);
  useEffect(function () {
    if (!moment) return undefined;
    const timer = setTimeout(function () { setMoment(null); }, 2600);
    return function () { clearTimeout(timer); };
  }, [moment]);
  const toast = C.Toast ? h(C.Toast, { toast: t.toast }) : t.toast
    ? h("div", { className: "poly poly-toast poly-toast-" + t.toast.type, role: "status", "aria-live": "polite" }, t.toast.message) : null;
  const badge = moment && moment.kind === "badge";
  return h(React.Fragment, null, toast, moment
    ? h("div", { key: moment.n, className: "poly poly-ach-moment " + AchTierClass(badge ? moment.tier : "level"), "aria-hidden": "true" },
      h("span", { className: "poly-ach-moment-medal" }, h(AchGlyph, { name: badge ? moment.icon : "trophy" })),
      h("span", { className: "poly-ach-moment-words" },
        h("span", { className: "poly-ach-moment-kicker" }, badge ? moment.tier + " unlocked" : "Level up"),
        h("span", { className: "poly-ach-moment-name" }, badge ? moment.name : "Level " + AchNum(moment.level) + ", " + moment.rank)))
    : null);
}

/** Polytropos's section on Hermes's Achievements page. Hermes's list takes no badges from plugins, and Hermes sees
    only the model auto while the router answers, so its model badges stay locked: here they count what answered. */
function AchSection(props) {
  const q = props.q, d = q.data;
  if (d && !d.router && !d.unlocked) return null;  // no router in this profile and nothing unlocked: nothing to say
  const lore = d ? (d.achievements || []).filter(function (a) { return a.category === "Model Lore"; }) : [];
  return h("section", { className: "poly poly-slot poly-ach-section", "aria-label": "Polytropos achievements" },
    h("div", { className: "poly-ach-section-head" },
      h("div", { className: "poly-ach-section-intro" },
        h("p", { className: "poly-ach-kicker" }, "Polytropos"),
        h("h2", { className: "poly-ach-section-title" }, "The models that really answered"),
        h("p", { className: "poly-muted poly-ach-section-lead" },
          "Hermes sees one model, auto, while the Polytropos router answers, so its model badges stay locked. These count the models and providers that answered.")),
      d ? h("div", { className: "poly-ach-section-side" },
        h("span", { className: "poly-ach-section-level" }, "Level " + AchNum(d.level && d.level.level) + ", " + (d.level && d.level.rank)),
        h("span", { className: "poly-muted" }, AchNum(d.unlocked) + " of " + AchNum(d.total) + " tiers"),
        h(ViewLink, { view: "achievements" }, "All Polytropos badges ", h(Icon, { name: "arrow" }))) : null),
    q.missing ? h(EmptyState, null, "Restart hermes dashboard to finish the update of Polytropos; its badges show here after that.")
      : !d && q.error ? h(ErrorState, { error: q.error, title: "Could not count Polytropos's achievements", onRetry: q.reload })
      : !d ? h(Skeleton, { lines: 2, label: "Counting Polytropos's achievements" })
      : h("ul", { className: "poly-ach-grid" }, lore.map(function (a) { return h(AchBadge, { key: a.id, a: a, heading: "h3" }); })));
}

/** The pre-main slot: the section, on Hermes's Achievements page only. It follows the address, and asks for
    /achievements only there. */
function AchPageSection() {
  const [, setPath] = useState(location.pathname);
  useEffect(function () {
    const nav = window.navigation;  // Hermes's router sends no popstate for its own pushes; the Navigation API sees them
    function follow() { setPath(location.pathname); }
    window.addEventListener("popstate", follow);
    if (nav && nav.addEventListener) nav.addEventListener("currententrychange", follow);
    return function () {
      window.removeEventListener("popstate", follow);
      if (nav && nav.removeEventListener) nav.removeEventListener("currententrychange", follow);
    };
  }, []);
  const here = AchOnHermesPage();
  const q = usePoll(here ? "/achievements" : null, AchPollMs);
  return here ? h(AchSection, { q: q }) : null;
}

POLY.slots.push({ slot: "pre-main", Component: AchPageSection }, { slot: "overlay", Component: AchMoment });
