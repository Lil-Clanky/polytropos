# Polytropos

![Odysseus turns a switch between a local chip and the cloud](docs/images/banner.webp)

Polytropos is a plugin pack for [Hermes Agent](https://github.com/NousResearch/hermes-agent). It sets up an existing Hermes install to use free cloud models through [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi) and small local models through [Ollama](https://ollama.com), on macOS, Linux and Windows.

The pack has two plugins of its own.

- `polytropos-router` is a model provider. A session runs on its model `auto`, and the router chooses a real model for each turn. A short classifier call puts the turn on the `simple` or the `complex` route, and each route is a list of models that the router tries in order. A local model only gets the turn when the machine has memory to spare and the request fits the `context_window` set for it.
- `polytropos` adds the `hermes polytropos` command. It installs the other parts at pinned versions, runs FreeLLMAPI as a background service on macOS and Linux, and checks that everything works together. It also pauses turns on a local model when memory runs low, and keeps the machine awake while a turn runs.

Every command, setting and path is listed in [docs/reference.md](docs/reference.md).

## What gets installed

| Part | What it does | Installed by |
|---|---|---|
| polytropos, polytropos-router | The two plugins above | The pack |
| superpowers | Hermes plugin with a set of working skills | The pack |
| polymetis | Hermes plugin that decides per session which skills a model gets, see [Polymetis](#polymetis) | The pack |
| ponytail | Hermes plugin for shorter replies and smaller code changes | `hermes polytropos install` |
| FreeLLMAPI | Local server that pools the free tiers of many model providers behind one OpenAI-compatible API | `hermes polytropos install` |
| rtk | Compresses command output to save tokens | `hermes polytropos install` |
| graphify | Builds a graph of a codebase or a folder of documents, with a Hermes skill | `hermes polytropos install` |
| ast-grep | Structural code search, with the official Hermes skill | `hermes polytropos install` |
| stack-canary | Tests whether a model's tool calls work | `hermes polytropos install` |

`hermes polytropos install` also offers these, with one question each.

| Part | What it does |
|---|---|
| OpenCode | Coding agent for the terminal, set up to use FreeLLMAPI, with the opencode skill |
| qmd | Local search over notes and documents, with the qmd skill. It runs local models of its own, which takes memory. |
| context7 | MCP server with library documentation |
| Ollama | Local model runtime, installed on macOS only when it is missing. On Linux and Windows install prints Ollama's own install command for you to run. |
| Memory | Holographic as the profile's memory provider, search by meaning through a small model in the local Ollama, and a folder of notes the agent can search. See [Memory](#memory). |

The programs are pinned in [versions.lock](versions.lock) and the plugins in [hermes-pack.yaml](hermes-pack.yaml), each at a fixed version or commit.

## Requirements

- Hermes Agent v0.23.2 or v0.23.3, installed and working. The doctor warns when it finds another version.
- macOS, Linux with systemd, or Windows. The FreeLLMAPI service runs as a LaunchAgent on macOS and as a systemd user unit on Linux. On Windows FreeLLMAPI is its own desktop app, which you install, or a FreeLLMAPI that you run yourself, see [On Windows](#on-windows).
- A Mac on arm64 or x86_64, a Linux machine on x86_64 or aarch64, or a Windows PC on x86_64. rtk has release downloads for these machines only. On another machine Polytropos leaves rtk out, says so once, and installs the other parts.
- git and [uv](https://docs.astral.sh/uv/).
- Node.js `>=20.18.0 <25.0.0` with npm, to build and run FreeLLMAPI. Polytropos does not install Node, and the doctor checks its version. On Windows only the optional npm programs need Node.
- `~/.local/bin` on your `PATH`, `%USERPROFILE%\.local\bin` on Windows. Polytropos puts rtk there, and on macOS also Ollama. uv puts its tools there too, and `uv tool update-shell` adds the folder to the `PATH`.

## Install

Run these commands in a terminal, in the Hermes profile you want to set up.

```sh
git clone https://github.com/Lil-Clanky/polytropos
hermes plugins pack install polytropos/hermes-pack.yaml
```

This first pack install stops polytropos and prints the findings of Hermes's install scan, as step 2 below explains. Read them, then run the pack install again with `--force`.

```sh
hermes plugins pack install --force polytropos/hermes-pack.yaml
```

Then run the doctor, which reports what is still missing.

```sh
hermes polytropos doctor
```

Install the rest. Install asks before it installs ponytail and before each optional program.

```sh
hermes polytropos install
```

Add your provider keys in FreeLLMAPI's dashboard and copy its unified API key, as step 5 below explains. Store that key in the profile, then run setup.

```sh
hermes config set FREELLMAPI_API_KEY <unified key>
hermes polytropos setup
```

Run the doctor again. It can ask whether to make the router the default model.

```sh
hermes polytropos doctor
```

Then open the Polytropos tab in Hermes's web dashboard.

```sh
hermes dashboard
```

Here is what each step does.

1. **Get the pack file.** Clone the repository, or download `hermes-pack.yaml` at a release tag from `https://raw.githubusercontent.com/Lil-Clanky/polytropos/<tag>/hermes-pack.yaml` and install that file. Releases do not attach the file.
2. **Install the pack.** Hermes shows its review screen, a list of the plugins with their sources and pinned commits, and asks you to confirm with `y`. That question is why the pack install needs a terminal. Then Hermes scans each plugin before it installs it. On Hermes v0.23.2 the first run stops polytropos and prints the findings of its scan, prints a failure line for ponytail, and exits with status 1. The scan gives polytropos a caution verdict, with findings about launch agents, systemd services, git clones and `sudo`. They come from what the plugin does. It writes a LaunchAgent or a systemd unit to run FreeLLMAPI, it clones the git repository of FreeLLMAPI, and its doctor names `sudo pmset -a sleep 0` as a fix for you to run. Read the findings for polytropos, and for any other plugin that the scan stopped, then run the same command again with `--force`. With `--force` Hermes installs a plugin with a caution verdict without printing its findings, and a dangerous verdict still stops the plugin. The second run installs polytropos, polytropos-router, polymetis and superpowers and prints the ponytail failure again. Hermes refuses ponytail's `plugin.json` in every git install, also on v0.23.3, so step 4 installs ponytail as a clone instead, see [Hermes v0.23.2 notes](docs/reference.md#hermes-v0232-notes). When an entry fails with `fatal: shallow file has changed since we read it`, run the command with `--force` once more. What this step says about the scan was read from Hermes's source and its scanner and has not been tried in a real install.
3. **Run the doctor.** On a new install it reports FreeLLMAPI, ponytail and the programs as missing.
4. **Install the rest.** `hermes polytropos install` builds FreeLLMAPI at its pinned tag and runs it as a service on `127.0.0.1:3001`. It asks before it clones a missing ponytail at its pinned commit into the profile's `plugins/` and enables it, the way ponytail's own install guide describes, and leaves a ponytail that it did not clone as it is. It installs the default programs, and asks about each optional one. When a FreeLLMAPI already answers on port 3001, Polytropos uses that one as it is and leaves its updates to you. To let Polytropos run it instead, stop it and run `hermes polytropos adopt --from <its checkout>`. When another program holds port 3001, install stops and asks you to free the port first.
5. **Add provider keys.** Open FreeLLMAPI's dashboard at http://127.0.0.1:3001, add your provider keys, and copy FreeLLMAPI's unified API key, which the next step stores.
6. **Connect Hermes.** `hermes config set FREELLMAPI_API_KEY <unified key>` stores the key in the profile's `.env`. Then `hermes polytropos setup` asks whether to make the router the default model, and writes the router settings with `hermes config set`. Setup stops when the profile has no `FREELLMAPI_API_KEY`. It changes the `model` section only after a yes, one key at a time, and records the old values so that uninstall can put them back. Routes and a classifier that the profile has already stay, so setup can run again. When Ollama answers on 127.0.0.1:11434 and the router has no Ollama upstream, setup asks whether to add it to the router, with its best downloaded model first on the simple route. `hermes polytropos default` makes the router the default model later, and changes nothing else.
7. **Run the doctor again.** When no check fails, the profile has `FREELLMAPI_API_KEY` and the router is not the default model yet, the doctor asks whether to make it the default. Without the key it prints the `hermes config set FREELLMAPI_API_KEY` command instead.
8. **Open the tab.** `hermes dashboard` serves Hermes's web dashboard, by default at http://127.0.0.1:9119, and the Polytropos tab is at http://127.0.0.1:9119/polytropos. It shows the health of each part, the doctor with a button that runs it, every routing decision, the models, and FreeLLMAPI with its providers, keys and quota, see [The dashboard](#the-dashboard).

### On Windows

On Windows Polytropos does not build or run FreeLLMAPI. Install FreeLLMAPI's desktop app from the [Microsoft Store](https://apps.microsoft.com/detail/9PBN6G8K2B7F), where it is signed and updates itself, or as the unsigned `.exe` installer from its [releases](https://github.com/tashfeenahmed/freellmapi/releases), and open it. `hermes polytropos install` records it in external mode and says the same. The app serves the API on `127.0.0.1:31415`, and a click on its tray icon opens the dashboard. There you add your provider keys, and the Keys page shows the unified API key for step 6. When that port was taken, the app uses the next free one and saves it in `%APPDATA%\FreeLLMAPI\config.json`, where Polytropos reads it. The Store app keeps its own copy of that file under `%LOCALAPPDATA%\Packages\TashAhmed.FreeLLMAPI_<id>\LocalCache\Roaming\`, and Polytropos reads that copy first. `setup` asks for FreeLLMAPI's URL and offers the one at that port. When the app moves to another port later, run `hermes polytropos setup` again, because setup writes that URL into the router settings, and restart the gateway. Setup then changes only that URL and keeps your routes. You can also run FreeLLMAPI yourself, for example from its source with `npm run dev`, which serves the API on `127.0.0.1:3001`. Polytropos uses the desktop app's port only when it finds the app's `config.json`, and `127.0.0.1:3001` otherwise. Install does not install Ollama on Windows either. It prints Ollama's PowerShell install command.

### From the plugin catalog

When Polytropos is listed in the Hermes plugin catalog, you can install its two plugins by name instead of with the pack.

```sh
hermes plugins install polytropos
hermes plugins install polytropos-router
```

Hermes installs each one at the commit the catalog pins and does not stop at a caution verdict of its scan, because a maintainer read the code at that commit. superpowers comes with the pack only, and polymetis installs on its own as described under [Polymetis](#polymetis). Then continue with `hermes polytropos doctor` as above.

### The FreeLLMAPI key

Hermes needs `FREELLMAPI_API_KEY` for every turn on the router, also when all routes are local. Without it Hermes stops the turn with an error that starts with `No usable credentials found for provider 'polytropos-router'. Set FREELLMAPI_API_KEY.` When fallback providers are set with `hermes fallback`, the gateway and the TUI run the turn on the first fallback that has credentials instead, without the router. `hermes config set FREELLMAPI_API_KEY <key>` stores the key in the profile's `.env`.

### Restarting the gateway

A running gateway keeps the old plugin code until it restarts. Hermes prints `hermes gateway restart` after a pack install, and `hermes polytropos uninstall` prints it when it changes plugins. Polytropos does not restart the gateway on its own, because a restart interrupts running chats. Where the tab offers Restart gateway, it asks first and then restarts the gateway through Hermes's own restart, as Hermes's System page does. Polymetis's Start now asks the running gateway to load its plugins again. Everywhere else Polytropos prints `hermes gateway restart` and leaves it to you.

### Profiles

`hermes polytropos` works on the active Hermes profile. Plugins, settings and the FreeLLMAPI key belong to a profile, so run the install steps in each profile that should use Polytropos, for example `hermes --profile <name> polytropos setup`. FreeLLMAPI and the programs are shared by the whole machine. Polytropos records which profiles use each shared part, and an uninstall from one profile removes a shared part only when no other profile uses it. In a second profile, `hermes polytropos install` adds the Hermes skills, rtk's Hermes plugin and the MCP entries that this profile lacks, and records them for this profile, so that its uninstall removes only those.

## What the router shows

<!-- router WP: the steps arrive with the answer (audit 170) -->
When the answer starts, the router shows its steps so far as the reasoning of the reply: the classifier, skipped and failed models, and the model that answers. Before that, during the classifier call or a retry, the reply shows nothing yet. Hermes shows reasoning as a thinking block in the desktop app, the TUI and the CLI by default, and on a chat platform such as WhatsApp or Telegram only when `display.show_reasoning` is on for that platform. A block looks like this.

```
Polytropos router
- Classifier: simple (0.4 s)
- ollama/llama3.2:3b skipped: needs 19k tokens, window 8k
- Model: freellmapi/auto → groq/llama-3.3-70b
```

The lines hold no message text and no keys. The router takes them out of the conversation before it sends the conversation on, so its models never get them. A provider other than the router does get them with the reasoning of earlier replies, after a switch with `/model` or when Hermes moves a turn to a fallback provider. `hermes config set plugins.entries.polytropos-router.show_steps false` turns them off. See [Steps](docs/reference.md#steps).

When nothing listens at the URL of any model that the router tried for a turn, for example because FreeLLMAPI is not running, the router tries once more after 2 seconds, in case it was restarting. Then the turn ends with a message that names that URL, instead of Hermes retrying for minutes. When you set fallback providers with `hermes fallback`, Hermes tries those first.

## The dashboard

Hermes's web dashboard, `hermes dashboard`, gets a tab **Polytropos** for the profile it shows. Its Overview starts with the Setup card until setup is finished, then with what needs attention, the worst first, each with a button for a fix that the tab can run or a command to copy.

- **Overview.** The health of FreeLLMAPI, Ollama, the memory guard and memory. Today's requests, how many went to a local model and how many to the cloud, why the local model was passed over, the last 7 days, the latest requests, and the doctor with a Run the doctor button and a link to the Doctor view.
<!-- p2-live-ui -->
- **Routing log.** Every turn from the router's traces, one row per turn, newest first; a turn that runs is on top and fills in live. Each row names its chat, by its title in Hermes or as Untitled chat, and links to it. Search it by chat, model, platform or error. Open a turn to see its route map, drawn as it happens: how the turn got its route, which models were passed over or failed and why, FreeLLMAPI's own attempts behind its `auto`, the model that answered, which lights up, how long it thought and answered, the tokens and what happened to memory.
- **Live turns.** The Overview's Now card shows the turns that run right now with their route maps, and a ring beats around the header's status dot while one runs. Hermes's Chat page gets a strip with the newest turn of the chat you resumed, or of this profile in a new chat, and what it does, and the Sessions page one with today's turns, the share answered on this machine and the failures. See [Live routing in the dashboard](docs/reference.md#live-routing-in-the-dashboard).
<!-- end p2-live-ui -->
- **Models.** The local Ollama models with their size, the memory their context takes at the window you set, whether they fit next to what is loaded, and their tool check. FreeLLMAPI's models and whether they need a key.
  <!-- p2-freellmapi-ui -->
- **FreeLLMAPI.** Its health with one button for what to do, such as Connect, Start or Install from the Store, the first steps, the providers with a key helper that adds and tests your keys, each provider's quota with when it resets and when it may run out, this month's use, and the service with its last log lines. Hermes's Keys page gets a card for `FREELLMAPI_API_KEY` and its Logs page the service card, a short banner shows above every page while FreeLLMAPI is down, and a notice says when a provider's free quota runs low. See [FreeLLMAPI in the dashboard](docs/reference.md#freellmapi-in-the-dashboard).
  <!-- end p2-freellmapi-ui -->
<!-- p2-rtk-graphify -->
- **Token savers.** What rtk saved (its estimate) and for whom, per project too, a warning when rtk stopped rewriting the agent's commands, and rtk's settings next to its numbers. The graphify graph of each project Hermes knows, how fresh it is, its report and how often the agent asked it, with a button that builds or refreshes it for free. See [Token savers](docs/reference.md#token-savers-rtk-and-graphify).
<!-- end p2-rtk-graphify -->
- <!-- p2-polymetis-ui -->**Polymetis.** Polymetis on or off and its modes, each saying what it changes and from when; an experiment that runs a share of sessions without skills; its decisions as turns run, in words, with their requests in the routing log; every skill Hermes has, with Pin, Block, Turn off in Hermes and its SKILL.md; Try a message; the numbers of `hermes polymetis report`; and its files. Not installed, it offers the install.<!-- end p2-polymetis-ui -->
- **Memory.** Holographic's facts, which you can search and forget, how full `MEMORY.md` and `USER.md` are, and the notes folder, which you can index again.
- **Settings.** The router's routes, which you can reorder, the default route, the classifier, channel hints, the steps, the routing log and the windows of the upstreams; whether stored memories go to cloud models; the memory guard and the sleep hold; and Polymetis's settings. A change applies from the next turn. Where an upstream is and which key it uses stay in `config.yaml`, so that no save from the browser can send a key elsewhere.
<!-- p2-ponytail -->
- **Ponytail.** ponytail's board for Hermes: chats, busy time, tokens and cost per day and per project, the level per chat, the tests after the last change, the callers left open and reuse, a 12-week activity honeycomb, a share card to save as PNG or SVG, and a read-only lane for Claude Code when ponytail's band files exist. A card with ponytail's install against its pin, on or off in the profile, a switch for its default level, what it adds to each turn, its commands, its published benchmark and the turns it was left out of for local models. The shortcut-debt ledger with a prompt per shortcut, and the last review and audit per project with their chat. In Hermes Desktop, a band above the chat input with the chat's level, today's tokens, the last tests and the callers left open. See [The Ponytail view](docs/reference.md#the-ponytail-view).
<!-- end p2-ponytail -->

<!-- p2-parts -->
- **Parts.** Every part of the pack with its state, its version against the pin, where it lives and its actions: turn a plugin of the pack on or off, check for updates with links to the release notes, update the programs and FreeLLMAPI, restart a gateway that still runs older router code, stack-canary's verdicts on the models in the routes, whatsapp-human-pace's delays and how many chats wait, and what the optional programs added and need. The Overview lists the companions with their versions.
- **Doctor.** Every check of the last run, grouped by part, with its fix as a button or a command to copy. Run the doctor again or check one part again, and read the run's output and exit code.

Hermes's Plugins page gets a card with what Polytropos installed against the versions it pins, and its update buttons.
<!-- end p2-parts -->
<!-- p2-onboarding -->
The tab's **Setup** view is the first-run checklist: FreeLLMAPI, its key, the router as the default model, a local model, memory, the token savers, which providers may see prompts, Hermes Desktop and, on Windows, FreeLLMAPI at login. Each step shows its state now and the one action that completes it, or the command when the dashboard cannot run it, and checks again when the action ends. Optional steps can be skipped, and a finished setup becomes a short summary. The first time a profile opens the dashboard, a welcome dialog says what Polytropos does and offers Set up, which opens the checklist, or Later. It shows once per profile, because the answer is saved in the profile and not in the browser. After Later, a line above the other pages, and in Hermes Desktop above the chat's input, says what is left until setup is done or you turn it off. Hermes Desktop's Polytropos page has the same Setup tab and welcome. See [Setup and the welcome dialog](docs/reference.md#setup-and-the-welcome-dialog).
<!-- end p2-onboarding -->

Hermes's Analytics page gets a card with the split between local and cloud, which Hermes itself cannot show because every turn runs on the model `auto`. The Skills page gets a card on Polymetis, and the header a status dot. The tab reads files and asks the services on this machine, apart from the outside hosts that [What stays on this machine](#what-stays-on-this-machine) lists, and FreeLLMAPI's key stays in the dashboard's server. See [Dashboard](docs/reference.md#dashboard).

<!-- p2-local-models -->
**Models** also finds the llama.cpp server Hermes runs for its own local model and offers it to the router next to Ollama, which stays the default. It checks whether a model and its context fit this machine before a download, offers a small model when Ollama has none, tests a model's tool calls with one click, and warns when a local model on a route gets nothing because its window is 0. Its cloud part and the route editor in Settings offer only the models that can answer now, `auto:fast` and `auto:smart` included. Hermes's Models page gets a card that says which models answered the requests Hermes counts as `auto`. See [Local and cloud models](docs/reference.md#local-and-cloud-models).
<!-- end p2-local-models -->
<!-- p2-achievements -->
The tab's **Achievements** view counts what the router did in this profile: badges in Hermes's five tiers, Copper to Olympian, and levels with XP and a rank. Hermes's own Achievements page sees only the model `auto` while the router answers, so its model badges stay locked; Polytropos adds a section there with Open Weights Pilgrim, Five-Model Flight, Multi-Model Mage and Provider Polyglot, counted from the models that really answered. A new unlock shows once, as a toast in the dashboard with a short badge animation (none under reduced motion), or as a notice in Hermes Desktop, and an unlocked badge can be saved or copied as a share card. See [Achievements](docs/reference.md#achievements).
<!-- end p2-achievements -->
<!-- p2-desktop -->
## Hermes Desktop and the TUI

Hermes's desktop app gets a Polytropos part of its own, which you turn on under Capabilities, Plugins.

- **Live route.** While a turn runs, its route right above the input: the models passed over, the failed tries and the model that answers, local or cloud. Then one line with the model, the time and the tokens.
- **Status bar.** The health and today's local share, with a menu that has the checks, the last route and the free quota pools with the least left.
- **Page.** Now, Overview, Routing log, Models and FreeLLMAPI, with a button that opens the web dashboard's tab where it has more.
- **Settings and commands.** The router's main switches in Settings, Polymetis's too when it is installed, and four commands in the palette.
- **Notifications.** When FreeLLMAPI goes down, a free quota pool runs low or the memory guard pauses local models.
- **Chats.** Where each chat ran, in the chat list; the router's models marked local or cloud in the model menu; and a **Keep on this machine** button that keeps a chat on local models.

`hermes polytropos install` also adds a card to Hermes's TUI with the last route, today's split and the lowest free quota pool, which `/polytropos-glance` opens and closes. See [Hermes Desktop](docs/reference.md#hermes-desktop).
<!-- end p2-desktop -->

## Memory

`hermes polytropos install` asks whether to set up memory, and `hermes polytropos install --only memory` does it without that question. `--all-optional` never includes it, because it changes how the agent remembers. It needs the router 0.4.0 or later in the profile, the version that keeps stored memories from cloud models.

- **Holographic.** Install runs `hermes plugins install holographic`, which installs [Holographic](https://github.com/itpartypattaya/hermes-plugin-holographic), a community plugin, from Hermes's plugin catalog, at the commit that catalog pins, and makes it the profile's memory provider. Holographic keeps facts in `memory_store.db` in the profile and adds the facts that match each turn, 500 tokens at most. A profile with another memory provider is left alone.
- **Search by meaning.** When the router has a local Ollama, or Ollama answers on 127.0.0.1:11434, install pulls the embedding model `nomic-embed-text:v1.5`, about 274 MB, and points Holographic at it, without a key. Without a local Ollama, Holographic finds facts by their words. A new embedding model means Holographic has to embed every fact again.
- **Notes.** Install asks for a folder of Markdown notes, such as an Obsidian vault, or takes it with `--vault FOLDER`. qmd indexes it in an index of this profile, with its keyword search only, so none of qmd's models load. The agent then gets the tools `notes_search` and `notes_read`. Hermes lists plugin tools behind its tool search, so a model finds them with `tool_search` and calls them with `tool_call`.

Requests to cloud models leave out recalled facts and what these tools return, also through Hermes's tool search, unless you set `memory_to_cloud: allow`. [What stays on this machine](#what-stays-on-this-machine) names the cases where memory can still reach a cloud model, such as a context compression. Holographic reads its database for every recall, so a fact you forget in the dashboard stops coming back from the next turn. Copies in earlier sessions stay.

<!-- p2-memory-ui -->
The dashboard's Memory view draws Holographic's facts and your notes as one graph, asks what Holographic cannot settle alone (contradictions, look-alike facts, stale `MEMORY.md` entries) with a button per answer, and lets you correct, confirm or forget a fact and edit or remove an entry of `MEMORY.md` and `USER.md`. Hermes Desktop shows the same graph in a pane beside the chat, where new facts appear within seconds. [The reference](docs/reference.md#the-memory-view) has the details.
<!-- end p2-memory-ui -->

## What the doctor checks

`hermes polytropos doctor` prints one line per finding, marked `ok`, `warn`, `fail` or `info`, with a fix on the next line where it has one. It exits with status 1 when a check fails. It looks at the following.

- The Hermes version.
- The pack plugins, against the commits pinned in `versions.lock` and the commit of the installed polytropos plugin.
- Whether FreeLLMAPI answers at the address the router uses, by default 127.0.0.1:3001, or on Windows the desktop app's port when the app is installed, whether it accepts the profile's `FREELLMAPI_API_KEY`, and in which mode Polytropos runs it.
- Whether the Node version fits FreeLLMAPI, unless FreeLLMAPI runs in external mode or on Windows.
- The router settings, cloud models with a window below Hermes's minimum of 64,000 tokens, and upstreams that do not answer.
- A leftover `router:` section from Hermes's closed router pull request, which Polytropos ignores.
- Whether chats still run an older router than the one installed, which `hermes gateway restart` fixes.
- The pinned programs and their versions.
- Whether rtk's Hermes plugin is in the profile and enabled, and finds rtk on the `PATH`.
- Whether rtk's Hermes plugin rewrote the agent's commands lately.
- stack-canary results for the models in the routes.
- Whether the local models fit a machine with 16 GB of RAM or less.
- Files in `~/Downloads`, `~/Desktop` and the home folder whose names look like key exports. It reads names and permissions only.
- The other Hermes profiles, and whether Polytropos is installed in them.
- ponytail's token cost in gateway chats.
- Whether the machine goes to sleep while Hermes's gateway runs in the background: on macOS with its LaunchAgent (`pmset -g`), on Windows with its gateway script or Startup entry (`powercfg /query`), and on Linux with a `hermes-gateway*.service` user unit (`systemctl is-enabled`, `gsettings get` and `busctl get-property` on logind). The doctor shows the command that changes it, such as `sudo systemctl mask sleep.target ...` on Linux, and leaves it to you.
- Whether `MEMORY.md` or `USER.md` look like they hold a secret. The doctor names the file, never the text. With the memory part also Holographic, the embedding model in Ollama and the notes folder.
- Polymetis, when it is installed: whether it is on, its settings and its log folder, whether its smaller requests for local models can work, and whether its experiment waits for the gateway to load it again.

## Updates

```sh
hermes polytropos update
```

`update` brings the programs and FreeLLMAPI, when Polytropos runs it, to the versions that the installed polytropos plugin pins in its `versions.lock`. It installs a missing ponytail after a yes, moves the ponytail it cloned to a new pin, and for a ponytail that Hermes installed at another commit it prints the command that moves it. It asks before it changes anything. `hermes polytropos update programs` and `hermes polytropos update freellmapi` update one part.

`update` does not change the Polytropos plugins themselves. Hermes updates those, so each new plugin commit goes through Hermes's own install and scan. After a catalog install, `hermes plugins update` moves the plugins to the commit the catalog pins. After a pack install, download `hermes-pack.yaml` of the newer release, or pull your clone, and run `hermes plugins pack install --force` on it. Then run `hermes polytropos update` to bring the other parts to the versions of that release.

Before a FreeLLMAPI update, Polytropos prints the installed tag, the new tag and a GitHub link that compares the two. It builds the new version next to the running one, stops the service, backs up the database and keys, starts the new version and checks that it answers. Then stack-canary runs its tool checks once on a cloud model from the router's routes. Polytropos puts the backup and the old version back when the new version does not answer within 60 seconds, or when the tested model does not pass all six checks, A1 to A6. A stack-canary `error`, such as a rate limit, counts as not passing. When the tool-call check cannot run at all, for example because stack-canary is not installed or no route has a cloud model on this machine, update says why and keeps the new version. To go back by hand later, run `hermes polytropos rollback freellmapi`. It asks first, because a rollback loses the changes made in FreeLLMAPI since the update.

Polytropos does not update anything until you run `update`.

## Uninstall

```sh
hermes polytropos uninstall
```

Uninstall sets the settings that Polytropos changed in this profile back to their old values. When you made the router the default model, the model you used before comes back. It also undoes the integrations that `install` recorded for this profile, such as the Hermes skills, the context7 MCP entry and the ponytail clone. It removes the FreeLLMAPI service and the programs that Polytropos installed, once no other profile uses them. At the end it prints a `hermes plugins remove` command for each pack plugin. Run those yourself, then `hermes gateway restart`. When a restore, an undo or a removal fails, uninstall exits with status 1 and keeps its record, so the next uninstall tries again.

Some things stay.

- FreeLLMAPI's database, the provider keys, the update backups, the password of the FreeLLMAPI dashboard account that install created and the tab's session with that dashboard, in `~/.local/share/polytropos/freellmapi`. On Windows the folder holds only the session. `hermes polytropos uninstall --purge-data` deletes that folder after you type `yes`.
- Programs that were on the machine before Polytropos, and the skills and MCP entries that the profile had before the install.
- Shared parts that another profile still uses.
- A FreeLLMAPI that Polytropos did not install. Polytropos leaves it alone.
- On Windows, FreeLLMAPI's desktop app, also when the tab installed it from the Microsoft Store, and the shortcut `FreeLLMAPI.lnk` that the tab's Start at login put in your Startup folder, so FreeLLMAPI still starts when you sign in. Uninstall prints where the shortcut is. Remove both yourself.
- The `FREELLMAPI_API_KEY` line that `hermes config set` or the tab's Connect wrote to the profile's `.env`.
- The changes that FreeLLMAPI's `setup-opencode` made for OpenCode. It added the `freellmapi` provider and a default model to `~/.config/opencode/opencode.json`, and stored FreeLLMAPI's key under `freellmapi` in `~/.local/share/opencode/auth.json`. Uninstall prints both paths, and you change them by hand.
- Polytropos's own files in `~/.local/state/polytropos`, `~/.cache/polytropos` and `~/.local/share/polytropos/canary`, and the profile's `plugin-data/polytropos`. On Windows the first three are all in `%LOCALAPPDATA%\polytropos`. `hermes polytropos purge` deletes, after you type `yes`, this profile's lines in the routing log, its daily tally, and what `plugin-data/polytropos` holds about its use: the doctor's results, the job logs, the achievements, ponytail's ledger and debt trend, rtk's ledger for this profile, graphify's query log and the Memory view's notes cache. Badges and levels do not come back after a purge. Your ponytail marker word and the welcome's answers stay. See [purge](docs/reference.md#purge), which also says what Hermes's backup leaves out.
- Holographic's facts, by default in `memory_store.db` in the profile, and your notes folder. Uninstall removes Holographic and takes your notes out of qmd's index, prints where the facts are, and asks before it deletes the embedding model from Ollama.
- The `graphify-out/` folder of each project whose graph was built. Uninstall takes graphify's git hooks and merge driver out of the repositories where Keep fresh on commit put them, unless graphify is gone already: then it names each repository, and you take graphify's lines out of `.git/hooks`, `.git/config` and `.gitattributes` there yourself.
- The Ollama models that the Models view downloaded. Delete them there first if you want them gone.

## What Polytropos runs and changes

This section lists what Polytropos does outside its own folders, so that you can judge it before you install.

- **Background processes.** In managed mode FreeLLMAPI runs as a LaunchAgent on macOS or a systemd user unit on Linux, and listens on 127.0.0.1:3001. On Windows Polytropos runs no service of its own. `hermes polytropos service start` and the tab's Start open FreeLLMAPI's desktop app on Windows and macOS, and on Windows the tab's Start at login puts the shortcut `FreeLLMAPI.lnk` in your Startup folder, so that the app starts at every sign-in. On macOS, when Polytropos installed Ollama, the Models view's **Start Ollama and keep it running** writes the LaunchAgent `io.github.lil-clanky.polytropos.ollama`. It runs `ollama serve` now and at every login, starts it again when it stops with an error, and writes its output to `~/.local/state/polytropos/ollama.log`. While a turn runs, the polytropos plugin keeps the machine awake with `caffeinate -i` on macOS, `systemd-inhibit` on Linux, or on Windows a child Python that calls `SetThreadExecutionState`. That process stops when the turn ends, and after two hours at the latest.
- **Commands.** The `hermes polytropos` commands run git, npm, npx, uv, `hermes config set`, `hermes mcp add`, `hermes plugins install`, and `launchctl` or `systemctl --user`, plus the install commands of the programs in `versions.lock`. The memory part runs `hermes plugins install holographic`, which installs third-party code from Hermes's plugin catalog, and `qmd`, and asks Ollama to pull its embedding model. The doctor runs the version commands of those programs, `pmset -g` on macOS, `powercfg /query` on Windows, and `systemctl is-enabled`, `gsettings get` and `busctl get-property` on Linux. The Models view runs `vm_stat` on macOS to read the free memory. `hermes polytropos service` and the tab run `journalctl --user` for FreeLLMAPI's log on Linux, `open -a FreeLLMAPI` on macOS, and on Windows `explorer.exe`, or the app's own `.exe`, to start FreeLLMAPI's desktop app. On Windows the tab also runs `powershell.exe` for Start at login and `winget` for Install from the Store. During a turn the memory guard runs `sysctl` on macOS, reads `/proc` on Linux and calls `GlobalMemoryStatusEx` on Windows. Polytropos never runs `sudo`. On Linux and Windows it does not install Ollama and prints Ollama's own install command instead, because the Linux script asks for `sudo` and neither script has a checksum to pin.
- **Files outside its own folders.** Setup and install change the profile's `config.yaml` through `hermes config set` and record the old values for uninstall. Install adds Hermes skills, rtk's Hermes plugin and MCP entries to the profile, a LaunchAgent in `~/Library/LaunchAgents` or a unit in `~/.config/systemd/user`, programs in `~/.local/bin`, and after you say yes, a git clone of ponytail in the profile's `plugins/`. The doctor reads Hermes's plugin install records, the plugin folders of the other profiles, and the names of files in `~/Downloads`, `~/Desktop` and the home folder. The tab's Connect writes `FREELLMAPI_API_KEY` into the profile's `.env` through Hermes, its fix for a FreeLLMAPI on a new port changes the router's `freellmapi` `base_url` in `config.yaml`, which uninstall puts back, and on Windows its Start at login adds `FreeLLMAPI.lnk` to `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`. On macOS the Models view's Start Ollama adds `~/Library/LaunchAgents/io.github.lil-clanky.polytropos.ollama.plist`, which uninstall stops and deletes once no profile uses Ollama.
- **Your own FreeLLMAPI.** `hermes polytropos adopt --from <checkout>` copies the database, `.env` and `.encryption-key` of the FreeLLMAPI checkout you name into Polytropos's data folder, so that FreeLLMAPI can still read its provider keys. Polytropos reads the encryption key only to write it into the `.env` of the FreeLLMAPI it runs.
- **Credentials.** The plugins read `FREELLMAPI_API_KEY`, and the key variable of any other upstream you add to the router, through Hermes's secret scope for the active profile. Provider keys stay in FreeLLMAPI's encrypted database. Every third-party program that Polytropos starts runs with a short list of environment variables, so it does not see the keys in Hermes's environment: npm, npx, uv, git, node, rtk, graphify, stack-canary, qmd, the version checks of the pinned programs, and on Windows the desktop app from FreeLLMAPI's `.exe` installer. The exceptions are `hermes` itself, the host, which keeps its environment; FreeLLMAPI's service, which gets a fixed environment; the operating system's own programs (`launchctl`, `systemctl`, `systemd-inhibit`, `caffeinate`, `pmset`, `sysctl`, `vm_stat`, `journalctl`, `open`, `powercfg`, `gsettings`, `busctl`, `explorer.exe`, `powershell.exe` and `winget`) and Hermes's own Python for the Windows sleep hold. Three steps get one variable more: rtk's Hermes set-up gets `HERMES_HOME`, FreeLLMAPI's `setup-opencode` gets `FREELLMAPI_API_KEY` and `FREELLMAPI_URL`, and `canary run` gets the one key variable that its upstream names, or, for a test of Hermes's own llama.cpp server, the key Hermes keeps for it as `POLYTROPOS_RUNTIME_KEY`.
- **Network.** The router sends each turn to the models on its routes. By default those are FreeLLMAPI and Ollama on this machine, and FreeLLMAPI passes cloud turns on to the providers whose keys you added. The router and the memory guard ask the Ollama API for its version, its models and the models in memory. The dashboard tab asks FreeLLMAPI, at the address that `config.yaml` gives the router's `freellmapi` upstream or else at the port FreeLLMAPI uses now, for its health, models, providers and quota with the profile's `FREELLMAPI_API_KEY`, and Ollama for its models. For FreeLLMAPI's dashboard API, such as its version, its quota pools and the fixes below, the tab's server side uses a dashboard session: the one that FreeLLMAPI's desktop app gives to a caller on this machine, or a sign-in with the account that install created. It keeps that session for its 30 days in `dashboard-session.json`, mode 0600, in Polytropos's data folder. The last item of the next section lists the rest.
- **Dashboard.** The tab's Run the doctor button runs `hermes polytropos doctor` for the profile, without a terminal, so the doctor changes no settings. The doctor keeps its last results in `plugin-data/polytropos/doctor-last.json` in the profile. Settings saved in the tab change the profile's `config.yaml`. Forget deletes one fact from Holographic's database, and Index again runs `qmd update`. The tab's server side also takes changes to Holographic's facts and to the entries of `MEMORY.md` and `USER.md`, which it writes, and provider keys, provider switches and the email and password of FreeLLMAPI's dashboard, which it passes to FreeLLMAPI.
- **Fixes from the tab.** The fixes in the Overview's list of what needs attention run as jobs, each with its log in `plugin-data/polytropos/jobs/` for a day. They are the same `install --only <part>` and `default` commands as in a terminal, run with `--yes`, and these FreeLLMAPI fixes: Connect, which fetches FreeLLMAPI's unified key and stores it as the profile's `FREELLMAPI_API_KEY`; pointing the router at the port FreeLLMAPI moved to; Start and Restart; turning off Kilo, AI Horde and OVH in FreeLLMAPI, which log or may share prompts; and on Windows Install from the Store, which runs `winget` and accepts the Microsoft Store's terms and FreeLLMAPI's license for you, and Start at login. The installs of rtk, graphify, ast-grep, stack-canary, qmd and context7, Connect, the port change, Start and Restart run at once; every other fix says what it does and asks first. The server side also runs `update`, `rollback freellmapi --discard-changes`, `canary run` and a stop of FreeLLMAPI when the tab asks, each after a question.
<!-- p2-ponytail -->
- **Ponytail.** The polytropos plugin's `post_tool_call` hook writes `plugin-data/polytropos/ponytail-ledger.jsonl` in the profile: test runs with their exit status and counts, and hashes of the function names that a code change defined or called, never command output, file content or paths. The Ponytail view's level switch writes `defaultMode` in ponytail's `config.json`, which every agent that ponytail serves for your user shares, and uninstall puts the old value back. The view reads Hermes's `state.db` and `projects.db` read-only and runs `git grep` in this profile's projects in Hermes and the git projects that your chats worked in. Its Turn on and Turn off use Hermes's own plugin switch, which writes `plugins.enabled` in `config.yaml`.
<!-- end p2-ponytail -->
- **Token savers.** To tell whether rtk still rewrites the agent's commands, the Token savers view reads the terminal commands that this profile's agent ran in the last 24 hours from Hermes's `state.db`, read-only, and asks `rtk rewrite` on this machine about at most 20 of them every 5 minutes, as the full doctor run does. Nothing leaves the machine. Commands that hold a key-like value are not passed to rtk. Otherwise the view writes outside Polytropos's folders only when you press one of its buttons. rtk's settings there (the days of history, the commands rtk leaves alone, Turn off rtk's telemetry and Complete rtk's settings) write rtk's `config.toml`: `~/Library/Application Support/rtk/config.toml` on macOS, `~/.config/rtk/config.toml` on Linux and `%APPDATA%\rtk\config.toml` on Windows. Every agent and profile of your user on this machine shares that file. **Count this profile apart** sets `RTK_DB_PATH` in the profile's `.env`, and **Turn on the query log** sets `GRAPHIFY_QUERY_LOG` there. graphify then writes each query of the agent, with its question, to `plugin-data/polytropos/graphify-queries.jsonl` in the profile. **Build the graph** runs `graphify update`, which writes the folder `graphify-out/` in the project. **Add the hint for Hermes** adds a marked section to the project's instructions file: `AGENTS.md`, or the `.hermes.md`, `CLAUDE.md` or `.cursorrules` that Hermes reads there instead. When the project has none of these, it creates `AGENTS.md`. **Keep fresh on commit** runs `graphify hook install` in the repository. graphify adds post-commit, post-checkout, post-merge and post-rewrite hooks to the repository's hooks folder, and registers a merge driver for `graph.json` in `.git/config` and in `.gitattributes`, a file you may commit. Uninstall puts back the `config.toml` and `.env` changes, takes out the hint's section and runs `graphify hook uninstall` in each repository where Keep fresh on commit put the hooks. `graphify-out/` stays; see [Uninstall](#uninstall).
- **Local models, Polymetis and whatsapp-human-pace.** The Models view's **Download** pulls a model into Ollama, often several GB, and **Delete the model** deletes a model from Ollama after a question. **Use local Ollama models** and **Use Hermes's own local model** add an upstream to the router's settings in `config.yaml`, and uninstall puts that back. The Polymetis view's **Clear the decision log** deletes Polymetis's decision log and running turns in the profile, after a question, and cannot be undone. The on and off buttons of the Polymetis and Parts views use Hermes's own plugin switch, which writes `plugins.enabled` in `config.yaml`. The Parts view's delays for whatsapp-human-pace write that plugin's `settings.json` in the profile's `plugins/whatsapp-human-pace/`, as `/pace` does.
- **Hermes's TUI.** A full `hermes polytropos install` writes the widget `$HERMES_HOME/tui-widgets/polytropos.mjs`, which uninstall removes unless you changed it. While it is there, the polytropos plugin asks FreeLLMAPI for its quota with the profile's `FREELLMAPI_API_KEY` after a turn, at most once every 5 minutes, and keeps only the names and numbers of the pools with the least left, in `~/.local/state/polytropos/glance/`.
- **Telemetry.** Polytropos sends no usage data anywhere.

## What stays on this machine

- In managed mode FreeLLMAPI listens on 127.0.0.1 only.
- Provider keys stay in FreeLLMAPI's encrypted database, and the unified key in the profile's `.env`. Polytropos does not print or log key values, and it records no `model.api_key`. The setup of Polytropos 0.1.1 kept a copy of the whole `model` section in `~/.local/state/polytropos/state.json`, with mode 0600, API key included. The first `hermes polytropos` command that reads that file splits the copy into single keys, drops the API key and saves the file. Uninstall does not write the key back.
- The router writes no message text to disk. Its traces are on by default and record, for each request, the route, the models tried and the one that answered, the token counts, and Hermes's session id, platform and turn id, without message text, in a file that only your user can read and that stays under about 10 MB. From them the router keeps a daily tally per profile for 400 days, which names a chat only by a short hash of its session id. `save_traces: false` turns both off.
- Stored memories stay out of requests to cloud models (`memory_to_cloud: strip`, the default): what a memory provider such as Holographic recalls, what it adds before a context compression, and what Holographic's tools `fact_store`, `fact_feedback` and `fact_experience`, the memory part's `notes_search` and `notes_read`, and obsidian-rag's `vault_*` tools got and returned, also when a model calls them through Hermes's tool search. Hermes's built-in `MEMORY.md` and `USER.md` are in every system prompt and go to every model, so keep secrets out of them. Other memory plugins' tools, memories that an earlier reply repeated, context compression, fallback providers set with `hermes fallback` and auxiliary tasks with a provider of their own can still pass memory to a cloud model; the reference has the details.
- The classifier sends the last user message of each turn to the classifier model, which is FreeLLMAPI's `auto:fast` model by default, without recalled memory. It sends at most 2,000 characters, the start and the end of a longer message. Hermes's own auxiliary calls, such as titles, context compression and smart approvals, also pass through the router, and each of them costs one classifier call. The user message of a compression call holds the conversation being summarized. With a cloud classifier that text reaches a cloud provider, also when the turn itself then runs on a local model.
- `hermes polytropos canary run` only tests endpoints on this machine, and its results stay in `~/.local/share/polytropos/canary`.
- The doctor's key-file check reads file names and permissions and does not open the files.
- Programs are installed at the versions in `versions.lock`. The FreeLLMAPI checkout is checked against its pinned commit, and the rtk and macOS Ollama archives against their SHA-256.
- Outside installs and updates, Polytropos contacts GitHub for stack-canary's public results, at most once a day while its copy is good and at most once an hour after a failed download. The tab's update check, which runs only when you ask, asks GitHub for the newest releases of Polytropos, FreeLLMAPI, rtk, ponytail and superpowers, PyPI for graphify and ast-grep, and npm for FreeLLMAPI's CLI, OpenCode, qmd and context7, with the user agent `polytropos-check`. When you press Check the fit in the Models view, and again before a download that you start there, the tab's server side reads the model's manifest and the first 512 KiB of its weights file from ollama.com's registry (`registry.ollama.ai`, which hands the weights read on to its file store), with Python's default user agent. That sends the model name you typed, and it happens only when you ask. Download, and the one-click download of the small model offered when Ollama holds no chat model, then ask Ollama to pull the model from its registry. Installs and updates download from GitHub, npm and PyPI, and the tab's Install from the Store from the Microsoft Store.

## WhatsApp pacing

The repository also holds `whatsapp-human-pace`, a plugin for Hermes's WhatsApp gateway. It holds incoming WhatsApp messages and answers after a random delay of 5 to 10 minutes. Text messages that arrived one after another in the meantime are joined into one turn, and a message with media, such as a photo, goes on as a message of its own. In WhatsApp replies the plugin turns Markdown into plain text, replaces long dashes with commas, straightens curly apostrophes, and removes most emoji, curly double quotes and a few Dutch stock openers. By default the first reply in a chat each day starts with the note "Replies in this chat come from an assistant." The plugin remembers that note per Hermes session in memory, so the note comes again after a gateway restart, a session reset or a context compression. `/pace` also takes the Dutch words `uit`, `aan` and `nu`, and the list of stock openers is Dutch. Both are kept on purpose. The plugin is not part of the pack. Install it on its own with

```sh
hermes plugins install Lil-Clanky/polytropos/plugins/whatsapp_human_pace
```

Hermes asks whether to enable it, and the default answer is no. From the terminal or any chat other than WhatsApp, `/pace` shows or changes the delay. The settings are in the reference.

## Polymetis

`polymetis` is a plugin that decides per session which of Hermes's skills a model gets. It ranks the skills in Hermes's skill index against each message, on this machine and without a model, and logs what it decided without message text. By default it changes nothing that a model gets. Turned on, it adds a short tip that names the matching skill, and it gives local models behind `polytropos-router` a smaller request with fewer tools and skills. `hermes polymetis report` shows what it decided and which skills the models loaded.

Polymetis has its own repository, [Lil-Clanky/polymetis](https://github.com/Lil-Clanky/polymetis), whose README describes its settings, files and report. The pack installs and enables it with its default settings, so it only decides and logs. It needs no other part of Polytropos and also installs on its own:

```sh
hermes plugins install Lil-Clanky/polymetis
```

Hermes then asks whether to enable it, and the default answer is no.

## Development

The tests use pytest, `openai` and `pyyaml`, and `fastapi` with `httpx` for the dashboard's API.

```sh
pip install "openai>=2" pytest pyyaml fastapi httpx
python scripts/sync_shared.py --check
python -m pytest -q -m "not e2e"
```

CI runs these on Ubuntu, macOS and Windows with Python 3.11 and 3.13. Code that both plugins use lives in `shared/polytropos_shared/`. `scripts/sync_shared.py` copies it into each plugin's `_shared/` folder and copies `versions.lock` into the polytropos plugin, and `--check` exits with status 1 when a copy is out of date. The copies are committed, because Hermes installs a plugin folder straight from git. A test run refreshes them as well.

### End-to-end tests

The end-to-end tests in `tests/e2e` run the Hermes Agent from `~/.hermes/hermes-agent` in an isolated home under `.sandbox/e2e`, against fake OpenAI-compatible servers on loopback ports. They run on your own macOS or Linux machine only, and CI leaves them out. Build their root once.

```sh
python scripts/hermes_sandbox.py build-root .sandbox/e2e
```

`build-root` runs one turn against a fake server. That first run in a new root prepares Hermes's own runtime there, which takes about 850 MB. Hermes installs its Python packages there with uv and fetches its plugin catalog and the models.dev data. Then run the tests.

```sh
POLYTROPOS_E2E=1 python -m pytest tests/e2e -q -rs
```

`-rs` prints why each skipped test was skipped. Without `POLYTROPOS_E2E=1` every test is skipped. A test also skips when the root is missing, when memory pressure is at warning or critical, or when less than 5 GiB of disk is free where the root lives. The launchd test runs on macOS only. On macOS each Hermes run starts a one-off launchd job for the sandbox gateway, and Hermes removes finished ones the next time it starts a gateway.

### The dashboard with made-up data

`scripts/dashboard_demo.py` starts Hermes's dashboard with the Polytropos tab in a sandbox home under `.sandbox/dashboard`, on macOS or Linux. It needs Hermes from a source checkout, which builds the dashboard's web pages on its first start.

```sh
python scripts/dashboard_demo.py --hermes /path/to/hermes --port 9200
```

It starts two stand-in servers that play FreeLLMAPI and Ollama, links the pack's plugin folders and Polymetis into the sandbox, writes a week of made-up router traces, and sends a real turn through Hermes and the router every 30 seconds. Open `http://localhost:9200/polytropos`. Edits to the tab's JavaScript and CSS show after a reload of the page; edits to Python need a restart of the script. Nothing reaches the machine's own Hermes home, FreeLLMAPI or Ollama. Ctrl+C stops it all. It also writes a notes folder of 30 linked notes once, `<root>/notes`, and points the profile's `vault` and `vault_index` at it, so the Memory view draws them as a graph. On its first start it sets up Holographic as `hermes polytropos install --only memory` does, with the stand-in Ollama as the embedding model, and stores two dozen made-up facts with names that match the notes, a contradiction, a near repeat, weak trust and ended facts, so the graph, the details, the open questions and the week have something to show. That step needs the network for Holographic, as the Polymetis clone does; when it fails, the script says why and the Memory view shows the notes only. qmd is not set up: with qmd installed, `HERMES_HOME=<root>/hermes hermes polytropos vault <root>/notes` indexes the notes, and the prompt about where you live then searches them through Hermes's tool search.

With `--webapp` the script also serves Hermes's Desktop in a browser on the port + 12 (`http://127.0.0.1:9212` for the command above), so the Desktop half can be tried: it prints the `hermes webapp` command that opens a one-use sign-in link, and Polytropos is turned on in Capabilities, Plugins. The first run builds the Webapp, which needs node and the network; `--webapp-dist <folder>` serves a prebuilt one. See [Trying the half in a browser](docs/dev/desktop.md#trying-the-half-in-a-browser).

How a release is made and how the weekly update job works is described in the maintainer section of the reference.

## License

MIT, see [LICENSE](LICENSE). Polytropos installs the other parts from their own sources under their own licenses, which `versions.lock` lists.
