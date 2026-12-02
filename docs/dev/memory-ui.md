# The Memory view and the memory graph pane

The web dashboard's Memory view and the Desktop's memory graph pane, built on the memory API in
[memory.md](memory.md) and the graph component in [graph.md](graph.md). This page lists what they add to that API, the
files, what each part asks the server and when, and what is not built.

Code: `plugins/polytropos/dashboard/src/55-view-memory.js` to `61-memory-ui-answers.js` and `55-view-memory.css`,
`57-settings-memory.js` (one field), `plugins/polytropos/desktop/src/55-memory-pane.js`,
`plugins/polytropos/memory_answers.py` and `actions_memory_ui.py`. Routes: the `p2-memory-ui` block at the end of
`dashboard/plugin_api.py`. Every top-level JS name starts with `Mem`, every CSS class with `poly-mem-`.

## Routes

All three follow the rules of [memory.md](memory.md#things-every-client-must-know): a store by its name, JSON errors
with a `detail` a person can act on, 500 with the kind of error only. The two changes drop the cached export and the
status's fact count.

### GET /memory/merges

The copies Holographic merged into its facts (the export's `MERGES`), for the graph's "Merged copies" filter. From the
cached export, like the graph: `?store=` names the store, and an empty or unknown name means the first store, as
`GET /memory/graph` picks it. `Cache-Control: no-store`.

```json
{"store": "memory_store.db", "problem": null,
 "merges": [{"from": 6, "into": 2, "d": "2026-12-01", "text": "Ana leads the Lisbon project", "cut": false}]}
```

`from` is the copy's own fact number, `into` the fact it became part of, `d` the day (or null). `text` is cut as a fact
node's (`cut` says so) and null where the export hides it (a secret or an instruction). An item without two numbers is
left out. No store: `{"store": null, "merges": [], "problem": null}`. A store Holographic cannot read: no merges and its
`problem`, as in `GET /memory`. 422 for a `store` over 500 characters. An older server answers 404: the page then says
the dashboard still runs an older Polytropos.

### POST /memory/end

A fact no longer holds: Holographic ends it (`MemoryStore.end_fact`). Recall leaves it out, it stays in its history, and
the graph shows it only with the "Ended facts" filter. The view's answers to a contradiction ("A no longer holds") and
to a fact against a MEMORY.md entry ("The entry holds: end the fact") use it, each after a confirmation
(`MemEndDialog`, "End fact #3?") that says it cannot be undone on the page: see Not built.

Body: `{"store": "memory_store.db", "id": 3}`. Answer: `{"status": "ended", "to": "2026-12-02"}` (`to` is the day the
fact stopped holding, as Holographic recorded it).

400 unless `store` is a string and `id` a number. 404 for an unknown store, or a fact Holographic does not hold
(`"no such current fact: it is forgotten, merged or ended already"`); 409 when Holographic refuses, as for a fact that
ended already (`"fact #3 already ended (...)"`), or the store is busy.

### POST /memory/merge

The person answers one of the nightly review's merge questions (`questions[]` of `GET /memory` with `kind: "merge"`):
Holographic merges the second fact into the first (`MemoryStore.merge_facts(keep, [copy])`). The kept fact keeps its
text and its own keywords; the copy's history stays under its own number, and recall brings only the kept one.

Body: `{"store": "memory_store.db", "question": "D-1", "keep": 2, "copy": 4}`. Answer: `{"into": 2, "merged": [4]}`.

The route reads the store's export again first and merges only when Holographic still asks exactly this: the question
id with this `keep` and `copy`, and both facts as they were when it asked. 400 unless `question` matches `D-<number>`,
`keep` and `copy` are two different numbers and `store` is a string. 404 when Holographic no longer asks it
(`"Holographic no longer asks this. Reload the page."`) or for an unknown store; 409 when a side changed since
(`"One of the two facts changed since Holographic asked, so the question no longer applies."`) or the store is busy.

Shortcut: no `expect=` version check and no `tags=` union. The export carries no version ids, so the route checks
`current` instead; and the screen shows only the texts, so the kept fact keeps only its own keywords.

## Action: memory.reindex

"Index the notes again" in the Notes folder card, through `POST /actions/memory.reindex` ([actions.md](actions.md)).
Part `qmd`, slow, no arguments. It runs `qmd --index <the profile's index> update` and its log is qmd's own output, the
first line the command. Result: `{"index": "polytropos-abc"}`. It fails with `"qmd ended with exit code 3. The lines
above say why."`, or `"qmd could not start: ..."`.

Not available, with this reason in `GET /actions`: `"This profile has no notes folder"` (no `vault_index` in the
profile's settings) or `"qmd is not installed"`. The card then shows the reason, and with no qmd at all the
`install.qmd` action or the install command. Without the action (an older server), the card shows the qmd command to
copy. The older `POST /memory/reindex` route stays for older pages; this page no longer calls it.

## Action: memory.vault

"Use this notes folder" in the Notes folder card. Part `qmd`, slow, `alone`. Its one argument, `folder`, is the `id` of
an entry of `notes_folders` (12 hex characters); the job looks the folder up in `vault.obsidian_vaults()` again, so the
page never sends a path, and fails with `"That folder is not a vault Obsidian lists on this machine"` for any other id.
It runs `hermes polytropos vault <folder>` (`job.cli`), which indexes the folder with qmd and sets only `vault` and
`vault_index`. Result: `{"folder": "/Users/me/Obsidian/Life"}`. Not available without qmd (`"qmd is not installed"`).

## The web view

`POLY.views` entry `memory` (order 60). Cards, top to bottom:

- **Memory** (`MemStatusCard`): provider and version, facts and ended facts, the recall budget, what cloud models get
  (the router's `memory_mode` from `/status`), search by meaning as `meaning` reports it (off, failing with the logged
  reason, nothing answers, model missing with `ollama pull <model>` to copy, on locally, or on at an address off this
  machine with a warning), and the hidden facts with "Forget these" (`POST /memory/forget-hidden`, after a destructive
  confirmation). Without a provider, `install.memory` from `GET /actions` as a button (Set up memory, with its
  confirmation), else `hermes polytropos install --only memory` to copy. Dates (`MemDay`) and trust (`MemTrust`) follow
  Hermes's language (`locale()`), as every view does.
- **Needs your answer** (`61`): `conflicts` with which side recall puts first (`relies.on`, `relies.why`) and an end
  button per side, confirmed; `questions` by kind: `merge` (Merge them, confirmed, `POST /memory/merge`), `memory_conflict`
  (remove the entry, confirmed, `POST /memory/builtin`; or end the fact, confirmed), `relevant` (remove the entry, confirmed),
  `queue` (counts only, with `/memory pending` to copy for Hermes's own approval). A question whose entry `key` is null
  is out of date and offers nothing. Ten show, then "Show all".
- **This week**: `week`, grouped by day, newest first; a fact is a link to its card.
- **Always in the prompt**: each file's use of its character limit (a bar with the number in words), an over-limit
  problem, and per entry its lines, a warning by file and line where `secret_lines` is not empty (the text is the
  masked one the server sent), and Edit, Mask the secret (only when `checked`) and Remove. Each change asks first. A
  server without `items` gets the plain list.
- **Memory graph** (`59`): `PolyGraph` with `MemKinds` (a shape per node kind; contradictions, near repeats, merge
  questions and merged copies each have their own line), or the list (`MemList`, also the only view where the browser
  has no canvas). Filters: node kinds (merged copies and tags off at first), ended facts, only weak trust, only this
  week (the export's day and the six before), and the store when there is more than one. "Merged copies" adds each copy
  of a loaded fact from `GET /memory/merges` as a faded circle with the badge "merged" and a faint "Merged into" line to
  its fact; a fact filter (weak trust, this week) leaves them out and says so. "N of M shown" counts what the filters
  show against the server's totals (merged copies only while they show). A row names a fact's trust only when it is
  not the usual `normal`. Typing lights matches in what is loaded and filters the list; "Search all facts" sends
  `GET /memory?store=&q=` once, for the newest 50 matches. "Load up to 1,000 of each" asks for `limit=1000`: the graph
  shown stays, with "Loading up to 1,000 of each…", and the keyboard's focus moves to the count line.
- **Another store**: `GET /memory` and `GET /memory/graph` answers are used only for the store picked (`store` in the
  answer); right after a pick the polls still hold the last store's answers, and those wait. The cards above show one
  skeleton named after the store that loads, and the graph card keeps its tools (store, search), filters and mode, with
  a skeleton in place of the graph, so the select keeps the keyboard's focus. A store gone from the list is answered
  with the first, as the server does. `MemUseSteady(data, key)` in `58` keeps the same object while answers do not
  change, keeps the last one while the next for the same key loads, and starts empty for another key (a store, or a
  profile in the Desktop pane).
- **Details** beside the graph (`60`): a fact's card from `GET /memory/fact` (text, trust, origin, recalls, dates,
  where it was written, confirmations, merged copies, weak reasons, names, open questions, history), with Correct,
  Confirm it holds, Forget (destructive, says it stops future recall) and Show contradictions. A name lists its facts,
  the names it shares facts with (by count) and its notes. The facts are every loaded fact that names it, whatever the
  filters; with none it says "No fact names it." (`facts` is 0) or that the graph did not load them, with "Load up to
  1,000 of each" and "Search all facts for “name”" (the search box takes the name and the results the focus). A note
  lists its names, links, backlinks and, on request, its text from `GET /memory/note`; a missing note who links to it;
  a tag its notes; a merged copy its text, the fact it became part of and the day.
- **Notes folder**, also without a folder: count, last index, stale note, `memory.reindex`; a `Select` of
  `notes_folders` (the folder in use left out) with `memory.vault` for the one picked; and `hermes polytropos vault
  <folder>` to copy for any other folder. Without qmd, `install.qmd` or its command.

What it asks: `GET /memory?store=` and `GET /memory/graph?store=&limit=` every minute while the page shows, and after
each change; `GET /actions` with them; `GET /memory/merges?store=` every minute while "Merged copies" is on;
`GET /memory/fact` while a fact's card is open; `GET /memory/note` only after "Show the text"; a search only when it is
sent. A forgotten fact is hidden at once by store and id until the next answer leaves it out.

Settings: the Memory section adds "Recall along shared names", Holographic's `graph_expansion`
([memory.md](memory.md#settings-graph_expansion)), shown only when the server lists it.

## The Desktop pane

`desktop/src/55-memory-pane.js` registers one `panes` part: id `memory-graph` (the host calls it
`polytropos:memory-graph`), title "Memory graph", `data: {placement: "main", dock: {pane: "workspace", pos: "right"},
defaultCollapsed: true, width: "420px", hideOnly: true}`, so it waits folded at the right edge beside the chat.

`hideOnly`, because Hermes turns a plugin that owns a single pane off when that pane is closed. The tab has no close
button and no Close in its menu, and Close others, Close all and Close to the right pass it by. Hermes adds the command
palette row "Toggle Memory graph tab" and Show and Hide rows in the tab menu, which bring it back. Cmd+W over the
graph's zone still closes it in Hermes 0.23.x, which turns Polytropos off; turning it back on in Settings, Plugins
restores the pane where it was.

- It asks `GET /memory/graph?limit=300` through `ctx.rest` when it shows and every 10 s after, and nothing while it is
  folded, behind another tab (`host.paneVisibility`, when the Desktop has it) or in a hidden window. An answer for
  another profile or connection, or for a plugin that was turned off, is dropped.
- A fact with a bigger number than the newest the pane saw since its first answer in this profile counts as new: it
  carries the badge "new", the status line counts it, and a polite live region names it once.
- It uses the dashboard's `20-graph.js` and `58-memory-ui-model.js`: `scripts/build_desktop.py` adds both to `SHARED`
  on a line of its own (`SHARED += (...)`, below the tuple), so a package that extends the tuple merges without a
  conflict. A Desktop plugin has no stylesheet, so while a pane is mounted one `<style data-polytropos="memory-pane">`
  holds `MemGraphCss`, a copy of `dashboard/src/20-graph.css`, and the pane's own rules (with `--dt-*` colours and
  its own reduced-motion block). `tests/test_p2_memory_ui_desktop.py` fails when the copy differs: after a change to
  20-graph.css, paste it into `MemGraphCss` again.
- Its look is the pack's graph, a shape per kind with a legend and no time rings, so it does not pass for the Star map.
- It reads only. Correct, Confirm, Forget and the answers stay in the web dashboard; the pane's details say so.

## Not built

- Answers that dismiss a question (keep both, both hold, not a contradiction): Holographic 0.33.4 has no call that
  records them, so the page says "To keep it, leave it" where that holds and offers nothing else.
- Undoing an end: Holographic's `revert_fact` takes back a fact's newest change, whatever it is (on a current fact, its
  last correction), with no check in the same transaction that the newest change is still this end. The page asks
  before it ends a fact instead.
- Merging keywords (`tags=`) and the version check (`expect=`) of `merge_facts`: see the shortcut above.
- A lock shared by the older `POST /memory/reindex` route and `memory.reindex`: only a page from before this version
  calls the old route.
- Pulling the embedding model from the page: `ollama.pull` belongs to another package, and `GET /actions` does not
  list the arguments it takes, so the card shows `ollama pull <model>` to copy instead of guessing them.
- Actions in the Desktop pane.

## Tests

- `tests/test_p2_memory_ui_answers.py`: ending and merging through stand-ins for Holographic's calls, the export read
  again after a change, a merge only for the question asked now, and the two routes' 400, 404, 409 and 500.
- `tests/test_p2_memory_ui_merges.py`: `GET /memory/merges` from the export of the store named or the first, what a
  copy keeps, no store, a store Holographic cannot read, and the route's header and 422.
- `tests/test_p2_memory_ui_action.py`: `memory.reindex`'s reasons, its log and its exit code.
- `tests/test_p2_memory_ui_desktop.py` with `tests/data/p2-memory-ui/pane.mjs`: the shared files, the CSS copy, the
  pane's registration, asking only while shown, the pane's own style element, which facts count as new, merged copies
  in the model and its totals, and `MemUseSteady`.
- `tests/smoke/memory-ui.js`: every card with a week of fixtures, each answer and change after its confirmation (ending
  a fact too), a search sent once, filters, rows without the usual trust, a note, a hub, Index again, Load more with
  the details kept, merged copies, another store (loading and loaded) with the filters and search kept, a name whose
  facts are not loaded, the empty, error and loading states and an older server, with and without Hermes's
  components, and the Settings switch.
