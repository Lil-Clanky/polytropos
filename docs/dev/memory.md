# Memory API

The memory backend of the dashboard tab: the Memory view, the memory graph and the actions on facts, MEMORY.md entries
and notes. Every route lives under `/api/plugins/polytropos/`, behind the Hermes dashboard's login, and serves the
profile of the request (`HERMES_HOME`).

The answers are personal data. GET routes send `Cache-Control: no-store`. Nothing here shares or exports fact text, and a
page built on it must not add a share or export of it either.

Code: `plugins/polytropos/recall.py` (view, actions, cache), `memgraph.py` (graph), `notes.py` (notes folder),
`vault.py` (qmd freshness). Routes: the "memory work package" block in `dashboard/plugin_api.py`.

## Things every client must know

- **Fact and entity ids are per store.** With Holographic's scope `user`, `chat` or `thread` there is one store per user
  or chat, and fact #12 exists in each. Key anything you keep (forgotten, selected, open) by store and id together.
- **A store is named by its path in the profile**, such as `memory_store.db` or `holographic-chats/telegram-200.db`,
  never by its place in `stores`.
- **One export per store is cached.** The first request after the store, its WAL file, the night's files
  (`cache/dream.json`, `cache/dream-proposals.json`, `pending/memory`) or the settings change makes a new one; so does
  the first request in a new hour. Searching, switching between list and graph and opening a fact's card cost nothing
  more. Actions through this API drop the cache themselves.
- **Hidden facts are only counted.** Holographic's exporter leaves out facts that look like a secret, an instruction or
  markup. They appear as `hidden` (a number) and `hidden_why` (`{"credential": 2, "instruction": 1}`), never as text.
- **The export holds the newest 10,000 facts** (`EXPORT_FACTS`). `total` counts the whole store, `searched` what the
  export holds.
- **Errors** are JSON: `{"detail": "a sentence a person can act on"}`. 400 for a request the route refuses, 404 for an
  unknown store, fact, entry or note, 409 when Holographic or Hermes cannot do it now (busy, too old, refused, a damaged
  store, a file another program holds), 422 for a query parameter of the wrong type or range, and 500 with the kind of
  error only (`"The memory action failed (TypeError)."`) for anything else. No answer quotes an error's own text.

## GET /memory

The Memory view: built-in memory, one store's facts, what Holographic asks, contradictions, the week, search by
meaning and the notes folder.

| Parameter | | |
|---|---|---|
| `store` | string, at most 500 | a name from `stores`; the first store when empty or unknown |
| `q` | string, at most 200 | words that must all be in a fact's text or its entities' names |
| `status` | `all` (default), `current`, `ended` | which facts |

Fields of the answer:

- `provider`, `holographic` (its version), `embeddings` (switched on in config.yaml), `budget`: as before.
  `embedding_model`: the model search by meaning uses, as `meaning.model`.
- `meaning`: search by meaning as it really is.
  `{on, model, where, answers, has_model, last_error}`. `where` is the endpoint without user, password or query. When
  it is on and config.yaml sets no address or model, Holographic uses its defaults, and so does the answer:
  `https://api.openai.com/v1` and `text-embedding-3-small` (OpenAI's cloud API, with the key in `OPENAI_API_KEY`).
  `answers` and `has_model` are null when nothing was checked: only an address on this machine or the local network is
  asked (Ollama's `/api/tags`, every 30 s at most). `last_error` is `{when, why}` from the last failure Holographic
  logged in `logs/agent.log`, or null once it logged that the endpoint works again. A "cannot run" failure, such as
  numpy missing, is logged at every start of Holographic, so it is null once Holographic started without one.
- `builtin`: MEMORY.md and USER.md, see below.
- `vault`: the notes folder, or null without one.
  `{path, exists, notes, truncated, newest, index, indexed, age, stale, qmd}`. `stale` is true when a note changed
  after qmd last wrote its index. A note dated in the future (a zip from a time zone ahead, a device whose clock runs
  ahead) counts from when it arrived on this machine, so it cannot keep the index stale. `qmd` says whether qmd is
  installed, so the page can say so before a click.
- `notes_folders`: a list of `{id, path, name}` for the vaults Obsidian lists in its own `obsidian.json`
  (`vault.obsidian_vaults`), each an existing folder, possibly empty. `id` is what the action `memory.vault` takes.
- `stores`, `store`: every store, and the one shown.
- `problem`: a sentence when Holographic cannot list this store (see "When Holographic cannot answer"); `facts` is
  then empty and `total` comes from a quick count, or null.
- `total`, `searched`, `matched`: facts in the store, in the export, and matching `q` and `status`.
- `hidden`, `hidden_why`, `counts` (Holographic's SNAP.counts), `made` (when the export was made).
- `facts`: the newest 300 that match, newest first.
- `conflicts`: every contradiction Holographic found. `a` and `b` are short facts; the text is null for a fact the
  export hides. `relies.on` is the fact search puts first (null when it cannot tell), `relies.why` why.
- `questions`: the rest of Holographic's open questions (PENDING): `merge` (D-n, `keep` and `copy` as short facts),
  `memory_conflict` (M-n, `fact` as a short fact against the MEMORY.md entry in `entry`), `relevant` (R-n, a MEMORY.md
  entry in `text` not mentioned for a while) and `queue` (Q, writes waiting for approval, counts only). The entry a
  question quotes comes from dream's last report and is masked as `builtin` masks the file, with `memory_numbers` and
  `memory_negations`. Such a question also has `key`: the entry's key in `builtin` for `POST /memory/builtin`, or null
  when the entry is no longer in MEMORY.md as written (the question is then out of date). Example:
  `{"kind": "memory_conflict", "id": "M-1", "fact": {"id": 2, "text": "Ana leads Project Lisbon", "status": "current",
  "trust_level": "normal"}, "entry": "Ana no longer leads Project Lisbon", "memory_negations": ["no longer"],
  "asked": "2026-12-02", "status": "open", "key": null}`.
- `week`: Holographic's FEED with the fact's text added where it names one (`f`). Kinds `k`: `new`, `chg` (`how`),
  `end`, `conf` (`by`), `del` (`id`), `mrg` (`from`, `into`), `night`.
- `reindexing` (as before) and `reindex`: `{running, exit_code}` of the last "Index again" in this dashboard process. A
  non-zero `exit_code` means the index failed.

A fact in `facts`:

| Field | |
|---|---|
| `id` | per store |
| `text`, `cat` | |
| `origin` | `said`, `confirmed`, `inferred` or `unknown` |
| `trust`, `trust_level` | 0 to 1; `weak` below 0.45, `normal`, `strong` from 0.65 |
| `status` | `current` or `ended`: an ended fact is history, not a current claim |
| `from`, `to`, `first`, `rec` | valid from and to, first recorded, this version recorded (days) |
| `recalls` | how often recall brought it |
| `weak` | reasons for little trust: `low_trust`, `never_recalled`, `unconfirmed_inference`, `near_duplicate`, `no_source` |
| `dup_of` | the fact it nearly repeats, or null |
| `merged` | how many copies were merged into it |
| `questions` | ids of open questions about it (C1, D-2, M-1) |
| `ents` | its entities' names |

Example (shortened):

```json
{
  "provider": "holographic", "holographic": "0.33.4", "embeddings": true,
  "embedding_model": "nomic-embed-text:v1.5", "budget": 0,
  "meaning": {"on": true, "model": "nomic-embed-text:v1.5", "where": "http://127.0.0.1:11434/v1",
              "answers": true, "has_model": true, "last_error": null},
  "builtin": [{"name": "MEMORY.md", "path": "memories/MEMORY.md", "entries": ["Likes tea"],
               "items": [{"key": "3f1c0a9e5b7d2c41", "text": "Likes tea", "lines": [1, 1], "secret_lines": []}],
               "chars": 9, "limit": 2200, "checked": true}],
  "vault": {"path": "/home/me/notes", "exists": true, "notes": 412, "truncated": false, "newest": 1796170000.5,
            "index": "polytropos-1a2b3c4d5e", "indexed": 1796100000.0, "age": 70512.3, "stale": true, "qmd": true},
  "stores": ["memory_store.db"], "store": "memory_store.db",
  "total": 5, "matched": 5, "searched": 5, "hidden": 3, "hidden_why": {"credential": 2, "instruction": 1},
  "counts": {"current": 4, "ended": 1}, "made": "2026-12-02T10:00:00+01:00",
  "facts": [{"id": 2, "text": "Ana leads Project Lisbon", "cat": "general", "origin": "said", "trust": 0.5,
             "trust_level": "normal", "status": "current", "from": null, "to": null, "first": "2026-11-30",
             "rec": "2026-11-30", "recalls": 0, "dup_of": null, "weak": ["low_trust"], "merged": 0,
             "questions": ["C1", "D-1"], "ents": ["Project Lisbon", "Ana"]}],
  "conflicts": [{"id": "C1", "score": 0.91, "since": "2026-11-30", "differ": {"a": [], "b": ["not"], "negation": true},
                 "relies": {"on": 2, "why": "weight"},
                 "a": {"id": 2, "text": "Ana leads Project Lisbon", "status": "current", "trust_level": "normal"},
                 "b": {"id": 3, "text": "Ana does not lead Project Lisbon", "status": "current", "trust_level": "normal"},
                 "shared": ["Project Lisbon", "Ana"]}],
  "questions": [{"kind": "merge", "id": "D-1", "current": true, "status": "open",
                 "keep": {"id": 2, "text": "Ana leads Project Lisbon", "status": "current", "trust_level": "normal"},
                 "copy": {"id": 4, "text": "Ana leads project Lisbon", "status": "current", "trust_level": "normal"}},
                {"kind": "queue", "id": "Q", "records": 1, "writes": 2, "status": "open"}],
  "week": [{"d": "2026-12-01", "k": "new", "f": 4, "text": "Ana leads project Lisbon"},
           {"d": "2026-12-01", "k": "del", "id": 11}],
  "reindexing": false, "reindex": {"running": false, "exit_code": null}
}
```

### Built-in memory (`builtin`)

One object per file: `name`, `path` (in the profile), `entries` (the texts, as before), `items`, `chars`, `limit` and
`checked` (false outside Hermes, when no secret check could run). The files are read as Hermes reads them: a BOM that
Notepad wrote is not part of the first entry.

Each item: `key` (names the entry for `POST /memory/builtin`; valid in this dashboard process only), `text`, `lines`
(first and last line in the file) and `secret_lines`. When Hermes's redaction finds a likely secret, `text` is the
masked entry and `secret_lines` lists the lines that hold it (all the entry's lines when the secret spans lines). The
secret itself, and any hash of it, never leaves the server.

## GET /memory/graph

The memory as nodes and edges for the graph view: one store's entities and facts, and the notes folder beside them.

| Parameter | | |
|---|---|---|
| `store` | string | as for `/memory` |
| `limit` | 1 to 1000, default 300 | at most this many entities, facts, notes, ghosts and tags each |
| `notes` | true (default) or false | include the notes folder |

The answer: `store`, `stores`, `problem` (as for `/memory`; with a problem the notes are still there), `made`,
`hub_degree` (40), `hidden`, `hidden_why`, `counts`, `limits`, `nodes`, `edges` and `notes` (`{exists, truncated}`,
or null without notes).

`limits` says what was left out, so the page can write "300 of 1,250 shown":
`{"entities": {shown, total}, "facts": {shown, exported, total}, "notes": {shown, total, truncated},
"ghosts": {shown, total}, "tags": {shown, total}}`.

What is shown first: facts with an open question, then facts about the entities shown (current before ended, newest
first); entities of facts with a question, then those with the most facts; notes that bridge to a shown entity, then
the most linked.

### Nodes

Every node has `id` and `kind`. Ids: `e:<entity id>`, `f:<fact id>`, `n:<note path>`, `g:<name, case folded>`,
`t:<tag>`.

| kind | fields |
|---|---|
| `entity` | `entity` (id), `name`, `type` (`person`, `topic` or null), `standing` (`established` or `provisional`), `stale`, `aliases`, `facts` (its facts in the store), `degree` (its edges in Holographic's graph table, counted as its recall counts them: also those of facts the export hides or leaves out; for a store without that table, the entities it shares a current exported fact with), `hub` (degree above 40: Holographic's graph recall never goes through it) |
| `fact` | `fact` (id), `text` (at most 160 characters, cut at a word with "…"), `cut`, `cat`, `trust`, `trust_level`, `status`, `origin`, `first`, `rec`, `recalls`, `dup_of`, `weak`, `merged` (copies merged into it: show a badge), `questions` |
| `note` | `name` (file name without .md), `path` (in the notes folder, forward slashes), `tags`, `aliases`, `links`, `backlinks`, `large` (over 1 MB: listed, not read) |
| `ghost` | `name` (as written in a [[link]] no note answers), `backlinks` |
| `tag` | `name` (case folded, nested tags keep their `/`), `notes` (shown notes with it) |

### Edges

Every edge has `source`, `target` and `kind`; those three name one edge.

| kind | source, target | more |
|---|---|---|
| `about` | fact, entity | |
| `co` | entity, entity | `weight`: current facts both are in |
| `contradicts` | fact a, fact b | `id` (C1), `score`, `relies` (the node id of the fact search puts first, or null), `why` |
| `duplicate` | fact, the fact it nearly repeats | |
| `merge_question` | copy, kept fact | `id` (D-1), `current` |
| `link` | note, note or ghost | `weight`: how often it links there |
| `tag` | note, tag | |
| `bridge` | entity, note | `by`: `name` (entity name is the note's title) or `alias` |

Holographic's `graph_expansion` setting (below) makes recall follow `co` edges one hop, skipping hubs: the graph shows
what it would follow.

Example:

```json
{
  "store": "memory_store.db", "stores": ["memory_store.db"], "problem": null,
  "made": "2026-12-02T10:00:00+01:00", "hub_degree": 40, "hidden": 0, "hidden_why": {}, "counts": {"current": 2},
  "limits": {"entities": {"shown": 2, "total": 2}, "facts": {"shown": 2, "exported": 2, "total": 2},
             "notes": {"shown": 2, "total": 2, "truncated": false}, "ghosts": {"shown": 1, "total": 1},
             "tags": {"shown": 1, "total": 1}},
  "nodes": [
    {"id": "e:1", "kind": "entity", "entity": 1, "name": "Project Lisbon", "type": "topic",
     "standing": "established", "stale": false, "aliases": [], "facts": 2, "degree": 1, "hub": false},
    {"id": "e:2", "kind": "entity", "entity": 2, "name": "Ana", "type": "person", "standing": "provisional",
     "stale": false, "aliases": [], "facts": 1, "degree": 1, "hub": false},
    {"id": "f:2", "kind": "fact", "fact": 2, "text": "Ana leads Project Lisbon", "cut": false, "cat": "general",
     "trust": 0.5, "trust_level": "normal", "status": "current", "origin": "said", "first": "2026-11-30",
     "rec": "2026-11-30", "recalls": 3, "dup_of": null, "weak": [], "merged": 0, "questions": []},
    {"id": "f:1", "kind": "fact", "fact": 1, "text": "Project Lisbon starts in May", "cut": false,
     "cat": "general", "trust": 0.7, "trust_level": "strong", "status": "current", "origin": "said",
     "first": "2026-11-29", "rec": "2026-11-29", "recalls": 8, "dup_of": null, "weak": [], "merged": 1,
     "questions": []},
    {"id": "n:projects/Project Lisbon.md", "kind": "note", "name": "Project Lisbon",
     "path": "projects/Project Lisbon.md", "tags": ["travel"], "aliases": ["Lisboa"], "links": 2, "backlinks": 0,
     "large": false},
    {"id": "n:Budget.md", "kind": "note", "name": "Budget", "path": "Budget.md", "tags": [], "aliases": [],
     "links": 0, "backlinks": 1, "large": false},
    {"id": "g:hotel", "kind": "ghost", "name": "Hotel", "backlinks": 1},
    {"id": "t:travel", "kind": "tag", "name": "travel", "notes": 1}],
  "edges": [
    {"source": "f:2", "target": "e:1", "kind": "about"}, {"source": "f:2", "target": "e:2", "kind": "about"},
    {"source": "f:1", "target": "e:1", "kind": "about"},
    {"source": "e:1", "target": "e:2", "kind": "co", "weight": 1},
    {"source": "n:projects/Project Lisbon.md", "target": "n:Budget.md", "kind": "link", "weight": 1},
    {"source": "n:projects/Project Lisbon.md", "target": "g:hotel", "kind": "link", "weight": 1},
    {"source": "n:projects/Project Lisbon.md", "target": "t:travel", "kind": "tag"},
    {"source": "e:1", "target": "n:projects/Project Lisbon.md", "kind": "bridge", "by": "name"}],
  "notes": {"exists": true, "truncated": false}
}
```

### How notes are read

From the Markdown files, not from qmd (qmd keeps no links): `[[Note]]`, `[[Note|alias]]`, `[[Note#heading]]`,
`[[Note^block]]`, `![[embed]]`, `[text](path.md)`, inline `#tag` and `#nested/tag` outside code, and the `tags` and
`aliases` of the front matter. A `[[name]]` resolves as Obsidian does: by file name, a note in the linking note's folder
first, then the shortest path; a name with a `/` by its path; a `[[./name]]` or `[[../folder/name]]` (Obsidian's
"relative path to file" links) from the linking note's folder, and not at all when it leads out of the notes folder.
A file is read again only when its size or time changed;
what was read is kept in `plugin-data/polytropos/notes-cache.json`. At most 20,000 notes; a note over 1 MB is listed,
not read. Dot folders (`.obsidian`, `.trash`) are skipped. A symlink is followed only to a note inside the folder, a
linked folder or junction never. No path outside the folder appears in any answer.

## GET /memory/fact?store=&id=

One fact's card: every field of the export's fact, with `versions` (each `{seq, status, text, from, to, rec, closed,
origin, via}`), where it was written (`via`, `chat`, `by`), `conf` (confirmations), `mergedFrom`, and:
`ents` as `[{id, name}]`, `questions`, `conflicts` (as in `/memory`) and `merges` (`{from, into, d, ...}` into it).
404 for a fact that is forgotten, hidden or older than the newest 10,000.

```json
{"id": 2, "text": "Ana leads Project Lisbon", "ents": [{"id": 1, "name": "Project Lisbon"}, {"id": 2, "name": "Ana"}],
 "cat": "general", "origin": "said", "trust": 0.5, "trust_level": "normal", "status": "current", "from": null,
 "to": null, "to_exact": null, "rec": "2026-11-30", "first": "2026-11-30", "via": "tool", "chat": null, "by": null,
 "conf": [], "recalls": 3, "helpful": 0, "last": "2026-12-01", "weak": [], "mergedFrom": [],
 "versions": [{"seq": 1, "status": "current", "text": "Ana leads Project Lisbon", "from": null, "to": null,
               "to_exact": true, "rec": "2026-11-30", "closed": null, "origin": "said", "via": "tool"}],
 "questions": ["C1"], "conflicts": [{"id": "C1", "score": 0.91, "...": "as in /memory"}], "merges": []}
```

## GET /memory/note?path=

One note's text for the note card: `{"path": "projects/Project Lisbon.md", "text": "..."}`. `path` as the graph names
it. 404 without a notes folder or for a missing note; 409 for a path that is no note's in the folder (absolute, with
`..`, in a dot folder, not `.md`) or a note over 1 MB.

## POST /memory/forget

Unchanged: `{"store": "memory_store.db", "id": 12}` gives `{"forgotten": true, "scrub": null}`. Holographic forgets the
fact for good, with its history. 404 for an unknown store or fact.

## POST /memory/correct

Holographic corrects a fact's text. The old text stays in the fact's history as corrected and is never recalled again;
the new text starts at the trust of the person's own words (origin `said`). Holographic's MemoryStore can correct, so
the fact keeps its id: nothing is forgotten and stored anew. A store without history is changed in place.

Body: `{"store": "memory_store.db", "id": 2, "text": "Ana leads Project Porto"}` (text 1 to 2,000 characters).
Answer: `{"status": "corrected"}`, or `{"status": "unchanged"}` for the same text.

409 when Holographic's screen refuses the text (`"Holographic would not store this text: reads like an instruction to
the assistant, not a fact"`), when another fact already says it (`"fact #3 already says this"`) or for an ended fact.
404 for an unknown store or fact.

## POST /memory/confirm

The person confirms that a current fact holds, as Holographic's own `fact_feedback` with `confirmed` records it
(`MemoryStore.record_confirmation`): the fact's `origin` becomes `confirmed` and its trust rises by 0.05, once a day
from the dashboard (Holographic keeps one confirmation per day for a caller without a session).

Body: `{"store": "memory_store.db", "id": 2}`. Answer: `{"confirmed": true, "confirmations": 1, "trust": 0.55,
"origin": "confirmed"}`; `confirmed` is false when it was confirmed today already, and then nothing changed. 404 for an
unknown store, or for a fact that ended or was forgotten (`"no such current fact: only a fact that holds now can be
confirmed"`).

## POST /memory/forget-hidden

Forget the facts the view hides because they look like a secret, an instruction or markup, after the person confirmed
how many. Body: `{"store": "memory_store.db", "count": 2, "why": "credential"}`; `why` is optional (all hidden facts
without it) and one of `credential`, `instruction`, `markup`. `count` must be the number the page showed: when it
differs, nothing is forgotten and the answer is 409. Answer: `{"forgotten": 2}`.

## POST /memory/builtin

Change one MEMORY.md or USER.md entry through Hermes's own memory tool (its file lock, its `§` separators, its checks).

Body: `{"file": "MEMORY.md", "key": "3f1c0a9e5b7d2c41", "action": "mask"}`. Actions: `remove`, `mask` (replace the
secret with Hermes's redaction) and `edit` with `"text"` (the new entry; no line with only `§`). Answer:
`{"file": "MEMORY.md", "done": "mask"}`.

404 when the entry is no longer in the file (reload); 409 when Hermes refused the change (the text is too long or not
allowed in memory) or its memory tool is not there. Hermes's own error text can quote entries, so it is never passed
on. Ask the person to confirm before calling it: these files go to every model with each turn.

## POST /memory/reindex

Unchanged: starts `qmd update` for the profile's notes index. 404 without a notes folder, 409 without qmd or while one
runs. `GET /memory` then reports `reindex.exit_code`.

Besides this button, `notes_search` keeps the index fresh by itself: when a note changed after the index was written,
it starts `qmd update` in the background (it looks at most once a minute and starts at most once in ten minutes) and
says so in its answer (`"note"`).

## Settings: graph_expansion

`GET /settings` lists `memory.values.graph_expansion` (true or false, as Holographic reads it). `PUT /settings/memory`
with `{"graph_expansion": true}` writes `plugins.hermes-memory-store.graph_expansion`; any value other than true or
false is a 400. Off by default. On, Holographic's recall also brings facts about entities that share a fact with the
ones a question names, one hop, never through a hub. Holographic reads its settings when Hermes loads the plugin, so
the change counts after Hermes (and a running gateway) starts again.

## When Holographic cannot answer

`problem` in `/memory` and `/memory/graph`, and the 409 `detail` of the actions, say what to do:

| Case | Message |
|---|---|
| no Holographic in the profile | Holographic is not installed in this profile, so its facts cannot be listed. |
| before 0.25.0 (no map, or a map without limits) | Holographic 0.24.0 is too old for this view: it needs 0.25.0 or newer. Update it with: hermes plugins update holographic |
| installed but does not import | Holographic 0.33.4 is installed but did not load (ImportError). Run hermes polytropos doctor. |
| an export format this Polytropos does not know | This Holographic exports its memory in a format this Polytropos does not know. Update Polytropos. |
| the store is locked | Holographic's database is busy. Try again in a moment. |
| the store file went away | This store is gone. Reload the page. |
| its settings do not read | Holographic's settings could not be read. Check plugins.hermes-memory-store in config.yaml, or run hermes polytropos doctor. |
