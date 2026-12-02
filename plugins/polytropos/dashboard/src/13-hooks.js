// --- hooks. Polling is shared: components that show the same path (the header dot and the page) ask once.

const polls = {};  // path -> { state, at, busy, subs }
const NO_POLL = { data: null, error: null, loading: false, missing: false };

function poller(path) {
  return polls[path] || (polls[path] = { state: { data: null, error: null, loading: true, missing: false }, at: 0, busy: null, subs: new Set() });
}

/** Fetch `path` and hand the answer to every component that shows it. A fetch on its way is shared; `force` waits for
    it and asks again, for a reload after a change. */
function refresh(path, force) {
  const p = poller(path);
  if (p.busy) return force ? p.busy.then(function () { return refresh(path); }) : p.busy;
  p.busy = api(path).then(
    function (data) { p.state = { data: data, error: null, loading: false, missing: false }; },
    function (error) { p.state = { data: p.state.data, error: problem(error), loading: false, missing: isMissing(error) }; })
    .then(function () {
      p.busy = null;
      p.at = Date.now();
      p.subs.forEach(function (set) { set(p.state); });
    });
  return p.busy;
}

/** The data at `path`: { data, error, loading, missing, reload }. Fetched every `ms` while the page is visible, and at
    once when it becomes visible again. A path the server does not have (404, `missing`) is not asked again. A null
    path fetches nothing. */
function usePoll(path, ms) {
  const [state, setState] = useState(function () { return path ? poller(path).state : NO_POLL; });
  useEffect(function () {
    if (!path) { setState(NO_POLL); return undefined; }
    const p = poller(path);
    let alive = true, timer = null;
    function due() { return !document.hidden && !p.state.missing && Date.now() - p.at >= ms - 1000; }
    function tick() {
      if (!alive) return;
      if (due()) refresh(path);
      timer = setTimeout(tick, ms);
    }
    function onVisible() { if (due()) refresh(path); }
    p.subs.add(setState);
    setState(p.state);
    tick();
    document.addEventListener("visibilitychange", onVisible);
    return function () {
      alive = false;
      clearTimeout(timer);
      p.subs.delete(setState);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [path, ms]);
  return Object.assign({}, state, { reload: function () { return path ? refresh(path, true) : Promise.resolve(); } });
}

/** The current time, ticking every second, for countdowns. */
function useNow(ms) {
  const [now, setNow] = useState(Date.now());
  useEffect(function () { const t = setInterval(function () { setNow(Date.now()); }, ms || 1000); return function () { clearInterval(t); }; }, []);
  return now;
}
