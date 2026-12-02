"""The API of the Polytropos tab in Hermes's web dashboard, under /api/plugins/polytropos/ behind the dashboard's login.

Hermes imports this file on its own, without a package, so it loads the polytropos package from the folder above.
Every route works on the profile of the request: Hermes binds it, with its secret scope, before the handler runs.
The handlers are plain functions, so Hermes runs them on its thread pool: they read files and ask local APIs."""

import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query, Response

_PACKAGE = Path(__file__).resolve().parent.parent
_NAME = "polytropos_dashboard"


def _load():
    for name in ("hermes_plugins.polytropos", _NAME):  # Hermes's own copy when this process loaded the plugin
        if name in sys.modules:
            return sys.modules[name]
    spec = importlib.util.spec_from_file_location(_NAME, _PACKAGE / "__init__.py",
                                                  submodule_search_locations=[str(_PACKAGE)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[_NAME] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_NAME, None)
        raise
    return module


_pkg = _load()
_pkg._stub_router()  # the router's settings parser, without registering the router a second time
board = importlib.import_module(_pkg.__name__ + ".board")
settings = importlib.import_module(_pkg.__name__ + ".settings")
state = importlib.import_module(_pkg.__name__ + ".state")
recall = importlib.import_module(_pkg.__name__ + ".recall")
programs = importlib.import_module(_pkg.__name__ + ".programs")
_reindex: dict[str, subprocess.Popen] = {}  # profile -> qmd indexing its notes folder
router = APIRouter()
_jobs: dict[str, subprocess.Popen] = {}  # profile -> its running doctor
_jobs_lock = threading.Lock()
_own_lock = threading.RLock()


def _config_lock():
    """The lock Hermes's own dashboard holds while it changes config.yaml, else a lock of this plugin's own."""
    try:
        lock = getattr(importlib.import_module("hermes_cli.config_backend"), "CONFIG_MUTATION_LOCK", None)
    except Exception:  # not in this Hermes
        lock = None
    return lock or _own_lock


def _home() -> Path:
    from hermes_constants import get_hermes_home  # the request's profile
    return Path(get_hermes_home())


def _key() -> str | None:
    try:
        from agent.secret_scope import get_secret
        return get_secret("FREELLMAPI_API_KEY") or None
    except Exception:  # no key, or no secret scope: the views say so
        return None


def _hermes_version() -> str | None:
    try:  # what `hermes --version` prints; __version__ is 0.0.0 in a source checkout
        from hermes_cli.version_info import get_version_info
        return str(get_version_info().derived_version)
    except Exception:
        try:
            import hermes_cli
            version = str(hermes_cli.__version__)
        except Exception:
            return None
        return None if version == "0.0.0" else version


@router.get("/status")
def status():
    home = _home()

    def make():
        data = board.status(home, _key(), hermes_version=_hermes_version())
        data["memory"] = recall.status(home, board.config(home))
        return data
    return board.cached(("status", str(home)), make)


@router.get("/memory")
def memory(response: Response, store: str = Query("", max_length=500), q: str = Query("", max_length=200),
           status: str = Query("all", max_length=10)):
    if status not in ("all", "current", "ended"):
        raise HTTPException(status_code=400, detail="status must be all, current or ended")
    response.headers["Cache-Control"] = "no-store"  # personal data: not for the browser's disk cache
    home = _home()
    data = recall.view(home, board.config(home), store=store, query=q, status=status)
    with _jobs_lock:
        job = _reindex.get(str(home))
        code = job.poll() if job is not None else None
    data["reindexing"] = job is not None and code is None
    data["reindex"] = {"running": data["reindexing"], "exit_code": code}  # a failed index says so
    return data


@router.post("/memory/forget")
def forget(body: dict = Body(...)):
    """Holographic forgets one fact for good. It stops coming back in recall; copies in old sessions stay."""
    store, fact = body.get("store"), body.get("id")
    if not isinstance(store, str) or isinstance(fact, bool) or not isinstance(fact, int):
        raise HTTPException(status_code=400, detail="store must be a store's name and id a number")
    home = _home()
    result = _memory_call(lambda: recall.forget(home, board.config(home), store, fact))
    board.forget(("status", str(home)))  # the fact count changed
    return result


@router.post("/memory/reindex")
def reindex():
    """Let qmd index the notes folder again, in its own process; one run per profile at a time."""
    home = _home()
    index = board.dig(board.config(home), "plugins.entries.polytropos.settings.vault_index")
    if not index:
        raise HTTPException(status_code=404, detail="This profile has no notes folder")
    qmd = shutil.which("qmd")
    if not qmd:
        raise HTTPException(status_code=409, detail="qmd is not installed")
    with _jobs_lock:
        job = _reindex.get(str(home))
        if job is not None and job.poll() is None:
            raise HTTPException(status_code=409, detail="qmd is indexing the notes already")
        _reindex[str(home)] = subprocess.Popen([qmd, "--index", str(index), "update"], env=programs.child_env(),
                                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL)
    return {"reindexing": True}


# --- memory work package: the graph, a fact's card, corrections, hidden facts, MEMORY.md entries and a note's text.
# Shapes and examples: docs/dev/memory.md. Personal data: never cached by the browser, no share or export of it.
def _memory_call(call):
    """Run a memory action, with its errors as JSON a person can act on, never a traceback."""
    import sqlite3
    try:
        return call()
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except (ValueError, recall.Unavailable) as error:
        raise HTTPException(status_code=409, detail=str(error))
    except ImportError:
        raise HTTPException(status_code=409, detail="Holographic is not installed in this profile")
    except sqlite3.OperationalError:
        raise HTTPException(status_code=409, detail=recall.BUSY)
    except sqlite3.DatabaseError as error:  # a damaged store, such as "file is not a database"
        raise HTTPException(status_code=409, detail=f"Holographic's database could not be read "
                                                    f"({type(error).__name__}). Run hermes polytropos doctor.")
    except RuntimeError as error:  # such as Holographic's HistoryTooNew: a newer release wrote the store
        raise HTTPException(status_code=409, detail=f"The change was refused ({type(error).__name__}). Run hermes "
                                                    "polytropos doctor to see why.")
    except OSError as error:  # such as MEMORY.md while another program holds it on Windows
        raise HTTPException(status_code=409, detail=f"A file is in use or cannot be written ({type(error).__name__})."
                                                    " Try again in a moment.")
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"The memory action failed ({type(error).__name__}).")


def _number(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@router.get("/memory/graph")
def memory_graph(response: Response, store: str = Query("", max_length=500), limit: int = Query(300, ge=1, le=1000),
                 notes: bool = Query(True)):
    response.headers["Cache-Control"] = "no-store"
    home = _home()
    return _memory_call(lambda: recall.graph(home, board.config(home), store=store, limit=limit, with_notes=notes))


@router.get("/memory/fact")
def memory_fact(response: Response, store: str = Query(..., max_length=500), fact: int = Query(..., alias="id", ge=0)):
    response.headers["Cache-Control"] = "no-store"
    home = _home()
    return _memory_call(lambda: recall.fact(home, board.config(home), store, fact))


@router.get("/memory/note")
def memory_note(response: Response, path: str = Query(..., min_length=4, max_length=400)):
    response.headers["Cache-Control"] = "no-store"
    home = _home()
    return _memory_call(lambda: recall.note(board.config(home), path))


@router.post("/memory/correct")
def memory_correct(body: dict = Body(...)):
    """Holographic corrects a fact's text; the old text stays in its history."""
    store, fact, text = body.get("store"), body.get("id"), body.get("text")
    if not isinstance(store, str) or not _number(fact) or not isinstance(text, str) or not 0 < len(text.strip()) <= 2000:
        raise HTTPException(status_code=400, detail="store must be a store's name, id a number and text from 1 to "
                                                    "2,000 characters")
    home = _home()
    return _memory_call(lambda: recall.correct(home, board.config(home), store, fact, text))


@router.post("/memory/confirm")
def memory_confirm(body: dict = Body(...)):
    """The person confirms a current fact: Holographic counts it as confirmed and trusts it a little more."""
    store, fact = body.get("store"), body.get("id")
    if not isinstance(store, str) or not _number(fact):
        raise HTTPException(status_code=400, detail="store must be a store's name and id a number")
    home = _home()
    return _memory_call(lambda: recall.confirm(home, board.config(home), store, fact))


@router.post("/memory/forget-hidden")
def memory_forget_hidden(body: dict = Body(...)):
    """Holographic forgets the facts the view hides, after the person confirmed how many."""
    store, count, why = body.get("store"), body.get("count"), body.get("why")
    if not isinstance(store, str) or not _number(count) or count < 1 or why not in (None, "credential", "instruction",
                                                                                     "markup"):
        raise HTTPException(status_code=400, detail="store must be a store's name, count the number of hidden facts "
                                                    "shown and why credential, instruction, markup or absent")
    home = _home()
    result = _memory_call(lambda: recall.forget_hidden(home, board.config(home), store, count, why))
    board.forget(("status", str(home)))  # the fact count changed
    return result


@router.post("/memory/builtin")
def memory_builtin(body: dict = Body(...)):
    """Remove, mask or rewrite one MEMORY.md or USER.md entry, through Hermes's own memory tool."""
    import re
    name, key, action, text = body.get("file"), body.get("key"), body.get("action"), body.get("text")
    if (name not in ("MEMORY.md", "USER.md") or not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{16}", key)
            or action not in ("remove", "mask", "edit") or (action == "edit") != isinstance(text, str)
            or (isinstance(text, str) and len(text) > 5000)):
        raise HTTPException(status_code=400, detail="file must be MEMORY.md or USER.md, key an entry's key, action "
                                                    "remove, mask or edit, and text the new text for edit only")
    home = _home()
    return _memory_call(lambda: recall.change_builtin(home, name, key, action, text))
# --- end of the memory work package's routes


@router.get("/summary")
def summary(days: int = Query(7, ge=1, le=30)):
    home = _home()
    return board.cached(("summary", str(home), days),
                        lambda: board.summary(board.traces(str(home)), board.router_config(home), time.time(), days))


@router.get("/traces")
def traces(kind: str = Query("all"), skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500)):
    if kind not in board.KINDS:
        raise HTTPException(status_code=400, detail=f"kind must be one of {', '.join(board.KINDS)}")
    home = _home()
    return board.log(board.traces(str(home)), board.router_config(home), kind, skip, limit)


def models_view(home: Path) -> dict:
    def make():
        cfg = board.router_config(home)
        return {"local": board.local_models(cfg, verdicts=board.matrix_verdicts()),
                "cloud": board.cloud_models(cfg, _key())}
    return board.cached(("models", str(home)), make, ttl=60.0)  # the view polls every 30 s; models change seldom


@router.get("/models")
def models():
    return models_view(_home())


@router.get("/quota")
def quota():
    home = _home()
    return board.cached(("quota", str(home)), lambda: board.quota(board.router_config(home), _key()))


@router.get("/skills")
def skills(days: int = Query(30, ge=1, le=90)):
    return board.skills(_home(), time.time(), days)


def _settings_view(home: Path) -> dict:
    config = board.config(home)
    models = models_view(home)
    slots = [f"{m['upstream']}/{m['name']}" for m in models["local"]]
    slots += [f"freellmapi/{m['id']}" for m in models["cloud"].get("models") or [] if m.get("id")]
    skills = board.skills(home, time.time())
    return settings.view(config, models=slots, polymetis_skills=board.index_names(board.polymetis_dir(home)),
                         polymetis_installed=skills["installed"], memory_provider=board.dig(config, "memory.provider"))


@router.get("/settings")
def get_settings():
    _pkg._stub_router()  # a router installed after the dashboard started
    return _settings_view(_home())


@router.put("/settings/{section}")
def put_settings(section: str, values: dict = Body(...)):
    """Check a section's new values and write the ones that changed into the profile's config.yaml, as Hermes's own
    dashboard writes it. Polytropos's own keys are recorded as config.yaml held them, so uninstall can put them back."""
    from hermes_cli.config import load_config, save_config
    _pkg._stub_router()
    home = _home()
    with _config_lock():
        raw, config = board.config(home), load_config()  # load_config fills in defaults and ${VAR}s
        try:
            planned = settings.changes(section, config, values)
        except settings.Invalid as error:
            raise HTTPException(status_code=400, detail={"field": error.field, "message": str(error)})
        for key, _, new in planned:
            settings.put(config, key, new)
        if planned:
            save_config(config)
        record = [(key, settings.dig(raw, key), new) for key, _, new in planned if settings.recorded(key)]
        if record:  # shortcut: one dashboard process at a time; setup running in a terminal meanwhile can lose one
            saved = state.load_state()
            for key, old, new in record:
                state.record_config_change(saved, str(home), key, old, new)
            state.save_state(saved)
    board.forget(("status", str(home)), ("models", str(home)), ("summary", str(home), 7))  # show the change now
    return {"saved": [key for key, _, _ in planned], "view": _settings_view(home)}


def _doctor_command() -> list[str]:
    """`hermes polytropos doctor` with the Hermes that runs this dashboard, started as Hermes starts its own."""
    args = ["polytropos", "doctor"]
    try:
        import hermes_cli
        from hermes_cli._launchers import runtime_command
        return runtime_command(Path(hermes_cli.__file__).resolve().parent.parent, args)
    except Exception:  # a Hermes without it: its own interpreter and module
        return [sys.executable, "-m", "hermes_cli.main", *args]


@router.get("/doctor")
def doctor():
    home = _home()
    with _jobs_lock:
        job = _jobs.get(str(home))
        running = job is not None and job.poll() is None
        code = None if job is None or running else job.returncode
    return {"running": running, "exit_code": code, "last": board.last_doctor(home)}


@router.post("/doctor")
def run_doctor():
    """Run `hermes polytropos doctor` for this profile in its own process, which keeps the profile; it saves its
    results where GET /doctor reads them. One run per profile at a time."""
    home = _home()
    with _jobs_lock:
        job = _jobs.get(str(home))
        if job is not None and job.poll() is None:
            raise HTTPException(status_code=409, detail="The doctor is already running for this profile")
        try:
            _jobs[str(home)] = subprocess.Popen(
                _doctor_command(), env={**os.environ, "HERMES_HOME": str(home)},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            raise HTTPException(status_code=500, detail=f"The doctor could not start: {type(error).__name__}")
    return {"running": True}
