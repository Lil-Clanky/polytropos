# Polytropos router

This plugin is a model provider for [Hermes Agent](https://github.com/NousResearch/hermes-agent), called `polytropos-router`. A session runs on its model `auto`, and the router chooses a real model for each turn. A short classifier call puts the turn on the `simple` or the `complex` route, and each route is a list of models that the router tries in order. The models `local` and `cloud` keep a session on this machine or in the cloud, and `simple` and `complex` pick a route without the classifier. A local model only gets the turn when the machine has memory to spare and the request fits the `context_window` set for it. Otherwise the turn goes to free cloud models through [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi).

The router is set up by the [polytropos](../polytropos/README.md) plugin.

## Install

```sh
hermes plugins install polytropos
hermes plugins install polytropos-router
hermes polytropos doctor
```

Then follow the steps in the [polytropos plugin](../polytropos/README.md#install). `hermes polytropos setup` writes the router settings, and the doctor can ask whether to make the router the default model.

Hermes needs `FREELLMAPI_API_KEY` for every turn on the router, also when all routes are local.

## What it sends and where

- Each turn goes to the models on its routes. By default those are FreeLLMAPI and Ollama on this machine. You can add any other OpenAI-compatible URL.
- The classifier sends at most 2,000 characters of the last user message, without recalled memory or ponytail's rules, to the classifier model, which is FreeLLMAPI's `auto:fast` model by default. It does so also when the turn then runs on a local model, and not when its answer cannot change the model.
- Requests to FreeLLMAPI carry the header `User-Agent: hermes-agent polytropos-router/<version>`, so FreeLLMAPI's log counts them as Hermes's. Nothing else about you or the machine.
- Local models get the user messages without ponytail's rules unless you set `ponytail_local: keep`.
- Stored memories stay out of requests to cloud models unless you set `memory_to_cloud: allow`: Hermes's recall blocks, what a memory provider adds before a compression, and the calls and results of Holographic's `fact_*` tools, the polytropos plugin's `notes_search` and `notes_read`, and obsidian-rag's `vault_*` tools, also when a model calls one of them through Hermes's tool search (`tool_call`). Hermes's built-in `MEMORY.md` and `USER.md` still go along. Context compression and auxiliary tasks with a provider of their own can still pass memory on; the main reference lists these cases.
- It asks the Ollama API for its version and for the models in memory.
- It downloads stack-canary's public test results from raw.githubusercontent.com at most once a day.
- Traces are on by default. They record the route, the models and the token counts of each request, with Hermes's session id, without message text, and a daily tally of them kept for 400 days. `save_traces: false` turns both off.
- It shows its steps, such as the classifier's answer and the model that answered, as the reasoning of each reply, without message text. Its models never get them. `show_steps: false` turns them off.
- Upstream keys are read through Hermes's secret scope. The router runs no shell commands and sends no usage data anywhere.

Every setting is in the [reference](../../docs/reference.md).

## License

MIT, see [LICENSE](../../LICENSE).
