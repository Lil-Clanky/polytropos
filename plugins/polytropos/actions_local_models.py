"""The dashboard's local model actions (docs/dev/local-models.md): use Ollama or Hermes's own llama.cpp server as a
local upstream, download and delete Ollama models with advice on RAM, and on macOS start the Ollama that Polytropos
installed and keep it running after a login [37]. actions.py imports this module by its name."""

import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import actions, board, filechanges, settings, state
from . import localmodels as lm
from ._shared import canary, guard, paths
from .jobs import JobError

URL = lm.Matching(lambda v: lm.local_root(v) is not None, "an http address on this machine, such as "
                                                           "http://127.0.0.1:11434")
MODEL = lm.Matching(lm.model_name, "an Ollama model name, such as qwen3:8b")
CHOICE = lm.Matching(lambda v: v == "none" or lm.model_name(v), "a pulled model's name, or none to change no route")
SERVED = lm.Matching(lambda v: v == "none" or lm.slot_name(f"x/{v}"), "a model id of Hermes's server, or none")
LABEL = "io.github.lil-clanky.polytropos.ollama"


def _router(home: Path) -> str | None:
    try:
        import polytropos_router.config  # noqa: F401  (the dashboard points this name at the router's folder)
    except ImportError:
        return "The polytropos-router plugin is not installed in this profile"
    return None


def _ollama_here(home: Path) -> str | None:
    if shutil.which("ollama") or _polytropos_ollama() or board._ollama_upstreams(board.router_config(home)):
        return None
    return "Ollama is not installed on this machine"


def _polytropos_ollama() -> Path | None:
    binary = Path.home() / ".local" / "bin" / "ollama"  # where install --only ollama links it on macOS
    return binary if binary.exists() else None


def _raw_router(home: Path) -> dict:
    raw = settings.dig(board.config(home), settings.ROUTER, {})
    return raw if isinstance(raw, dict) else {}


def _version(root: str) -> str:
    status, body = board.http_get(f"{root}/api/version", None, 3.0)
    if status != 200 or not isinstance(body, dict):
        raise JobError(f"Nothing answers at {root}. Start Ollama, or install it with: {lm._install_command(sys.platform)}")
    return str(body.get("version") or "")


def _root(home: Path, url: str | None) -> str:
    """The Ollama to work on: the address given, else the router's Ollama, else Ollama's usual port."""
    return lm.local_root(url) if url else lm.ollama_root(board.router_config(home))


def _save(job, section: dict, done: str) -> list[str]:
    try:
        lm.check(section)
        changed = lm.save_router(job.home, section)
    except lm.Refused as refused:
        raise JobError(str(refused)) from None
    lm.forget(job.home)
    job.say(done if changed else "Nothing changed: the router's settings already say this.")
    return changed


def _placed(slot: str | None) -> str:
    return (f" {slot} is now first on the simple route; Settings, Routes changes that." if slot else
            " No route changed: add a model to a route from Models.")


@actions.action("ollama.add_local", "Use local Ollama models", "ollama",
                "This adds Ollama to the router's settings in config.yaml and puts its best downloaded model first on "
                "the simple route. Uninstall puts the settings back.",
                args={"url": URL, "window": lm.WINDOWS, "model": CHOICE}, available=_router)
def add_ollama(args: dict, job) -> dict:
    root = lm.local_root(args.get("url") or lm.OLLAMA)
    job.say(f"Asking Ollama at {root}")
    job.say(f"Ollama {_version(root)} answers")
    cfg, raw = board.router_config(job.home), _raw_router(job.home)
    name = next((u.name for u in board._ollama_upstreams(cfg)), "ollama")
    old = (raw.get("upstreams") or {}).get(name) if isinstance(raw.get("upstreams"), dict) else None
    window = args.get("window") or (old or {}).get("context_window") or lm.WINDOW
    _, rows = lm.ollama(name, root, window, get=board.http_get, post=board.http_post, total=lm.ram()["total"],
                        places={}, matrix=lm.cached_matrix(), results=canary.load_local_results())
    choice = args.get("model")
    if choice and choice != "none":
        pick = next((r for r in rows if choice in (r["name"], r["name"].removesuffix(":latest"))), None)
        if pick is None:
            raise JobError(f"{choice} is not downloaded in this Ollama. Download it first.")
    else:
        pick = None if choice == "none" else lm.best(rows)
        if pick is None and choice != "none":
            job.say("No chat model is downloaded yet. Download one under Models, then add it to a route there.")
    slot = pick["slot"] if pick else None
    try:
        section = lm.plan(raw, name=name, entry={"base_url": f"{root}/v1", "local": True, "runtime": "ollama",
                                                 "context_window": window}, slot=slot,
                          freellmapi=board.freellmapi_url(cfg))
    except lm.Refused as refused:
        raise JobError(str(refused)) from None
    changed = _save(job, section, f"The router uses the Ollama at {root} as {name}, with a {window:,}-token "
                                  f"window.{_placed(slot)}")
    return {"upstream": name, "url": root, "window": window, "slot": slot, "changed": changed}


@actions.action("llamacpp.add_local", "Use Hermes's own local model", "polytropos-router",
                "This adds Hermes's own llama.cpp server to the router's settings in config.yaml and puts its model "
                "first on the simple route. Uninstall puts the settings back.",
                args={"window": lm.WINDOWS, "model": SERVED}, available=_router)
def add_llamacpp(args: dict, job) -> dict:
    found = lm.hermes_server()
    if not found:
        raise JobError("Hermes's own local model server is not running. Start a local model in Hermes, then try "
                       "again.")
    if not found["answers"]:
        raise JobError(f"Hermes's local model server at {found['url']} does not answer yet. Try again in a moment.")
    job.say(f"Hermes's local model server answers at {found['url']}")
    models, choice = found["models"], args.get("model")
    if choice and choice != "none":
        pick = next((m for m in models if m["id"] == choice), None)
        if pick is None:
            raise JobError(f"Hermes's server has no model {choice}")
    else:
        loaded = [m for m in models if m["state"] in ("loaded", "ready")]
        pick = None if choice == "none" else (loaded or models or [None])[0]
    cfg, raw = board.router_config(job.home), _raw_router(job.home)
    name = next((u.name for u in (cfg.upstreams.values() if cfg else []) if u.local and u.runtime == "llamacpp"),
                "llamacpp")
    known = [m["window"] for m in ([pick] if pick else models) if m.get("window")]
    if not known and not args.get("window"):
        raise JobError("Polytropos cannot tell which window Hermes gives its local model. Load the model in Hermes, "
                       "then try again.")
    # never more than Hermes gives a model: a longer prompt would be refused by its server
    window = min(known + ([args["window"]] if args.get("window") else []))
    slot = f"{name}/{pick['id']}" if pick else None
    try:
        section = lm.plan(raw, name=name, entry={"base_url": f"{found['url']}/v1", "local": True,
                                                 "runtime": "llamacpp", "context_window": window}, slot=slot,
                          freellmapi=board.freellmapi_url(cfg))
    except lm.Refused as refused:
        raise JobError(str(refused)) from None
    changed = _save(job, section, f"The router uses Hermes's local model server as {name}, with a {window:,}-token "
                                  f"window. Its key stays with Hermes.{_placed(slot)}")
    return {"upstream": name, "url": found["url"], "window": window, "slot": slot, "changed": changed}


@actions.action("ollama.pull", "Download the model", "ollama",
                "This downloads the model into Ollama, often several GB. It stops first when the model will not fit "
                "this machine.", args={"model": MODEL, "url": URL, "window": lm.WINDOWS, "force": ("yes",)},
                available=_ollama_here)
def pull(args: dict, job) -> dict:
    """The fit at the window asked, else the router's window for Ollama, before and after the download."""
    name = args.get("model")
    if not name:
        raise JobError("Name the model to download, such as qwen3:8b")
    root = _root(job.home, args.get("url"))
    _version(root)
    up = next(iter(board._ollama_upstreams(board.router_config(job.home))), None)
    window = args.get("window") or (up.context_window if up else 0) or lm.WINDOW
    before = lm.download_advice(job.home, name, root=root, window=window)
    size, loaded, facts = before["size"], before["loaded"], lm.ram()
    limits = guard.configured_limits(job.home) if sys.platform == "win32" else None
    job.say(f"{name} is {lm._gb(size)} to download." if size else
            f"Polytropos could not read the size of {name} before the download.")
    job.say(before["text"])
    if before["verdict"] == "no" and args.get("force") != "yes":
        raise JobError(f"{name} will not fit this machine at a {window:,}-token window, so nothing was downloaded.")
    try:
        lm.pull(root, name, job.say)
    except RuntimeError as error:
        raise JobError(f"Ollama could not download {name}: {error}") from None
    lm.forget(job.home)
    if up and up.context_window and up.context_window != window:
        job.say(f"The router gives Ollama's models a {up.context_window:,}-token window. Settings, Router changes it.")
    _, rows = lm.ollama(None, root, window, get=board.http_get, post=board.http_post, total=facts["total"], places={},
                        matrix=None, results={})
    row = next((r for r in rows if lm._same(r["name"], name)), None)
    if row is None or row["kv"] is None:  # Ollama tells no more than the registry did
        return {"model": name, "size": size, "verdict": before["verdict"], "window": window}
    after = lm.advice(row["size"], row["kv"], total=facts["total"], available=facts["available"], loaded=loaded,
                      limits=limits, window=window)
    job.say(after["text"])
    if after["verdict"] != "fits" and row["max_window"]:
        job.say(f"A {row['max_window']:,}-token window fits next to what is loaded now.")
    return {"model": name, "size": row["size"], "verdict": after["verdict"], "window": window,
            "max_window": row["max_window"]}


@actions.action("ollama.delete", "Delete the model", "ollama",
                "This deletes the model from Ollama. Downloading it again takes as long as the first time.",
                args={"model": MODEL, "url": URL}, available=_ollama_here)
def delete(args: dict, job) -> dict:
    """Refused for a model the routes, the classifier or memory recall use: its deletion would switch them off."""
    name = args.get("model")
    if not name:
        raise JobError("Name the model to delete")
    cfg = board.router_config(job.home)
    if held := lm.placed(cfg, name):
        raise JobError(f"{name} is on the routes ({', '.join(held)}). Take it off them under Settings, Routes first.")
    users = lm.held_by(cfg, board.config(job.home), name)
    if "classifier" in users:
        raise JobError(f"The router's classifier runs on {name}. Pick another classifier under Settings, Routes "
                       "first.")
    if "memory" in users:
        raise JobError(f"Memory recall searches by meaning with {name}; without it, it finds facts by their words "
                       "only. To delete it anyway, first run: hermes config set "
                       "plugins.hermes-memory-store.embeddings false")
    try:
        if not lm.delete(_root(job.home, args.get("url")), name):
            raise JobError(f"Ollama has no model {name}")
    except RuntimeError as error:
        raise JobError(f"Ollama could not delete {name}: {error}") from None
    lm.forget(job.home)
    job.say(f"Deleted {name}")
    return {"model": name}


def _can_start(home: Path) -> str | None:
    if _polytropos_ollama() is None:
        return "Polytropos did not install Ollama on this Mac. Ollama's own app starts itself at login."
    return None


@actions.action("ollama.start", "Start Ollama and keep it running", "ollama", platforms=("darwin",),
                available=_can_start, alone=True)
def start_ollama(args: dict, job) -> dict:
    binary, plist = _polytropos_ollama(), Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    log = paths.state_dir() / "ollama.log"
    text = plistlib.dumps({"Label": LABEL, "ProgramArguments": [str(binary), "serve"], "RunAtLoad": True,
                           "KeepAlive": {"SuccessfulExit": False}, "StandardOutPath": str(log),
                           "StandardErrorPath": str(log)}).decode()
    try:
        with state.lock():  # uninstall deletes the file again
            saved = state.load_state()
            filechanges.change(saved, str(job.home), plist, text)
            state.save_state(saved)
    except state.Busy:
        raise JobError(lm.BUSY) from None
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True, check=False)  # an older one
    done = subprocess.run(["launchctl", "bootstrap", domain, str(plist)], capture_output=True, text=True, check=False)
    if done.returncode:
        raise JobError(f"launchctl could not start Ollama: {(done.stderr or '').strip()[:300]}")
    for _ in range(20):
        if board.http_get(f"{lm.OLLAMA}/api/version", None, 1.0)[0] == 200:
            job.say("Ollama runs, and starts again at every login.")
            break
        time.sleep(0.5)
    else:
        job.say(f"Ollama was started but does not answer yet. Its log is {log}.")
    lm.forget(job.home)
    return {"plist": str(plist)}
