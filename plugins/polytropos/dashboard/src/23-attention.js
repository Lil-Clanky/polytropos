// --- what needs attention. GET /attention lists problems, each with its fix: an action the server runs, a command
// to copy, or none. The Overview lists them and the header dot shows the worst. An older server has no such route
// (404): the Overview then shows the router notes it had before, and the dot follows /status as before.

const LEVEL_RANK = { fail: 0, warn: 1, info: 2 };
const LEVEL_WORD = { fail: "Problem", warn: "Warning", info: "Note" };
const LEVEL_DOT = { fail: "bad", warn: "warn", info: "off" };

function rank(level) { return level in LEVEL_RANK ? LEVEL_RANK[level] : 3; }

/** The attention list, worst first, polled at most every 15 s and only while the page is visible:
    { items, supported, loaded, error, checkedAt, reload }. `supported` is false on a server without the route. */
function useAttention() {
  const a = usePoll("/attention", 15000);
  const items = ((a.data && a.data.items) || []).slice().sort(function (x, y) { return rank(x.level) - rank(y.level); });
  return { items: items, supported: !a.missing, loaded: !!a.data, error: a.data ? null : a.error,
    checkedAt: a.data && a.data.checked_at, reload: a.reload };
}

/** The worst level of a list sorted by useAttention: "fail", "warn", "info", or null when it is empty. */
function worstLevel(items) { return items.length ? items[0].level : null; }

/** An item's fix: a button for a server action, a command to copy, or nothing. */
function Fix(props) {
  const fix = props.fix;
  if (!fix) return null;
  if (fix.action) {
    return h(ActionButton, { action: props.actions[fix.action] || { id: fix.action, label: fix.label }, label: fix.label, onDone: props.onDone });
  }
  if (fix.command) return h(CopyCommand, { command: fix.command });
  return null;
}

function AttentionPanel(props) {
  const att = useAttention();
  const withActions = att.items.some(function (i) { return i.fix && i.fix.action; });
  const actions = usePoll(withActions ? "/actions" : null, 60000);
  if (!att.supported) return h(RouterNotes, { status: props.status });
  if (!att.loaded) {
    return att.error ? h(ErrorState, { error: att.error, title: "Could not check what needs attention", onRetry: att.reload })
      : h(Card, { title: "Needs attention" }, h(Skeleton, { lines: 2, label: "Checking what needs attention" }));
  }
  const checked = att.checkedAt ? "checked " + ago(att.checkedAt) : null;
  if (!att.items.length) {
    return h("div", { className: "poly-allclear", role: "status" }, h(StatusDot, { state: "ok" }),
      h("span", null, "Nothing needs your attention."), checked ? h("span", { className: "poly-muted" }, checked) : null);
  }
  const byId = {};
  ((actions.data && actions.data.actions) || []).forEach(function (x) { byId[x.id] = x; });
  function done() { att.reload(); actions.reload(); if (props.reload) props.reload(); }
  return h(Card, { title: "Needs attention", className: "poly-attention",
    extra: h("span", { className: "poly-muted" }, plural(att.items.length, "item") + (checked ? " · " + checked : "")) },
    h("ul", { className: "poly-attention-list" }, att.items.map(function (item) {
      return h("li", { key: item.id, className: "poly-attention-item poly-attention-" + item.level },
        h(StatusDot, { state: LEVEL_DOT[item.level] || "off" }),
        h("div", { className: "poly-attention-body" },
          h("div", { className: "poly-attention-title" },
            h("span", { className: "poly-attention-level" }, (LEVEL_WORD[item.level] || "Note") + ": "), item.title),
          item.detail ? h("p", { className: "poly-attention-detail" }, item.detail) : null,
          h(Fix, { fix: item.fix, actions: byId, onDone: done })));
    })));
}

/** What the Overview said before /attention: the router's own state, with the command that fixes it. */
function RouterNotes(props) {
  const r = (props.status || {}).router || {};
  const notes = [];
  if (r.installed === false) notes.push(["The router plugin is not installed in this profile.", null]);
  else if (r.default === false) notes.push(["The router is not this profile's default model. This command makes it so:", "hermes polytropos setup"]);
  if (r.traces === false) notes.push(["The routing log is off (save_traces: false), so the log and the counts stay empty. Turn it on under Settings, Router.", null]);
  if (r.memory_mode === "strip" && r.last_trace && !r.trace_memory_mode) {
    notes.push(["The last request came from an older router that does not filter memories. Update the router plugin.", null]);
  }
  return notes.length ? h("div", { className: "poly-notes", role: "status" }, notes.map(function (n, i) {
    return h("div", { key: i, className: "poly-note" }, h("p", null, n[0]), n[1] ? h(CopyCommand, { command: n[1] }) : null);
  })) : null;
}

POLY.overviewCards.push({ id: "attention", order: 10, Component: AttentionPanel });
POLY.help.push({ view: "overview", term: "Needs attention", text: "Problems Polytropos found in this profile, the worst first, with what fixes each. The dot at the bottom of Hermes's sidebar shows the worst of them." });
