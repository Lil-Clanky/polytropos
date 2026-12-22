# Actions, jobs, attention and parts

This is the server side that lets the dashboard, and the Desktop half, do what otherwise needs a terminal: run a command for a profile, follow its output, show what needs attention and list every part with its version. It covers Polytropos 0.4.x. Everything here works on the profile of the request, which Hermes binds before a route runs.

| File | What it holds |
|---|---|
| `plugins/polytropos/actions.py` | The registry of actions, and the doctor's fixes as actions |
| `plugins/polytropos/jobs.py` | Jobs: a command or a function that runs in the background, with its log and state on disk |
| `plugins/polytropos/attention.py` | What needs attention: the quick doctor checks and the last full doctor run |
| `plugins/polytropos/parts.py` | One entry per part, and the `updates.check` action |
| `plugins/polytropos/releases.py` | Where the newest releases come from; `scripts/check_updates.py` uses it too |
| `plugins/polytropos/dashboard/plugin_api.py` | The routes, in the block marked `cli work package` |

## Routes

All routes are under `/api/plugins/polytropos/`, behind the dashboard's login. An error is an HTTP status with `{"detail": "<a sentence to show>"}`, as in the other routes. No answer holds a traceback or a secret.

### GET /actions

```json
{"actions": [
  {"id": "install.qmd", "label": "Install qmd", "part": "qmd", "confirm": null,
   "available": false, "why": "This needs npm, which is not on PATH"}
]}
```

Every registered action, in the order of registration. `part` is an id from `GET /parts`. `confirm` is a sentence to show, with a way to cancel, before the action runs, or `null` when the action needs no confirmation. The server does not ask again: the request is the confirmation. `available` is `false` when the action cannot run for this profile now, and `why` then says why in a sentence to show; otherwise `why` is `null`.

### POST /actions/{id}

The body is `{"args": {...}}`, or empty for no arguments. The answer is `{"job": "<id>"}` for a slow action, which runs as a job, and `{"result": {...}}` for an instant one.

| Status | When | `detail` |
|---|---|---|
| 400 | The body is not `{"args": {...}}`, or an argument is not one the action allows | What is wrong |
| 404 | There is no action with this id | `There is no such action` |
| 409 | The action cannot run here now | Its `why` |
| 409 | The same action runs for this profile already | `This action is already running for this profile` |
| 409 | The action runs alone, and another such action runs, for any profile | `<label of the running one> is running. Polytropos runs its commands one at a time, so start this one when it ends` |
| 409 | An instant action failed | Its error |
| 500 | The job could not start | `The action could not start: <error type>` |

### GET /jobs/{job}

```json
{"id": "5f0c...", "action": "install.qmd", "state": "running", "started": 1764680000.1, "ended": null,
 "lines": ["$ hermes polytropos install --only qmd --yes", "..."], "result": null, "error": null}
```

`state` is `running`, `done` or `failed`. `started` and `ended` are Unix times; `ended` is `null` while the job runs. `lines` are the job's last 200 lines of output. `result` is what the action returned, and `error` says why the job failed, in words to show. A job id is 32 lowercase hex characters: anything else is a 400 with `That is not a job id`, and a job that this profile does not have is a 404 with `This profile has no such job`. Poll this route while `state` is `running`, every second or two.

### GET /doctor and POST /doctor

These routes keep their earlier answers and add three keys. `POST /doctor` starts the `doctor.run` action and answers `{"running": true, "job": "<id>"}`, or 409 with `The doctor is already running for this profile`. `GET /doctor` answers:

```json
{"running": false, "exit_code": 1, "last": {"time": 1764680000.0, "results": [...], "counts": {"ok": 9, "warn": 2}},
 "job": "5f0c...", "error": null, "lines": []}
```

`last` is the last saved run, from `plugin-data/polytropos/doctor-last.json`, or `null`. Its results keep `fix` as text, as the doctor card shows it. `job`, `error` and `lines` belong to the newest doctor job that this dashboard process started, or are `null`, `null` and `[]`. A run that fails shows its error and its output here, so a failure is never silent.

### GET /attention

```json
{"items": [
  {"id": "rtk", "part": "rtk", "level": "warn", "title": "rtk's Hermes plugin is not enabled in this profile",
   "detail": "Hermes loads it only when plugins.enabled lists it. Restart the gateway afterwards",
   "fix": {"command": "hermes plugins enable rtk-rewrite"}}
], "checked_at": 1764680000.0, "doctor_at": 1764670000.0}
```

The items are the `fail`, `warn` and `info` results of the quick doctor checks, which run in the dashboard's process at most every 15 seconds, and the `fail` and `warn` results of the last full doctor run that no quick check covers. They are sorted `fail`, then `warn`, then `info`. `checked_at` is when the quick checks ran, and `doctor_at` when the last full run ran, or `null`. `fix` is described under [Doctor results](#doctor-results). Poll this route at most every 15 seconds; a request in between gets the same answer.

### GET /parts

```json
{"parts": [
  {"id": "rtk", "name": "rtk", "kind": "program", "what": "Compresses command output to save tokens",
   "installed": true, "enabled": true, "version": "1.2.0", "pinned": "1.2.1", "update_available": true,
   "scope": "user", "platform_ok": true, "where": "/home/me/.local/bin/rtk", "actions": ["update.programs"],
   "notes": []}
], "updates_checked": 1764680000.0}
```

One entry per part, always in the same order: `polytropos`, `polytropos-router`, `freellmapi`, `ollama`, `polymetis`, `holographic`, `embedding-model`, `qmd`, `ponytail`, `rtk`, `graphify`, `ast-grep`, `opencode`, `context7`, `stack-canary`, `superpowers`, `whatsapp-human-pace`.

| Key | Meaning |
|---|---|
| `kind` | `plugin`, `program`, `service`, `model` or `mcp` |
| `installed` | Whether the part is in this profile or on this machine. rtk is read where its Hermes plugin finds it, on the `PATH` first. FreeLLMAPI counts when `state.json` records its mode, or when a FreeLLMAPI answers `/livez` at its address, which then counts as external, as install would record it |
| `enabled` | For a plugin, whether Hermes loads it in this profile; for rtk, whether its Hermes plugin is enabled; for context7, whether the MCP entry exists. `null` when it does not apply or the part is missing. |
| `version`, `pinned` | The installed version and the one Polytropos pins, or `null` |
| `update_available` | `true` when the pin is newer than the installed version, from the pins and the installed versions only, never from the network. `null` when there is nothing to compare. |
| `scope` | `profile`, `user` or `machine`: who shares the part |
| `platform_ok` | `false` when the part has no release for this machine |
| `where` | A path, a URL, or a dashboard page such as `/plugins` or `/mcp`, or `null` |
| `actions` | Ids of the actions that fit the part now |
| `notes` | Sentences to show, such as how a plugin is updated |

`updates_checked` is the time of the last `updates.check` answer that is less than a day old, or `null`. Run `updates.check` when the user asks, or when `updates_checked` is `null`. It and `canary.refresh`, which downloads stack-canary's matrix from GitHub, are the only reads of this API that ask the network; the install, update and download actions run commands that download.

Polytropos updates only what it installed itself: the programs that `state.json` records as its own installs, and FreeLLMAPI when it runs it as a service. A program that was there before Polytropos installed anything, or that `state.json` has no record of, gets no action and a note, and `update` leaves it. So does an rtk earlier on the `PATH` than the copy Polytropos installed. The plugins are Hermes's to update, so a plugin that is behind its pin gets a note and no action of its own. The note follows Hermes's install record in `plugins/.install-metadata.json`, because Hermes's update refuses a pinned plugin unless it came from Hermes's catalog:

| Install record | The note says |
|---|---|
| From Hermes's catalog, or without a pin | `hermes plugins update <name>`, or Update on the Plugins page |
| Pinned, as the pack install pins every plugin, or none | For `polytropos` and `polytropos-router`: `hermes plugins pack install --force` with the `hermes-pack.yaml` of the newer release. For `superpowers`: `hermes plugins install <repo> --force --ref <commit>` with its pin. |

ponytail is the exception: Hermes refuses its `plugin.json`, so no Hermes command moves it. The clone that Polytropos made gets `ponytail.install`, which moves it; any other ponytail gets a note to remove it with `hermes plugins remove ponytail` and install it again with `hermes polytropos install --only ponytail`.

## The registry

An action is a function `run(args, job)`, registered with the decorator in `actions.py`:

```python
@actions.action(id, label, part, confirm=None, platforms=None, slow=True, *,
                args=None, available=None, command=(), alone=False)
def run(args: dict, job: jobs.Job | None) -> dict | None: ...
```

| Parameter | Meaning |
|---|---|
| `id` | Unique, such as `install.qmd`. Registering an id twice raises `ValueError`. |
| `label` | The button text |
| `part` | A part id of `parts.py` |
| `confirm` | The sentence the dashboard shows before it runs the action. Give one when the action downloads a lot, sends requests that use quota, or loses data. |
| `platforms` | The `sys.platform` values it runs on, such as `("darwin",)`, or `None` for all |
| `slow` | `True`: it runs as a job and `job` is a `jobs.Job`. `False`: it runs in the request, `job` is `None`, and its return value is the `result`. Keep an instant action well under a second. |
| `args` | The allowed values per argument, such as `{"days": (1, 7, 30)}`. Every argument is optional. A value must be a string or an integer in its list; anything else is a 400. |
| `available` | `available(home) -> str | None`: why the action cannot run for this profile now, or `None`. An exception in it counts as a reason, so one broken check does not break the list. |
| `command` | The `hermes polytropos` arguments that the action stands for, such as `("install", "--only", "qmd")`. A doctor fix that names this command becomes this action. |
| `alone` | `True` for an action that changes what the profiles share: `state.json`, the programs or the FreeLLMAPI service. Its job starts only while no other such job runs, for any profile. Every action that runs `install`, `update`, `rollback` or `default` has it, and `canary.run`. |

After an action, `actions.changed(home)` drops the cached status, attention and program versions, so the dashboard shows the change at once.

A job offers `job.home` (the profile), `job.say(line)` (a line of output) and `job.cli(argv)`, which runs `hermes polytropos <argv> --yes` for the profile and returns its exit code. Raise `jobs.JobError("<sentence>")` to fail a job with words to show; any other exception fails it with its type and message. Output goes to the browser, so a command must never print a secret.

The foundation's actions are below. `GET /actions` lists every action: `parts.py`, `freellmapi_api.py` and the `actions_*.py` modules of the part-2 packages register the others, which their pages in `docs/dev/` describe.

| Id | Runs |
|---|---|
| `install.freellmapi`, `install.rtk`, `install.graphify`, `install.ast-grep`, `install.stack-canary`, `install.opencode`, `install.qmd`, `install.context7`, `install.ollama`, `install.memory` | `install --only <name>` |
| `ponytail.install` | `install --only ponytail`, when git is on the `PATH`: a clone of the pinned commit, or the move of the clone Polytropos made to a new pin |
| `router.make_default` | `default`, when the router is installed and is not the default model yet |
| `traces.clear` | Deletes this profile's lines from the routing log and its live turn files, in the dashboard's own process. The other profiles' lines stay. |
| `update.programs` | `update programs` |
| `update.freellmapi` | `update freellmapi`, when Polytropos runs FreeLLMAPI |
| `rollback.freellmapi` | `rollback freellmapi --discard-changes`, when Polytropos runs FreeLLMAPI; its `confirm` is the question that flag answers |
| `canary.run` | `canary run`, when stack-canary is installed |
| `memory.vault` | `vault <folder>`, when qmd is on the `PATH`. Its argument `folder` is the `id` of an entry of `notes_folders` in `GET /memory` (12 hex characters), never a path: the job looks the folder up in the vaults Obsidian lists |
| `doctor.run` | `doctor`, then returns the saved run as `doctor --json` prints it, with `exit_code` |
| `updates.check` | One request to GitHub for the newest Polytropos release, and one for the newest release of each part whose pin `scripts/check_updates.py` moves, to GitHub, PyPI or npm, all with the user agent `polytropos-check` |

`setup`, `adopt`, `uninstall` and `purge` are not actions: setup asks for FreeLLMAPI's address, adopt needs a path on this machine, uninstall removes the dashboard itself, and purge deletes what the profile's `plugin-data/polytropos/` holds about its use, `jobs/` included, the log of the job that would run it. `traces.clear` does purge's part for the routing log.

### Adding an action from another module

`actions.py` imports a fixed list of modules once it has loaded, in `MODULES` at its end, so their decorators run before the first request. To add actions in another module, import `actions` there, decorate the functions, and add the module's name to `MODULES`. For example, a re-index of the notes folder in `recall.py`:

```python
# plugins/polytropos/recall.py
import shutil
import subprocess

from . import actions, board, programs


@actions.action("memory.reindex", "Index the notes again", "qmd",
                available=lambda home: None if shutil.which("qmd") else "qmd is not installed")
def reindex(args: dict, job) -> dict:
    index = board.dig(board.config(job.home), "plugins.entries.polytropos.settings.vault_index")
    if not index:
        raise actions.JobError("This profile has no notes folder")
    done = subprocess.run(["qmd", "--index", index, "update"], env=programs.child_env(),
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)
    for line in (done.stdout + done.stderr).splitlines():
        job.say(line)
    if done.returncode:
        raise actions.JobError(f"qmd ended with exit code {done.returncode}")
    return {"index": index}
```

```python
# plugins/polytropos/actions.py, at the end
MODULES = ("parts", "recall")
```

A module in `MODULES` must not be needed by `actions.py`'s own imports (`board`, `jobs`, `programs`, `state`) at import time.

## Jobs

`jobs.start(home, action, work, alone=False)` runs `work(job)` on a thread of its own and returns the job's id, a random 32-character hex string. One job per profile and action runs at a time; a second start raises `jobs.Busy`. With `alone`, one such job runs for all profiles at a time, and a second one raises `jobs.Busy` whose `running` names the action that runs; `actions.busy_text` turns it into the 409's sentence. Jobs that are not alone, such as the doctor's, run meanwhile. The thread runs in a copy of the request's context, which holds the profile that Hermes bound to it.

The dashboard's jobs are one side. A terminal, or a second dashboard, can start a command too, and each command loads `state.json` when it starts and writes the whole file back as it goes, so two at once would each drop the other's records. So `setup`, `default`, `install`, `adopt`, `update`, `rollback`, `uninstall` and `service` hold a lock on `state.json` (`state.lock()`, on the file `state.lock` next to it) for their whole run, and so does the doctor while it writes the router as the default model. The lock does not wait: while another process holds it, the command prints `Another hermes polytropos command is installing, updating or changing settings on this machine, here or in the dashboard. Run this one again when it ends.` and exits with status 1, so its job fails with that line. `PUT /settings/{section}` takes the same lock before it writes, and answers 409 with `Polytropos is installing, updating or changing settings in another command right now. Save again when it ends.` while a command holds it. The FreeLLMAPI actions Start, Stop, Restart and the port change take it too, and answer 409 while a command holds it, see [FreeLLMAPI](freellmapi.md#actions). The other commands only read `state.json`, and `purge` and `canary` do not touch it. The lock goes with the process that holds it, so a command that crashes holds it no longer.

`job.cli(argv)` starts `hermes polytropos <argv> --yes` with the Hermes that runs the dashboard, with no input, standard error merged into the output, and no console window on Windows. Its environment is that of the profile: Hermes serves every profile from one process whose environment is the launch profile's, so the child gets `served_profile_child_env(target_home=<profile>, inherit_credentials=True)` from Hermes's `tools.environments.local`, which leaves out the launch profile's secrets and adds this profile's own. Outside Hermes the child gets the short environment of the programs Polytropos runs, which holds no keys. `HERMES_HOME` is the profile, and the child runs unbuffered in UTF-8 without colors.

Each job writes `plugin-data/polytropos/jobs/<id>.log` and `<id>.json` in the profile. The log keeps every line until it reaches 2 MB; after that only the last 200 lines are kept, after a line `[N lines left out]`. A line is cut at 2,000 characters. The JSON file holds the job's view without its lines, plus the exit code of its last command, so a finished job still shows after the dashboard restarts. A job that was running when the dashboard stopped then shows as `failed` with `The dashboard stopped while this job ran`. Jobs and their files go a day after they ended, when the next job of the profile starts.

## Doctor results

Every doctor result has an `id`, a `part`, a `status`, a `label`, a `detail` and a `fix`. The id is the check's name, such as `rtk`, or the check's name and a sub-id, such as `programs.qmd`; a repeated id gets `.2`, `.3` and so on. The part is one of `GET /parts`, and `polytropos` for checks of the whole setup. The detail says why the result matters, or why its fix must stay manual. In the text report and in `doctor-last.json` the fix is a command as text. In `doctor --json`, in `doctor.run`'s result and in `GET /attention` it is structured:

- `{"action": "install.qmd", "label": "Install qmd"}` when the fix is `hermes polytropos <command>` and a registered action with that `command` can run here now;
- `{"command": "hermes gateway restart"}` for a command to run by hand, which the dashboard can show with a copy button;
- `null` when there is nothing to run.

`hermes polytropos doctor --json` prints `{"time": ..., "counts": {"ok": 9, "warn": 2}, "results": [...]}` and nothing else on standard output. It asks nothing and exits with status 1 when a check fails.

The quick checks, `doctor.QUICK`, reach no network beyond this machine and together take well under a second: Hermes's version, the plugins, FreeLLMAPI, an old `router:` section, the gateway's router code, rtk and key files. The FreeLLMAPI check is quick only while the router reaches FreeLLMAPI on this machine (`localhost` or a loopback address): `attention.quick_checks` leaves a FreeLLMAPI on another machine, whose answer can take seconds, to the full run, and `GET /attention` then shows the full run's FreeLLMAPI result. For such a FreeLLMAPI that does not answer, the check says `FreeLLMAPI does not answer at <address>` without a fix, since Polytropos runs no FreeLLMAPI there. The other checks may ask a cloud endpoint or start a process per program, so they run only in a full doctor run.

### A gateway that runs old router code

Hermes keeps the plugin code it loaded until the gateway restarts, and does not say which code that is. The router writes its version into each trace line, so the doctor compares the version in the newest trace line of the profile, written after the router's `plugin.yaml` changed, with the installed router. When they differ, the `gateway_code` check warns and gives `hermes gateway restart`, and the router's part gets a note. Without traces (`save_traces: false`), and before the first chat after an update, it cannot tell. A chat in a terminal loads the new code, so its lines hide a gateway that still runs the old code until the gateway writes the next line.

## --yes

Every `hermes polytropos` command takes `--yes`, so a job can run it without input. `--yes` answers yes to the questions that are safe to answer so, and prints each question with its answer. A question about a large download, a system program or deleting data is answered no, and the printed line names the flag that answers it:

| Question | Its own flag |
|---|---|
| `Install <name>?` for an optional program | `install --only <name>` or `--all-optional` |
| `Set up memory ...?`, which pulls an embedding model | `install --only memory` |
| The doctor's offer to make the router the default model | none: `hermes polytropos default` does that |
| `Restore FreeLLMAPI from the backup of its last update?` | `rollback freellmapi --discard-changes` |
| `Delete the embedding model <model> from Ollama?` | `uninstall --remove-embedding-model` |

`setup --yes` makes the router the default model and takes the default FreeLLMAPI URL: the address setup wrote before, unless FreeLLMAPI's desktop app on this machine saved another port. `uninstall --purge-data --yes` deletes FreeLLMAPI's data without the typed `yes`, because `--purge-data` is that deletion's own flag, and `purge --yes` does the same for purge, which is a command of its own. `default` asks nothing.

## PUT /settings when it cannot record the change

While a Polytropos command holds the lock on `state.json`, `PUT /settings/{section}` answers 409 and writes nothing, as [Jobs](#jobs) says.

On a Hermes that a package manager manages (`HERMES_MANAGED`, or a `.managed` marker as on NixOS), Hermes's `save_config` writes nothing and says so only on standard error. `PUT /settings/{section}` then answers 409 with Hermes's own reason on one line, `Cannot save settings: this Hermes installation is managed by <system>. Use your package manager to upgrade or reinstall Hermes.`, writes nothing and records nothing for uninstall. It is 409 and not 403, as in Hermes's own routes, because the Desktop reads a 403 as a failed login.

## Tests

`tests/test_cli_yes.py`, `test_cli_jobs.py`, `test_cli_actions.py` (with the routes, and the jobs that run alone), `test_cli_attention.py`, `test_cli_parts.py`, `test_cli_doctor.py` and `test_cli_lock.py` (the lock on `state.json`, held by another process). They use no network: jobs that run a command start the test's own Python, and the update check gets its answers from a fake. The actions of part 2 have theirs in `test_cli_setup.py` (`router.make_default`), `test_cli_ponytail.py`, `test_cli_purge.py` (`traces.clear`) and `test_cli_managed.py` (Settings on a managed install and while a command holds the lock). `test_cli_freellmapi_address.py` covers a FreeLLMAPI on another machine and the key that never follows a redirect.

## Adding actions from a new module

Name the module `plugins/polytropos/actions_<name>.py`. `actions.py` imports every `actions_*.py` in the package
after its own, in name order, so its `@actions.action(...)` functions join the registry without an edit to
`MODULES`. Action ids must be unique: `GET /actions` lists the ones that exist.
