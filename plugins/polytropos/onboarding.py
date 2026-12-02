"""The first-run checklist of the tab's Setup view, and the welcome dialog's state, for each profile.

The welcome shows once per profile: its answer lives in <HERMES_HOME>/plugin-data/polytropos/onboarding.json, never in
the browser, so another device or browser tab does not show it again. The checklist is made on every request from
/status and the parts list, so each step shows its live state. docs/dev/onboarding.md is the contract."""

import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import actions, board, doctor, filechanges, parts
from .freellmapi_providers import OFF_BY_DEFAULT, PRIVACY
from .freellmapi_providers import name as provider_name

FILE = "onboarding.json"
# new: the welcome shows. seen: its Set up was chosen. skipped: its Later. done: the checklist was finished.
STATES = ("new", "seen", "skipped", "done")
OPTIONAL = ("local", "memory", "savers", "privacy", "desktop", "login")  # the steps a user may skip
BY_HAND = ("desktop",)  # steps only the user can mark done: Hermes Desktop keeps its plugin switches to itself
NOT_UP = ("not_installed", "not_running", "port_moved")  # FreeLLMAPI states in which nothing answers
READY = ("ok", "skipped", "na")
# actions after which the gateway needs a restart to load what changed
RESTART = {"install.memory", "ponytail.install", "install.rtk"}
DESKTOP = ("Hermes Desktop has a Polytropos half: the route above the composer, a status chip and a Polytropos page. It "
           "stays off until you switch it on: in Hermes Desktop open Capabilities, Plugins, and turn on Polytropos. A "
           "half that is new to Desktop shows after Rescan there, the palette's Reload desktop plugins, or a restart. "
           "Once it runs, it marks this step done.")
_lock = threading.RLock()  # reads too: on Windows os.replace fails while another thread has the file open


class BadChange(ValueError):
    """A change the PUT route does not take; the message says why."""


def path(home: Path) -> Path:
    return home / "plugin-data" / "polytropos" / FILE


def _allowed(step: Any, mark: Any) -> bool:
    return step in OPTIONAL and (mark == "skipped" or (mark == "done" and step in BY_HAND))


def load(home: Path) -> dict:
    """{"state", "marks", "updated"}: the saved answer, or a new profile's. A file that cannot be read counts as seen,
    so a broken file never brings the welcome back on every page; the Setup view stays in the tab's nav."""
    fresh = {"state": "new", "marks": {}, "updated": None}
    try:
        with _lock:
            raw = json.loads(path(home).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return fresh
    except (OSError, ValueError):
        return {**fresh, "state": "seen"}
    if not isinstance(raw, dict):
        return {**fresh, "state": "seen"}
    marks = raw.get("marks") if isinstance(raw.get("marks"), dict) else {}
    updated = raw.get("updated")
    return {"state": raw.get("state") if raw.get("state") in STATES else "seen",
            "marks": {step: mark for step, mark in marks.items() if _allowed(step, mark)},
            "updated": updated if isinstance(updated, (int, float)) and not isinstance(updated, bool) else None}


def save(home: Path, change: Any, now: float | None = None) -> dict:
    """Apply {"state": ..., "marks": {step: "skipped" | "done" | null}} and write the file in one rename. BadChange
    for any other body; OSError when the file cannot be written. Returns what load() now returns."""
    if not isinstance(change, dict) or not change or set(change) - {"state", "marks"}:
        raise BadChange('Send {"state": ...}, {"marks": {...}} or both, and nothing else.')
    if "state" in change and change["state"] not in STATES:
        raise BadChange(f"state must be one of {', '.join(STATES)}.")
    marks = change.get("marks", {})
    if not isinstance(marks, dict):
        raise BadChange("marks must map step ids to skipped, done or null.")
    for step, mark in marks.items():
        if not (mark is None and step in OPTIONAL) and not _allowed(step, mark):
            raise BadChange(f"Only these steps can be skipped: {', '.join(OPTIONAL)}; only {', '.join(BY_HAND)} can be "
                            "marked done, and null takes a mark away.")
    with _lock:
        current = load(home)
        if "state" in change:
            current["state"] = change["state"]
        for step, mark in marks.items():
            if mark is None:
                current["marks"].pop(step, None)
            else:
                current["marks"][step] = mark
        current["updated"] = time.time() if now is None else now
        target = path(home)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{FILE}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, target)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
    return current


# --- the checklist

def _step(step_id: str, title: str, state: str, detail: str, **extra: Any) -> dict:
    """A step or a part of one. state: ok, todo, wait (an earlier step first), skipped, unknown (the check failed) or
    na (not for this machine). actions: [{"id", "label", "restart"}], the server actions that complete it; command:
    the same by hand, for when this server lacks the action or may not run it."""
    step = {"id": step_id, "title": title, "state": state, "detail": detail, "optional": step_id in OPTIONAL,
            "by_hand": step_id in BY_HAND, "actions": [], "command": None, "command_note": None, "link": None,
            "warning": None, "mark": None}
    step.update(extra)
    step["actions"] = [{**a, "restart": a["id"] in RESTART} for a in step["actions"]]
    return step


def _act(action_id: str, label: str) -> list[dict]:
    return [{"id": action_id, "label": label}]


def _fix(fix: Any) -> list[dict]:
    """A health fix as a step's actions: [] for a fix that is a command, or none."""
    return _act(fix["action"], fix.get("label") or fix["action"]) if isinstance(fix, dict) and fix.get("action") else []


def _said(health: dict) -> str:
    return f"{health.get('title') or 'FreeLLMAPI'}. {health.get('detail') or ''}".strip()


def _unknown(step_id: str, title: str, what: str) -> dict:
    return _step(step_id, title, "unknown", f"Polytropos could not check {what}. The doctor says why.",
                 command="hermes polytropos doctor")


def _link(health: dict, page: str, label: str) -> dict:
    """The tab's FreeLLMAPI view, where a dashboard sign-in and the key helper are, else that page of FreeLLMAPI's own
    dashboard (links: dashboard or keys)."""
    links = health.get("links") if isinstance(health.get("links"), dict) else {}
    return {"view": "freellmapi", "href": links.get(page), "label": label,
            "loopback_only": bool(links.get("loopback_only"))}


def freellmapi_step(health: Any, card: dict, platform: str) -> dict:
    title = "FreeLLMAPI runs"
    if not isinstance(health, dict):
        return _unknown("freellmapi", title, "FreeLLMAPI")
    state, managed = health.get("state"), health.get("mode") == "managed"
    if state == "not_installed":
        if platform == "win32":  # the desktop app from the Store; FreeLLMAPI's fix says so
            return _step("freellmapi", title, "todo", _said(health), actions=_fix(health.get("fix")))
        return _step("freellmapi", title, "todo", _said(health), actions=_act("install.freellmapi", "Install FreeLLMAPI"),
                     command="hermes polytropos install --only freellmapi")
    if state in ("not_running", "port_moved", "unhealthy"):
        command = {"not_running": "hermes polytropos service start",
                   "unhealthy": "hermes polytropos service restart"}.get(state) if managed else None
        return _step("freellmapi", title, "todo", _said(health), actions=_fix(health.get("fix")), command=command)
    version = card.get("version")
    return _step("freellmapi", title, "ok", f"It answers at {health.get('url') or card.get('url') or 'its address'}"
                 + (f", release {version}." if version else "."))


def connect_step(health: Any) -> dict:
    title = "Connect FreeLLMAPI"
    if not isinstance(health, dict):
        return _unknown("key", title, "FreeLLMAPI's key")
    state = health.get("state")
    if state in NOT_UP or state == "unhealthy":
        return _step("key", title, "wait", "This waits for FreeLLMAPI to run. Connect then fetches its unified key into "
                                           "this profile; the key never reaches the browser.")
    if state in ("no_key", "key_refused"):  # Connect can need a sign-in to FreeLLMAPI first: the link leads there
        where = health.get("url") or "its address"
        return _step("key", title, "todo", _said(health), actions=_fix(health.get("fix")),
                     command="hermes config set FREELLMAPI_API_KEY <key>",
                     command_note=f"with the unified key from FreeLLMAPI's dashboard at {where}",
                     link=_link(health, "dashboard", "Open FreeLLMAPI"))
    if state in ("no_providers", "providers_failing"):
        return _step("key", title, "todo", _said(health), link=_link(health, "keys", "Add a provider key"))
    if state == "client_profile_key":
        return _step("key", title, "ok", _said(health))
    ready = health.get("ready_upstreams")
    return _step("key", title, "ok", "This profile has FreeLLMAPI's key" +
                 (f", and {ready} providers are ready." if isinstance(ready, int) else "."))


def router_step(status: dict, health: Any) -> dict:
    title = "The router is the default model"
    r = status.get("router") if isinstance(status.get("router"), dict) else None
    if not r:
        return _unknown("router", title, "the router")
    if r.get("installed") is False:
        return _step("router", title, "todo", "The polytropos-router plugin is not in this profile, so there is nothing "
                                              "to make the default. Install Polytropos again, as Install in its README "
                                              "says.")
    if r.get("default"):
        return _step("router", title, "ok", "Every turn goes through the router. Uninstall puts back the model you had "
                                            "before.")
    replaced = health.get("router_replaced") if isinstance(health, dict) else None
    warning = None
    if isinstance(replaced, dict):  # [75]
        warning = (f"FreeLLMAPI's own Connect Hermes made {replaced.get('model') or 'one of its models'} the default "
                   "model, so turns skip the router. Only the key it saved in .env helps Polytropos.")
    return _step("router", title, "todo", "Hermes sends each turn straight to one model, so the router never runs. This "
                                          "makes it the default model; uninstall puts the model you have now back.",
                 actions=_act("router.make_default", "Put the router back" if warning else "Make it the default"),
                 command="hermes polytropos default", warning=warning)


def local_step(cfg: Any, status: dict) -> dict:
    title = "A local model"
    if cfg is None:
        return _step("local", title, "wait", "This waits for the router plugin.")
    places = {slot: where for slot, where in board._routes_of(cfg).items() if board.is_local(cfg, slot)}
    if places:
        listed = "; ".join(f"{slot} ({', '.join(where)})" for slot, where in places.items())
        upstreams = {slot.partition("/")[0] for slot in places}
        down = [o for o in status.get("ollama") or [] if isinstance(o, dict) and o.get("upstream") in upstreams
                and not o.get("running")]
        if down:
            return _step("local", title, "todo", f"In the routes: {listed}. Ollama at {down[0].get('url')} does not "
                                                 "answer, so those turns go to the cloud until it runs.",
                         command="ollama serve")
        return _step("local", title, "ok", f"In the routes: {listed}. The turns it takes stay on this machine.")
    if any(up.local for up in cfg.upstreams.values()):
        return _step("local", title, "todo", "The router has a local upstream, but no route has a local model yet, so "
                                             "every turn goes to the cloud.",
                     link={"view": "models", "label": "Choose one in Models"})
    return _step("local", title, "todo", "Every turn goes to the cloud. Add Ollama, or the llama.cpp server Hermes runs, "
                                         "as a local upstream; then put one of its models in a route.",
                 actions=_act("ollama.add_local", "Add Ollama") + _act("llamacpp.add_local", "Use Hermes's llama.cpp"),
                 command="hermes config edit",
                 command_note="add an upstream with local: true under plugins.entries.polytropos-router.upstreams")


def memory_step(status: dict) -> dict:
    title = "Memory"
    memory = status.get("memory")
    if not isinstance(memory, dict):
        return _unknown("memory", title, "the memory provider")
    provider = memory.get("provider")
    if provider:
        done = f"{'Holographic' if provider == 'holographic' else provider} keeps facts in this profile."
        if memory.get("vault"):
            return _step("memory", title, "ok", done)
        return _step("memory", title, "ok", done + " The agent has no notes folder to search yet.",
                     link={"view": "memory", "label": "Choose your notes folder in Memory"})
    return _step("memory", title, "todo", "Hermes keeps only MEMORY.md and USER.md, and both go to every model. "
                                          "Holographic keeps facts in this profile and finds them by meaning with a "
                                          "local embedding model of about 274 MB.",
                 actions=_act("install.memory", "Set up memory"), command="hermes polytropos install --only memory")


def _level_action() -> dict | None:
    """ponytail.set_level and the name of its argument that takes a level, when this install has that action."""
    a = actions.REGISTRY.get("ponytail.set_level")
    if a is None:
        return None
    try:
        arg = next((name for name, values in a.args.items() if "lite" in tuple(values)), None)
    except TypeError:  # an argument checked another way
        arg = None
    # ponytail reads its config.json on every turn, so a new level needs no restart (docs/dev/ponytail.md)
    return {"id": a.id, "label": a.label, "arg": arg, "restart": False} if arg else None


def ponytail_env(home: Path, environ=os.environ) -> dict:
    """What ponytail's level depends on, as this profile's gateway reads it when it starts: PONYTAIL_DEFAULT_MODE from
    the profile's .env, where `hermes config set` writes it, and the folders of ponytail's config.json, where
    ponytail.set_level writes the level. This process's own PONYTAIL_DEFAULT_MODE never counts: one dashboard serves every profile, and that
    value came from the profile it started in."""
    env = {name: environ[name] for name in ("XDG_CONFIG_HOME", "APPDATA") if environ.get(name)}
    try:
        value = filechanges.read(home / ".env", "PONYTAIL_DEFAULT_MODE")
    except (OSError, ValueError):  # unreadable: as if unset, so config.json decides
        value = None
    word = re.match(r"\s*['\"]?([A-Za-z]+)", value) if isinstance(value, str) else None  # quoted, or a comment after
    if word:
        env["PONYTAIL_DEFAULT_MODE"] = word.group(1)
    return env


def _ponytail(part: dict, platform: str, environ, cfg: Any) -> dict:
    if not part.get("installed"):
        return _step("ponytail", "ponytail", "todo", "Shorter replies and smaller code changes. Hermes refuses its "
                                                     "plugin.json, so Polytropos clones it into this profile at the "
                                                     "commit it pins.",
                     actions=_act("ponytail.install", "Install ponytail"),
                     command="hermes polytropos install --only ponytail")
    if part.get("enabled") is False:
        return _step("ponytail", "ponytail", "todo", "ponytail is in this profile but turned off, so it changes no "
                                                     "reply. Restart the gateway after you turn it on.",
                     command="hermes plugins enable ponytail")
    mode, source = doctor.ponytail_mode(platform, environ)
    where = "to each turn that goes to the cloud; the router keeps it out of local requests" \
        if getattr(cfg, "ponytail_local", "strip") == "strip" else "to each turn"
    return _step("ponytail", "ponytail", "ok",
                 f"Level {mode}. Each level but off adds about {doctor.PONYTAIL_TOKENS} tokens {where}. ponytail's own "
                 "benchmark finds no gain on small local models such as llama3.2.",
                 level=mode, levels=list(doctor.PONYTAIL_MODES), level_source=source, level_action=_level_action(),
                 level_command="hermes config set PONYTAIL_DEFAULT_MODE {level}")


def _rtk(home: Path, part: dict) -> dict:
    what = "Shrinks command output before the model reads it, so turns with many commands cost fewer tokens."
    if part.get("platform_ok") is False:
        return _step("rtk", "rtk", "na", "rtk has no release for this machine.")
    install = {"actions": _act("install.rtk", "Install rtk"), "command": "hermes polytropos install --only rtk"}
    if not part.get("installed"):
        return _step("rtk", "rtk", "todo", what, **install)
    if not (home / "plugins" / "rtk-rewrite").is_dir():
        return _step("rtk", "rtk", "todo", "rtk is installed, but its Hermes plugin is not in this profile, so it "
                                           "shrinks nothing here.", **install)
    if not part.get("enabled"):
        return _step("rtk", "rtk", "todo", "rtk's Hermes plugin is in this profile but not enabled. Restart the gateway "
                                           "after you enable it.", command="hermes plugins enable rtk-rewrite")
    return _step("rtk", "rtk", "ok", what)


def _graphify(part: dict) -> dict:
    what = "Maps a codebase from its code alone, free and without a model, so the agent reads the map instead of every file."
    if not part.get("installed"):
        return _step("graphify", "graphify", "todo", what, actions=_act("install.graphify", "Install graphify"),
                     command="hermes polytropos install --only graphify")
    # graphify.build needs a project, which Token savers lists; the command is for a tab without that view
    return _step("graphify", "graphify", "ok", what + " In a chat, /graphify maps a project's folder.",
                 link={"view": "savers", "label": "Build a graph for a project"}, command="graphify update",
                 command_note="in a project's folder: maps it from the code, free and without a model")


def savers_step(home: Path, found: dict | None, platform: str, environ, cfg: Any) -> dict:
    title = "Token savers"
    if found is None:
        return _unknown("savers", title, "ponytail, rtk and graphify")
    items = [_ponytail(found.get("ponytail") or {}, platform, environ, cfg), _rtk(home, found.get("rtk") or {}),
             _graphify(found.get("graphify") or {})]
    state = "ok" if all(i["state"] in ("ok", "na") for i in items) else "todo"
    return _step("savers", title, state, "Three helpers that cut what each turn costs. Each is optional.", items=items)


def privacy_step(health: Any) -> dict:
    title = "Which providers may see prompts"
    providers = [{"id": p, "name": provider_name(p), "logs": bool(i.get("logs")), "trains": bool(i.get("trains")),
                  "human_review": bool(i.get("human_review")), "note": i.get("note") or "",
                  "off_by_default": p in OFF_BY_DEFAULT, "on": None} for p, i in PRIVACY.items()]
    names = ", ".join(provider_name(p) for p in OFF_BY_DEFAULT)
    extra = {"providers": providers, "skip_label": "Keep them on"}
    if not isinstance(health, dict) or health.get("unified_key") is not True:  # only that key lists the providers
        fix = _fix(health.get("fix")) if isinstance(health, dict) and health.get("state") == "client_profile_key" else []
        return _step("privacy", title, "wait", f"Polytropos can tell which providers are on once FreeLLMAPI runs with "
                                               f"this profile's unified key. {names} log or train on prompts, and a new "
                                               "FreeLLMAPI may turn them on by itself.", actions=fix, **extra)
    on = [p for p in OFF_BY_DEFAULT if p in (health.get("logging_providers") or [])]
    for p in providers:
        if p["off_by_default"]:
            p["on"] = p["id"] in on
    if on:
        return _step("privacy", title, "todo", f"{', '.join(provider_name(p) for p in on)} "
                                               f"{'is' if len(on) == 1 else 'are'} on. They log or train on prompts, so "
                                               "Polytropos keeps them off unless you choose them.",
                     actions=_act("freellmapi.privacy_default", "Turn them off"),
                     link=_link(health, "keys", "Choose providers yourself"), **extra)
    return _step("privacy", title, "ok", f"{names}, which log or train on prompts, are off.", **extra)


def login_step(health: Any) -> dict:
    title = "FreeLLMAPI starts at login"
    login = health.get("login_start") if isinstance(health, dict) else None
    if not isinstance(login, dict):
        return _step("login", title, "wait", "This waits for FreeLLMAPI's desktop app. Without a start at login, cloud "
                                             "turns fail after a restart until you open it.")
    if login.get("enabled") is True:
        return _step("login", title, "ok", "FreeLLMAPI starts when you sign in to Windows, so cloud turns work after a "
                                           "restart.")
    if login.get("fix"):  # the Store build: its own switch probably does nothing (electron/electron#42016)
        return _step("login", title, "todo", "After a restart, cloud turns fail until you open FreeLLMAPI. Its own switch "
                                             "probably does nothing in the Store build, so Polytropos puts a shortcut in "
                                             "your Startup folder.", actions=_act(login["fix"], "Start at login"))
    unknown = login.get("enabled") is None  # the registry could not be read: the doctor says why
    return _step("login", title, "unknown" if unknown else "todo",
                 f"After a restart, cloud turns fail until you open FreeLLMAPI. {login.get('how') or ''}".strip(),
                 command="hermes polytropos doctor" if unknown else None)


def checklist(home: Path, status: dict, *, found: dict | None = None, platform: str = sys.platform,
              environ=os.environ) -> dict:
    """The saved answer with every step's live state: {"state", "marks", "updated", "platform", "steps", "counts"}.
    `status` is /status (as add_to_status filled it in), or {} when it failed; `found` the parts by id, else read;
    `environ` this process's environment, of which only the folders of ponytail's config.json count."""
    saved = load(home)
    status = status if isinstance(status, dict) else {}
    card = status.get("freellmapi") if isinstance(status.get("freellmapi"), dict) else {}
    health = card.get("health")
    if found is None:
        try:
            found = {p["id"]: p for p in parts.view(home)["parts"]}
        except Exception:  # one broken part must not take the checklist down: that step says it could not check
            found = None
    cfg = board.router_config(home)
    savers = savers_step(home, found, platform, ponytail_env(home, environ), cfg)
    steps = [freellmapi_step(health, card, platform), connect_step(health), router_step(status, health),
             local_step(cfg, status), memory_step(status), savers, privacy_step(health),
             _step("desktop", "Hermes Desktop", "todo", DESKTOP, skip_label="I don't use Desktop")]
    if platform == "win32":
        steps.append(login_step(health))
    for step in steps:
        step["mark"] = saved["marks"].get(step["id"])
        if step["mark"] and step["state"] != "ok":
            step["state"] = "ok" if step["mark"] == "done" else "skipped"
    ready = sum(step["state"] in READY for step in steps)
    router = status.get("router") if isinstance(status.get("router"), dict) else {}
    finished = saved["state"] == "done"
    steps.append(_step("done", "Done", "ok" if finished else "todo",
                       "Setup is finished." if finished else
                       "Send Hermes a message: the routing log shows which model took it.",
                       open=len(steps) - ready, last_turn=router.get("last_trace")))
    return {**saved, "platform": platform, "steps": steps, "counts": {"ready": ready, "total": len(steps) - 1}}
