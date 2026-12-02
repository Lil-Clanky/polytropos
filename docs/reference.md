# Polytropos reference

This reference covers Polytropos 0.4.0 on Hermes Agent v0.23.2 and v0.23.3. Paths are shown with their defaults. `$HERMES_HOME` is `~/.hermes`, and `$XDG_DATA_HOME`, `$XDG_STATE_HOME` and `$XDG_CACHE_HOME` are `~/.local/share`, `~/.local/state` and `~/.cache`. For a named Hermes profile the Hermes paths are under `~/.hermes/profiles/<name>/`. On Windows `~` is `%USERPROFILE%`, `$HERMES_HOME` is `%LOCALAPPDATA%\hermes`, and Polytropos keeps its data, state and cache together in `%LOCALAPPDATA%\polytropos` unless the `XDG_*` variables are set. The install steps are in the [README](../README.md).

- [Commands](#commands)
- [How the router picks a model](#how-the-router-picks-a-model)
- [The classifier's extra call](#the-classifiers-extra-call)
- [Dashboard](#dashboard)
  - [Setup and the welcome dialog](#setup-and-the-welcome-dialog)
  - [Live routing in the dashboard](#live-routing-in-the-dashboard)
  - [Local and cloud models](#local-and-cloud-models)
  - [FreeLLMAPI in the dashboard](#freellmapi-in-the-dashboard)
  - [Token savers: rtk and graphify](#token-savers-rtk-and-graphify)
  - [The Polymetis view](#the-polymetis-view)
  - [The Ponytail view](#the-ponytail-view)
  - [The Memory view](#the-memory-view)
  - [Parts, updates and the doctor in the tab](#parts-updates-and-the-doctor-in-the-tab)
  - [Achievements](#achievements)
  - [Hermes Desktop](#hermes-desktop)
- [Settings](#settings)
- [Memory guard](#memory-guard)
- [Sleep hold](#sleep-hold)
- [FreeLLMAPI](#freellmapi)
- [Programs and integrations](#programs-and-integrations)
- [Canary data](#canary-data)
- [Files and paths](#files-and-paths)
- [Hermes v0.23.2 notes](#hermes-v0232-notes)
- [Not included](#not-included)
- [For maintainers](#for-maintainers)

## Commands

The polytropos plugin adds `hermes polytropos <command>` to Hermes. Every command works on the active Hermes profile, and `hermes --profile <name> polytropos <command>` works on another one. A question takes `y` or `yes` as yes. Any other answer counts as no, and so does a run without a terminal.

| Command | What it does |
|---|---|
| `doctor [--json]` | Checks the setup |
| `setup` | Connects Hermes to FreeLLMAPI and writes the router settings |
| `default` | Makes the router the default model, and changes nothing else |
| `install [--all-optional] [--only NAME ...] [--vault FOLDER]` | Installs FreeLLMAPI, ponytail and the pinned programs |
| `adopt --from PATH` | Runs an existing FreeLLMAPI checkout as the Polytropos service |
| `update [freellmapi \| programs \| all]` | Updates the programs and FreeLLMAPI, or one of them, to the versions the installed plugin pins, and checks ponytail |
| `rollback freellmapi [--discard-changes]` | Restores FreeLLMAPI from the backup of its last update |
| `canary run` | Runs the stack-canary tool checks on the cloud models |
| `status` | Shows FreeLLMAPI health, the guard verdict, Polymetis's state and the last router decision |
| `uninstall [--purge-data] [--remove-embedding-model]` | Removes what Polytropos installed and restores the settings it changed |
| `purge` | Deletes this profile's routing log, daily tally, achievements, ledgers, job logs and doctor results, after you type `yes` |
| `service start \| stop \| restart \| logs` | Starts, stops or restarts FreeLLMAPI, or prints its service's last log lines, see [the service command](#dashboard-account-and-first-boot) |
| `vault FOLDER` | Lets the agent search a folder of Markdown notes, such as an Obsidian vault: qmd indexes it as the memory part's install does, and only `vault` and `vault_index` change, not Holographic, its recall budget or the embedding model. It needs the router 0.4.0 or later and qmd. Restart the gateway afterwards |

Every command also takes `--yes`, which answers the questions that are safe to answer so, see [Without a terminal](#without-a-terminal).

In a chat, `/polytropos` shows the same as `status`.

`doctor`, `setup`, `install`, `adopt`, `update programs` and `update freellmapi` read `versions.lock` from the polytropos plugin folder, or from the repository when the plugin runs from a checkout. When the file is missing they stop with status 1.

### doctor

`hermes polytropos doctor` runs the checks below in this order and prints one line per finding. Each line starts with `ok`, `warn`, `fail` or `info`, and a fix, where there is one, follows on the next line. A check that crashes is reported as a failed check, and the other checks still run. The doctor exits with status 1 when any check fails. It does not read `hermes-pack.yaml`. It builds the list of expected plugins from `versions.lock` and Hermes's install record of the polytropos plugin.

| Check | What it reports |
|---|---|
| Hermes | A `fail` when `hermes --version` shows no version. A `warn` for any version other than the tested ones, which `versions.lock` lists under `[hermes]`: 0.23.2 and 0.23.3. |
| Plugins | Compares Hermes's install records in `~/.hermes/plugins/.install-metadata.json` with the expected plugins. ponytail and superpowers are expected at their commits in `versions.lock`. polytropos and polytropos-router are expected at the commit in Hermes's install record of the polytropos plugin. Without that record, as when the plugin runs from a checkout, both count as not installed. A missing plugin is a `fail`. Its fix says to install Polytropos again for the own plugins and `hermes plugins install <repo> --ref <commit>` for superpowers. ponytail is the exception, because Hermes does not accept its `plugin.json` yet, so `install` makes a clone of it and records that in `state.json`. Such a clone counts as installed at the commit its `.git` folder names, and at another commit than the pin it is a `warn` with the fix `hermes polytropos install --only ponytail`. A missing ponytail is an `info` with that fix, and a ponytail folder that neither Hermes nor Polytropos recorded, such as the clone that Polytropos 0.1.1 made, is an `info`. A plugin at another commit is a `warn`. |
| FreeLLMAPI | Whether something answers at the address of the router's `freellmapi` upstream, which setup writes, and without that upstream on 127.0.0.1:3001, or on Windows at the desktop app's port when the app is installed, and whether it is FreeLLMAPI. Nothing on the port, or another program on it, is a `fail`. When that address is on another machine and no FreeLLMAPI answers there, the `fail` is `FreeLLMAPI does not answer at <address>`, without a fix, since Polytropos runs no FreeLLMAPI there. Then the doctor asks `/v1/models` with the profile's `FREELLMAPI_API_KEY` and never prints the key. That request goes to the address itself, through no proxy, and a redirect counts as an answer that is not healthy, so the key never goes elsewhere. A profile without the key, and a key that FreeLLMAPI refuses with 401, are a `warn` with the fix `hermes config set FREELLMAPI_API_KEY <key>`. Any other result is a `warn`. It names the HTTP status when FreeLLMAPI returned one, and otherwise says that FreeLLMAPI did not answer. The `ok` line shows the mode Polytropos runs FreeLLMAPI in, and in managed mode also the tag of the installed release. |
| Node | `node --version` against FreeLLMAPI's range `>=20.18.0 <25.0.0`. A Node outside the range, or no Node, is a `fail` that says to install Node 22 or 24. In external mode it is an `info`, because Polytropos does not run FreeLLMAPI then, and on Windows it is an `info` as well. |
| Router | Each error in the `polytropos-router` settings is a `fail`. A cloud model whose window is below 64,000 tokens, and an upstream that does not answer on `<base_url>/models`, are a `warn`. A local upstream whose `/api/version` does not answer as Ollama gets an `info` line. The fit check covers Ollama only, so such an upstream gets the memory, swap and disk checks without it. |
| Old router section | An `info` when `config.yaml` has a top-level `router:` section, as written by Hermes's closed router pull request. Polytropos ignores that section. |
| Gateway code | A `warn` with the fix `hermes gateway restart` when chats still run an older router than the installed one, see below. |
| Programs | The pinned programs that are present at their version, as one `ok` line with the version the doctor read for each. A missing default program or one at another version is a `warn`, and a missing optional program is an `info`. rtk is checked where its Hermes plugin finds it: on the `PATH`, else at `~/.local/bin/rtk`, or `~/.local/bin/rtk.exe` on Windows. An rtk earlier on the `PATH` than that copy, at another version than its pin, is an `info`, because install leaves it as it is. stack-canary has no version flag. It counts as present at its pin when `canary run --help` works and the commit that `install` recorded in `state.json` is the pinned commit, and its line shows that commit. A stack-canary that runs without such a record is a `warn` that its commit is unknown. Ollama only has to be present, and its line shows the version found. |
| rtk | When rtk is installed, a `warn` when its Hermes plugin `rtk-rewrite` is missing from the profile, with the fix `hermes polytropos install --only rtk`, when it is not enabled, with the fix `hermes plugins enable rtk-rewrite`, or when `rtk` is not on the `PATH`, where the plugin looks for it, see below. |
| rtk rewriting | Once the rtk check is `ok`, whether rtk's Hermes plugin rewrote the agent's commands lately, as the Token savers view tells. A `warn` with the fix `hermes gateway restart` when it stopped rewriting them, an `info` while that cannot be told yet, an `ok` when it rewrote them, and nothing while the agent ran nothing that rtk rewrites. The dashboard's quick checks leave it out, because it starts rtk. |
| Canary | For each local model with `runtime: ollama` in the routes, the stack-canary verdict for the installed Ollama version. A failed tool check is a `warn` that names an Ollama version that passes, when the matrix has one. No verdict is an `info`. Each model that failed `canary run` is a `warn` as well. |
| Fit | Only on machines with 16 GB of RAM or less. A `warn` for each model on this machine whose name says it has more than 3B parameters, such as the `8b` in `llama3.1:8b`, or whose upstream has a window above 8192 tokens. Ollama's `-cloud` models run in Ollama's cloud, so they do not count. The warning adds that such a window serves short requests without tools, and that an agent turn with Hermes's default tools needs a window of about 20,000 tokens by the router's estimate. See [Window fit](#window-fit). |
| Key files | A `warn` per folder for files in `~/Downloads`, `~/Desktop` and `~` whose names match `*key*.json`, `*keys*.json`, `*.env.bak`, `.env.backup*` or `*.env.backup*`. It lists names and permissions and does not open the files. |
| Profiles | An `info` for each profile in `~/.hermes/profiles/`, saying whether Polytropos is installed there. |
| ponytail | An `info` when ponytail is installed. ponytail adds text to every turn, which costs tokens in gateway chats. Setting `PONYTAIL_DEFAULT_MODE=off` in the gateway's environment turns it off there. Polytropos does not change that setting. |
| Sleep | On macOS with a Hermes gateway LaunchAgent (`~/Library/LaunchAgents/ai.hermes.gateway*.plist`). A `warn` when `pmset -g` shows a sleep timer, with `sudo pmset -a sleep 0` as the fix for you to run. Windows and Linux: see [Sleep check on Windows and Linux](#sleep-check-on-windows-and-linux). |
| Memory | A `warn` for `MEMORY.md` or `USER.md` in the profile's `memories/` folder when Hermes's own redaction finds something that looks like a secret in it, naming the file only: these files go to every model. The Doctor view shows it under Polytropos, with the key warnings, not under Holographic. With `memory.provider: holographic`, whether the Holographic plugin is installed, whether Ollama has the embedding model when embeddings are on, and whether the notes folder still exists. Another provider is an `info`. |

Polymetis's checks come last, and only when Polymetis is installed. An `info` when it is off in the profile, with the command that turns it on. A `fail` when its experiment's end date is not in quotes, because every new session fails until it is. A `warn` when Polytropos cannot read its code, for each setting Polymetis refuses, when it cannot write its log folder, when its smaller local requests are on but the router is not the default model or changed no request yet, and when the gateway runs older Polymetis code than the installed one. An `info` when its experiment waits for the gateway to load the plugin again. Otherwise an `ok` with its version.

When no check fails, `model.provider` in `config.yaml` is not `polytropos-router` and the profile has `FREELLMAPI_API_KEY`, the doctor asks `Make the Polytropos router the default model (provider polytropos-router, model auto)? [y/N]`. A yes sets `model.provider` to `polytropos-router` and `model.default` to `auto`, removes `model.context_length` as [setup](#setup) does, records the changes for uninstall and prints `The Polytropos router is now the default model.` Without the key the doctor prints `To use the Polytropos router, store FreeLLMAPI's unified API key with: hermes config set FREELLMAPI_API_KEY <key>`. Without a terminal it prints `To make the Polytropos router the default model, run: hermes polytropos default`.

### setup

`hermes polytropos setup` runs these steps.

1. It checks that the profile has `FREELLMAPI_API_KEY`, FreeLLMAPI's unified API key. Without it, setup prints the address of FreeLLMAPI's dashboard, where the key is, and `hermes config set FREELLMAPI_API_KEY <key>`, the command that stores the key in the profile's `.env`, and exits with status 1.
2. In external mode it asks `FreeLLMAPI URL [<default>]: `. The default is the address setup wrote before. When FreeLLMAPI's desktop app is installed on this machine and that address is on this machine too, the default is the app's port instead, `http://127.0.0.1:31415` unless the app saved another port, so setup follows the app when it moves. Before setup has written an address, the default is the app's port when the app is installed, and `http://127.0.0.1:3001` without it.
3. It asks `Make the Polytropos router the default model (provider polytropos-router, model auto)? [y/N]`.
4. It writes the router settings with `hermes config set`, in this order, so that the settings parse after each step. After a yes it also sets `model.provider` to `polytropos-router` and `model.default` to `auto`, and removes `model.context_length` with `hermes config unset`. Hermes v0.23.2 uses a configured `model.context_length` over the window that the provider reports (`agent/agent_init.py:1554-1598` and `agent/model_metadata.py:2218-2220` in Hermes's source). Left in place, it would replace the window that the router reports, see [Context window reported to Hermes](#context-window-reported-to-hermes).

| Key | Value |
|---|---|
| `plugins.entries.polytropos-router.routes.complex` | `["freellmapi/auto:smart"]` |
| `plugins.entries.polytropos-router.routes.simple` | `["freellmapi/auto:fast"]` |
| `plugins.entries.polytropos-router.classifier` | `freellmapi/auto:fast` |
| `plugins.entries.polytropos-router.upstreams.freellmapi` | `{"base_url": "<FreeLLMAPI URL>/v1", "api_key_env": "FREELLMAPI_API_KEY"}` |

Setup writes the routes only when the router has none, and the classifier only when the router has no `classifier` key, also not one switched off with `null`, and no `upstreams` yet. So routes and a classifier that you chose in the tab's Settings stay, and setup says so. When the `freellmapi` upstream exists already, setup sets only its `base_url`, and its other keys stay. Setup can therefore run again, for example when FreeLLMAPI's desktop app moved to another port.

5. When Ollama answers on `127.0.0.1:11434` and the router has no Ollama upstream, it asks `Ollama <version> runs on this machine. Add it to the router, with its best downloaded model first on the simple route? [y/N]`. After a yes it writes `plugins.entries.polytropos-router.upstreams.ollama`, `{"base_url": "http://127.0.0.1:11434/v1", "local": true, "runtime": "ollama", "context_window": 32768}`, and then `routes.simple` with that model first, the model that **Use local Ollama models** in the tab's Models view would pick, with `hermes config set`, recorded for uninstall. Without a downloaded chat model it writes the upstream only and says which model to pull. `--yes` does not answer this question; after a no it names the tab's button.

Setup records every value it changes, with the old value, in `state.json`. A key that it removes is recorded the same way, so uninstall sets it back. When a key changes twice, the first old value stays. A key that already has the new value is skipped, and so is a key to remove that is not there. `hermes config set model.provider` removes `model.base_url` and `model.api_mode` when they belonged to the previous provider, so setup records their old values as well, and uninstall restores them. When a `hermes config set` or `hermes config unset` fails, setup stops with `Setting <key> failed` or `Removing <key> failed` and prints the command, so you can run it yourself and then run setup again. Setup never writes the `.env` file or the whole `model` section, and never records `model.api_key`. Setup exits with status 1 when the key is missing or a write fails, and prints `The router settings are written.` when it is done. When the router is not the default model then, it prints `To make the Polytropos router the default model, run: hermes polytropos default`.

### install

`hermes polytropos install [--all-optional] [--only NAME ...]`

| Option | Meaning |
|---|---|
| `--all-optional` | Also install every optional program, without questions |
| `--only NAME ...` | Install only the named parts, without questions. The names are `freellmapi`, `ponytail`, `rtk`, `graphify`, `ast-grep`, `stack-canary`, `opencode`, `qmd`, `context7`, `ollama` and `memory`. An unknown name stops the command with status 1. |
| `--vault FOLDER` | With the memory part: the folder of Markdown notes that the agent may search. Without it, install asks. |

Without `--only`, install handles FreeLLMAPI, ponytail, the programs and the memory part, in that order.

- **FreeLLMAPI.** When port 3001 answers and the answer is not FreeLLMAPI, install stops with status 1. When the Polytropos service already runs, it is kept, and when it answers its declarative config becomes `{}`, see [Dashboard account and first boot](#dashboard-account-and-first-boot). When another FreeLLMAPI answers, Polytropos records it in external mode and prints how to adopt it. When the release that Polytropos built before is there and its service is stopped, install starts it and waits up to 60 seconds for it to answer, and builds nothing. When that release is not the pinned tag, install says to run `hermes polytropos update freellmapi`, which backs up FreeLLMAPI's data before it moves to the pin. Otherwise install checks Node, builds the pinned tag, writes `ENCRYPTION_KEY`, starts the service and waits up to 60 seconds for it to answer. On Windows install builds and checks nothing. It records external mode and prints where to get FreeLLMAPI's desktop app. See [FreeLLMAPI](#freellmapi).
- **ponytail.** When `~/.hermes/plugins/ponytail` does not exist, install asks `ponytail is not installed. Install it from its pinned commit? [y/N]`, and with `--only ponytail` it does not ask. Hermes refuses ponytail's `plugin.json` in every git install, see [Hermes v0.23.2 notes](#hermes-v0232-notes), so after a yes install does what ponytail's own install guide describes. It clones `https://github.com/DietrichGebert/ponytail` into a hidden folder in the profile's `plugins/`, which Hermes does not load, checks out the commit from `versions.lock`, checks that the clone is at that commit, and only then moves it to `plugins/ponytail`. git runs with the short environment of [Programs and integrations](#programs-and-integrations). Install records the commit in `state.json`, because Hermes keeps no install record of a clone, runs `hermes plugins enable ponytail` and asks you to restart the gateway. A clone that fails, or that ends at another commit, never reaches `plugins/`, and install exits with status 1. When the folder exists and Polytropos recorded the clone, install moves a clone at another commit to the pin with `git fetch` and `git checkout`. git refuses when that would overwrite files you changed in the clone. Any other ponytail stays as it is. When Hermes's install record of ponytail, from a Hermes before v0.23.2, has another commit than `versions.lock`, Hermes cannot move it either, because it refuses ponytail's `plugin.json`. Install then says to remove it with `hermes plugins remove ponytail` and run `hermes polytropos install --only ponytail`, which installs the pinned commit as a clone, and runs neither itself.
- **Programs.** A default program is installed when it is missing or at another version. An optional program is installed after `Install <name>? [y/N]`. Ollama is installed only when no `ollama` is found. See [Programs and integrations](#programs-and-integrations).
- **Memory.** After `Set up memory (Holographic, local embeddings, a notes folder)? [y/N]`, or with `--only memory`. `--all-optional` never includes it, because it changes how the agent remembers. It stops when the profile's router is older than 0.4.0, which does not keep stored memories from cloud models, and when `memory.provider` names another provider, with the command that switches. Otherwise it runs `hermes plugins install holographic` when `plugins/holographic` is missing. Hermes then installs Holographic, a community plugin, from its plugin catalog at the commit the catalog pins, and Polytropos records the install. It sets `memory.provider` to `holographic` and `plugins.hermes-memory-store.prefetch_max_tokens` to 500. When the router has a local Ollama upstream, or else Ollama answers on `127.0.0.1:11434`, it pulls the embedding model that `versions.lock` names, `nomic-embed-text:v1.5`, through Ollama's `/api/pull` when Ollama lacks it, and sets `embeddings: true`, `embedding_url` to that Ollama's `/v1`, `embedding_model`, and `embedding_key_env` to `POLYTROPOS_NO_EMBEDDING_KEY`, a variable that stays unset, so that Holographic sends no key; with an empty `embedding_key_env` it would send `OPENAI_API_KEY`. Without a local Ollama, or when the pull fails, embeddings stay off and Holographic finds facts by their words, and install says to start Ollama or add it under Models in the tab, then run `install --only memory` again. Then it asks `A folder of Markdown notes the agent may search, such as an Obsidian vault (Enter for none): `. For a folder it needs qmd. It adds the folder to qmd's index `polytropos-<10 characters of a hash of the profile's home>` as the collection `obsidian` with the mask `**/*.md`, runs `qmd update`, records the collection, and sets `plugins.entries.polytropos.settings.vault` and `vault_index`. Each value is written with `hermes config set` and recorded for uninstall, and the embedding model is recorded as a shared part. It ends with `Restart the gateway with hermes gateway restart.`

Install records each part in `state.json`, with the profile that uses it and whether Polytropos installed it. A program that was already present counts as not installed by Polytropos, so uninstall leaves it. Install also records what the set-up commands of the programs change in this profile, such as Hermes skills, rtk's Hermes plugin, graphify's skill, the context7 MCP entry and OpenCode's config. Uninstall works from that record. It records only what changed during the install, so a skill you already had stays yours. An MCP entry that the profile already has stays as it is. Install does not run `hermes mcp add` for it and records nothing.

The programs serve the whole machine, and their integrations belong to each profile. When a program is installed already, for example from another profile, install runs only the set-up commands whose result this profile lacks, such as a Hermes skill, rtk's Hermes plugin or an MCP entry. It prints `<name> is set up for this profile.` and records them for this profile. graphify stamps its skill with its version in `.graphify_version`, so install and update also refresh a profile's copy that names another version, which is the case in the other profiles after one profile's update has moved graphify to a new pin. OpenCode's config lies outside every profile, so install does not run FreeLLMAPI's `setup-opencode` again for another profile.

When a part fails, install goes on with the next one and exits with status 1 at the end. Run it again after fixing the error. A full run ends with `Install finished. Next, run hermes polytropos setup.`, followed by a line that points to the Polytropos tab, see [Without a terminal](#without-a-terminal).

### adopt

`hermes polytropos adopt --from PATH` turns a FreeLLMAPI checkout that you ran yourself into the Polytropos service. On Windows, where Polytropos runs no service, adopt changes nothing and exits with status 1.

- Stop the old server first. adopt refuses while port 3001 answers.
- adopt refuses when `~/.local/share/polytropos/freellmapi/data/` already holds FreeLLMAPI data. Clear that folder by hand first.
- It checks the port, the data folder and Node before it copies anything, so an adopt that stops at one of these checks can be run again.
- It copies `server/data/freeapi.db` with its `-wal` and `-shm` files, `server/data/.encryption-key` and the checkout's `.env` into the data folder, and gives the key files mode 0600.
- Then it builds the pinned tag and starts the service the way `install` does, and records managed mode. When the build fails, or the service does not answer, the copied files stay in `data/`, and adopt refuses to run again while they are there. Remove them by hand before you run adopt again. The old checkout keeps its own data, because adopt copies it.

When port 3001 still answers, adopt prints how to stop the old FreeLLMAPI and keep it from starting again. On macOS it shows `launchctl list | grep -i freellm` to find the label of a launchd job, then `launchctl bootout gui/$(id -u)/<label>` and `launchctl disable gui/$(id -u)/<label>`. On Linux it shows `systemctl --user disable --now <unit>`. When a terminal or a dashboard runs the old server, stop it there. adopt never stops or disables anything itself. The old checkout stays as it is.

### update

`hermes polytropos update [freellmapi | programs | all]`, with `all` as the default. Update moves parts to the versions in the `versions.lock` of the installed polytropos plugin, the file that `install` and the doctor read. `all` moves the programs and FreeLLMAPI and checks ponytail, and `programs` and `freellmapi` move one part. Update fetches nothing from the Polytropos repository and never changes the Polytropos plugins. Hermes updates those, with `hermes plugins update` after a catalog install, or `hermes plugins pack install --force` on the pack file of a newer release after a pack install.

1. When Polytropos runs FreeLLMAPI and the pinned tag differs from the installed one, update prints both tags and `https://github.com/tashfeenahmed/freellmapi/compare/<installed tag>...<new tag>`. `update programs` skips this. When FreeLLMAPI is already on the pinned tag, `update freellmapi` prints `FreeLLMAPI is already on <tag>.` and stops.
2. It asks `Update ponytail, the programs and FreeLLMAPI to the versions Polytropos pins? [y/N]`. With `programs` it asks `Update the programs to the versions Polytropos pins? [y/N]`. With `freellmapi` it asks `Update FreeLLMAPI to <tag>? [y/N]`, or `Update FreeLLMAPI from <installed tag> to <new tag>? [y/N]` when Polytropos runs another tag. Any answer other than yes prints `Nothing changed.`
3. With `all`, when `~/.hermes/plugins/ponytail` is missing, it asks `ponytail is not installed. Install it from its pinned commit? [y/N]` and after a yes installs ponytail the way `install` does. When that folder is there, update does what `install` does: it moves the clone that Polytropos recorded to the pinned commit, and for a ponytail that Hermes installed at another commit it says how to move it.
4. With `all` or `programs`, it installs the pinned versions of the programs that Polytropos installed: the default ones, and the optional ones that `install` recorded for this profile. A program that was there before, or that `state.json` has no record of, stays as it is, and update says so. Update adds no Hermes skill, rtk Hermes plugin or MCP entry that this profile lacks, so one that you removed stays removed. `hermes polytropos install` adds them.
5. With `all` or `freellmapi`, it updates FreeLLMAPI when Polytropos runs it. In external mode it prints the pinned tag and leaves the update to you, and when FreeLLMAPI is not installed it says to run `hermes polytropos install` first. See [Updates and backups](#updates-and-backups).
6. With `all`, it installs the [TUI widget](#the-tui-widget) of the installed plugin, or refreshes the one it installed before, so a profile from 0.3.x gets it too. A widget you deleted after an install stays deleted.
7. With `all`, it ends with a note on how Hermes updates the Polytropos plugins, and to run `hermes polytropos update` again after that, so the TUI widget matches the new plugin.

Update exits with status 1 when it cannot read `versions.lock` or when a part fails.

### rollback

`hermes polytropos rollback freellmapi` asks `Restore FreeLLMAPI from the backup of its last update? The database and keys go back to that backup, so changes made since the update are lost. [y/N]`. It takes the newest backup. It refuses when that backup belongs to an update other than the one that made the current release, or when the old release is gone from `releases/`. Otherwise it stops the service, restores the data from the backup, points `current` back at the old release and starts it. It exits with status 1 when the rollback did not finish.

### canary run

`hermes polytropos canary run` tests the cloud models in the router's routes with stack-canary. For each cloud upstream whose base URL is on this machine, it runs one stack-canary command with all of that upstream's models.

```sh
canary run --openai-endpoint <base_url> --api-key-env <api_key_env> --model <model> [--model <model> ...] --attempts 1 --summary-json <file>
```

Polytropos passes the name of the upstream's key variable, and stack-canary reads the key from that variable itself. stack-canary runs with the short environment described under [Programs and integrations](#programs-and-integrations), plus that one variable, with the value that Hermes's secret scope gives for this profile. `--api-key-env` is left out when the upstream has no `api_key_env`. A model passes when checks A1 to A6 all pass, with one attempt per check to save free quota. Any other status, and a check without a status, counts as a failure, so a model whose check ends in an `error`, for example from a rate limit, is recorded as `fail`. In the published matrix an `error` counts as unknown, see [The published matrix](#the-published-matrix). The results are merged into `~/.local/share/polytropos/canary/openai-results.json`. Upstreams on other hosts are skipped with a message, because stack-canary only tests endpoints on this machine. Local upstreams are skipped as well, unless `--model` names their models: see [Tool checks](#tool-checks). For local Ollama models the router reads the published matrix.

The command prints one line per model. It exits with status 1 when a model fails or when no model was tested. When the router settings have an error, it tests the default routes. The router uses the results to move a failing model to the end of the chain for turns that offer tools.

### status and /polytropos

`hermes polytropos status`, and `/polytropos` in a chat, print three or four lines: FreeLLMAPI, the memory guard, Polymetis (on, off or not installed, with its mode), and the last router decision when there is one. `status` adds a line that points to the Polytropos tab.

- FreeLLMAPI at the address the doctor checks, see [doctor](#doctor), with the profile's `FREELLMAPI_API_KEY`.
- The memory guard verdict for local models.
- Polymetis: not installed, off, or on with its mode, its experiment, when it last decided and how many of its settings have a problem.
- The last router decision of this profile, when `save_traces` is on, which it is by default.

### uninstall

`hermes polytropos uninstall [--purge-data]` works on the active profile.

- It sets each config value that Polytropos changed in this profile back to its old value, newest change first. It uses `hermes config set`, or `hermes config unset` when the key did not exist before. Uninstall reads `config.yaml` again before each key. A key that already has its old value is left alone, and so is a key whose value changed after Polytropos last wrote it, by hand or by another program: uninstall then says so and keeps your value. A save in the tab's Settings counts as a write of Polytropos, so uninstall puts such a key back as well. The `model` keys go together, because Hermes uses `model.base_url` and `model.api_mode` for whichever provider is named: while `model.provider` is still `polytropos-router`, uninstall puts the whole model section back, and when you chose another provider since, it leaves the section as it is. `model.provider` comes back before the other `model` keys, because setting it removes `model.base_url` and `model.api_mode`. When the old value is a plain value and the key now holds a mapping, or the other way round, uninstall first removes the key, because Hermes refuses to set one over the other. Uninstall never writes a `model.api_key` back. When `state.json` came from Polytropos 0.1.1, uninstall removes the `${FREELLMAPI_API_KEY}` pointer that FreeLLMAPI's `setup-hermes` wrote to `model.api_key` while that key still holds it. When the section from before that setup had an `api_key`, uninstall says so, and you set it again yourself. When a restore fails, uninstall prints the command and keeps the record. For a mapping, which can hold an API key, it prints where the old value is recorded and leaves the command out.
- It undoes the integrations that `install` recorded for this profile. Hermes skills go with `hermes skills uninstall <name> --yes`, and rtk's Hermes plugin with `~/.local/bin/rtk init --agent hermes --uninstall`. The context7 MCP entry goes with the other config changes, unless it changed after the install. graphify's skill goes with its folder `skills/graphify/` in the profile. In each repository where **Keep fresh on commit** turned graphify's git hooks on, uninstall runs `graphify hook uninstall`, which keeps your own hook lines; when graphify is gone already, it names the repository so you can take them out yourself. Polytropos 0.3.0 and earlier let graphify write that skill to Hermes's default home whatever the profile. For an install from then, uninstall deletes that folder only in the default profile and prints its path in the others. Update does not add the skill to such a profile, so run `hermes polytropos install --only graphify` there to give it its own copy. FreeLLMAPI's `setup-opencode` added its provider and a default model to OpenCode's config and stored FreeLLMAPI's key under `freellmapi` in `$XDG_DATA_HOME/opencode/auth.json`. Uninstall prints both paths and leaves those changes to you. When an undo command fails, uninstall prints the command and keeps the record.
- The memory part goes with the other integrations: `hermes plugins remove holographic`, and `qmd --index <index> collection remove obsidian`. Uninstall prints where Holographic's facts stay, `memory_store.db` in the profile unless `db_path` or the scope puts them elsewhere, and deletes none of them. The collection's removal takes the notes out of qmd's index; its file, `<index>.sqlite` in `$XDG_CACHE_HOME/qmd/`, and the notes folder stay. The settings it wrote go back with the other config changes.
- It drops this profile from each shared part. When no other profile uses a part and Polytropos installed it, uninstall removes it. For the embedding model that Polytropos pulled, it asks `Delete the embedding model <model> from Ollama? [y/N]` first, because another program may use it. For FreeLLMAPI that is the service, `releases/` and the `current` link. Programs go with `uv tool uninstall`, `npm uninstall -g`, or by deleting their files in `~/.local` for rtk and the macOS Ollama. Ollama on Linux and Windows came from Ollama's install script, and uninstall asks you to remove it yourself. On Windows the desktop app is FreeLLMAPI, and uninstall leaves it, also when the tab installed it from the Microsoft Store. It also leaves the shortcut `FreeLLMAPI.lnk` that the tab's Start at login put in the Startup folder, so FreeLLMAPI still starts when you sign in. Uninstall prints the shortcut's path; delete it yourself.
- With `--purge-data` it asks `Type yes to delete <path> with FreeLLMAPI's database, keys and backups: ` and deletes `~/.local/share/polytropos/freellmapi` after `yes`. That folder also holds `dashboard-admin.json`, the password of the dashboard account that install created, and `dashboard-session.json`, the tab's session with FreeLLMAPI's dashboard, which is there on Windows too. While another profile still uses FreeLLMAPI, the folder stays. Without the option, uninstall prints that the folder stays, names what is in it, such as `data` and the dashboard files, and gives the command that deletes it. It does so on Windows too, where the folder holds the tab's session.
- Then it names what stays. When the profile has `plugin-data/polytropos/` or the routing log exists, it says that the profile's data stays there and in Polytropos's state folder, and to run `hermes polytropos purge` before you remove the polytropos plugin, which takes that command with it. When `FREELLMAPI_API_KEY` is set, it says the line stays in the profile's `.env`, without the key. When `~/.ollama/models` exists, it says that models downloaded into Ollama stay there, and that `ollama list` shows them and `ollama rm <model>` deletes one.
- Last, it prints `hermes plugins remove <name>` for each pack plugin in the profile (`polytropos-router`, `polymetis`, `ponytail`, `superpowers` and `polytropos`) and asks you to restart the gateway with `hermes gateway restart`.

Uninstall exits with status 1 when a restore, an undo or the removal of a shared part failed. It keeps the record of what failed, so the next uninstall tries again.

<!-- cli work package: default, purge, --yes, doctor --json, the new flags and doctor checks, key masking, backups. The dashboard's side: docs/dev/actions.md -->
### default

`hermes polytropos default` makes the router the profile's default model. It sets `model.provider` to `polytropos-router` and `model.default` to `auto`, removes `model.context_length` as [setup](#setup) does after its question, and records the changes for uninstall. It writes no route, classifier or upstream. It exits with status 1 when the polytropos-router plugin is not in the profile, or when the profile has no `FREELLMAPI_API_KEY`, without which the router cannot answer. When the router is the default model already, it says so and changes nothing. The tab offers it as the action `router.make_default`.

### purge

`hermes polytropos purge` deletes what Polytropos keeps about the use of this profile:

- What `$HERMES_HOME/plugin-data/polytropos/` holds about the use of this profile: the doctor's last results (`doctor-last.json`), the tab's job logs (`jobs/`), the [achievements](#achievements) (`achievements.json`), ponytail's ledger and debt trend (`ponytail-ledger.jsonl`, `ponytail-debt.json`), rtk's ledger for this profile (`rtk-history.db`, which `RTK_DB_PATH` in `.env` keeps naming), graphify's query log (`graphify-queries.jsonl`) and the Memory view's notes cache (`notes-cache.json`). With the daily tally below gone too, badges and levels do not come back.
- This profile's lines in the routing log, `router-traces.jsonl` and its older file `.1`, and the lines that name no profile, which a router before 0.4.0 wrote and which the tab shows in every profile. A line that the router writes while purge rewrites the file can be lost.
- This profile's running turns, the files in `live/` next to the routing log, when the router writes them.
- This profile's [daily tally](#the-daily-tally), its file in `tally/` next to the routing log, with the copies that the router set aside as broken. The empty lock file beside it stays, and the router starts a new tally with the next request. A write of the router that read the file before purge deleted it puts its days back, and a second purge deletes them.
- This profile's quota glance for the TUI widget, its file in `glance/` next to the routing log. The next turn or Hermes Desktop writes a new one, as [the TUI widget](#the-tui-widget) says.

It prints what it deletes, then asks `Type yes to delete them: `, and any other answer deletes nothing. The command is that deletion's own flag, so `purge --yes` deletes without the typed `yes`. When a file cannot be changed, purge exits with status 1, and a second run deletes the rest. It leaves `state.json`, which uninstall needs to put back what Polytropos changed, the profile's settings in `plugin-data/polytropos/` (`ponytail.json` with ponytail's marker word and `onboarding.json` with the welcome's answers), FreeLLMAPI's database and keys, which `uninstall --purge-data` deletes, the lines, turns and tallies of other profiles, and the canary results and caches, which every profile shares. The tab offers the action `traces.clear` on the router's part, which deletes this profile's lines and running turns only: a job of the tab keeps its own log in `plugin-data/polytropos/`.

Hermes's `hermes backup` archives `$HERMES_HOME`, `plugin-data/polytropos/` included, and purge does not reach archives made before it. Polytropos's own folders, `~/.local/state/polytropos`, `~/.local/share/polytropos` and `~/.cache/polytropos`, or `%LOCALAPPDATA%\polytropos` on Windows, are outside `$HERMES_HOME`, so a backup leaves out `state.json`, the routing log, FreeLLMAPI with its database and keys, and the canary data. Hermes gives plugins no way to add files to a backup. A profile restored from one still uses the router, but `state.json` has no record of it there, so uninstall cannot put the old model back. Set `model.provider` and `model.default` yourself then.

### Without a terminal

Every command takes `--yes`, so the dashboard can run it in a process without input. `--yes` answers yes to the questions that are safe to answer so, and prints each question with its answer. A question about a large download, a system program or deleting data is answered no, and the printed line names the flag that answers it: `--only <name>` or `--all-optional` for an optional program, `--only memory` for the memory part, `hermes polytropos default` for the doctor's offer to make the router the default model, `rollback freellmapi --discard-changes` for a rollback, and `uninstall --remove-embedding-model` for the embedding model. The last two flags also work without `--yes`. `setup --yes` makes the router the default model and takes the default FreeLLMAPI URL of [setup](#setup): the address setup wrote before, unless FreeLLMAPI's desktop app on this machine saved another port. `uninstall --purge-data --yes` deletes FreeLLMAPI's data without the typed `yes`, because `--purge-data` is that deletion's own flag.

`hermes polytropos doctor --json` prints only JSON, `{"time", "counts", "results"}`, and asks nothing. Each result has an `id` such as `programs.qmd`, the `part` it is about, its `status`, `label` and `detail`, and its `fix`: `{"action": <id>, "label": <text>}` when the dashboard can run it, `{"command": <text>}` to run yourself, or `null`. It exits with status 1 when a check fails, as the text report does.

The doctor also checks rtk and the gateway's router code. When rtk is installed, it warns when rtk's Hermes plugin `rtk-rewrite` is missing from the profile, when `plugins.enabled` does not list it, and when `rtk` is not on the `PATH`, where the plugin looks for it. The next check tells whether rtk's plugin rewrote the agent's commands lately, as the Token savers view does: a `warn` with the fix `hermes gateway restart` when it stopped rewriting them, an `info` while that cannot be told yet, and nothing while the agent ran nothing that rtk rewrites. Hermes keeps the plugin code it loaded until the gateway restarts and does not say which version that is, so the doctor reads the router's build from this profile's newest trace line. When that line was written after the router's files changed and names another build than the router's files have now, the doctor warns with the fix `hermes gateway restart`, so it also finds a gateway that runs an earlier build of the same version; it then names both builds. A line from before the build stamp is compared by version. A gateway that started after that line runs the files as they are, so its `gateway.pid` clears the warning. Without traces, or before the first chat after an update, it cannot tell. The ponytail line says that ponytail adds about 700 tokens to each turn at its level, which comes from `defaultMode` in ponytail's `config.json` (in `$XDG_CONFIG_HOME/ponytail/`, `%APPDATA%\ponytail\` on Windows, or `~/.config/ponytail/`) unless `PONYTAIL_DEFAULT_MODE` is set. A program at another version than its pin that Polytropos did not install is an `info`, and `update` leaves it as it is and says so.

`install`, `setup`, `doctor` and `status` end with a line that points to the Polytropos tab of `hermes dashboard`. With `--yes`, the way the tab runs commands, they leave it out.

Uninstall also removes the ponytail clone that `install` made in this profile, with `hermes plugins remove ponytail`, and drops its record. When that fails, it prints the command and keeps the record. It puts back what Polytropos wrote to files outside `config.yaml`, newest change first, from records in `state.json`: the old value of one key in a JSON, TOML or `.env` file, or a whole file, while the file still holds what Polytropos wrote. A value changed since stays, and uninstall says so. Such a record never holds a secret, see `docs/dev/file-changes.md`.

### Key masking

Hermes masks known key shapes in its logs, its session store and tool output. The polytropos plugin adds the shapes that FreeLLMAPI uses and Hermes does not know, through Hermes's `register_redaction_patterns`: FreeLLMAPI's unified key, `freellmapi-` with 48 hex characters, and the provider keys it pools from Cerebras (`csk-`), NVIDIA (`nvapi-`), Chutes (`cpk_`), Vercel (`vck_`), Cloudflare (`cfut_`) and Aion (`alv2_`). The shapes follow FreeLLMAPI's own log redaction, `server/src/lib/log-redaction.ts`. A Hermes without that function masks only its own shapes.

### Settings on a managed install

On a managed Hermes install, as on NixOS or with `HERMES_MANAGED`, Hermes writes no config. A save in the tab's Settings then answers HTTP 409 with Hermes's own message, as Hermes's own routes do, and changes nothing, also not in `state.json`.
<!-- end of the cli work package block -->

## How the router picks a model

Hermes keeps one model for a whole session, so the router runs as a model provider. A session uses provider `polytropos-router` with model `auto`, or one of the models in [Models other than auto](#models-other-than-auto), and the router sends each request on to a real model.

### One decision per turn

The router makes one decision per user message. The requests of the tool loop that follows reuse it, because decisions are cached under a hash of all user messages so far, and of the Hermes session when the polytropos plugin names it, so two sessions with the same words each get their own. A decision comes from the first rule that applies.

1. **Model.** A model other than `auto` sets the route itself, without the classifier. The reason is `model:<name>`. See [Models other than auto](#models-other-than-auto).
2. **Channel hint.** When the turn came from a gateway platform listed in `channel_hints`, the router takes that route and skips the classifier. The reason is `hint:<platform>`. The polytropos plugin tells the router which platform a turn came from, so channel hints need both plugins.
3. **No classifier.** With the classifier turned off, the router takes `default_route`. The reason is `default`.
4. **Routes identical.** When the routes `simple` and `complex`, and `default_route`, all start with the same model and none has a model on this machine, the classifier's answer cannot change the model, so the router takes `default_route` without asking it. The reason is `default`, and the trace's `classifier_why` is `routes identical`.
5. **Classifier.** The classifier answers `simple` or `complex`. When the answer names a route, the router takes it, with the reason `classifier`. Any other answer, an error or a timeout leads to `default_route`, with the reason `classifier_error`.

### The chain

The chain for a turn is the route's list of models. The `simple` route continues with the models of `complex`, so a simple turn falls back to them when its own models cannot take it. Each model appears once in the chain.

Before each request the router filters the chain.

- A model on this machine must pass the memory guard, and the request must fit its window. See [Window fit](#window-fit). A model on this machine is one on a local upstream (`local: true`), except Ollama's cloud models, whose names end in `-cloud` or `:cloud`. Those count as cloud models, with the window `cloud_window_default`.
- On an upstream with `runtime: ollama`, a model on this machine must also pass the fit check. When the check cannot tell, the model is allowed.
- When the request offers tools, a model that failed its tool checks moves to the end of the chain. For a model on a local Ollama upstream, `-cloud` models included, the router looks up the Ollama version that the upstream reports in the stack-canary matrix, and for a model on a cloud upstream it reads the results of `hermes polytropos canary run`.

Once a model has answered, later requests in the same turn try it first.

### Window fit

The router checks the window of models on this machine only. It estimates the size of a request in tokens as the length of the request's messages and tool definitions written as JSON, divided by 3. To that it adds the request's `max_tokens`, or 1024 when the request has none. A local model gets the request when this sum is at most the `context_window` of its upstream. A local upstream without `context_window` gets no requests. When another plugin changes the request for a local model, the check counts the changed request; see [Request hooks for local models](#request-hooks-for-local-models). The code is `_candidates` and `_unusable` in `plugins/polytropos_router/client.py`, with the estimate in `tokens.py`.

Hermes v0.23.2 has no setting for the output limit. Its provider guide says that it no longer reads `model.max_tokens`, `HERMES_MAX_TOKENS` or provider output-cap settings (`website/docs/integrations/providers.md` in Hermes's source), and the router's provider profile sets no output limit of its own. A normal turn therefore reaches the router without `max_tokens`, and the check counts the router's default of 1024 output tokens (`client.py`). The router forwards the request with only `model` changed, so the model gets no `max_tokens` either. When Hermes retries a request, for example after a reply was cut off or an output limit was too large, it can set a one-time `max_tokens`, and the check counts that value.

With `context_window: 8192`, a request fits when its estimate is at most 7168 tokens, which is about 21,500 characters of JSON. Hermes's system prompt and tool definitions count toward that. Hermes's prompt-surface test fixture (`tests/fixtures/prompt_surface/surfaces.json` in Hermes's source) puts a default turn with tools at about 12,000 tokens before any history, which the router's estimate counts as about 16,000. With the 1024 output tokens and the conversation's history on top, an agent turn with Hermes's default tools needs a window of about 20,000 tokens by the router's estimate. A window of 8192 serves short requests without tools, such as titles, and the next model in the chain gets the other requests.

### Request hooks for local models

Another plugin can change the request that a local model gets, for example to leave out tools and skills so that it fits a small window. [Polymetis](https://github.com/Lil-Clanky/polymetis) does this. A plugin registers a hook in the dict `local_request` of a module named `polytropos_router_hooks` in `sys.modules`, which the first plugin that registers creates:

```python
import sys, types

store = sys.modules.setdefault("polytropos_router_hooks", types.ModuleType("polytropos_router_hooks"))
store.__dict__.setdefault("local_request", {})["my-plugin"] = my_hook
```

For each local model in the chain, the router calls the hooks in the order they were registered, with a copy of the request and a dict of `upstream`, `model`, `window` (the model's `context_window`) and `fits`. `fits(request)` tells whether a request fits that window by the router's own estimate. A hook returns `None` to leave the request alone, or `{"request": ..., "variant": ...}` with a new request and a short name for it. The first hook that returns a request wins. The window fit and the request sent to that model then use it, with the `stream` setting of the request the router received, and the trace names the variant: a name of up to 32 letters, digits, `.`, `_` or `-`, else the hook's key. A hook that raises, or returns a request whose messages the router cannot read, is skipped, and the router logs the error type once, without the message. What a hook changes in its copy reaches no other model, so cloud models get the request as the router received it, apart from stored memories (see [Stored memories and cloud models](#stored-memories-and-cloud-models)). Without hooks nothing changes.

The memory guard, the fit check and the canary filter work as before. The router judges broken tool calls against the tools of the request it received, because Hermes can run each of those.

### Stored memories and cloud models

With `memory_to_cloud: strip`, the default, stored memories stay on this machine. For a request to a cloud model, the router takes out:

- every `<memory-context>` block that Hermes made, in every user message. Hermes puts what a memory provider such as Holographic recalls in this block, at the end of the user message, and sends it again with every later request of the session (`build_memory_context_block` in `agent/memory_context.py`, and `agent/turn_context.py`, in Hermes's source). Only a block that starts with Hermes's own `[System note: The following is recalled memory context` counts, so a `<memory-context>` tag that you type yourself stays. A block that a compression cut off before its end tag runs to the end of the message.
- the `<memory-provider-context>` block that a memory provider adds to the request of a context compression.
- the results of Holographic's tools `fact_store`, `fact_feedback` and `fact_experience`, of the memory part's `notes_search` and `notes_read`, and of obsidian-rag's vault tools `vault_search`, `vault_read`, `vault_list` and `vault_write`. Hermes's tool search lists plugin tools behind `tool_search`, and a model then calls one through `tool_call`, as `{"calls": [{"name": "notes_search", "arguments": ...}]}` or `{"name": ..., "arguments": ...}`. Such a call counts as a call of the tool it names. A result becomes `[Polytropos kept this result on this machine: stored memories do not go to cloud models.]`, matched to its call in the assistant message right before it, and the call's arguments become `{"withheld": "kept on this machine"}`. The tools stay available, so a cloud model can still save a memory.

A user message that held nothing but memory becomes `(recalled memory, kept on this machine)`, because some providers refuse an empty message. A model on a local upstream counts as a cloud model here when its name ends in `-cloud` or `:cloud`, as Ollama's cloud models such as `gpt-oss:120b-cloud` do. The classifier never gets these blocks. The router builds new messages and leaves the ones Hermes keeps unchanged, and the steps then say `Stored memories stayed on this machine`. With `memory_to_cloud: allow` cloud models get the request as Hermes sent it.

Hermes's built-in memory, `MEMORY.md` and `USER.md` in the profile's `memories/` folder, is part of every system prompt, and the router leaves it there: it is the short profile that every model gets. Keep secrets out of it.

What the router does not take out:

- The tools of other memory providers and vault plugins, and memories that an earlier reply, its reasoning or a `session_search` result repeated.
- Context compression writes the conversation as plain text for the model that summarizes it, with tool calls and their results in it, so a cloud model that summarizes can get memory tool calls and results, and the end of a recall block that a cut left without its start. The summary then stays in the session.
- Hermes's background review, and auxiliary tasks with a provider of their own (`auxiliary.<task>.provider`), do not pass through the router when you point them at another provider, so they can carry recall blocks and tool results.
- Fallback providers that you set with `hermes fallback`. When Hermes moves a turn to one of them, the turn no longer passes through the router, so it goes with its recall blocks and tool results.

A local model whose window is too small for a request with recalled memory gets the request without it, the fewest blocks the oldest first, before the router passes the model over. The request hooks of [Request hooks for local models](#request-hooks-for-local-models) see the request with the memory, because Polymetis knows its session by the full text of the user messages, and their `fits` counts the memory. The steps then say `Recalled memory left out to fit the window`. A cloud model on a local upstream gets its memories stripped instead.

### Fallback

On a rate limit (HTTP 429), a connection error or timeout, or a server error (HTTP 5xx), the router tries the next model in the chain, and so it does when a local model rejects a request that a hook changed or that the router left recalled memory out of (HTTP 400 or 422), or the OpenAI SDK refuses that request before sending it. Other errors go straight to Hermes. When every model fails this way, Hermes gets the last error. When no model in the chain passes the filters, the error is `polytropos-router: no model in the route can take this request`.

When every model that the router tried refused the connection, because nothing listens at the `base_url` of its upstream, the router waits 2 seconds and tries them once more, in case the upstream was restarting, as during `hermes polytropos update` or a relaunch of FreeLLMAPI's desktop app. When they refuse again, the error names those upstreams and URLs, for example ``polytropos-router: no answer from FreeLLMAPI at http://127.0.0.1:3001/v1. Start FreeLLMAPI there, or run `hermes polytropos doctor` to check the setup.`` The router's provider profile tells Hermes, through its `classify_api_error`, that this error is not worth a retry (`_profile_verdict` in Hermes's `agent/error_classifier.py`). Hermes then tries its fallback providers, when you set any, and otherwise ends the turn with `Polytropos router rejected the request and retrying won't help.`, followed by `Provider said:` and the router's message. Without this Hermes would retry a refused connection for minutes, as a network error. A refused connection next to another error, such as a rate limit on the next model, and a refused connection after a model already answered in the same request, keep Hermes's retries.

### Broken tool calls

A tool call is broken when it names a tool the request did not offer, when its arguments are not a JSON object, or when it lacks a required argument. The router then sends the request once more, to the next model in the chain. When that request fails with an error, the router keeps the first answer.

With streaming, text goes to Hermes as it arrives, and the tool-call part of the stream is held until the stream ends. A retry happens only while nothing has reached Hermes yet. A stream that fails with an error also moves to the next model only before any output. After output the error goes to Hermes.

### Watchdog

While a request to a model on this machine runs, the router reads the memory signals every 2 seconds. At critical memory pressure, or with swap above the limit, it aborts the request, and on an Ollama upstream it unloads the model with `keep_alive: 0`. A request that has not sent output yet then moves to the next model. The Ollama server itself keeps running.

### Context window reported to Hermes

Hermes refuses a model whose context window is below 64,000 tokens. For `auto` and `cloud` the router reports the smallest window among the cloud models in its routes, and never less than 64,000; for its other models see [Models other than auto](#models-other-than-auto). A cloud upstream without `context_window` counts as `cloud_window_default`, which is 128,000. The doctor warns about cloud models below 64,000. A `model.context_length` in `config.yaml` takes the place of this window in Hermes, so `setup` and the doctor remove that key when they make the router the default model.

### Hermes's asynchronous calls

Hermes runs some auxiliary tasks asynchronously, such as vision analysis and plugins that use Hermes's plugin LLM API asynchronously, and awaits the router's `chat.completions.create` there (`async_call_llm` in Hermes's `agent/auxiliary_client.py`). On a thread with a running event loop, the router's `create` returns a coroutine that routes the request on a worker thread, so the event loop never waits on an upstream, and a stream comes back for `async for`, with `close()`. The router has chat completions only: a call to another endpoint, such as image generation or embeddings, fails at once, before any request. Whether the model that gets an image can read it depends on the route, so set `auxiliary.vision.provider` to a provider with a vision model to be sure. Hermes reads such a setting per task, as `auxiliary.<task>.provider`. This was tested with fakes, not in Hermes.

### Keys

For an upstream with `api_key_env: FREELLMAPI_API_KEY`, the router uses the key that Hermes resolved for the profile. For another `api_key_env` it reads that variable through Hermes, from the environment or the profile's `.env`. An upstream without a key gets the placeholder `none`.

### Traces

With `save_traces: true`, the default, the router appends one JSON line per request to `~/.local/state/polytropos/router-traces.jsonl`, or `%LOCALAPPDATA%\polytropos\router-traces.jsonl` on Windows, a file it creates with mode 0600. The lines hold no message text and no keys. Every profile writes to this one file, and each line names its profile. A line has:

| Field | Meaning |
|---|---|
| `time` | Unix time of the line |
| `v` | The router's version, from its `plugin.yaml` |
| `build` | The code the router runs: the first 12 hex digits of a SHA-256 over its `.py` files and `plugin.yaml`, taken when the gateway loaded it. The doctor compares it with the files on disk |
| `profile` | The profile's Hermes home, as `state.json` keys it |
| `session`, `platform`, `turn` | Hermes's session id, gateway platform and turn id, which the polytropos plugin hands over; empty without it |
| `tier`, `reason` | The route and how the turn got it, see [One decision per turn](#one-decision-per-turn) |
| `slot` | The model that answered, empty when no model did |
| `served_by` | FreeLLMAPI's `X-Routed-Via`: the provider and model behind `auto` |
| `retried` | The router sent the request once more after a broken tool call or a failed stream |
| `fell_back_from` | The models tried before the one that answered |
| `failed` | Each model that failed, with `HTTP <status>`, `connection refused`, `timed out` or an error type |
| `skipped` | The local models that the hard filters left out, with `window` (and its `need` and `window` in tokens), `guard` or `fit`, and the models that moved to the end for their tool checks, with `canary` |
| `memory_mode` | The `memory_to_cloud` setting the router ran with |
| `memory` | `stripped` when stored memories stayed out of the answering model's request, `dropped` when recalled memory was left out to fit a local window |
| `tokens_est` | The router's estimate of the request the answering model got, without the room for the reply |
| `usage` | The upstream's token counts, `in` and `out`, when it sent them; for a stream when Hermes asked for them |
| `classifier_ms` | How long the classifier took, on the first request of a turn |
| `shaped` | The variant, when a request hook changed the answering model's request |
| `duration_ms` | From the start of the request to the answer, or to the end of the stream |
| `error` | Why a request failed that no model took: `UpstreamDown`, `RouterError`, or the last model's failure |

At 5 MB the file moves to `router-traces.jsonl.1`, which replaces the older one, so the traces take at most about 10 MB. `status` and `/polytropos` show this profile's last line. Set `save_traces: false` to stop writing them.

<!-- router WP: how a request ended, its timing, the live turns, the router's models, ponytail, FreeLLMAPI's fallback and the daily tally -->
A line also says how the request ended and when things happened, in fields that older lines lack:

| Field | Meaning |
|---|---|
| `ended` | `done`; `cut`, a stream that broke off after text reached Hermes or ended without a finish reason; `stopped`, when Hermes stopped the turn; `failed`, when no model answered |
| `ended_why` | Why a stream was cut: `guard_stop`, `no finish reason`, or the failure, as in `failed` |
| `pressure` | The memory reading at which the memory guard stopped the local model in mid-answer |
| `ttft_ms` | From the start of the request to the first text or tool call of a stream |
| `thinking_ms` | How long a stream reasoned before its first text or tool call |
| `classifier_why` | Why the classifier gave no route: `ambiguous`, `guard`, `fit`, `guard_stop`, or its failure; `routes identical` when the router did not ask it |
| `model` | The model Hermes asked for: `auto`, `local`, `cloud` or a route name. Any other name counts as `auto` |
| `local` | Whether the model that answered runs on this machine, when one answered. Ollama's `-cloud` models do not |
| `ponytail` | `stripped` when ponytail's rules stayed out of the answering model's request, see [Ponytail and local models](#ponytail-and-local-models) |
| `hops` | FreeLLMAPI's failed attempts before its answer, at most 10, each with `model`, `key` and `why`, and `t` and `ms` when FreeLLMAPI sends them, see [FreeLLMAPI's own fallback](#freellmapis-own-fallback) |
| `hops_total` | How many of FreeLLMAPI's attempts failed before its answer |

Each `failed` entry also has `t`, when the router tried that model in ms from the start of the request, and `ms`, how long the try took; when the memory guard stopped a local model, `why` is `guard_stop` and `pressure` holds the reading. A model whose stream broke off before any text, or whose tool call was broken, is in `failed` too when the router went on to the next model, with the failure or `broken tool call` as `why`. Each `skipped` entry has `t`. A request that no model answered has no `slot`, also a stream that broke off before any text, and its `error` says why. The session, platform and turn come from headers that the polytropos plugin adds to each request to the router, which the router takes out before it forwards the request.

While a turn runs, the router also keeps a record of it next to the traces, in the folder `live`, and sends it to the Desktop app: see [Live routing](dev/live.md). The dashboard reads it at `/api/plugins/polytropos/live`, and at `/api/plugins/polytropos/sessions/models?ids=<id>,<id>` which models answered each of up to 100 chats, from the traces.

### The daily tally

With `save_traces: true` the router also keeps a daily tally for each profile, in the folder `tally` next to the traces. For each local day it counts the requests, the answers from this machine and from the cloud, the failures, the tokens in and out on each side, the models that answered and their providers, the router's models that Hermes asked for, the classifier's calls and skips, what stayed out of the requests, the longest run of answers from this machine, and for the achievements FreeLLMAPI's tokens, the requests another model rescued and the chats a local model answered, each as a short hash of its session id. It keeps 400 days, so the numbers outlive the traces. The dashboard reads it at `/api/plugins/polytropos/tally?days=<1 to 400>`, 30 days by default. The format, for anything that builds on it, is in [The daily tally](dev/tally.md).

### Models other than auto

Next to `auto` the router offers the models `local`, `cloud`, `simple` and `complex`, and one for each route of your own. It names them when Hermes asks the provider for its models (`fetch_models`, and the provider profile's `fallback_models`), so they can be picked like the models of any provider. This was not tried in Hermes.

| Model | Which models get the turn |
|---|---|
| `auto` | The route that [One decision per turn](#one-decision-per-turn) picks |
| `local` | Only models on this machine: the local models of every route, those of `default_route` first, each once. Ollama's `-cloud` models are not among them. |
| `cloud` | Only cloud models: the cloud models of every route, those of `default_route` first, Ollama's `-cloud` models included |
| `simple`, `complex` or another route | That route's chain, without the classifier. `simple` still continues with the models of `complex`. |

Any other name counts as `auto`. Each model makes its own decision for a turn, so the same turn on another model gets a new one. The reason is `model:<name>`, and the first step says `Model local: models on this machine only`, `Model cloud: cloud models only` or `Model <route>: the <route> route, no classifier`. The memory guard, the window fit, the fit check and the tool checks work as for `auto`.

With `local` a request never goes to a cloud model. When no model on this machine can take it, it fails with a message that starts with `polytropos-router: `:

- No local model in the routes: `the model local needs a model on this machine in the routes, and there is none. Add one to the router settings, or pick another model.`
- Too big for every local window: `this request needs about <n>k tokens, more than the largest local window (<n>k). Compress the conversation, or pick another model.` When that window is at least 64,000 tokens, Hermes knows it as the window of `local` (see below), so the router tells Hermes that the context overflowed, and Hermes compresses the conversation and tries again. A smaller window Hermes cannot know, as it takes none below 64,000, so it would compress toward 64,000 in vain: the turn ends with this message instead. Compress the conversation with `/compress`, or pick another model.
- The memory guard or the fit check left every local model out: `no model on this machine can take this request now (<reasons>). Try again later, or pick another model.`
- Every local model failed: the last model's error.

For each of these the router tells Hermes, through its `classify_api_error`, not to move the turn to a fallback provider, which can be a cloud one, and apart from an overflow that Hermes can compress not to retry. With the other models Hermes's fallback works as before. Hermes moves some turns without asking the router: after answers that come back empty or unusable, it tries its fallback providers, when you set any with `hermes fallback`. Such a turn leaves the router, and its memory filter with it. To keep the turns of `local` on this machine, set no cloud model as a fallback provider.

Hermes asks the provider for the window of each model (`get_model_context_length`). For `auto` and `cloud` the router reports the smallest window among the cloud models of all routes. For `local` it reports the largest local window, because a request that is too big for the others goes to that model. For a route it reports the smallest cloud window in the route's chain, or the largest local window when the chain has no cloud model. It never reports less than 64,000, which Hermes requires, so with only small local windows a long conversation on `local` ends each turn with the message above until you compress it.

### Ponytail and local models

[ponytail](https://github.com/DietrichGebert/ponytail) adds its rules to the user message of each turn through Hermes's `pre_llm_call` hook: a line `PONYTAIL MODE ACTIVE` with its level, then its `SKILL.md` for that level, or a short text when that file is missing, and `PONYTAIL MODE OFF` once the mode is off. Hermes sends the message again with every later request of the session. With `ponytail_local: strip`, the default, a request to a model on this machine gets its user messages without these blocks. On a small local model ponytail's own benchmark found no stable gain from the rules, only their tokens (llama3.2 through Ollama, `benchmarks/results/2026-06-15-llama3.2-local.md` in ponytail's repository). The router builds new messages and leaves the ones Hermes keeps unchanged. Only a whole block goes: a block whose end the router does not recognize stays as it is. Cloud models, Ollama's `-cloud` models included, get the rules as Hermes sent them, and so does every model with `ponytail_local: keep`.

The window fit counts the request without the rules. The steps then say `Ponytail rules left out for the local model`, the trace's `ponytail` is `stripped`, the live turn's `trying` step has `"ponytail": "stripped"`, and the daily tally counts it. A local model that rejects the request without the rules (HTTP 400 or 422) passes the turn to the next model, as after a request hook.

### FreeLLMAPI's own fallback

FreeLLMAPI's `auto` tries its own providers and models until one answers. Its answer names the model that answered in `X-Routed-Via`, and the attempts that failed before it in three headers (`setFallbackHeaders` in FreeLLMAPI's `server/src/lib/fallback-loop.ts`):

| Header | What it holds |
|---|---|
| `X-Fallback-Attempts` | How many attempts failed; only when any did |
| `X-Fallback-Trail` | Each failed attempt as `platform/model keyN=<error class>`, such as `groq/llama-3.3-70b key1=rate_limited`, at most 10, then `+N more`, cut at 1024 characters |
| `X-Fallback-Detail` | The same with the start and the length of each attempt and the provider's message; only when FreeLLMAPI runs with `FALLBACK_DETAIL_HEADER=1` in its environment, which is off by default because of those messages. No request can ask for it |

The router reads them as the answer's headers arrive, in a stream before the first chunk. It keeps each attempt's model, key number and error class, and from `X-Fallback-Detail` its start and length in ms, never the message. `keyN` is FreeLLMAPI's number for a key within the request, never the key. The trace gets `hops` and `hops_total`, the live turn a `routed` step, and the steps a line before the last one, such as `FreeLLMAPI tried first: groq/llama-3.3-70b rate_limited, cerebras/qwen-3-32b timeout and 2 more`.

The router names itself to FreeLLMAPI with the header `User-Agent: hermes-agent polytropos-router/<version>` on each request to an upstream with `api_key_env: FREELLMAPI_API_KEY`, so FreeLLMAPI's request log counts these requests as Hermes Agent's, as it does for Hermes's own (`server/src/lib/client-classifier.ts`). The header says nothing about you or the machine. Other upstreams get the OpenAI SDK's own `User-Agent`.

### New step lines

Besides the lines in [Steps](#steps), the first line can say `Classifier skipped: routes identical, so the default route: <route>`, or name the model, see [Models other than auto](#models-other-than-auto). `Ponytail rules left out for the local model` and `FreeLLMAPI tried first: ...` come right before the last line.
<!-- end router WP -->

### Steps

With `show_steps: true`, the default, the router puts its steps in front of the reasoning of each reply, as a block of short lines without message text or keys.

```
Polytropos router
- Classifier: simple (0.4 s)
- ollama/llama3.2:3b skipped: needs 19k tokens, window 8k
- Model: freellmapi/auto → groq/llama-3.3-70b
```

The first line after the title says how the turn got its route: the classifier's answer and how long the choice took, `Classifier gave no answer`, `Default route` when the classifier is off, or `Route <route> for turns from <platform>` for a channel hint. Later requests of the same turn reuse the decision and leave this line out. Then come the models the router passed over: `skipped` with the window, the memory guard or the fit check, `moved to the end` for a failed tool check, `failed` with the HTTP status, `connection refused` or `timed out`, `sent a broken tool call`, and `gave no usable answer` for a stream that failed before any output. `Tried again after 2 s` follows models that all refused the connection, see [Fallback](#fallback). `Stored memories stayed on this machine` and `Recalled memory left out to fit the window` say what happened to memory, see [Stored memories and cloud models](#stored-memories-and-cloud-models). The last line names the model that answered. For FreeLLMAPI it adds the provider and model from its `X-Routed-Via` header, or `cache` for an answer from its cache.

In a stream the block arrives as one reasoning chunk right before the first text or tool call of the answer, after the model's own reasoning when the model reasons first, so it also names a model that the router moved to after a failed stream. A reply without a stream gets the block in front of each reasoning field that the model filled, `reasoning_content` and `reasoning`, and in `reasoning_content` when it filled neither. A reply with neither text nor tool calls gets no block, in a stream or without one, because Hermes's auxiliary tasks, such as context compaction, then take the reasoning as the answer (`extract_content_or_reasoning` in Hermes's `agent/auxiliary_client.py`).

Hermes shows reasoning in a thinking block. In the desktop app, the TUI and the CLI it does so by default (`display.show_reasoning`, default `true`, in Hermes's `hermes_cli/config_defaults.py`). On a gateway platform such as WhatsApp or Telegram it shows reasoning only when `display.show_reasoning` or `display.platforms.<platform>.show_reasoning` is set to `true` in `config.yaml`, as a block of at most 15 lines above the reply (`gateway/display_config.py` and `gateway/run_turn_persistence.py` in Hermes's source). Set `show_steps: false` to keep the steps out of every surface.

Hermes stores the block with the reply's reasoning in the session and sends that reasoning back with later requests. The router takes its blocks out of the reasoning and the text of the messages it receives, so its models never get them. Another provider does get the stored blocks of earlier replies as their `reasoning_content`: after a switch with `/model`, and when Hermes moves a turn to one of its fallback providers, as it does when no upstream of the route is running. The blocks hold no message text and no keys.

## The classifier's extra call

With the classifier on, each new user message costs one extra request before the turn starts. By default it goes to `freellmapi/auto:fast` with a fixed system prompt, which is in `plugins/polytropos_router/classifier.py`, and the text of the last user message, without the `<memory-context>` block that Hermes appends and without ponytail's rules. A message longer than 2,000 characters is cut to its first 1,000 and its last 1,000 characters. It asks for at most 16 output tokens, with `temperature` 0 and a timeout of 8 seconds. Requests later in the same turn reuse the decision, so a tool loop does not repeat the call.

Hermes's auxiliary calls also pass through the router, because Hermes tries the main provider first for them. Titles, context compression and smart approvals each have a user message of their own, so each of these calls costs one classifier call. The user message of a compression call holds the conversation being summarized, so the classifier gets the start and the end of that conversation.

The call uses free quota and adds its latency to the start of every turn. There is no rule that skips it for short messages. A channel hint skips it for the turns of that platform, a model other than `auto` skips it, the router skips it when its answer cannot change the model (see [One decision per turn](#one-decision-per-turn)), and `classifier: null` turns it off, which sends every turn to `default_route`. The classifier sees up to 2,000 characters of the last user message, so with a cloud classifier that text goes to a cloud provider, also on turns that then run on a local model. A classifier on this machine passes the memory guard and the fit check first, like any model on this machine.

## Dashboard

The polytropos plugin adds a tab to Hermes's web dashboard (`hermes dashboard`), through Hermes's dashboard plugin system. The files are in `plugins/polytropos/dashboard/`: `manifest.json`, the page in `dist/index.js` and `dist/style.css` (built from `src/`, see [dev/dashboard.md](dev/dashboard.md)), and the server side in `plugin_api.py`, which uses `plugins/polytropos/board.py`. Hermes shows the tab when the plugin is enabled in the profile, which the pack install does. On Hermes v0.23.2 the manifest's `name` must equal the plugin's name, `polytropos`.

The tab works on the profile the dashboard shows. Its server side runs in the dashboard's process, or in the profile's plugin host when Hermes runs one, never in the gateway. So it sees files and the services on this machine:

| What | Where it comes from |
|---|---|
| Health | FreeLLMAPI's `/livez` and `/readyz`, Ollama's `/api/version` and `/api/ps` for each local Ollama upstream, the memory guard's readings, the profile's `config.yaml` and the plugins' `plugin.yaml` versions |
| Today, the week and the routing log | The router's traces, this profile's lines only. Lines from a router before 0.4.0 name no profile; the log marks them with `?`. |
| Models | Ollama's `/api/tags`, `/api/ps` and `/api/show`, the router's routes, the cached stack-canary matrix (never fetched from here), and FreeLLMAPI's `/v1/models` |
| FreeLLMAPI | FreeLLMAPI's health, models, providers, keys, quota pools and usage, asked by the server side, which reads FreeLLMAPI's unified key through Hermes's secret scope and never sends it to the browser. See [FreeLLMAPI in the dashboard](#freellmapi-in-the-dashboard). |
| Skills | Polymetis's `decisions.jsonl` and `index-<platform>.json` in `plugin-data/agent-plugin-polymetis-*` in the profile, and its settings |
| Doctor | `plugin-data/polytropos/doctor-last.json` in the profile, which `hermes polytropos doctor` writes after each run |
| Memory | Holographic's facts, read with Holographic's own `memory_map.export_map`, which leaves out what looks like a secret, and its scoped stores; the size of `MEMORY.md` and `USER.md` against Hermes's limits; and the notes folder with qmd's last index time |

The routes are under `/api/plugins/polytropos/`, behind the dashboard's login: `status`, `summary?days=`, `traces?kind=all|local|cloud|fallbacks|errors&skip=&limit=` (the line written last first; `skip` passes over that many lines), `models`, `quota`, `skills?days=`, `memory?store=&q=`, `memory/forget` (`POST` with the store and the fact's id), `memory/reindex` (`POST`), and `doctor` with `GET` for the state and `POST` to start a run. A store is named by its path in the profile. Forget opens it with the profile's `hrr_dim` and `default_trust`, as Holographic does, and calls Holographic's `forget_fact`, which deletes the fact with its history. Holographic reads its database for every recall and notices a write by another process, so a forgotten fact stops coming back from the next turn; copies in earlier sessions stay. Re-index runs `qmd --index <index> update` in its own process, one at a time per profile. A run starts `hermes polytropos doctor` with the Hermes that runs the dashboard, the profile's `HERMES_HOME` and no input, so the doctor asks nothing and changes no settings; one run per profile at a time. The health, the quota and today's numbers are kept for 10 seconds and the models for 60, requests that come together wait for one answer, and a trace file is parsed again only when its size or time changed. A request with FreeLLMAPI's key never follows a redirect. The page asks again every few seconds while it is visible, and stops while its browser tab is hidden. Each request opens the trace file, reads it and closes it, so the router can still rotate it on Windows.

<!-- memory work package -->
The Memory view and its graph have more routes: `memory/graph`, `memory/fact`, `memory/note`, `memory/correct`, `memory/confirm`, `memory/forget-hidden` and `memory/builtin`. [docs/dev/memory.md](dev/memory.md) lists every field with an example. Holographic's export is kept per store until the store, the night's files or its settings change, so a search, the graph and a fact's card read the store once. The memory section of the settings also switches Holographic's `graph_expansion`.

### Settings in the tab

`GET /settings` returns each section's values as the plugins read them, defaults filled in, and `PUT /settings/<section>` saves the keys you changed in one section: `router`, `memory`, `polytropos` or `polymetis`. The server checks every value before it writes anything: a key it does not know, a wrong type, a number out of range or a name with other characters than letters, digits and `. _ : / -` is refused with HTTP 400 and the setting it is about, never with the value. The router's section also goes through the router's own `parse_config`, so a save can never turn the router back to its defaults. Both per-platform pickers, a channel hint's route and Polymetis's level, offer the same list: the platforms Hermes knows, with its labels (`platforms`, `[{name, label}]`), and Polytropos's own list outside Hermes. Of an upstream only `context_window` can change: its `base_url` and `api_key_env` decide where the profile's keys go, so they stay in `config.yaml`.

A save writes the changed keys into the profile's `config.yaml` with Hermes's own `load_config` and `save_config`, under the lock Hermes's dashboard holds for its own config changes, so `${VAR}` references stay as they are. Polytropos's own keys, under `plugins.entries.polytropos-router`, `plugins.entries.polytropos.settings` and `plugins.hermes-memory-store`, are recorded in `state.json` like the ones setup writes, so `uninstall` puts them back; Polymetis's keys are not, because Polymetis stays installed. The router and the polytropos plugin read their settings for every turn, so a change applies from the next turn. Polymetis takes `block` from the next turn, `pin` and `platform_levels` from the next session, and an ablation after a restart of the gateway.

### Cards and theme

The tab's cards on Hermes's own pages use these slots, which `manifest.json` lists. A slot that several parts use shows them together.

| Slot | Where | What it shows |
|---|---|---|
| `header-right` | Hermes's sidebar | A status dot with the worst of what needs attention, which links to the Overview; while a turn runs, a ring beats around it |
| `header-banner` | Above every page | A short banner while FreeLLMAPI is down or refuses the key, and a notice when a free quota pool runs low |
| `overlay` | Over every page | The welcome dialog, and the toast and badge of a new achievement |
| `pre-main` | Above every page | After Later, the line with what is left of setup; on the Achievements page, the Polytropos section |
| `analytics:top` | Analytics | Where the router's requests went, local or cloud, over 7 or 30 days, and the Tokens card with what rtk and graphify saved |
| `models:top` | Models | Which models answered the requests Hermes counts as `auto` |
| `chat:top` | Chat | The newest turn of the chat, with a small route map |
| `sessions:top` | Sessions | Today's turns, the share answered on this machine and the failures |
| `skills:top` | Skills | Polymetis on or off, its modes, its level per platform and the numbers of its report |
| `skills:bottom` | Skills | The skills no turn loaded in 30 days |
| `plugins:top` | Plugins | What Polytropos installed against its pins, with its update buttons |
| `env:top` | Keys | The `FREELLMAPI_API_KEY` card, with Connect |
| `logs:top` | Logs | FreeLLMAPI's service card with its last log lines |

The page uses only Hermes's theme variables, so it follows the theme, light themes included, and every animation stops when the system asks for reduced motion. Hermes's desktop app and TUI show a settings form for `guard_hook` and `awake` from the `config_schema` in the plugin's `plugin.yaml`.

<!-- foundation: views in the URL, what needs attention, the restart banner -->
Each view has its own address, such as `/polytropos?view=log`, so reload, Back and Forward keep the view; links in the tab move within the dashboard without loading it again, under a base path too. When the server side has `/attention`, the Overview starts with what needs attention, worst first, each with a button for a fix the server runs or a command to copy, and the status dot shows the worst of them, or a warning when the list cannot be read. A fix's button runs only an action the server lists as available, after the confirmation the server asks for. Without `/attention`, the Overview shows the router notes and the dot follows the health. `GET /status` names `api_version`, the plugin version the dashboard process imported at its start. After an update the browser loads the new page at once while the dashboard runs the old server side until it restarts, so when the two versions differ the tab says "Restart hermes dashboard to finish the update". A part of the tab that fails shows its error with a Reload button, and a card on Hermes's own pages that fails shows nothing. On a plugin SDK of another major version than 1 the tab shows a notice and adds no cards.
<!-- /foundation -->

<!-- p2-onboarding -->
## Setup and the welcome dialog

The Polytropos tab's **Setup** view is the first-run checklist of the profile the dashboard shows. Each step checks the profile as it is now and offers the one action that completes it. The dashboard runs that action on its own server, as the Overview's fixes run. When the server does not offer the action, or may not run it on this machine, the step shows the command to run in a terminal instead. When an action ends, the checklist checks again.

| Step | Done when | What completes it |
|---|---|---|
| FreeLLMAPI runs | FreeLLMAPI answers | Start FreeLLMAPI or install it; by hand `hermes polytropos service start` or `hermes polytropos install --only freellmapi` |
| Connect FreeLLMAPI | the profile has FreeLLMAPI's key and providers answer | Connect, after signing in to FreeLLMAPI when it asks; by hand `hermes config set FREELLMAPI_API_KEY <key>` with the unified key from FreeLLMAPI's dashboard |
| The router is the default model | `model.provider` is `polytropos-router` | Make it the default; by hand `hermes polytropos default`. Uninstall puts back the model you had |
| A local model, optional | a route holds a model of a local upstream | Add Ollama, or use the llama.cpp server Hermes runs; by hand `hermes config edit` |
| Memory, optional | a memory provider is set | Set up memory; by hand `hermes polytropos install --only memory`, then restart the gateway. Without a notes folder, the done step links to the Memory view, which offers one |
| Token savers, optional | ponytail, rtk and graphify are in place | Their installs and ponytail's level; a code graph per project in Token savers, or `graphify update` in a project's folder |
| Which providers may see prompts, optional | Kilo, AI Horde and OVH are off | Turn them off, or choose providers in FreeLLMAPI's dashboard |
| Hermes Desktop, optional | Polytropos runs in Hermes Desktop, or you mark it done | In Hermes Desktop, Capabilities, Plugins, turn on Polytropos; a new half shows after Rescan, Reload desktop plugins or a restart |
| FreeLLMAPI starts at login, optional, Windows only | FreeLLMAPI starts when you sign in | Start at login, or the switch in the tray icon's Compact Panel |
| Done | you press Finish setup | |

A step's state is Done, To do, Waits (an earlier step comes first), Skipped, Not checked (the check itself failed; `hermes polytropos doctor` says why) or Not for this machine. Skip marks an optional step as not wanted, and it counts as handled until you undo it. A skipped step that gets done later counts as done. Hermes Desktop keeps its plugin switches to itself, so its Polytropos half marks that step done while it runs; without it you mark the step yourself. When an action fails, the step shows the command as well, and the Connect step leads to FreeLLMAPI, where you can sign in. The Router step warns when FreeLLMAPI's own Connect Hermes has made one of its models the default model: turns then skip the router, and only the key that Connect Hermes saved helps Polytropos.

Memory, rtk, ponytail and ponytail's level take effect when the gateway starts again. After those actions the step offers **Restart gateway**, which asks first, because running chats stop and connected channels reconnect, and then restarts the gateway the way Hermes's own System page does. On a Hermes without that, the step shows `hermes gateway restart`.

ponytail adds about 700 tokens to each turn at every level but off; the router keeps its rules out of requests to local models unless `ponytail_local` is `keep`. ponytail's own benchmark finds no gain on small local models such as llama3.2. The level shown is the one the profile's gateway reads when it starts: `PONYTAIL_DEFAULT_MODE` in the profile's `.env`, else `defaultMode` in ponytail's `config.json`, else full. `hermes config set PONYTAIL_DEFAULT_MODE <level>` sets it in the profile's `.env`; restart the gateway after it. When ponytail is installed but turned off, the step says so, with `hermes plugins enable ponytail`. With rtk set up, the step shows how many tokens it saved so far, and whether that counts every agent on this machine or only this profile. graphify maps a codebase from its code alone, without a model and for free; the step says how many of the profile's projects have a map, and Token savers builds one per project.

Once you press Finish setup, Setup shows a short summary: each step in a line, the steps that need a look now with their fix, and Show the checklist. The Overview shows a Setup card with the next step until then.

The first time a profile opens Hermes's web dashboard, a welcome dialog opens over whichever page it shows. It says in three lines what Polytropos does and offers **Set up**, which opens the checklist, and **Later**. Escape and its close button count as Later. The answer is saved in the profile's `plugin-data/polytropos/onboarding.json` and never in the browser, so the welcome shows once per profile, in any browser; the Setup summary has Show the welcome again. When that file cannot be read, the welcome stays closed. Its animation, paths fanning out from a turn to the models, is off when the system asks for reduced motion.

After Later, a line above Hermes's other pages says how many steps are done and which is next, with Open Setup, until every step is done. **Don't remind me** turns it off; it saves the same answer as Finish setup.

In Hermes Desktop, the first time Polytropos runs for a profile it opens its Polytropos page once, at **Setup**. That tab has the same checklist, each step with its state and the action that completes it, the command to copy where Hermes Desktop cannot run it, and Skip, Undo and Finish setup. While the welcome is not answered, the page shows it above its tabs with Set up and Later, which save the same answer as the web dashboard's dialog. ponytail's level picker and the table of providers stay in the web dashboard's Setup view. While setup is not finished and the welcome was not answered or was answered with Later, a line above the chat's input says how many steps are done and which is next, with Open Setup and Don't remind me.
<!-- end p2-onboarding -->
<!-- p2-live-ui -->
## Live routing in the dashboard

While a turn runs, the dashboard shows its route as it happens, and a finished turn replays the same way. The tab reads the router's live turns at `/api/plugins/polytropos/live` (see [Live routing](dev/live.md)), which the router writes only with `save_traces: true`. The page asks once a second while a turn runs and every 10 seconds otherwise, only while its browser tab is visible, and at once when it becomes visible again; one ask serves every part of the page.

- **Now.** The Overview's first card after what needs attention: each turn that runs, with what it does now, such as `Thinking on cerebras/qwen-3-235b in the cloud`, its seconds, its chat and its route map. When nothing runs, the last turn in one line, with Show its route.
- **The status dot.** While a turn runs, a ring beats around the dot in Hermes's sidebar, and its name and tooltip say what the newest turn does.
- **Routing log.** Under All, one row per turn of Hermes, newest first. A turn of several requests, such as one round of tools each, is one row, with the number of requests under its time. A turn that runs is on top and fills in live. The filters Local, Cloud, Fell back and Errors list single requests instead, each with its own time, tokens and duration, since only some requests of a turn may match. Each row names its chat by the title Hermes gave it, else "Untitled chat" with the session id in its tooltip, with the platform it came from; the link opens the chat in Hermes (`/chat?resume=<id>`). Enter or a click on a row opens its route map. Show older requests still pages by requests, 50 at a time.
- **Search the log.** The box above the log keeps the rows whose chat title, session id, platform, route, models (FreeLLMAPI's included) or reasons, such as `connection refused` or `UpstreamDown`, hold every word you type. It looks in the requests loaded so far; Show older requests loads more.
- **The route map.** A turn's way through its route, left to right: the route and how the turn got it; each model tried, where a model the router passed over or that failed bends away below the line with its reason; FreeLLMAPI's own attempts behind its `auto`, and what answered there: a model, FreeLLMAPI's cache, its replay of an earlier answer or a fusion of several models; the model that answers, which lights up at its first word; how long it thought and answered; and how the request ended, with its time and tokens. The stop that runs now beats and the line into it flows. A turn of several requests shows one request at a time, with buttons for the earlier and later ones. With reduced motion the map shows its final state without movement.
- **Hermes's Chat page.** A strip at the top with the chat's newest running turn: a small route map, what it does, its seconds and its chat. When nothing runs, the chat's last route in one line. A chat you resumed has its session in the address (`?resume=<id>`), so the strip shows that chat's turns; when Hermes goes on with it under a new session, as after it compressed the conversation, reload the page to follow it. A new chat has no such id, and Hermes does not tell a plugin which chat is on screen, so the strip shows this profile's newest turn of any chat, which with several chats at once can be another chat than the one you look at; it names its chat as the newest chat, and a short note beside it says so.
- **Hermes's Sessions page.** A strip with today's turns, the share a model on this machine answered, the failures and a link to the tab, since Hermes's own pages name only the model `auto`.

The chats' titles come from `/api/plugins/polytropos/sessions/titles?ids=<id>,<id>`: up to 100 session ids of letters, digits and `. _ : -`, 128 characters each, read from the profile's `state.db`, which it opens read-only. It answers `{"titles": {"<id>": "<title>"}}`, leaves out chats without a title, cuts a title at 120 characters, and answers HTTP 400 with `{"error": "..."}` for other ids. The format of everything above, for anything that builds on it, is in [Live UI](dev/live-ui.md).
<!-- end p2-live-ui -->
<!-- p2-local-models -->
## Local and cloud models

The tab's **Models** view shows the models this machine runs and the free cloud models FreeLLMAPI offers, with what the router does with each. The server side is `plugins/polytropos/localmodels.py` and `plugins/polytropos/actions_local_models.py`; [dev/local-models.md](dev/local-models.md) is the contract with the page.

### On this machine

Two runtimes are listed. Ollama stays the default: each local upstream with `runtime: ollama`, or Ollama's usual address `http://127.0.0.1:11434` when the router has none. Next to it the llama.cpp server that Hermes starts for its own local model, found through Hermes's `hermes_cli.local_runtime`. For each runtime the view says whether it is installed and answers, its version and address, which upstream the router uses it as and with which window, and which models are loaded now. Under it is the one step that makes it useful.

| State | What the view offers |
|---|---|
| Ollama is not installed | The install command to copy: `curl -fsSL https://ollama.com/install.sh \| sh` on Linux, `irm https://ollama.com/install.ps1 \| iex` on Windows, `hermes polytropos install --only ollama` on macOS |
| Ollama is installed and does not answer | On macOS, when Polytropos installed it, **Start Ollama and keep it running** (`ollama.start`). Elsewhere the command `ollama serve` to copy |
| Ollama answers and the router does not use it | **Use local Ollama models** (`ollama.add_local`), with a window of 8,192 to 131,072 tokens, 32,768 by default. An 8,192-token window serves short requests without tools only, and the view says so when you pick it |
| Hermes's llama.cpp server runs and the router does not use it | **Use Hermes's own local model** (`llamacpp.add_local`), with the window Hermes gives that model: the one its server granted, or for a model it has not loaded yet the one Hermes plans for it. A smaller window can be asked for, a larger one never, since the server refuses a longer prompt. When Polytropos cannot tell that window, it asks you to load the model in Hermes first |

Both add actions accept only an address on this machine. They write an upstream with `local: true`, its `runtime` and the window, and no `api_key_env`: the router hands Hermes's llama.cpp server the key Hermes keeps for it at request time, so `config.yaml` never holds that key. It hands that key only to an upstream at that server's own address; another llama.cpp server, on this machine or elsewhere, never gets it. A router section without `upstreams` gets FreeLLMAPI's upstream, its routes and its classifier written out too, because an `upstreams` section replaces the router's defaults. The model they pick goes first on the `simple` route: Hermes's loaded model, or the downloaded Ollama chat model with the best tool check that fits. They record their changes like setup does, so `uninstall` puts the settings back.

Each model shows its size, the memory its context takes at the upstream's window, whether it fits (see [Fit check](#fit-check); when it does not, the largest window that would), whether it is loaded, its tool check and the routes that hold it. The tool check says where it comes from: **Test tool calling** on this machine, else the published stack-canary matrix for the Ollama version. A chat model that fits and is on no route has **Add to route**, which puts it first on the route you pick and keeps the other routes as saved. **Delete** (`ollama.delete`) removes an Ollama model that nothing uses, after a confirmation. A model stays while a route holds it, while the router's classifier runs on it, or while memory recall searches by meaning with it (`plugins.hermes-memory-store.embedding_model` with `embeddings` on); the row says which. When Ollama answers and holds no chat model, the view offers a small one, `llama3.2:3b`, as a one-click download, unless the public matrix says it fails the tool check on that Ollama version.

A local upstream that a route uses with a `context_window` of 0 gets no requests: the router passes it over. The view says so above the list, with a button that sets a window of 32,768 tokens, and the router's section in Settings marks that field.

### Downloads

**Check the fit** reads the model from ollama.com's registry before anything downloads: its size from the manifest, and the numbers of its layers from the first 512 KiB of its weights file. From those it works out the memory the model's context takes at the window you pick, by default the one the router gives Ollama's models, and compares the model and its context with this machine's RAM. The verdict is one of these: it fits; it is tight, because it fits only once the loaded models are unloaded or with more free memory than now, or on Windows because it would take the RAM in use past the guard's limit; it will not fit, because it needs more than the RAM minus the 4.3 GB Polytropos keeps for the system; or it is unknown. When only its context is too large, the view names the largest window at which it fits and checks that window in one click. A model from another registry, such as `hf.co`, has no size before its download, so its fit is unknown; a weights file whose head does not give the layer numbers is judged on its size alone, and the text says its context adds to that. A model that will not fit gets no download button, only the command `ollama pull <model>` to run yourself. Otherwise **Download** (`ollama.pull`) asks first. The server checks the fit again at the same window and stops before the download when the model will not fit, then shows Ollama's progress lines, and at the end the fit from Ollama's own numbers. When that window is not the router's, the view and the download say so: Settings, Router changes the router's.

### In the cloud

The cloud part lists FreeLLMAPI's models that can answer now and those a route holds, and **Show all models** lists every one. Each model shows its provider, its window, marked when it is under 64,000 tokens, the least Hermes works with, whether it makes tool calls, FreeLLMAPI's status in words (ready, needs a key, exhausted, turned off), the routes that hold it and its last tool check, with **Test tool calling** for a ready one. A filter finds a model by name or provider. FreeLLMAPI's routers (`auto`, `auto:<chain>`, `fusion`) and its aliases (`claude-*-4-5`, its names for a free model, not Claude) are listed apart.

### Tool checks

**Test tool calling** runs the action `canary.run` with one model, which runs `hermes polytropos canary run --model <upstream>/<model>`. `--model` can be given more than once. It tests only those models, local ones too, whether a route holds them or not. Hermes's llama.cpp server gets the key Hermes keeps for it through the variable `POLYTROPOS_RUNTIME_KEY`, set for stack-canary alone, and only when the upstream's address is that server's. The results join the others in `openai-results.json`, and the router prefers a result from this machine to the published matrix.

### Routes in Settings

The route editor offers only models that can answer now: a local chat model that fits this machine, and a cloud model FreeLLMAPI calls ready. They come in groups: *On this machine*, *FreeLLMAPI's routers* and *Cloud models*, and last *Other upstreams*, with the models of an upstream neither list covers, such as one written into `config.yaml` by hand, offered as they are. With a `freellmapi` upstream the editor always offers `freellmapi/auto`, `freellmapi/auto:fast` (the fastest ready model, by FreeLLMAPI's measured speed) and `freellmapi/auto:smart` (the most capable), and explains them. A model that is on a route already and cannot answer stays there, marked with the reason. When the model lists cannot be read, the editor offers every model the router knows and says so. The up and down buttons keep the focus on the moved model and tell screen readers its new place. The row slides there unless the system asks for reduced motion.

### This machine in Settings

The section shows the RAM in use and the memory guard's verdict. Next to it is Hermes's own reading of memory pressure, from the gateway's heartbeat in Hermes 0.23 and later. It also shows the doctor's last sleep check, with its fix and a button that runs the doctor again. Hermes Desktop can keep the computer awake itself (Settings, Keep computer awake, While working); with that on, Polytropos's [Sleep hold](#sleep-hold) can stay off. Where the hold's tool is missing (`systemd-inhibit` on Linux, `caffeinate` on macOS), the section says that the switch does nothing there.

On Windows the guard's two limits are settings. Each is a whole percent of RAM in use from 50 to 99, and the first must be below the second.

| Key | Default | Meaning |
|---|---|---|
| `plugins.entries.polytropos.settings.guard_load_warning_pct` | `90` | From this share of RAM in use, local turns pause |
| `plugins.entries.polytropos.settings.guard_load_critical_pct` | `95` | From this share, a running local turn stops |

The settings refuse other values. A value written by hand that is out of range, or a pair out of order, counts as the defaults.

### Sleep check on Windows and Linux

The doctor's Sleep check also runs on Windows and Linux when the gateway runs in the background. On Windows that is Hermes's gateway script in `gateway-service`, or its Startup entry. The check reads `powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE`, in any language of Windows: it reads the values, not the labels. It gives a `warn` when the PC sleeps on power, with `powercfg /change standby-timeout-ac 0` as the fix, and only notes the timer on battery. On Linux that is a `hermes-gateway*.service` in `~/.config/systemd/user`. The check is `ok` when `sleep.target` and `suspend.target` are masked. It gives a `warn` when GNOME's idle action on power, or logind's `IdleAction`, suspends the machine, and names the command for you to run.

### Hermes's Models page

Hermes counts every request through the router as the model `auto`. The card on its Models page (slot `models:top`) says which models answered them, from the router's [daily tally](dev/tally.md), over 7, 30 or 90 days. It shows the local and cloud split, the five models that answered most, the requests no model took, and the model names Hermes asked for.

### Uninstall

`uninstall` puts back the router settings that the add actions wrote. On macOS the LaunchAgent `io.github.lil-clanky.polytropos.ollama.plist` that **Start Ollama** wrote serves every profile, as Ollama does. When no profile uses Ollama any more, uninstall stops that Ollama with `launchctl bootout` and deletes the file, before it deletes the Ollama that install put there. Models downloaded with **Download** stay in Ollama: delete them first if you want them gone.
<!-- end p2-local-models -->
<!-- p2-freellmapi-ui -->
## FreeLLMAPI in the dashboard

The tab's **FreeLLMAPI** view, where Quota was, is the one place for FreeLLMAPI. A link or bookmark to `?view=quota` opens it. The browser never talks to FreeLLMAPI and never holds a key: the dashboard's server does the asking, with the routes in [dev/freellmapi.md](dev/freellmapi.md).

- **Health.** One line on how FreeLLMAPI is, and one button for the thing to do. Connect fetches FreeLLMAPI's unified key through its own API and saves it as this profile's `FREELLMAPI_API_KEY`, without copy and paste; Connect again does the same after FreeLLMAPI refused the key; Use the unified key replaces a client key (`sk-cp-...`), with which turns work but quota and usage do not. Start FreeLLMAPI starts the service Polytropos runs or the desktop app, Restart restarts the service, Use port N follows a desktop app that moved, and on Windows Install from the Store opens the Store's own install, which asks you first. Where Polytropos cannot do it, the view shows the command to run. When no provider key works, Test the keys tests the failing ones at once and says what each test found. Below it, what else asks for something: FreeLLMAPI does not start when you sign in, its LAN access is on, its own Connect Hermes replaced the router as the default model, providers that log prompts are on, or an update waits.
- **Getting started.** FreeLLMAPI's three steps, a provider key, a test request and Connect. As in FreeLLMAPI's own dashboard, they go for good once FreeLLMAPI has a key and has served a request, or when you dismiss them; each profile keeps its own.
- **Providers.** How many providers have a key, the ones that do with their keys and an on and off switch, and a chip for each one without. A chip or a provider opens its key helper: where to sign up, the free tier and what trips people up, what the provider says it may do with your prompts (logs, trains, human review), the stored keys with a Test button each, the switch, and a field for a new key. The key goes to FreeLLMAPI through the dashboard's server, and FreeLLMAPI tests it at once. The field clears when you send it, and the page never shows the key again. Turning on a provider that logs or trains on prompts asks first, and the view never turns on Kilo, AI Horde or OVH by itself. FreeLLMAPI's offer of the providers that need no key can be accepted one by one, all at once, or dismissed.
- **Quota outlook.** Each pool FreeLLMAPI counts, in requests, tokens, credits or Neurons, with what is left, how it resets (a fixed schedule, a rolling window, a steady refill, or the provider's own reset time) and when it may run out, in FreeLLMAPI's words. A balance FreeLLMAPI does not know shows as unknown, never as 0. As FreeLLMAPI does, a pool that refills within the hour is not rated, and an empty pool whose reset has passed needs a fresh reading rather than being exhausted. Above the pools, how many providers are healthy or rate limited, and how much of each provider's requests is left. Token, credit and Neuron pools need FreeLLMAPI's dashboard session, see below.
- **This month.** Requests and tokens per provider since the first of the month, and the caps set on keys.
- **Service.** How FreeLLMAPI runs here, its release and pin, the address, on Windows which app and whether it starts at sign-in, the dashboard account of a managed install, the last lines of its log and the command that shows more. The same card is on Hermes's Logs page, and on the Overview while FreeLLMAPI is down or unhealthy.

The key helper and the extra pools need a session in FreeLLMAPI's dashboard. The desktop app hands one to Polytropos on this machine, and a managed install signs in with the account it created. Otherwise the view asks once for FreeLLMAPI's dashboard email and password; they go to FreeLLMAPI only, and the session stays in the dashboard's server for FreeLLMAPI's 30 days. FreeLLMAPI's own dashboard answers only on the machine that runs it, so from another device the view says so instead of linking to it.

Hermes's Keys page gets a **FreeLLMAPI key** card: whether `FREELLMAPI_API_KEY` is set and accepted, Connect when it is missing or refused, and Check again, which checks FreeLLMAPI anew rather than repeating the last check. While FreeLLMAPI is down or refuses the key, a short banner above every page says that cloud turns fail, and when the memory guard has paused local turns as well, that nothing can answer now. Dismiss hides it for this outage and profile until the browser tab closes; a new outage shows again, and it never shows while all is well. When a provider's free quota runs low or may run out within the hour, a notice says so once, on whatever page is open, and stays quiet about that pool for six hours.
<!-- end p2-freellmapi-ui -->
<!-- p2-rtk-graphify -->
## Token savers: rtk and graphify

The dashboard's Token savers view (`?view=savers`) shows what rtk and graphify save, and has their switches. `docs/dev/rtk-graphify.md` has the routes and actions.

rtk: the tokens it cut from the agent's command output in the last 7, 30 or 90 UTC days and in all the history it keeps, with their scope, how long those commands ran, and on request the same per project folder. The tokens are rtk's estimate, about four characters of output a token, not tokens a provider counts or bills. rtk counts every agent on the machine in one file; **Count this profile apart** sets `RTK_DB_PATH` in the profile's `.env`, so rtk counts the agent's commands in `<HERMES_HOME>/plugin-data/polytropos/rtk-history.db` from the gateway's next restart. A warning shows when the agent ran at least three commands in the last 24 hours that rtk rewrites and rtk recorded none on those days: its Hermes plugin then is not rewriting them, and the warning names the likely cause. Next to the numbers: rtk's Hermes plugin on or off in this profile (Hermes's own switch, run for the profile on screen as on the Parts card, or the `hermes -p <profile> plugins enable rtk-rewrite` command on a Hermes before 0.23.2), the days of history rtk keeps, the commands it leaves alone, and whether its telemetry sends anything (rtk sends only when it is on and you agreed, and `RTK_TELEMETRY_DISABLED=1` stops it). Those settings live in rtk's `config.toml` and count for every agent and profile on the machine. rtk ignores that whole file while a `[tracking]`, `[display]`, `[filters]`, `[telemetry]` or `[limits]` table lacks a value; **Complete rtk's settings** adds rtk's own defaults.

graphify: graphify's version against the one Polytropos pins, its skill in this profile and how often Hermes used it, and each project Hermes knows (its projects, the terminal's working folder, the repositories it found and the folders its sessions ran in) with its graph's size, how sure its links are, when it was built, how many commits it is behind and what building it cost. **Build the graph** runs `graphify update`, which reads the code only: no model, no cost. It writes the folder `graphify-out/` in the project, which uninstall leaves. When documents changed, the view says that only the graphify skill's `--update` rebuilds them, with the agent's model. **Keep fresh on commit** installs graphify's git hooks in the repository, also for a project deep in one, after it asks; the off button removes them and keeps your own hook lines. **Add the hint for Hermes** adds a marked section that tells the agent to ask the graph first, to the instructions file Hermes reads in that project (`AGENTS.md`, or its `CLAUDE.md`, `.hermes.md` or `.cursorrules`). **Turn on the query log** sets `GRAPHIFY_QUERY_LOG` in the profile's `.env`, so graphify writes the agent's queries to a file in the profile; the view shows counts per kind only, never the questions. **Show the report** shows graphify's `GRAPH_REPORT.md` as text. **Show the graph** draws the project's 1,500 best connected nodes; choosing one shows what it links to.

Hermes's Analytics page gets a second card, Polytropos tokens: rtk's estimate and the share of output it cut, the tokens of the router's requests on this machine and to cloud models, and how many queries graphify answered, in tokens, never in money. The status bar menu of Hermes Desktop gets an rtk line.

Uninstall puts back every change these switches made to `.env` and `config.toml`, takes the hint's section out of the instructions file, whatever else changed in it, and runs `graphify hook uninstall` in each repository where Keep fresh on commit turned the hooks on (a hook that was on before stays), or names the repository when graphify is gone. The doctor's warning that rtk is not on PATH now comes with a command that adds `~/.local/bin` to the user's PATH once, and the full doctor run tells whether rtk rewrote the agent's commands lately.
<!-- end p2-rtk-graphify -->
<!-- p2-polymetis-ui -->
## The Polymetis view

The tab's Polymetis view, which was called Skills, shows what Polymetis does in this profile and changes it. It reads
Polymetis's own code and files, so its numbers are those of `hermes polymetis report`. Its text is English; numbers
and dates follow the dashboard's language.

**On and off.** The top says whether Hermes loads Polymetis in this profile, with a button that runs Hermes's own
`hermes plugins enable polymetis` or `disable`. Either one loads or unloads it in the running gateway at once; a chat
open in a terminal (CLI or TUI) keeps its state until it starts again. Its settings and its log stay.

**The modes.** Each mode says what it changes, for which models and from when:

| Mode | What it changes | From |
|---|---|---|
| Watch | Nothing a model gets: Polymetis ranks the skills, gives each session a level and logs it | the next turn |
| Tips | A hint in the user's message naming up to `max_tips` skills that score at least `min_score`. Every model gets it; a local request that smaller local requests shape drops it | the next turn |
| Smaller local requests | A request the Polytropos router sends to a local model keeps only `local_tools`, `skill_view` and the session's own skills (lean), or no skill index (none). Cloud models get Hermes's request as it is. It needs the router as the profile's model; the view says when it is not | the next turn; a running session keeps its level |
| Experiment | A share of new sessions runs without skills, for every model | the gateway's next load of the plugin |

The facts below say which Polymetis the gateway runs and since when, whether the log is on, the open sessions, and
the skill index. Problems with the settings, as Polymetis reads them and as the running processes found them, come
with their fix: a button, a command to copy, or the way to Settings. An end date of the experiment without quotes
makes every new session fail; the view's fix saves it as a string.

**The experiment.** Set a share of new sessions (1 to 100 percent) and a last day, or none to run until you stop it,
and press Start the experiment. A running gateway starts it at its next load of the plugin: Start now asks Hermes to
load the gateway's plugins again. Running sessions keep going without a group; a chat open in a terminal starts it at
its next start. Stop ends it from the next turn. The view shows the sessions open in each group and the report's
comparison: tool errors, corrections, repeats, failed turns and tokens per turn, for both groups. After a stop, the
gateway still copies each request until it loads Polymetis again; a restart ends that. When Polymetis refuses the
experiment's values, such as a share above 100 percent, the view says so and why: none runs until you save a share
and a last day again, or stop it.

**Decisions.** Each turn as Polymetis decided it, newest first, with the turns that run now; filter them by days,
platform, level, tip, loaded skills, outcome and group, and page back with Show older decisions. Open one to read why
the session has its level, how each candidate scored against `min_score` and why it is or is not in the tip, what the
local request kept, the models that answered, the turn's tokens, tools and outcome, the settings it ran with, and its
requests in the routing log with their route. A request among the routing log's newest 50 opens there.

**Skills.** Every skill Hermes has in this profile, and each name pinned or blocked, with how often it was a
candidate, tipped, would have been tipped and loaded, its last scores and when a turn last loaded it. Pin and Block
save at once. Turn off in Hermes and Turn on in Hermes change the skill for this profile, as Hermes's Skills page
does; Hermes keeps its essential skills on, and the table says so. Show SKILL.md shows the skill's file. A pin of a
skill Hermes has off or lacks, or of a blocked skill, has no effect, and the table says so.

**Try a message.** Type a message to see the skills ranked as at a turn, the level a new session would get, the tip,
and the scale of the scores, with the saved `min_score` and `max_tips` or values to try. The message goes only to the
dashboard's server, which ranks it with Polymetis's code and keeps nothing.

**The report.** The numbers of `hermes polymetis report` for 7, 30 or 90 days: chats and turns, the tips sent and the
tips not sent apart, levels per chat and why, platforms, the skills loaded most, local requests, tokens per turn by
level, outcomes, turns per day, and each turn's best score against `min_score`. The skills no turn loaded (once the
log covers 14 days) each get Turn off in Hermes, which takes the skill out of the index Hermes sends to every model,
with Undo, and Block in Polymetis, which only stops Polymetis ranking and tipping it. Hermes keeps its essential skills
on.

**Polymetis's files.** Where Polymetis keeps its log, status and skill index, their sizes, and Clear the decision log,
which asks first and cannot be undone.

Not installed, the view offers Install Polymetis, which runs `hermes plugins install Lil-Clanky/polymetis --enable`.

An older Polymetis lacks the experiment's comparison, the report of its own and the turn ids that match the routing
log, and the view says how to update it. After a pack install, a newer Polymetis comes with the pack of a newer
Polytropos release (`hermes plugins pack install --force`), as for the other plugins of the pack, because the pack
pins it and `hermes plugins update` leaves a pinned plugin as it is. After `hermes plugins install`, it is
`hermes plugins update polymetis`. When Polytropos cannot read Polymetis's code, the view and the doctor offer
`hermes plugins install Lil-Clanky/polymetis --force`, which installs the same commit again.

### Settings, Polymetis

Settings, Polymetis holds the same settings with what each changes and from when. A level per platform lists the
platforms Hermes knows, with its labels, and changes requests only while smaller local requests are on. `local_tools`
cannot be empty: without a tool, a local model at lean or none can only answer in text. When each setting counts:

| Setting | Counts from |
|---|---|
| `apply`, `log`, `max_tips`, `block`, `local_tools` | the next turn |
| `min_score` | tips from the next turn, levels from the next session |
| `pin` | ranking from the next turn, the lean local request from the next session |
| `platform_levels` | the next session |
| `ablation` | the next load of the plugin; its end from the next turn |

### Elsewhere

The Overview has a Polymetis card: on or off, the mode, the last decision, the experiment and the problems. On
Hermes's Skills page, the card at the top turns Polymetis on and off and sets its modes and levels per platform at
once, and a card at the bottom (`skills:bottom`) lists the skills no turn loaded. `hermes polytropos status` has a
line on Polymetis, and the doctor checks that it is on, that its settings and log folder are fine, that smaller local
requests can work, and whether an experiment waits for a load of the plugin.
<!-- end p2-polymetis-ui -->
<!-- p2-ponytail -->
## The Ponytail view

The dashboard tab has a view **Ponytail** (`/polytropos?view=ponytail`), laid out like the board of [ponytail](https://github.com/DietrichGebert/ponytail)'s band in Claude Code, for the profile the dashboard shows. It reads Hermes's session store, `state.db` in the profile, read-only for each request, as Hermes's own dashboard pages do. [dev/ponytail.md](dev/ponytail.md) is the contract.

### The board

| Part | What it shows |
|---|---|
| Period and project | 7 days, 30 days, 90 days or a year, and all projects or one. A project is the working folder of a chat, its git root when Hermes knows it. The six with the most busy time have a colour; the rest are other projects. |
| Chats, busy time, cost, tokens | Each with its line per day and the change against the same number of days before. A chat is a Hermes session with the sessions that carry it on: the one after a context compression, and the sessions of its subagents and tools. Busy time is the agent's time from your message to its last reply before your next one, at most two hours a turn. |
| Per day | A bar per day, split by project, for the measure you pick. **Show as a table** lists the same numbers per active day, newest first. |
| Chats list | The chats of the period with their busy time, cost, tokens in and out, turns, ponytail's level, the tests after the last change, the callers left open, and reuse. Search filters by title, project, model and platform. |
| Activity | Busy time per day over the last 12 weeks as a honeycomb, the active days and the streak of active days in a row up to today (or yesterday while today has none yet), and the busiest day, the longest chat and the averages. **Show as a table** lists the active days with their busy time. |
| Level per chat | ponytail's level per chat (off, lite, full or ultra), read from the marker ponytail writes into the messages it changes. A chat without a marker is "no marker". |
| Claude Code | Only when ponytail's band in Claude Code has written its files to `~/.config/ponytail/band/` (`$XDG_CONFIG_HOME/ponytail/band/` when that is set; also `~/.config` on Windows). Read only, labelled as Claude Code, and never mixed into Hermes's numbers. A file that cannot be read as a band file is counted, and the lane says its sessions are missing. |

Cost is $0 for turns that FreeLLMAPI or Ollama answered and for turns a plan includes. Otherwise it is the cost Hermes recorded, marked "about" when Hermes estimated it; a total with an estimate in it is "about" too, and the cost number says how many sessions are estimated. A turn without a recorded price has no price, and the board says how many there are; it never makes one up. Tokens and cost count on the day their session started, because Hermes keeps them per session. A message that a rewind, an edit or a regenerate replaced does not count, as in Hermes.

**Share card.** **Share card** opens an image of the project and period on screen, as ponytail's board makes one: busy time, cost, tokens, chats and busy time per day, in the theme's colours. **Save PNG** and **Save SVG** download it. It names the project and no chat.

**Tests and reuse.** The polytropos plugin's `post_tool_call` hook counts what ponytail's band counts in Claude Code, with ponytail's own rules: a terminal command that runs tests, with its exit status and its passed and failed counts, and each `write_file` or `patch` of a code file in a git project. Tests shows the last run after the last change: passed, failed, stale (code changed after it) or not run. A test command that was denied, waits for approval or that the terminal refused is no run. Reuse is the share of the functions a chat's changes used that the project already had, against the ones it defined; it needs at least three names. **Callers open** counts, as ponytail's band does, the lines that still call a function the chat removed or renamed and that nothing defines again; it goes back to 0 once the chat fixes them. The hook writes `plugin-data/polytropos/ponytail-ledger.jsonl` in the profile: times, session ids, exit status, counts, and 12-character hashes of function names. It never stores command output, file content or file paths. The file moves to `.1` past 1 MB, so the two stay under about 2 MB. Git runs on a thread of its own, so a tool call never waits for it.

### The ponytail card

- **Installed.** ponytail's version and commit against the pin in `versions.lock`, and who installed it: Polytropos (recorded, so `uninstall` removes it), Hermes's installer, or neither. When it is missing, the doctor's fix installs it.
- **On or off.** Whether Hermes loads ponytail in this profile: Hermes loads a plugin only when `plugins.enabled` in `config.yaml` lists it. When the dashboard runs this profile, **Turn on** or **Turn off** uses Hermes's own plugin switch; restart Hermes so running chats follow. Hermes's switch changes the profile the dashboard was started with, so for another profile the card gives the command instead, such as `hermes -p work plugins enable ponytail`.
- **Default level.** The level for new turns, with a switch for off, lite, full and ultra. The switch runs the action `ponytail.set_level`, which writes `defaultMode` into ponytail's `config.json` (`$XDG_CONFIG_HOME/ponytail/`, `%APPDATA%\ponytail\` on Windows, or `~/.config/ponytail/`), keeps the file's other keys, and records the change, so `hermes polytropos uninstall` puts the old value back. The file is per user of the computer: the level also changes for ponytail in Claude Code, in Codex and in every Hermes profile. Chats pick it up from their next turn without a restart; a Hermes process where someone typed `/ponytail <level>` keeps that level for all its chats until it restarts. When `PONYTAIL_DEFAULT_MODE` is set, in the profile's `.env` or, for the profile the dashboard was started with, in the environment of the dashboard's process, it wins over the file: the card says "Overridden by environment" with where it is set, and the switch is off. When the server does not offer the action, the switch gives the command to type in a chat instead.
- **Added to each turn.** What ponytail adds to every turn at each level, measured on its installed rules, in characters and about tokens.
- **Local models.** "Left out on N local requests today": the requests to a local model that went without ponytail's rules (a turn with tool calls makes several), with the router's setting `ponytail_local` (`strip`, the default, or `keep`) to change it. The router counts these requests only while its routing log is on (`save_traces`). See [Ponytail and local models](#ponytail-and-local-models).
- **Platforms.** Per platform (CLI, Telegram, WhatsApp and the others) the chats of the last 30 days, and how many got ponytail's rules.
- **Commands.** ponytail's commands in Hermes with what they do.
- **Benchmark.** ponytail's published benchmark, Claude Code + Opus 5.5, labelled as a benchmark with a link to its numbers. The board shows no saving per repository, because nothing measures one.
- **Doctor.** The doctor's ponytail findings, each with its fix: an action the server runs, or a command to copy. A ponytail folder that neither Hermes nor Polytropos recorded, and a ponytail that Hermes recorded at another commit than the pin, get `hermes plugins remove ponytail` and then `hermes polytropos install --only ponytail`. The doctor's info line names the level, where it comes from and about 700 tokens a turn.

### Shortcut debt and reviews

For this profile's projects in Hermes (the projects of its Desktop sidebar, from `projects.db` in the profile, not the archived ones) and the git projects that its chats worked in over the last 90 days, the eight with the most chats, the view lists the comments that mark a deliberate shortcut, as ponytail's `/ponytail-debt` does: `git grep --no-index --exclude-standard -nE '(#|//|/[*]) ?(shortcut|ponytail):'`, so ignored and binary files are skipped. A project in Hermes shows under its name. No model reads the code, and only the text after the marker reaches the page. Each row is a prompt to copy into a chat in that project, `Fix the shortcut at <file>:<line>`, with the limit and the upgrade path of the convention `shortcut: <the limit>, <when to upgrade>`, and "no trigger" when the comment says neither when nor to what. The count per project and day is kept 90 days in `plugin-data/polytropos/ponytail-debt.json` for the trend. A scan is kept five minutes; Scan again scans now. The marker word can be one of your own (letters, digits, `_` or `-`), kept in `plugin-data/polytropos/ponytail.json`. Below each project are the last `/ponytail-review` and `/ponytail-audit` of the last year in a chat in that project, with their verdict line and counts, read from the answer as well as its form allows, a link that opens that chat, and the command to run it again. The dashboard's chat is a terminal, so the command is copied, not sent; for a project without one, pick its folder as the chat's workspace first.

### The band in Hermes Desktop

Above the chat input, Hermes Desktop shows a ponytail band for that chat: buttons for the four levels with the chat's level pressed (or the default, marked so) and the words "all chats", the tokens in and out of the profile's chats active today, the chat's last test run and the callers it left open, and Review and Audit. A button sends `/ponytail <level>`, `/ponytail-review` or `/ponytail-audit` to that chat as if you typed it. A level picked so applies to every chat of that Hermes process until it restarts, as `/ponytail <level>` typed by hand does, and the band says so after the click. The band sits under the setup banner and above the route. While ponytail is installed but turned off in the profile, the band says so in one line, with how to turn it on. The band shows nothing while ponytail is not installed or the Polytropos API is not loaded.
<!-- end p2-ponytail -->
<!-- p2-memory-ui -->
## The Memory view

The Memory view of the Polytropos tab shows what Holographic remembers and the notes folder together, and asks you what Holographic cannot settle alone. It stays behind the dashboard's login, and nothing on it shares or exports the text of a fact.

- **Memory.** The provider, how many facts it holds and how many of them ended, the recall budget, whether cloud models get recalled memory, and search by meaning as it really is: off, on with a model that answers, on but failing (with the reason Holographic logged), or on with a model that is missing (with the `ollama pull` command to copy). Facts that look like a secret or an instruction are only counted, and Forget these deletes them after you confirm. Without a memory provider, Set up memory does what `hermes polytropos install --only memory` does, after it says what it changes. Dates and numbers follow Hermes's language.
- **Needs your answer.** Two facts that contradict each other, with the one recall puts first: say which no longer holds, and Holographic ends it. It leaves recall and stays in the fact's history. Then the nightly review's questions: two facts that look the same (Merge them), a fact against a `MEMORY.md` entry (remove the entry, or end the fact), an entry no chat mentioned for a while (remove it, or leave it), and writes that wait for your approval in Hermes (type `/memory pending` in a chat). Ending a fact, a merge and a removal ask first: the page cannot undo them.
- **This week.** What Holographic stored, corrected, confirmed, ended, merged and forgot, day by day, and when the nightly review ran.
- **Always in the prompt.** How much of its character limit `MEMORY.md` and `USER.md` each use, and their entries with Edit and Remove. An entry that looks like a secret shows masked, with its file and line, and Mask the secret replaces the secret in the file with Hermes's redaction. Every change asks first, because these files go to every model.
- **Memory graph.** Facts, people, topics, notes, missing notes and tags in one graph. A fact links to the names in it, names that share facts link to each other, and a note links to the notes it names and to the name it is about. Contradictions, near repeats and open merge questions have lines of their own. A name in more than 40 links is a hub, which Holographic's graph recall never goes through. Filter by kind, ended facts, weak trust, this week and store; typing lights what matches, and Search all facts asks the store. Merged copies, off at first, are the facts Holographic merged into others: they show faded, with a line to the fact they became part of. Picking another store or loading more keeps your filters and your search. The List tab shows the same items as rows, for the keyboard and screen readers. Select an item for its details: a fact's whole text, trust, recalls, dates and history with Correct, Confirm it holds, Forget and its contradictions; a name's facts, the names it shares facts with and its notes, and when the graph did not load its facts, Load more and a search for its name; a note's links and its text.
- **Notes folder.** How many notes there are, when qmd last indexed them, and Index the notes again, with qmd's own output, and its exit code when it fails. Without a folder, or for another one, it lists the vaults Obsidian knows on this machine (from Obsidian's own `obsidian.json`), and Use this notes folder runs `hermes polytropos vault` for the one you pick (the `memory.vault` action, which takes the vault's id from `notes_folders` in `GET /memory`, never a path). Any other folder takes the command the card shows, `hermes polytropos vault <folder>`. Only the folder changes; restart the gateway afterwards.

The Memory section of the settings adds **Recall along shared names**, Holographic's `graph_expansion`. It counts once Hermes, and a running gateway, start again.

Hermes Desktop shows the same graph in a **Memory graph** pane, folded at the right edge beside the chat until you open it. While it shows, it asks every 10 seconds, so a fact the agent stores appears within seconds, marked new. Correcting and forgetting stay in the web dashboard.
<!-- end p2-memory-ui -->
<!-- p2-parts -->
## Parts, updates and the doctor in the tab

The tab has a **Parts** view and a **Doctor** view, the Overview lists the companions, and Hermes's Plugins page gets a card **Polytropos parts** (slot `plugins:top`).

**Parts** has a card for every part, grouped by kind. A card says what the part does, its state in a word, the installed version against the pin, its scope (this profile, every profile of this user, or the machine) and where it lives: Hermes's Plugins or MCP page, FreeLLMAPI's address, or the program's path. It has the part's actions and links to the views with its settings or data. The pack's plugins that this profile has, Polymetis, ponytail, superpowers, whatsapp-human-pace and rtk's plugin `rtk-rewrite`, can be turned on and off through Hermes's own switch, from Hermes 0.23.2 on; turning one off asks first. A running gateway keeps a plugin it loaded until it restarts. Polytropos, its router, Holographic and context7 are switched where Hermes manages them.

**Updates.** Check for updates asks GitHub, npm and PyPI once, and its answer counts for a day. The card names each newer release with a link to its notes, and the Hermes release that runs the dashboard. Hermes updates the pack's plugins itself, on its Plugins page or with `hermes plugins update`, and each plugin's card says how that plugin moves; Polytropos's buttons move the programs and FreeLLMAPI to the versions it pins. When the router's trace lines show that the chats still run older router code than the files hold, the view says so with Restart gateway. That uses Hermes's own restart and its question, and on a Hermes without it the view shows `hermes gateway restart` to copy. A restart interrupts the chats that are running.

**stack-canary.** The verdicts behind the router's choice of a model for a tool turn: stack-canary's own runs on the cloud models in the routes (Test the cloud models, which uses some of their free quota), and the published matrix for the local Ollama models, check by check, at the installed Ollama version, with the Ollama versions where a failing model passes. Download the newest verdicts fetches the matrix now, also within the hour after a failed download.

**whatsapp-human-pace.** Holding replies on or off, the shortest and the longest delay in seconds (0 to 86400), and whether replies are made to read like a person's. A save writes the plugin's `settings.json` as `/pace` does, and the gateway reads it at the next message. The disclosure shows as `config.yaml` sets it. The waiting chats show as numbers only: the dashboard never shows the messages. Only the gateway holds the waiting chats, so to answer them now, send `/pace now` in a chat the gateway serves on another platform than WhatsApp. Texts held by a gateway that has stopped since show as such: the plugin sends each chat's texts along with that chat's next message, and `/pace now` does not release them.

**The optional programs.** What install added to the profile, such as a skill or the context7 MCP entry; whether context7's entry has an API key, without showing it (without one, add `CONTEXT7_API_KEY` to the entry's env on Hermes's MCP page); how much disk qmd's models take, which qmd keeps loaded while it runs; and that OpenCode keeps its own copy of FreeLLMAPI's key, with the `setup-opencode` command that gives it the current key. When the router reaches FreeLLMAPI at an address with a user name, password or query, which can hold a key, the page leaves that address out and says how to run the command instead. Polytropos never reads OpenCode's auth file.

**Doctor** shows every check of the last run, grouped by part, worst first, each fix as a button for an action Polytropos runs here or as a command to copy. Run the doctor runs every check. Check a part again runs only the checks that report on that part and puts their results in place of the old ones; the run keeps its time. It runs in the dashboard's process, so a check that reads an environment variable, such as ponytail's `PONYTAIL_DEFAULT_MODE`, reads the dashboard's; the full run reads the profile's. Run the doctor waits while a part is checked again. The run's output and exit code are in a folded block, which is open when the run stopped before it saved results.

The routes are `parts/details`, `parts/pace` (`PUT`) and `parts/doctor`, and the actions `parts.enable`, `parts.disable`, `doctor.part` and `canary.refresh`; [dev/parts.md](dev/parts.md) has their fields.
<!-- end p2-parts -->
<!-- p2-achievements -->
## Achievements

The tab's **Achievements** view, `/polytropos?view=achievements`, shows badges and a level for the profile the dashboard shows. They are counted only from what was recorded for that profile: the router's daily tally, its routing log (the trace lines that name this profile, so those of router 0.4.0 and later), rtk's ledger and the graphify graphs of the profile's projects. Nothing is estimated. Tokens count only when a model counted them itself, `auto` is a choice and not a model, and a request through FreeLLMAPI counts toward a provider only when FreeLLMAPI named it. The router counts only in a profile where it is installed. With `save_traces: false` the router records nothing, so nothing new counts; the view says so and the unlocks so far stay.

The routing log is shared by all profiles and keeps about 10 MB before it rotates. Open Weights Pilgrim, Free Lunch and Fallback Survivor count from the router's daily tally, which keeps each day's local chats (as short hashes), FreeLLMAPI's tokens and rescued requests, so a request counts also when its line rotated out of the routing log before anyone looked.

### Badges

Each badge has Hermes's five tiers, Copper, Silver, Gold, Diamond and Olympian, each at a larger count. A badge's card shows its highest tier, the count that unlocks the next one, how far it is, and under **What counts** every tier with the day it was unlocked.

| Badge | Category | Counts | Copper, Silver, Gold, Diamond, Olympian |
|---|---|---|---|
| Open Weights Pilgrim | Model Lore | chats in which a model on this machine answered | 1, 3, 10, 30, 100 |
| Five-Model Flight | Model Lore | different models that answered | 5, 10, 20, 40, 80 |
| Multi-Model Mage | Model Lore | different models that answered | 10, 20, 40, 80, 160 |
| Provider Polyglot | Model Lore | providers whose models answered | 2, 3, 5, 8, 12 |
| Quota Saver | On This Machine | requests a model on this machine answered | 1, 100, 1,000, 10,000, 100,000 |
| Home-Grown Tokens | On This Machine | tokens that models on this machine counted | 10 thousand to 100 million, times 10 per tier |
| Unbroken Hearth | On This Machine | the longest run of requests in a row that models on this machine answered | 10, 50, 250, 1,000, 5,000 |
| Home Majority | On This Machine | the longest run of days in a row on which models on this machine answered at least half of the requests | 2, 7, 30, 90, 365 |
| Free Lunch | Routing | tokens that FreeLLMAPI's providers counted | 10 thousand to 100 million, times 10 per tier |
| Many Ways | Routing | requests for the model `local`, `cloud` or a route's name instead of `auto` | 1, 25, 250, 2,500, 25,000 |
| Fallback Survivor | Routing | requests that another model answered after one failed, when the router or FreeLLMAPI went on to the next; a first answer the router kept because no other model answered does not count | 1, 25, 250, 2,500, 25,000 |
| Long Voyage | Routing | days on which the router answered a request | 1, 7, 30, 100, 365 |
| Steady Course | Routing | the longest run of days in a row on which the router answered a request | 3, 7, 30, 90, 365 |
| Privacy Keeper | Privacy and Thrift | requests to a cloud model that left stored memories out | 1, 50, 500, 5,000, 50,000 |
| Lean Ponytail | Privacy and Thrift | requests to a local model that left ponytail's rules out | 1, 100, 1,000, 10,000, 100,000 |
| Output Trimmer | Privacy and Thrift | tokens that rtk's ledger says it saved | 10 thousand to 100 million, times 10 per tier |
| Mapmaker | Privacy and Thrift | projects whose graphify graph Polytropos saw built at the project's latest commit | 1, 2, 4, 8, 16 |

The four Model Lore badges are Hermes's own, with its names and tiers. Hermes's Achievements page reads its session records, where every turn the router answers runs on the model `auto`, so it keeps them locked. Polytropos counts them from the models that really answered. Output Trimmer reads the profile's own rtk ledger when its `.env` names `RTK_DB_PATH`, which **Count this profile apart** in the **Token savers** view sets, and otherwise rtk's ledger for the whole machine, where every program that runs its commands through rtk counts; its card says which. Mapmaker reads the projects of the **Token savers** view at most every 10 minutes: a project counts once its graph is at its latest commit, and stays counted when the graph falls behind later.

### Levels

Requests earn XP: 3 for each request a model on this machine answered, 1 for each request a cloud model answered, and 1 for each request to a cloud model that left stored memories out. Each level needs more XP than the one before: level 2 starts at 50 XP, level 5 at 1,600, level 10 at 12,150 and level 20 at 78,678. Each level has a rank, from Deckhand at level 1 to Polytropos at level 20. The view shows the level, the rank, the XP to the next level, and how XP is earned.

Beside the level, the view shows the streak, the days in a row up to today on which the router answered a request (today counts once it has one, and does not end the streak before it is over), the longest streak, and the active days among the last 84, as ponytail's board counts them.

### Unlocks

An unlock is a badge's tier or a level. Polytropos keeps them with their time in `$HERMES_HOME/plugin-data/polytropos/achievements.json`, with the counts so far: each tally day goes into the file once it is two days old, and every count keeps the highest value it showed. So no unlock, level or count goes back when the tally drops old days, the routing log rotates, or a new machine starts without the tally; a card never shows a count below a tier it unlocked. A tier reached before the file was started over shows no date. The file holds no message text and no keys; it keeps a chat only as a short hash of its session id, to count each chat once. Uninstall leaves the file, `hermes polytropos purge` deletes it, and `hermes backup` takes it along. A file that cannot be read is moved aside as `achievements.json.broken-<time>`, and counting starts over from what the tally and the routing log still hold.

Nothing counts in the background: the dashboard asks once a minute while its browser tab is visible, and Hermes Desktop at most once a minute while its window is visible. The first look takes in the past quietly. After that, each new unlock shows once:

- In the web dashboard, on any page: a toast such as "Unlocked: Quota Saver, Silver" or "Level 4 reached: Rigger", and the badge rising at the top right for a moment. When the system asks for reduced motion, the toast shows without the badge.
- In Hermes Desktop: a notice, "Polytropos: achievement unlocked" or "Polytropos: level up".

When several unlocks arrive together, one toast names the newest and how many more came with it. An unlock that one of them showed is not shown again by the other, or by another browser tab, unless both looked within the same 20 seconds.

### Share cards

Each unlocked badge in the view has a **Share** button. It draws the badge as an image of 1200 by 630 pixels, the size of Hermes's own share cards and the one social sites show whole, in the dashboard's colours: the badge's icon in its tier's colour, its name, tier, count and description, and the level. **Download PNG** saves it, and **Copy image** puts it on the clipboard where the browser allows that (on `https` or `localhost`). The image is drawn in the browser and goes nowhere else; there is no share link.

### On Hermes's Achievements page

Hermes's own Achievements page gets a **Polytropos** section above its list, with the four Model Lore badges as Polytropos counts them, the level and a link to the view. It is not shown in a profile without the router where nothing was unlocked.

The routes are `GET /api/plugins/polytropos/achievements` and `POST /api/plugins/polytropos/achievements/seen`, which takes `{"n": <the number of the newest unlock shown>}`. [docs/dev/achievements.md](dev/achievements.md) lists every field.
<!-- end p2-achievements -->
<!-- p2-desktop -->
## Hermes Desktop

Hermes's desktop app does not show the web dashboard's tabs. Polytropos brings a part of its own for it, `plugins/polytropos/desktop/plugin.js`, which the app copies from the installed plugin. It stays off until you turn it on under Capabilities, Plugins. A new or updated version shows after a restart of the app, Rescan on that page, or Reload desktop plugins in the command palette. It asks the same server side as the web dashboard, so the `polytropos` plugin must be enabled in the profile the app shows; otherwise it says `Polytropos not loaded` and gives the command that enables it. It follows the profile the app shows, and never sees a key.

- **The route above the input.** While a turn runs on the router, a line right above the input draws its steps from left to right: the route, the models it passed over (dashed), failed tries (red) and the model that answers, green on this machine and in the app's accent colour in the cloud. When the steps are wider than the input, the line scrolls to the newest one. A screen reader hears each step in words. Four seconds after the turn ends, the line folds to a summary such as `Polytropos: qwen3:8b · local · 2.4 s · 1.2k in · 300 out`, which stays until the next turn or until you close it. Each input follows its own chat, so a split view shows the route of each chat.
- **The status bar.** On the right of the status bar, what the router does while a turn runs, such as `Polytropos: Trying qwen3:8b`, and otherwise the overall state with today's local share, such as `Polytropos ok · 80% local today`, or the worst problem by name, such as `FreeLLMAPI down`. Its menu has what the router does now, the health checks, today's split, the last route and the two free quota pools with the least left, and the items Open Polytropos, Open the routing log and Run Polytropos doctor. A right-click on the status bar hides it.
- **The page.** The row Polytropos in the sidebar opens a page with six views. **Now** shows the turns of the last 10 minutes with their routes. **Overview** shows the health, what needs attention with a button for its fix or a command to copy, today's requests, the doctor's last run and the versions. **Routing log** shows the router's requests, 30 at a time, each with its route when you open it. **Models** shows where each of the router's models runs, the local models with their size, whether they are loaded and fit, their tool check and the routes that use them, and FreeLLMAPI's models. **FreeLLMAPI** shows its health with the fix, and its free quota pools, lowest first, with when each resets. **Setup** shows this profile's first-run checklist, each step with the action that completes it, and until you answer it the welcome shows above the tabs. The arrow keys, Home and End move between the views. The buttons **Memory graph** and **Settings** at the top open the memory graph pane and the page under Settings, Plugins, Polytropos. Where the web dashboard has more, such as the log's filters or the editor for the routes, a button opens the same view on the `hermes dashboard` that runs for this Hermes, at `<its address>/polytropos?view=<view>`. When none runs, the button says to start it with `hermes dashboard`.
- **Settings.** Settings, Plugins, Polytropos has the router's main switches: the steps (`show_steps`), the routing log (`save_traces`), stored memories for cloud models (`memory_to_cloud`) and ponytail's rules for local models (`ponytail_local`). A switch saves at once through the same settings API as the web dashboard, see [Settings in the tab](#settings-in-the-tab), and applies from the next turn. The routes show read-only, with a button that opens them in the web dashboard. With Polymetis installed, the page also says whether Hermes loads it in this profile and its mode, with Turn on or Turn off, and has its switches (Tips, Smaller local requests, Log the decisions) and two numbers (the least match for a tip, skills per tip), which save when you leave the field or press Enter; its skill lists and its level per platform show read-only, with a button that opens them in the web dashboard. The memory guard and keep awake are under the same page as Agent settings, and the FreeLLMAPI key is on Settings, Providers, API keys.
- **Commands.** The command palette has Open Polytropos, Run Polytropos doctor, Open Polytropos routing log and Open FreeLLMAPI in Polytropos.
- **Notifications.** When FreeLLMAPI stops or moves to another port, a free quota pool runs low or the memory guard pauses local models, the app says so once. A FreeLLMAPI that is not installed is not a problem. In the app each is a message. While the app is in the background, one system notification names all of them and opens the page when you click it; in the first seconds after the app connects to Hermes it waits, since Hermes drops system notifications then. Each kind comes at most once per 10 minutes, and again only after its cause has gone and come back. The app's own setting for plugin notifications applies.
- **The model menu.** In a chat on the router, the model pill reads `Polytropos ·` and the model that answered last, such as `Polytropos · qwen3:8b`. The app asks for the pill's words by the model's name only, so they show only while that name is surely the router's for every chat on screen; otherwise, for example next to a chat on another provider's model of the same name, the pill keeps the app's own words. The model menu marks each of the router's models with where its requests can run: `local`, `cloud`, `local + cloud` or `no model`.
- **Keep on this machine.** In a chat on the router, the button **Keep on this machine** at the end of the line right above the input switches that chat to the router's model `local`, and back to `auto` when you press it again, as choosing the model in the model menu does for one chat. When no route holds a model on this machine, the button says so and does nothing. When Hermes asks to confirm the switch, the app's own confirm dialog asks you. When Hermes applies it from the next turn, the app says so.
- **The chat list.** Each chat in the sidebar ends with where its requests ran: `local`, `cloud`, or the share that ran on this machine, such as `40%`. The share includes the sessions that a context compression continued the chat in. The marks come from the routing log, so a chat it does not know shows nothing, and with `save_traces: false` nothing shows.

### The TUI widget

A full `hermes polytropos install` puts a widget for Hermes's TUI in `$HERMES_HOME/tui-widgets/polytropos.mjs`, `hermes polytropos update` installs or refreshes it, and `uninstall` removes it unless you changed the file. Update leaves a widget you deleted. In `hermes`, `/polytropos-glance` opens a small card with what the router does now or the last route, today's local and cloud split with a bar, and the free quota pool with the least left. Run `/polytropos-glance` again to close it. The card reads the router's files on this machine and asks no server. The pools come from the last look at FreeLLMAPI's quota: a turn takes one at most every 5 minutes while the widget is installed, and Hermes Desktop once a minute while it runs. Until one did, the card says `lowest pool: not known yet`.

### Routes for the app

The app asks four routes beyond the web dashboard's, all `GET` under `/api/plugins/polytropos/`. `/desktop/models` says where each of the router's models runs. `/desktop/dashboard` says where `hermes dashboard` runs for this Hermes, for the buttons that open the web dashboard. `/desktop/sessions?ids=<id>,<id>` gives the models of up to 100 chats, each with the sessions its compactions continued it in, which it reads from Hermes's `state.db` without writing to it. `/desktop/glance` gives today's counts and the three free quota pools with the least left, and leaves those pools, names and numbers only, in the folder `glance` of Polytropos's state folder for the TUI widget: `$XDG_STATE_HOME/polytropos`, else `~/.local/state/polytropos`, on Windows `%LOCALAPPDATA%\polytropos`. See [The Desktop half](dev/desktop.md).
<!-- end p2-desktop -->

## Settings

### Router

The router reads its settings from `plugins.entries.polytropos-router` in the profile's `config.yaml`. Change them with `hermes config set` or `hermes config edit`. The router reads the settings again for every new client, so a change applies from the next turn.

| Key | Default | Meaning |
|---|---|---|
| `upstreams.<name>.base_url` | required | Base URL of an OpenAI-compatible API, such as `http://127.0.0.1:3001/v1` |
| `upstreams.<name>.api_key_env` | empty | Name of the variable that holds the key |
| `upstreams.<name>.local` | `false` | Marks a model runtime on this machine. Its models go through the memory guard and the window check, except those whose name ends in `-cloud` or `:cloud`, which Ollama runs in its cloud: they count as cloud models, with the window `cloud_window_default`. |
| `upstreams.<name>.runtime` | empty | `ollama` turns on the fit check, the matrix lookup and unloading |
| `upstreams.<name>.context_window` | `0` | Window in tokens. With `0` a cloud upstream counts as `cloud_window_default`, and a local upstream gets no requests. |
| `routes.<route>` | see below | List of `upstream/model` entries, tried in order. Everything after the first `/` is the model name. |
| `classifier` | `freellmapi/auto:fast` | An `upstream/model` entry, a mapping with `model`, `max_tokens` and `timeout_s`, or `null`, `false` or `""` to turn it off |
| `classifier.max_tokens` | `16` | Output tokens for the classifier |
| `classifier.timeout_s` | `8.0` | Timeout of the classifier call in seconds |
| `default_route` | `complex` | Route used when the classifier is off or gives no usable answer |
| `channel_hints.<platform>` | none | Route for turns from a gateway platform, such as `whatsapp: simple`. These turns skip the classifier. |
| `save_traces` | `true` | Write a trace line per request, see [Traces](#traces) |
| `cloud_window_default` | `128000` | Window assumed for a cloud upstream without `context_window` |
| `show_steps` | `true` | Show the router's steps as the reasoning of each reply, see [Steps](#steps) |
| `memory_to_cloud` | `strip` | `strip` keeps stored memories out of requests to cloud models, `allow` sends them, see [Stored memories and cloud models](#stored-memories-and-cloud-models) |
| `ponytail_local` | `strip` | `strip` leaves ponytail's rules out of requests to local models, `keep` sends them, see [Ponytail and local models](#ponytail-and-local-models) |

Without an `upstreams` key the router has one upstream, `freellmapi`, with `base_url: http://127.0.0.1:3001/v1`, or on Windows with FreeLLMAPI's desktop app the app's port, `http://127.0.0.1:31415/v1` unless the app saved another one, and `api_key_env: FREELLMAPI_API_KEY`. A missing `routes` then means `simple: [freellmapi/auto:fast]` and `complex: [freellmapi/auto:smart]`, and a missing `classifier` means `freellmapi/auto:fast`. FreeLLMAPI ranks its models for each request, by speed for `auto:fast` and by intelligence for `auto:smart` (its `GLOBAL_SORT_ALIASES`, the same in v0.16.36 and in the pinned v0.16.57). Once you set `upstreams`, it replaces the default upstream, `routes` is required and a missing `classifier` means no classifier.

Every route entry must name a known upstream, and `default_route` and every channel hint must name a route. The classifier only answers `simple` or `complex`, so a route with another name is reached through `default_route`, a channel hint or the model of that name only. When the settings have an error, the router runs on the built-in defaults above, logs a warning, and the doctor shows the error.

Here is an example with a local Ollama model first on the simple route. With `context_window: 8192` that model serves short requests without tools, such as titles, and the other requests go to `freellmapi/auto`. An agent turn with Hermes's default tools needs a window of about 20,000 tokens by the router's estimate, as described in [Window fit](#window-fit).

```yaml
plugins:
  entries:
    polytropos-router:
      upstreams:
        freellmapi: {base_url: "http://127.0.0.1:3001/v1", api_key_env: FREELLMAPI_API_KEY}
        ollama: {base_url: "http://127.0.0.1:11434/v1", local: true, runtime: ollama, context_window: 8192}
      default_route: complex
      classifier:
        model: freellmapi/auto
        max_tokens: 16
      routes:
        simple: [ollama/llama3.2:3b, freellmapi/auto]
        complex: [freellmapi/auto]
      channel_hints:
        whatsapp: simple
      memory_to_cloud: strip
```

The pack seeds `default_route: complex` when that key is absent. Hermes refuses pack seeds whose names look like secrets, which rules out keys such as `max_tokens` and `api_key_env`, so `hermes polytropos setup` writes the other keys.

### polytropos plugin

| Key | Default | Meaning |
|---|---|---|
| `plugins.entries.polytropos.settings.guard_hook` | `true` | Pause turns of sessions that use a local model directly while the memory guard refuses. See [Guard hook](#guard-hook). |
| `plugins.entries.polytropos.settings.awake` | `true` | Keep the machine awake while a turn runs. See [Sleep hold](#sleep-hold). |
| `plugins.entries.polytropos.settings.vault` | none | The notes folder of the memory part. Set by install or `vault`. |
| `plugins.entries.polytropos.settings.vault_index` | none | This profile's qmd index of that folder. With it, the plugin adds the tools `notes_search` (qmd's keyword search, up to 20 notes with a short excerpt) and `notes_read` (one note, at most 12,000 characters). Without it, the tools do not exist. |

For example, `hermes config set plugins.entries.polytropos.settings.awake false` turns the sleep hold off.

### Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `FREELLMAPI_API_KEY` | Hermes, the router, `doctor`, `status`, `canary run` | FreeLLMAPI's unified API key, kept in the profile's `.env` |
| `HERMES_HOME` | all parts | The profile's Hermes home, `~/.hermes` by default |
| `XDG_DATA_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME` | all parts | Base folders for Polytropos's data, state and cache |
| `PONYTAIL_DEFAULT_MODE` | ponytail | ponytail's mode. The doctor mentions `off` for the gateway. |
| `RTK_DB_PATH` | rtk, the Token savers view | The profile's own rtk ledger, `plugin-data/polytropos/rtk-history.db`. **Count this profile apart** writes it to the profile's `.env` |
| `GRAPHIFY_QUERY_LOG` | graphify | Where graphify logs the agent's queries, `plugin-data/polytropos/graphify-queries.jsonl`. **Turn on the query log** writes it to the profile's `.env` |
| `RTK_TELEMETRY_DISABLED` | rtk | Set to `1` for the rtk commands that the tab, the doctor and the achievements run, so that they send nothing |
| `POLYTROPOS_RUNTIME_KEY` | stack-canary | The key Hermes keeps for its own llama.cpp server, set for stack-canary alone when it tests that server, see [Tool checks](#tool-checks) |
| `POLYTROPOS_NO_EMBEDDING_KEY` | Holographic | Named in Holographic's `embedding_key_env` and left unset, so that Holographic sends no key to Ollama |

### whatsapp-human-pace

The plugin reads two keys from `plugins.entries.whatsapp-human-pace` in `config.yaml`.

| Key | Default | Meaning |
|---|---|---|
| `disclosure` | `true` | Start the first reply in a chat each local day with a note |
| `disclosure_text` | `Replies in this chat come from an assistant.` | The note |

It reads three variables from the gateway's environment, which Hermes loads from the profile's `.env`.

| Variable | Default | Meaning |
|---|---|---|
| `HUMAN_PACE_MIN_SECONDS` | `300` | Shortest delay |
| `HUMAN_PACE_MAX_SECONDS` | `600` | Longest delay |
| `HUMAN_PACE_DISABLED` | empty | `1`, `true`, `yes` or `on` turns pacing off |

`/pace` changes the delay from the terminal or any chat other than WhatsApp. It cannot be used from WhatsApp.

| Command | Effect |
|---|---|
| `/pace` | Shows the current delay and the chats that wait |
| `/pace 1-3` | Random delay of 1 to 3 minutes |
| `/pace 2` | About 2 minutes, from 1.5 to 2.5 |
| `/pace 30s-90s` | Delay in seconds |
| `/pace off` | Replies right away, and answers what waits now |
| `/pace on` | Turns pacing back on |
| `/pace reset` | Back to the delay from the environment |
| `/pace now` | Answers everything that waits now |
| `/pace help` | Shows these commands |

`/pace` writes `enabled`, `min_seconds` and `max_seconds` to `~/.hermes/plugins/whatsapp-human-pace/settings.json`, and these win over the environment. The same file can hold `humanize`, which is `true` by default. With `false`, WhatsApp replies keep the model's Markdown and emoji. While messages wait, their text is saved in `pending.json` in the same folder, with mode 0600. After a gateway restart, the saved texts of a chat go along with the next message from that chat.

### Polymetis

Polymetis reads its settings from `plugins.entries.polymetis.settings` in `config.yaml`, at the start of every turn. With the defaults it only decides and logs. An ablation starts when Hermes next loads the plugin, as after a restart of Hermes or the gateway, because Polymetis adds the middleware it needs then. The keys, the log fields and the report are in [Polymetis's README](https://github.com/Lil-Clanky/polymetis).

## Memory guard

The guard decides whether a local model may run now. It reads three signals.

| Signal | macOS | Linux | Windows | A local turn is refused when |
|---|---|---|---|---|
| Memory pressure | `sysctl -n kern.memorystatus_vm_pressure_level`. 1 or lower is normal, 2 and 3 are warning, 4 and higher critical. | `/proc/pressure/memory`. `full avg10` at 10.0 or above is critical. Otherwise `some avg10` at 10.0 or above is warning. | The memory load from `GlobalMemoryStatusEx`, the percentage of RAM in use. 90 or above is warning, 95 or above critical. | the pressure is warning or critical |
| Swap in use | `sysctl -n vm.swapusage` | `SwapTotal` minus `SwapFree` in `/proc/meminfo` | not read | swap use is above 4 GiB |
| Free disk | at `~/.ollama/models`, or the home folder when that does not exist | the same | the same | free disk is below 5 GiB |

The Linux PSI threshold of 10.0 and the Windows memory loads of 90 and 95 percent are untuned starting values. The two Windows loads are settings, see [This machine in Settings](#this-machine-in-settings); the other limits are fixed in the code. A signal that cannot be read counts as unknown and does not block. A refusal names its reason, in the form `memory pressure is <level>`, `swap use is <n> GB` or `free disk is <n> GB`.

### Fit check

For a model on an Ollama upstream that is not loaded yet, the guard adds up the model's size from `/api/tags`, the KV cache for the upstream's `context_window`, the models already loaded (`/api/ps`) and a reserve of 4 GiB. The KV cache is 2 × layers × KV heads × head size × window × 2 bytes, with the numbers from `/api/show`. The model fits when the sum is at most the machine's RAM. A model that is already loaded always fits. The guard compares names without regard to case and reads a name without a tag as `<name>:latest`. When `/api/tags` answers and does not list the model, Ollama has not pulled it. The check then refuses the model and logs a warning that the model is not pulled, once per model while Hermes runs, so the router goes on to the next model in the chain. When `/api/tags` or another number cannot be read, the check does not block, and the watchdog stays as the safety net.

### Watchdog

During a request to a model on this machine the watchdog reads the signals every 2 seconds. It trips only at critical pressure or with swap above 4 GiB, and free disk does not trip it. See [Watchdog](#watchdog) under the router for what happens next.

### Guard hook

Sessions that use a local model without the router get the guard through a `pre_llm_call` hook. A session counts as local when its provider is not `polytropos-router` and its base URL is on this machine (`localhost` or a loopback address) with a port other than the FreeLLMAPI port, 3001, or on Windows the desktop app's port when the app is installed. The hook takes the provider from Hermes's last API request of the session, or from `model` in the `config.yaml` of the turn's profile when the turn uses the default model. When the provider is unknown, the turn goes ahead. When the guard refuses, the turn ends with this message.

> Polytropos paused this turn because <reason>. A local model can freeze this machine at this level. Switch to a cloud model with /model, or wait and try again.

Set `plugins.entries.polytropos.settings.guard_hook` to `false` to turn the hook off.

## Sleep hold

While a turn runs, the polytropos plugin keeps the machine from going to sleep. On macOS it runs `caffeinate -i -t 7200`, and on Linux `systemd-inhibit --what=idle:sleep --who=polytropos --why="Hermes turn" sleep 7200`. On Windows it starts Hermes's own Python with a short script that calls `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` and sleeps 7200 seconds, without a console window. The display may still turn off, as with `caffeinate -i`. All sessions in one Hermes process share one hold. It ends when the last running turn ends, or after 7200 seconds in case a turn hangs, and the next turn starts a new one. Sleep settings such as `pmset` values stay yours, and the doctor only reports them. Set `plugins.entries.polytropos.settings.awake` to `false` to turn the hold off.

## FreeLLMAPI

### Managed and external mode

Polytropos runs FreeLLMAPI in one of two modes, which it records in `state.json`.

- **Managed.** Polytropos built FreeLLMAPI from its pinned tag and runs it as a service. `install` sets this up on a machine without a FreeLLMAPI, and `adopt` turns an existing checkout into it. `update` changes FreeLLMAPI only in this mode.
- **External.** A FreeLLMAPI already answered on port 3001 when you ran `install`, for example the desktop app, a Docker container or your own checkout. Polytropos uses it as it is and leaves its updates to you. `setup` asks for its URL.

On Windows the mode is always external. Polytropos builds no FreeLLMAPI there and runs no service. You install FreeLLMAPI's desktop app from the [Microsoft Store](https://apps.microsoft.com/detail/9PBN6G8K2B7F), where it is signed and updates itself, or as the unsigned `.exe` installer from its [releases](https://github.com/tashfeenahmed/freellmapi/releases). The app serves the API on `127.0.0.1:31415` and keeps its data in `%APPDATA%\FreeLLMAPI`. A click on its tray icon opens the dashboard, where you add provider keys, and the Keys page shows the unified API key. When 31415 is taken, the app moves to the next free port and saves it as `port` in `%APPDATA%\FreeLLMAPI\config.json`. The Microsoft Store app keeps its own copy of that file in its package folder, `%LOCALAPPDATA%\Packages\TashAhmed.FreeLLMAPI_<id>\LocalCache\Roaming\FreeLLMAPI\config.json`, because Windows redirects a Store app's `%APPDATA%`, and the app reads that copy first. Polytropos does the same: it reads the port from the newest such copy, and from the plain file only without one, so the doctor, setup's default URL, the guard hook and the router's default upstream follow it. Setup writes the URL into `upstreams.freellmapi.base_url`, so after the app moved, run `hermes polytropos setup` again. The doctor and the guard hook follow the saved port by themselves, in the gateway after a restart, because each process reads the port once. The app writes `config.json` with its port each time it starts its server (`desktop/src/main.ts` in FreeLLMAPI's source). Without any such file, Polytropos takes `127.0.0.1:3001`, where FreeLLMAPI listens when you run it yourself, for example from its source with `npm run dev`. A file without a usable port counts as the app at its default, 31415.

### Files

Managed FreeLLMAPI lives in `~/.local/share/polytropos/freellmapi/`.

| Path | What it holds |
|---|---|
| `releases/<tag>/` | A shallow clone of the tag, checked against the commit in `versions.lock` and built with `npm ci` and `npm run build` |
| `current` | Link to the active release |
| `data/` (mode 0700) | `freeapi.db` with its `-wal` and `-shm` files, `.encryption-key`, and `.env` (mode 0600) |
| `backups/<time>-<old tag>-to-<new tag>/` | Copies of the files in `data/` from before an update. The newest five are kept. |

The service sets `FREEAPI_DB_PATH` to `data/freeapi.db`, and FreeLLMAPI reads its database from there. Each release's `server/data` is also a link to `data/`, the folder where FreeLLMAPI keeps its database and key file by default. The link stays, so both ways lead to the same folder.

### Service

| | macOS | Linux |
|---|---|---|
| Kind | LaunchAgent `io.github.lil-clanky.polytropos.freellmapi` | systemd user unit `polytropos-freellmapi.service` |
| File | `~/Library/LaunchAgents/io.github.lil-clanky.polytropos.freellmapi.plist` | `~/.config/systemd/user/polytropos-freellmapi.service` |
| Start and restart | Starts at login, and starts again after it exits with an error | `Restart=on-failure`, enabled for `default.target` with `systemctl --user enable --now` |
| Output | `~/.local/state/polytropos/freellmapi.log` | The user journal, `journalctl --user -u polytropos-freellmapi` |

Both run `<node> ~/.local/share/polytropos/freellmapi/current/server/dist/index.js` in the `current` folder, where `<node>` is the `node` that was on the `PATH` at install time. The service has a fixed environment.

| Variable | Value |
|---|---|
| `PORT` | `3001` |
| `HOST` | `127.0.0.1` |
| `NODE_ENV` | `production` |
| `FREEAPI_ENV_PATH` | `~/.local/share/polytropos/freellmapi/data/.env` |
| `FREEAPI_DB_PATH` | `~/.local/share/polytropos/freellmapi/data/freeapi.db` |

With `HOST` set to 127.0.0.1, FreeLLMAPI listens on this machine only.

FreeLLMAPI encrypts the provider keys in its database with `ENCRYPTION_KEY`. Polytropos writes it into `data/.env` once. It takes the value from `data/.encryption-key` when that file holds one, as after `adopt`, and otherwise makes a random key of 64 hex characters. A key that is already set is never replaced. Keep `data/.env` together with the database. The backups include both.

### Updates and backups

In managed mode, `hermes polytropos update freellmapi`, and `update` with `all`, run these steps.

1. Build the new tag in `releases/<new tag>/` while the running service stays up. A failed build changes nothing.
2. Stop the service and wait up to 30 seconds until port 3001 is free.
3. Copy the files in `data/` to `backups/<UTC time>-<old tag>-to-<new tag>/`, and delete all but the newest five backups.
4. Point `current` at the new release and start the service.
5. Check the new version. FreeLLMAPI has to answer `/v1/models` with JSON (status 200 or 401) within 60 seconds. Then stack-canary's tool checks run once each on the first cloud model in the routes whose upstream is on this machine.
6. When a check fails, stop the service, restore the backup, point `current` back at the old release and start it. The restore first deletes the database's `-wal` and `-shm` files, so stale ones cannot damage the restored database.

The update rolls back when FreeLLMAPI does not answer `/v1/models` within 60 seconds, or when the tested model does not pass all of A1 to A6. Every status other than `pass`, such as a stack-canary `error` from a rate limit, counts as not passing, and so does a check without a row in stack-canary's summary. An error while the new version starts or is checked also rolls the update back. When the tool-call check cannot run at all, update prints that it was skipped and why, and the new version stays. That happens when the router plugin cannot be loaded or no route has a cloud model on this machine, when stack-canary is not installed, in which case update names `hermes polytropos install`, and when stack-canary cannot run or leaves no summary that Polytropos can read. When the old version does not start again after a restore, Polytropos prints the command to start it by hand.

`hermes polytropos rollback freellmapi` runs step 6 by hand, with the newest backup.

<!-- freellmapi work package: the dashboard account, the declarative config, the service command and the desktop app -->
### Dashboard account and first boot

A new managed install, one without a database yet, writes `declarative-config.json` (mode 0600) next to `data/`, and the service passes it to FreeLLMAPI as `FREEAPI_CONFIG_PATH`. FreeLLMAPI applies it at every boot, before it listens. It creates the dashboard account `polytropos@freellmapi.invalid` with a random password, so no other program can claim the setup page, and it keeps Kilo, AI Horde and OVH off, because they log or may share prompts. The password is in `dashboard-admin.json` (mode 0600), and install prints where it is and where a password reset code appears: FreeLLMAPI writes the code to its log, the user journal on Linux and `~/.local/state/polytropos/freellmapi.log` on macOS. Once FreeLLMAPI answers after that first boot, at the end of install, at the next look at the Polytropos tab, or when install, Start or Restart finds it answering, the file becomes `{}`, so a later boot does not turn off a provider you turned on. An existing database, as after `adopt`, keeps its accounts and providers. FreeLLMAPI does not boot without the file, so Start on the Polytropos tab puts it back when it is missing. The Polytropos tab holds a dashboard session in `dashboard-session.json` (mode 0600) to manage provider keys. When you reset or change the account's password, FreeLLMAPI ends that session, and the tab tries the password in `dashboard-admin.json` once; when FreeLLMAPI refuses it, the tab asks you to sign in and does not try that password again until the file changes, so it never locks your own sign-in. See [the developer notes](dev/freellmapi.md).

`hermes polytropos service start|stop|restart|logs` does from a terminal what the tab's Service part does: it starts, stops or restarts the FreeLLMAPI service that Polytropos runs, or prints its last 200 log lines with keys masked. `start` also opens FreeLLMAPI's desktop app on Windows and macOS. `stop` waits until FreeLLMAPI's port is free, and when FreeLLMAPI still answers it says so and prints the command that stops it by hand. The command exits with status 1 when it could not do what you asked.

On macOS and Linux, install uses FreeLLMAPI's desktop app when it is installed (its `config.json` is in `~/Library/Application Support/FreeLLMAPI` or `~/.config/FreeLLMAPI`) and no Polytropos service exists, also while the app is closed. It records external mode and runs no second FreeLLMAPI, and Polytropos follows the port the app saved. In WSL, install first asks `127.0.0.1:31415`, where FreeLLMAPI's Windows app answers when WSL uses mirrored networking (`networkingMode=mirrored` in `.wslconfig`). When it answers, install uses the app and builds nothing; run `hermes polytropos setup` and give it `http://127.0.0.1:31415`. When FreeLLMAPI does not answer, the doctor's fix says to open the desktop app, or for the Polytropos service gives the command that starts it. When FreeLLMAPI answers but `/readyz` does not, the doctor adds a `warn` with the reason, such as no provider keys.

## Programs and integrations

The pins are in `versions.lock`. Polytropos checks a program with `<program> --version`, rtk as `~/.local/bin/rtk --version` and stack-canary with `canary run --help`. Each command starts through the `PATH` lookup of Python's `shutil.which`, so on Windows npm's `.cmd` files run as well. A default program is installed when the check shows another version or nothing. Ollama only has to be present.

Every third-party program that Polytropos starts gets only part of the environment, so that it does not see the provider keys in Hermes's environment: npm, npx and uv, which run the scripts of the packages they install, git and node, the downloaded rtk, graphify, stack-canary and qmd, the version checks of the pinned programs, and on Windows the desktop app from FreeLLMAPI's `.exe` installer. They get `PATH`, `HOME`, `USER`, `LOGNAME`, `TERM`, `LANG`, `LANGUAGE`, `TMPDIR`, the `LC_*` variables, the proxy variables, the CA certificate variables `SSL_CERT_FILE`, `SSL_CERT_DIR`, `NODE_EXTRA_CA_CERTS`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE` and `GIT_SSL_CAINFO`, the version manager variables `NVM_DIR`, `VOLTA_HOME`, `ASDF_*` and `MISE_*`, and the `npm_config_*`, `UV_*` and `XDG_*` variables. On Windows they also get `SYSTEMROOT`, `COMSPEC`, `PATHEXT`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `TEMP` and `TMP`, because node does not start without `SYSTEMROOT` and npm and uv find their folders through the others. The same holds for `npm ci` and `npm run build` when Polytropos builds FreeLLMAPI, and for `npm uninstall -g` and `uv tool uninstall` during uninstall. Three steps get one variable more: `rtk init --agent hermes` and its `--uninstall` get the profile's home as `HERMES_HOME`, FreeLLMAPI's `setup-opencode` gets `FREELLMAPI_API_KEY` and `FREELLMAPI_URL` (see OpenCode below), and `canary run` gets only the key variable that its upstream names in `api_key_env`, with the value Hermes's secret scope gives for this profile, or, for a test of Hermes's own llama.cpp server, the key Hermes keeps for it as `POLYTROPOS_RUNTIME_KEY`. The exceptions are `hermes` itself, which keeps Hermes's environment because it is the host; FreeLLMAPI's service, which gets the fixed environment under [Files](#files); the operating system's own programs `launchctl`, `systemctl`, `systemd-inhibit`, `caffeinate`, `pmset`, `sysctl`, `vm_stat`, `journalctl`, `open`, `powercfg`, `gsettings`, `busctl`, `explorer.exe`, `powershell.exe` and `winget`; and Hermes's own Python, which holds the sleep on Windows with a fixed script.

- **rtk.** Downloads the release archive for this platform (`darwin-arm64`, `darwin-x86_64`, `linux-x86_64`, `linux-aarch64` or `windows-x86_64`), checks its SHA-256, installs the binary as `~/.local/bin/rtk`, then runs `~/.local/bin/rtk init --agent hermes`, which adds rtk's Hermes plugin to the profile's `plugins/rtk-rewrite/`. That command and its `--uninstall` get the profile's home as `HERMES_HOME`, because rtk otherwise uses `~/.hermes`, also on Windows. Another rtk on the `PATH` does not count as installed. On Windows the archive is a zip, and its `rtk.exe` replaces `~/.local/bin/rtk.exe` in place. Windows cannot overwrite a running exe, so install first renames the old one to `rtk.exe.old`, which the next install or uninstall deletes, and puts it back when the new one cannot take its place. That is the folder where uv puts its tools on Windows too. rtk has no build for Windows on arm64. On such a machine `install` and `update` leave rtk out and say so once, the other parts install as usual, and the doctor shows an `info`.
- **graphify.** `uv tool install graphifyy==<version>`, then `graphify install --platform hermes --project` in a temporary folder. graphify ignores `HERMES_HOME` and would write its skill to Hermes's default home whatever the profile, so Polytropos lets it write the skill under that folder and copies it into the profile's `skills/graphify/`. A copy the profile has already goes into the temporary folder first, so graphify keeps a `SKILL.md.bak` of an edited one, as it does in its own install. When graphify keeps such a `.bak`, install prints its path. The `AGENTS.md` that graphify also writes there goes with the temporary folder. Files that graphify removes, such as the `references/` of an older version, go from the profile too, and files of your own stay. graphify's output, read as UTF-8, is printed only when it fails.
- **ast-grep.** `uv tool install ast-grep-cli==<version>`, then `hermes skills install official/software-development/ast-grep`.
- **stack-canary.** `uv tool install git+https://github.com/Lil-Clanky/stack-canary@<commit>`. stack-canary has no version flag, so `install` records the commit it installed in `state.json`. It counts as installed at its pin when `canary run --help` works and that record is the pinned commit. Without a record, or with a record of another commit, `install` and `update` install the pinned commit.
- **OpenCode**, optional. `npm install -g opencode-ai@<version>`, then `npx -y freellmapi@<cli_version> setup-opencode`, then `hermes skills install official/autonomous-ai-agents/opencode`. `setup-opencode` also gets the profile's `FREELLMAPI_API_KEY`, FreeLLMAPI's own key, and asks for it when the profile has none. It gets `FREELLMAPI_URL` as well, `http://127.0.0.1:3001`, or on Windows the desktop app's port when the app is installed, because the CLI looks for FreeLLMAPI on `localhost:3001` without it. The CLI's version 0.8.5 also removes the `apiKey` and `baseURL` of `provider.freellmapi` from OpenCode's other config files, such as `opencode.jsonc`, when they set them, because those would win over the key it stores, and keeps a backup of each.
- **qmd**, optional. `npm install -g @tobilu/qmd@<version>`, then `hermes skills install official/research/qmd`. qmd downloads and runs local GGUF models of its own, which is heavy on a machine with little memory.
- **context7**, optional. `npm install -g @upstash/context7-mcp@<version>`, then `hermes mcp add context7 --command context7-mcp`. When the profile has a `context7` entry already, install leaves it as it is and skips that step. When `hermes mcp add` fails, install says that the MCP server was not added, prints the command to run yourself and goes on.
- **Ollama**, optional and only when missing. On macOS install downloads `ollama-darwin.tgz` of the pinned version, checks its SHA-256, unpacks it into `~/.local/lib/polytropos/ollama/<version>/` and links `~/.local/bin/ollama` to it. On Linux and Windows Polytropos does not install Ollama, because Ollama's install script asks for `sudo` on Linux and has no checksum to pin on either. After a yes, install prints `Polytropos installs Ollama on macOS only. Install it with: curl -fsSL https://ollama.com/install.sh | sh`, on Windows `Install it in PowerShell with: irm https://ollama.com/install.ps1 | iex`, the command from Ollama's download page. That is not a failure, so it does not change the exit status of install. When Ollama is there, install says how to give the router a local model instead: pull one, such as `llama3.2:3b`, and add Ollama as an upstream with that model in the routes, as under [Router](#router). On macOS Polytropos does not start Ollama. When it does not answer, install says to open the Ollama app, or to click **Start Ollama and keep it running** under Models in the tab, which also starts it at every login.

## Canary data

### The published matrix

The router and the doctor read stack-canary's published results from `https://raw.githubusercontent.com/Lil-Clanky/stack-canary/matrix/matrix.json`. Polytropos keeps a copy in `~/.cache/polytropos/canary-matrix.json` and downloads a new one when the copy is older than 86400 seconds, or when its modification time lies in the future. When the download fails, it uses the old copy, or an empty matrix when there is none, and writes the stamp file `canary-matrix.json.failed` next to the copy. While that stamp is younger than 3600 seconds, Polytropos tries no new download and uses the old copy. A good download removes the stamp.

The file has this form. The example cell is the one in stack-canary's own reference.

```json
{
  "schema": 1,
  "generated": "<ISO 8601 time>",
  "cells": [
    {"ollama": "0.40.16", "model": "qwen3.5:0.8b", "check": "A6", "status": "fail", "passed": 0, "attempts": 3}
  ]
}
```

| Field | Meaning |
|---|---|
| `schema` | Format version. Polytropos reads only `1`. |
| `generated` | The time of the newest run in the matrix. Polytropos does not read it. |
| `cells[].ollama` | Ollama version |
| `cells[].model` | Model name as Ollama knows it |
| `cells[].check` | stack-canary check, `A1` to `A6` |
| `cells[].status` | `pass`, `fail`, `error` or `n/a`. stack-canary reports `flaky` and `timeout` as `fail`. |
| `cells[].passed`, `cells[].attempts` | Passing attempts and recorded attempts |

The file holds no B6 cells and no results of `--openai-endpoint` runs. Polytropos reads `ollama`, `model`, `check` and `status`. A model passes on an Ollama version when A1 to A6 all have `pass`, and it fails when one of them has `fail`. Anything else counts as unknown, which the router allows and the doctor reports as an `info`.

### Local results

`hermes polytropos canary run` stores its verdicts for cloud models in `~/.local/share/polytropos/canary/openai-results.json`. The file is a JSON object that maps `"<upstream>/<model>"` to `"pass"` or `"fail"`. A new run replaces the entries of the models it tested. The results depend on your own keys and providers, so they stay on this machine.

## Files and paths

| Path | What it is |
|---|---|
| `~/.hermes/config.yaml` | Hermes settings. The router reads `plugins.entries.polytropos-router`, and the polytropos plugin reads `plugins.entries.polytropos.settings`. |
| `~/.hermes/.env` | `FREELLMAPI_API_KEY`, written by `hermes config set FREELLMAPI_API_KEY <key>` |
| `~/.hermes/plugins/polytropos/`, `polytropos-router/`, `polymetis/`, `superpowers/`, `ponytail/` | The pack plugins |
| `~/.hermes/plugins/polytropos/versions.lock` | The copy of `versions.lock` that the commands read |
| `~/.hermes/plugins/.install-metadata.json` | Hermes's install records, which the doctor reads |
| `~/.hermes/plugins/whatsapp-human-pace/` | whatsapp-human-pace with its `settings.json` and `pending.json`, when installed |
| `~/.hermes/plugin-data/agent-plugin-polymetis-1717164d/` | Polymetis's `decisions.jsonl` and `index-<platform>.json`, mode 0600, when installed and `log` is on |
| `~/.hermes/skills/graphify/` | graphify's Hermes skill, which install copies into the profile |
| `~/.hermes/plugins/rtk-rewrite/` | rtk's Hermes plugin, written by `rtk init --agent hermes` |
| `~/.config/opencode/opencode.json` | OpenCode's config, where FreeLLMAPI's `setup-opencode` adds its provider and sets a default model |
| `~/.local/share/opencode/auth.json` | OpenCode's stored keys, where FreeLLMAPI's `setup-opencode` stores its key under `freellmapi` |
| `~/.local/share/polytropos/freellmapi/` | Managed FreeLLMAPI, see [Files](#files) |
| `~/.local/share/polytropos/freellmapi/dashboard-admin.json`, `declarative-config.json` | The password of the dashboard account that a managed install created, and what FreeLLMAPI applies at every boot: that account and the providers it keeps off until FreeLLMAPI has answered once, then `{}`. Mode 0600, see [Dashboard account and first boot](#dashboard-account-and-first-boot); uninstall leaves them unless `--purge-data` |
| `~/.local/share/polytropos/freellmapi/dashboard-session.json`, `dashboard-admin-refused.json` | The tab's session with FreeLLMAPI's dashboard, which lasts 30 days and is kept on Windows too, and whether FreeLLMAPI refused the account's password or locked its sign-in. Mode 0600; uninstall leaves them unless `--purge-data` |
| `~/.local/share/polytropos/canary/openai-results.json` | Results of `canary run` |
| `~/.local/state/polytropos/state.json` | What Polytropos installed and changed, mode 0600 |
| `~/.local/state/polytropos/state.lock` | The lock that lets one `hermes polytropos` command at a time change `state.json` |
| `~/.local/state/polytropos/freellmapi.log` | FreeLLMAPI's output on macOS |
| `~/.local/state/polytropos/ollama.log` | Ollama's output on macOS, when the tab's Start Ollama runs it |
| `~/.local/state/polytropos/router-traces.jsonl` | Router traces of every profile, on by default (`save_traces`), mode 0600, with one older file `.1` |
| `~/.local/state/polytropos/live/` | The turns that run now, with `save_traces`, one file per turn whose name starts with a hash of its profile, mode 0600. A finished turn's file stays about 10 minutes; uninstall leaves them, and `purge` deletes this profile's files |
| `~/.local/state/polytropos/glance/` | The free quota pools with the least left, names and numbers only, one file per profile named by a hash of it, mode 0600, for the TUI widget; Hermes Desktop and a turn with the widget installed write it; uninstall leaves them, and `purge` deletes this profile's file |
| `~/.local/state/polytropos/tally/` | The router's [daily tally](#the-daily-tally), with `save_traces`, one file per profile named by a hash of it, mode 0600, kept for 400 days; uninstall leaves them, and `purge` deletes this profile's file |
| `$HERMES_HOME/plugin-data/polytropos/doctor-last.json` | The doctor's last results for the dashboard; uninstall leaves it, and `purge` deletes it |
| `$HERMES_HOME/plugin-data/polytropos/jobs/` | The log and state of each job that the tab ran, which go a day after the job ended, when the next job starts; uninstall leaves them, and `purge` deletes them |
| `$HERMES_HOME/plugin-data/polytropos/notes-cache.json` | The links, tags and aliases that the Memory view read from the notes folder; uninstall leaves it, and `purge` deletes it |
| `$HERMES_HOME/plugin-data/polytropos/achievements.json` | The unlocks with their time and the counts so far, see [Unlocks](#unlocks), mode 0600; uninstall leaves it, and `purge` deletes it |
| `$HERMES_HOME/plugin-data/polytropos/onboarding.json` | The welcome dialog's answer and the skipped and done steps of Setup; uninstall and `purge` leave it |
| `$HERMES_HOME/plugin-data/polytropos/ponytail-ledger.jsonl` | The `post_tool_call` hook's ledger of test runs and reuse, with one older file `.1`, see [The Ponytail view](#the-ponytail-view); uninstall leaves them, and `purge` deletes them |
| `$HERMES_HOME/plugin-data/polytropos/ponytail-debt.json`, `ponytail.json` | The shortcut debt per project and day for 90 days, and ponytail's marker word, mode 0600; uninstall leaves them, and `purge` deletes the debt and keeps the marker word |
| `$HERMES_HOME/plugin-data/polytropos/rtk-history.db` | rtk's ledger of this profile, which rtk writes while the profile's `.env` sets `RTK_DB_PATH`; uninstall leaves it, and `purge` deletes it |
| `$HERMES_HOME/plugin-data/polytropos/graphify-queries.jsonl` | graphify's log of the agent's queries, which graphify writes while the profile's `.env` sets `GRAPHIFY_QUERY_LOG`; uninstall leaves it, and `purge` deletes it |
| `$HERMES_HOME/tui-widgets/polytropos.mjs` | The TUI widget, see [The TUI widget](#the-tui-widget); uninstall removes it unless you changed it |
| `$HERMES_HOME/memory_store.db` | Holographic's facts, with the memory part, unless its `db_path` or scope says otherwise; uninstall leaves it |
| `~/.cache/qmd/polytropos-<hash>.sqlite` | qmd's index of the profile's notes folder, with the memory part, in `$XDG_CACHE_HOME` when that is set; uninstall takes the notes out and leaves the file |
| `~/.cache/polytropos/canary-matrix.json` | Cached stack-canary matrix |
| `~/.cache/polytropos/canary-matrix.json.failed` | Stamp of a failed matrix download, see [The published matrix](#the-published-matrix) |
| `~/.cache/polytropos/updates.json` | The last answer of the tab's update check, which counts for a day |
| `~/Library/LaunchAgents/io.github.lil-clanky.polytropos.freellmapi.plist` | FreeLLMAPI service on macOS |
| `~/.config/systemd/user/polytropos-freellmapi.service` | FreeLLMAPI service on Linux |
| `~/.local/bin/rtk` | rtk, `rtk.exe` on Windows |
| `~/.local/bin/ollama`, `~/.local/lib/polytropos/ollama/<version>/` | Ollama on macOS |
| `~/Library/LaunchAgents/io.github.lil-clanky.polytropos.ollama.plist` | Ollama's start at login on macOS, from the tab's Start Ollama; uninstall stops and deletes it when no profile uses Ollama |
| `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\FreeLLMAPI.lnk` | On Windows, the shortcut that the tab's Start at login makes, so that FreeLLMAPI's Store app starts when you sign in; uninstall leaves it and prints its path |

On Windows the Hermes paths are under `%LOCALAPPDATA%\hermes` instead of `~/.hermes`, and the `polytropos` folders under `~/.local/share`, `~/.local/state` and `~/.cache` are one folder, `%LOCALAPPDATA%\polytropos`. Windows keeps no POSIX modes, so the files marked mode 0600 are as private as their folder in the user's profile.

### state.json

`~/.local/state/polytropos/state.json` records what Polytropos changed, so that uninstall can undo it. Polytropos writes it with mode 0600. A file that cannot be read is moved aside to `state.json.corrupt`, and Polytropos starts with an empty record.

```json
{
  "version": 1,
  "profiles": {
    "<HERMES_HOME>": {
      "config_changes": [{"key": "model.provider", "old": "<old value>", "new": "polytropos-router"}],
      "integrations": [{"ran": ["hermes", "skills", "install", "official/software-development/ast-grep"],
                        "added": "<HERMES_HOME>/skills/software-development/ast-grep"}]
    }
  },
  "shared": {
    "freellmapi": {"installed_by_us": true, "profiles": ["<HERMES_HOME>"], "version": "<tag>", "mode": "managed"}
  }
}
```

`profiles` is keyed by the profile's Hermes home. `config_changes` lists each changed key with its first old value, `null` when the key did not exist, and its latest new value. Setup records each `model` key it changes on its own and never records `model.api_key`. The setup of Polytropos 0.1.1 recorded the whole `model` section under the key `model`, API key included, as it was before FreeLLMAPI's `setup-hermes` rewrote it. When Polytropos loads such a `state.json`, it turns that record into one record per key of the old and the new section and saves the file at once. The record for `model.api_key` holds no key. It holds only the `${...}` pointer that the setup wrote, `null` otherwise, and `old_dropped`, which says whether the old section had a key. See [uninstall](#uninstall). An MCP server that `install` added is recorded here too, under `mcp_servers.<name>`, and an entry that was there before is not recorded. `integrations` lists the other set-up commands that `install` ran for this profile, each with the folder or file it added or changed. `shared` has an entry per shared part, `freellmapi` or a program name, with the profiles that use it, whether Polytropos installed it and its version. The FreeLLMAPI entry also has the mode. For stack-canary the version is the short commit that `install` installed, which the doctor and `install` compare with the pin.

## Hermes v0.23.2 notes

- **Pack install.** `hermes plugins pack install` needs a terminal and one `y` at Hermes's review screen. It exits with status 1 when any entry fails. Hermes reads ponytail's `plugin.json` as an Agent Plugins manifest and refuses it, because the file has no `$schema`. That holds for v0.23.2, v0.23.3 and Hermes's main branch of 2026-11-23. The pack install prints `Plugin 'ponytail' is unavailable: plugin.json declares an unsupported or missing Agent Plugins schema.` and exits with status 1, also when the other plugins installed. `hermes plugins install` runs the same check. Hermes loads a plugin from its `plugin.yaml` when both files are there, so `hermes polytropos install` installs ponytail as a clone at its pinned commit, see [install](#install).
- **Install scan.** Hermes scans each plugin before it installs it, after the review screen, which shows no verdict. A `safe` verdict installs the plugin, and a `dangerous` verdict always stops it. A `caution` verdict stops a plugin in a pack install with `Security scan blocked plugin install:` and the findings. `hermes plugins install` of one plugin shows the findings and asks first. With `--force` Hermes accepts a caution verdict without printing the findings and only notes it in its log. The scan gives polytropos a caution verdict, with findings about launch agents, systemd services, git clones and `sudo`. polytropos writes a LaunchAgent or a systemd unit for FreeLLMAPI, clones the git repository of FreeLLMAPI, and its doctor names `sudo pmset -a sleep 0` as a fix for you to run. The first pack install therefore stops polytropos and prints its findings. Read them, then run the same command again with `--force`. This was read from Hermes's source and its scanner and has not been tried in a real install.
- **Reinstall.** Installing the pack over an earlier install needs `--force`. Without it each plugin that is installed already fails with a message that it already exists, except polytropos, which the scan stops first. With `--force` Hermes also accepts a caution verdict without printing the findings, and a dangerous verdict still stops the plugin. `hermes plugins pack install` without `--force`, or `hermes plugins install` of one plugin, shows the findings.
- **Shallow fetch.** Hermes fetches a plugin with `git clone --depth 1` and `git fetch --depth 1 origin <commit>`, and that fetch fails now and then with `fatal: shallow file has changed since we read it`. Hermes does not retry it, so run the install again with `--force`.
- **Plugin folders.** A pack entry with a `subdir` installs under the plugin's manifest name, so `plugins/polytropos_router` becomes `~/.hermes/plugins/polytropos-router/`.
- **Pack config seeds.** A seed lands at the top level of `plugins.entries.<plugin>` and only fills keys that are absent. Hermes refuses seed keys whose names match `(?i)(token|secret|passw(or)?d|api[_-]?key|private[_-]?key|credential|auth)`, and that pattern catches `max_tokens` and `api_key_env`.
- **Router key.** Hermes refuses a turn on the router when `FREELLMAPI_API_KEY` has no value for the profile, also when every route is local. The error starts with `No usable credentials found for provider 'polytropos-router'. Set FREELLMAPI_API_KEY.` When fallback providers are set with `hermes fallback`, the gateway and the TUI walk that chain instead, so the turn runs without the router. `hermes config set FREELLMAPI_API_KEY <key>` stores the key in the profile's `.env`.
- **Context minimum.** Hermes refuses a model that reports a context window below 64,000 tokens. The router reports at least 64,000.
- **Provider switch.** `hermes config set model.provider` removes `model.base_url` and `model.api_mode` when they belonged to the previous provider. Polytropos records both before it switches the provider, so uninstall can restore them.
- **Model section.** `hermes config set model '<mapping>'` is refused while `model` is a mapping, and a plain string goes into `model.default`. With `--force` Hermes replaces the whole section. Polytropos never sets the whole section. Setup and uninstall change one `model` key at a time.
- **Output limit.** Hermes has no setting for the output limit, so a normal turn reaches the router without `max_tokens`. Hermes sets a one-time `max_tokens` when it retries a request. See [Window fit](#window-fit).
- **Asynchronous auxiliary calls.** Hermes awaits `chat.completions.create` in an asynchronous auxiliary call, such as vision analysis. The router then routes the request on a worker thread. See [Hermes's asynchronous calls](#hermess-asynchronous-calls).
- **Gateway restart.** A running gateway loads plugin changes only after `hermes gateway restart`. The commands print it and leave the restart to you, because a restart interrupts running chats. In the tab, Restart gateway restarts it through Hermes's own restart after a question, and Polymetis's Start now reloads the gateway's plugins.

## Not included

These were considered for version 1 and left out.

| Item | Reason |
|---|---|
| OSS worker from the FreeLLMAPI control panel | The maintainer's own contribution workflow |
| Tailscale remote access | Personal network setup with its own security questions |
| Odysseus | A separate project |
| langfuse | Needs a Langfuse server or account. The router's local traces cover version 1. |
| bubblewrap | Linux-only sandbox, unrelated to model choice and token use |
| Hermes WebUI | Interfaces are out of scope for version 1 |
| advanced-delegation | Overlaps with the core settings `delegation.provider` and `delegation.model`. It can be revisited if subagents need routing. |
| nvidia-switchyard, cortiq-hermes-router, kfchow-llm-value-router | Other routers. Two routers in one session would conflict. |
| ui-ux-pro-max | No working Hermes support |
| markitdown | Document conversion, unrelated to model choice and token use |
| llm-wiki, code-wiki | Overlap with graphify and qmd |
| Serena, codebase-memory-mcp | Overlap with graphify and ast-grep, and keep an index resident in memory |
| grill-me | An interview skill. Users can install it from the Skills Hub. |
| codex-on-mac | Tied to the maintainer's own ChatGPT account |

## For maintainers

### Releases

A release takes two commits, because the pack file can only pin a commit that already exists.

1. Commit the code.
2. Run `python scripts/release.py`. It sets the `ref` of each `Lil-Clanky/polytropos` entry in `hermes-pack.yaml` to that commit, which is `git rev-parse HEAD` unless you pass `--sha <commit>`. `--repo` picks another repository. The script rewrites the `ref` lines only, and exits with status 1 when no entry matched.
3. Commit the pack file, tag this second commit and publish a GitHub release for the tag.
4. For the Hermes plugin catalog, open a pull request on `NousResearch/hermes-agent` that sets `sha` and `version` in `plugin-catalog/polytropos.yaml` and in `plugin-catalog/polytropos-router.yaml` to the code commit from step 1. A maintainer reviews the commits between the old and the new pin before the catalog moves.

The pack pins Polymetis to a commit of its own repository, `Lil-Clanky/polymetis`. Move that pin with `python scripts/release.py --repo Lil-Clanky/polymetis --sha <commit>` before step 3. The Polymetis view of this release needs Polymetis's panel contract (Lil-Clanky/polymetis#2, 0095e26 or later); with an older pin it shows no live decisions, turn ids, groups or explain.

### Pins

`versions.lock` pins FreeLLMAPI (tag, commit, Node range and CLI version), the programs and the third-party plugins. A comment above each section says where its values came from and gives the license. `python scripts/check_updates.py` compares the pins with the newest upstream releases and prints the updates as JSON, and `--lock PATH` reads another lock file. `--apply <component>` writes one update into `versions.lock`. For ponytail and superpowers it also sets their `ref` in `hermes-pack.yaml`. The components are `freellmapi`, `freellmapi-cli`, `rtk`, `graphify`, `ast-grep`, `ponytail`, `superpowers` and the optional programs `opencode`, `qmd` and `context7`, whose versions come from npm; the dashboard's update check uses the same list. Three pins are moved by hand: stack-canary's, a commit of a repository without releases; Ollama's, which follows the newest row of the stack-canary matrix where the local model passes, not Ollama's newest release; and Polymetis's `ref` in `hermes-pack.yaml`, as above. So is `[hermes] tested`, the Hermes releases Polytropos was tested on, after a test on a new release.

After a change to `versions.lock`, run `python scripts/sync_shared.py`, which copies the file into `plugins/polytropos/`. A pack install copies only the plugin folders, so the commands read that copy.

### The weekly bump job

`.github/workflows/bump.yml` runs every Monday at 06:17 UTC, and you can start it by hand (`workflow_dispatch`). It asks `check_updates.py` which components have an update and starts one job per component. Each job applies its update, runs `sync_shared.py` and the tests without the `e2e` ones, and pushes the branch `bump/<component>`. Then it opens a pull request for that branch, or updates the open one, so there is one pull request per component. For FreeLLMAPI the job also builds the new tag, starts it with an empty database, and checks that `/livez` answers and that `/v1/models` answers 200 or 401 with JSON. Because the database starts empty, CI does not check a database migration. On a user's machine the update backs up the database first and rolls back when the new version does not answer, and `hermes polytropos rollback freellmapi` restores the backup by hand.

The job needs the repository setting "Allow GitHub Actions to create and approve pull requests", under Settings, Actions, General, Workflow permissions. Without it the job cannot open the pull request.

### Shared code

`shared/polytropos_shared/` holds the code that both plugins use, such as the paths, the memory guard and the canary reader. `python scripts/sync_shared.py` copies it into `plugins/polytropos/_shared/` and `plugins/polytropos_router/_shared/`, and `--check` exits with status 1 when a copy differs. The copies are committed, because Hermes installs a plugin folder straight from git. The test run syncs them at the start, and CI runs `--check` before the tests.

### Tests

CI (`.github/workflows/test.yml`) runs on `ubuntu-latest`, `macos-latest` and `windows-latest` with Python 3.11 and 3.13. It installs `openai>=2`, `pytest`, `pyyaml`, `fastapi` and `httpx`, runs `python scripts/sync_shared.py --check` and then `python -m pytest -q -m "not e2e"`. The router tests run against a fake OpenAI-compatible server on loopback, `tests/fake_openai.py`, and the `tmp_home` fixture points `HOME`, `HERMES_HOME` and the XDG folders at a temporary folder. The end-to-end tests in `tests/e2e` are marked `e2e` and run only on your own machine with `POLYTROPOS_E2E=1`. `python scripts/hermes_sandbox.py build-root .sandbox/e2e` builds their root, and `scripts/hermes_sandbox.py` makes the isolated Hermes homes inside it. The README's development section says how to run them.

