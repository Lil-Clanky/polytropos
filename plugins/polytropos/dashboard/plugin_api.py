"""The API of the Polytropos tab in Hermes's web dashboard, under /api/plugins/polytropos/ behind the dashboard's login.

Hermes imports this file on its own, without a package, so it loads the polytropos package from the folder above.
Every route works on the profile of the request: Hermes binds it, with its secret scope, before the handler runs.
The handlers are plain functions, so Hermes runs them on its thread pool: they read files and ask local APIs."""

import contextlib
import importlib
import importlib.util
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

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
        fl.add_to_status(data, home, _key())  # freellmapi work package: health, real version
        data["api_version"] = _API_VERSION  # foundation
        return data
    return board.cached(("status", str(home)), make)


# --- foundation: the plugin version this process imported. After an update the browser loads the new page while the
# dashboard runs this code until it restarts; the page compares the two and asks for the restart.
_API_VERSION = board.plugin_version(_PACKAGE)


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
                                               stderr=subprocess.DEVNULL,
                                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
                "cloud": board.cloud_models(fl.base_url(home), _key(), get=fl.models_get(str(home)))}
    return board.cached(("models", str(home)), make, ttl=60.0)  # the view polls every 30 s; models change seldom


@router.get("/models")
def models():
    return models_view(_home())


@router.get("/quota")
def quota():
    home = _home()
    return board.cached(("quota", str(home)), lambda: board.quota(fl.base_url(home), _key()))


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
                         polymetis_installed=skills["installed"], memory_provider=board.dig(config, "memory.provider"),
                         platforms=polymetis_panel.platforms(home, None))  # Hermes's own list, as Polymetis's levels use


@router.get("/settings")
def get_settings():
    _pkg._stub_router()  # a router installed after the dashboard started
    return _settings_view(_home())


@router.put("/settings/{section}")
def put_settings(section: str, values: dict = Body(...)):
    """Check a section's new values and write the ones that changed into the profile's config.yaml, as Hermes's own
    dashboard writes it. Polytropos's own keys are recorded as config.yaml held them, so uninstall can put them back."""
    from hermes_cli.config import load_config, save_config
    _refuse_when_managed()  # cli work package [188]
    _pkg._stub_router()
    home = _home()
    with _config_lock(), _record_lock():  # cli work package: the lock on state.json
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
        if record:
            saved = state.load_state()
            for key, old, new in record:
                state.record_config_change(saved, str(home), key, old, new)
            state.save_state(saved)
    board.forget(("status", str(home)), ("models", str(home)), ("summary", str(home), 7))  # show the change now
    return {"saved": [key for key, _, _ in planned], "view": _settings_view(home)}


# --- cli work package: the doctor as a job, the actions, the jobs, attention and the parts (docs/dev/actions.md)

def _refuse_when_managed() -> None:
    """[188] On a managed install Hermes's save_config writes nothing and says so only on stderr, so a save would show
    as done. Refuse as Hermes's own routes do: 409 with its reason on one line, not 403, which reads as a login."""
    try:
        from hermes_cli.config import format_managed_message, is_managed
    except ImportError:  # a Hermes without managed installs
        return
    if is_managed():
        raise HTTPException(status_code=409, detail=" ".join(format_managed_message("save settings").split()))


@contextlib.contextmanager
def _record_lock():
    """While a Polytropos command holds the lock on state.json, a save here would record its change in a copy that the
    command then writes over, so uninstall could not put it back. Refuse before anything is written."""
    try:
        with state.lock():
            yield
    except state.Busy:
        raise HTTPException(status_code=409, detail="Polytropos is installing, updating or changing settings in another "
                                                    "command right now. Save again when it ends.") from None


actions = importlib.import_module(_pkg.__name__ + ".actions")
jobs = importlib.import_module(_pkg.__name__ + ".jobs")
attention = importlib.import_module(_pkg.__name__ + ".attention")
parts = importlib.import_module(_pkg.__name__ + ".parts")


@router.get("/doctor")
def doctor():
    """The doctor's last saved run, and its newest job in this dashboard: whether it runs, its exit code, and why it
    failed with its last lines of output."""
    home = _home()
    job = jobs.latest(home, "doctor.run")
    view = job.view() if job else {}
    return {"running": view.get("state") == "running", "exit_code": job.code if job else None,
            "last": board.last_doctor(home), "job": view.get("id"), "error": view.get("error"),
            "lines": view.get("lines", [])}


@router.post("/doctor")
def run_doctor():
    """Run `hermes polytropos doctor` for this profile as a job, in a process with this profile's environment. It
    saves its results where GET /doctor reads them. One run per profile at a time."""
    try:
        started = actions.start("doctor.run", {}, _home())
    except jobs.Busy:
        raise HTTPException(status_code=409, detail="The doctor is already running for this profile")
    except actions.Unavailable as error:  # p2-parts: while a part is checked again
        raise HTTPException(status_code=409, detail=str(error))
    except OSError as error:
        raise HTTPException(status_code=500, detail=f"The doctor could not start: {type(error).__name__}")
    return {"running": True, "job": started["job"]}


@router.get("/actions")
def list_actions():
    return actions.listing(_home())


@router.post("/actions/{action_id}")
def run_action(action_id: str, body: Any = Body(default=None)):
    """Start an action for this profile: {"job": id} for a slow one, {"result": ...} for an instant one."""
    body = {} if body is None else body
    if not isinstance(body, dict) or set(body) - {"args"}:
        raise HTTPException(status_code=400, detail='The body must be {"args": {...}}')
    try:
        return actions.start(action_id, body.get("args", {}), _home())
    except LookupError:
        raise HTTPException(status_code=404, detail="There is no such action")
    except actions.BadArgs as error:
        raise HTTPException(status_code=400, detail=str(error))
    except (actions.Unavailable, jobs.JobError) as error:  # JobError: an instant action that failed
        raise HTTPException(status_code=409, detail=str(error))
    except jobs.Busy as busy:
        raise HTTPException(status_code=409, detail=actions.busy_text(busy))
    except OSError as error:
        raise HTTPException(status_code=500, detail=f"The action could not start: {type(error).__name__}")


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    try:
        found = jobs.get(_home(), job_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="That is not a job id")
    if found is None:
        raise HTTPException(status_code=404, detail="This profile has no such job")
    return found


@router.get("/attention")
def get_attention():
    data = attention.view(_home(), _hermes_version())
    try:  # orchestrator: FreeLLMAPI's own health items, from the cached /status
        current = status()
        extra = fl.freellmapi_attention(current)
        health = (current.get("freellmapi") or {}).get("health") or {}
    except Exception:  # its check failed: the doctor's items stay
        extra, health = [], {}
    return attention.merge(data, extra, unhealthy=health.get("level") in ("fail", "warn"))  # info is no problem


@router.get("/parts")
def get_parts():
    return parts.view(_home())


# --- router WP: live turns, the models of each chat (docs/dev/live.md) and the daily tally (docs/dev/tally.md) ---
live = importlib.import_module(_pkg.__name__ + ".live")
tally = importlib.import_module(_pkg.__name__ + ".tally")


@router.get("/live")
def live_turns():
    return live.turns(str(_home()))


@router.get("/sessions/models")
def session_models(ids: str = Query("", max_length=13_000)):
    try:
        wanted = live.session_ids(ids)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    home = _home()
    return live.session_models(board.traces(str(home)), wanted, board.router_config(home))


@router.get("/tally")
def router_tally(days: int = Query(30, ge=1, le=tally.MAX_DAYS)):
    return tally.tally(str(_home()), days)
# --- end router WP ---


# --- freellmapi work package: FreeLLMAPI's quota, usage, key helper, service and actions. Thin routes over
# freellmapi_api and freellmapi_service; docs/dev/freellmapi.md is the contract for the views. Keys stay here.
from fastapi.responses import JSONResponse  # noqa: E402

fl = importlib.import_module(_pkg.__name__ + ".freellmapi_api")
fl_service = importlib.import_module(_pkg.__name__ + ".freellmapi_service")


def _fl_base(home: Path) -> str:
    return fl.base_url(home)


def _fl_error(message: str, status: int = 400, **extra) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


def _fl_run(home: Path, run):
    """A change in FreeLLMAPI: its answer, or its Problem as {"error": ...}; the views show the change at once."""
    try:
        return run()
    except fl.Problem as problem:
        return _fl_error(str(problem), problem.status, **problem.extra)
    finally:
        fl.forget(home)


@router.get("/freellmapi/quota")
def freellmapi_quota():
    home = _home()
    return board.cached(("freellmapi-quota", str(home)), lambda: fl.quota(_fl_base(home), _key()))


@router.get("/freellmapi/usage")
def freellmapi_usage():
    home = _home()
    return board.cached(("freellmapi-usage", str(home)), lambda: fl.usage(_fl_base(home), _key()), ttl=60.0)


@router.get("/freellmapi/providers")
def freellmapi_providers():
    home = _home()
    return board.cached(("freellmapi-providers", str(home)), lambda: fl.provider_list(_fl_base(home)))


@router.post("/freellmapi/keys")
def freellmapi_add_key(body: dict = Body(...)):
    platform, key, label = body.get("platform"), body.get("key"), body.get("label")
    key = (key.strip() or None) if isinstance(key, str) else key  # a pasted key often ends in a newline
    if not isinstance(platform, str) or not fl.PLATFORM.fullmatch(platform):
        return _fl_error("platform must be a FreeLLMAPI provider id.")
    if key is not None and not (isinstance(key, str) and fl.PROVIDER_KEY.fullmatch(key)):
        return _fl_error("key must be one key: 4 to 4096 characters, no spaces.")
    if label is not None and not (isinstance(label, str) and len(label) <= 80 and label.isprintable()):
        return _fl_error("label must be one line of at most 80 characters.")
    home = _home()
    return _fl_run(home, lambda: fl.add_key(_fl_base(home), platform, key, label or None))


@router.post("/freellmapi/keys/{key_id}/test")
def freellmapi_check_key(key_id: int):
    if not 0 < key_id < 2**31:
        return _fl_error("key_id must be a key's id.")
    home = _home()
    return _fl_run(home, lambda: fl.check_key(_fl_base(home), key_id))


@router.post("/freellmapi/providers/{platform}")
def freellmapi_set_provider(platform: str, body: dict = Body(...)):
    enabled = body.get("enabled")
    if not fl.PLATFORM.fullmatch(platform) or not isinstance(enabled, bool):
        return _fl_error('Send {"enabled": true} or {"enabled": false} for a FreeLLMAPI provider id.')
    home = _home()
    return _fl_run(home, lambda: fl.set_provider(_fl_base(home), platform, enabled))


@router.post("/freellmapi/keyless/{choice}")
def freellmapi_keyless(choice: str):
    if choice not in ("enable", "dismiss"):
        return _fl_error("choice must be enable or dismiss.")
    home = _home()
    return _fl_run(home, lambda: fl.keyless_choice(_fl_base(home), choice))


@router.post("/freellmapi/sign-in")
def freellmapi_sign_in(body: dict = Body(...)):
    email, password = body.get("email"), body.get("password")
    if not (isinstance(email, str) and "@" in email and len(email) <= 254) or \
            not (isinstance(password, str) and 0 < len(password) <= 1024):
        return _fl_error("Send the email and password of FreeLLMAPI's dashboard account.")
    home = _home()
    return _fl_run(home, lambda: fl.sign_in(_fl_base(home), email, password))


@router.post("/freellmapi/sign-out")
def freellmapi_sign_out():
    home = _home()
    return _fl_run(home, lambda: fl.sign_out(_fl_base(home)))


@router.get("/freellmapi/service")
def freellmapi_service():
    return board.cached(("freellmapi-service",), fl_service.info)


@router.get("/freellmapi/logs")
def freellmapi_logs():
    return fl_service.logs()


@router.get("/freellmapi/actions")
def freellmapi_actions():
    return {"actions": fl.describe_actions(_home())}


@router.post("/freellmapi/actions/{action_id}")
def freellmapi_action(action_id: str, body: dict | None = Body(None)):
    """Run one action of fl.ACTIONS; one with a confirm question needs {"confirm": true}."""
    home = _home()
    return _fl_run(home, lambda: fl.run_action(action_id, home, body or {}))


# --- p2-parts: the Parts and Doctor views' data beyond /parts, and whatsapp-human-pace's settings (docs/dev/parts.md)
parts_details = importlib.import_module(_pkg.__name__ + ".parts_details")


@router.get("/parts/details")
def get_parts_details():
    return parts_details.view(_home())


@router.put("/parts/pace")
def put_parts_pace(body: Any = Body(default=None)):
    """whatsapp-human-pace's settings.json: {"pacing", "humanize", "min_seconds", "max_seconds"}, each optional."""
    try:
        return parts_details.save_pace(_home(), body)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except OSError as error:
        raise HTTPException(status_code=500, detail=f"The settings were not saved: {type(error).__name__}")


@router.get("/parts/doctor")
def get_parts_doctor():
    """GET /doctor with the last run as a report: each fix as an action or a command, per part."""
    view = doctor()
    return {**{k: v for k, v in view.items() if k != "last"}, "report": parts_details.doctor_report(_home(), view["last"])}
# --- end p2-parts
# --- p2-freellmapi-ui: the FreeLLMAPI view's own routes (docs/dev/freellmapi-ui.md)
fl_ui = importlib.import_module(_pkg.__name__ + ".freellmapi_ui")


@router.get("/freellmapi/setup")
def freellmapi_setup():
    """FreeLLMAPI's 30-day request count, for the getting-started checklist."""
    home = _home()
    return board.cached(("freellmapi-setup", str(home)), lambda: fl_ui.setup(_fl_base(home)), ttl=60.0)


@router.post("/freellmapi/check")
def freellmapi_check():
    """Check again: the next /status and FreeLLMAPI answers are made anew, not taken from the cache."""
    home = _home()
    fl.forget(home)
    board.forget(("freellmapi-setup", str(home)))
    return {"ok": True}
# --- end p2-freellmapi-ui
# --- p2-local-models: the Models view's runtimes and catalog, and this machine (docs/dev/local-models.md). The
# caches start again once config.yaml changes, so a route or a window saved anywhere shows at once.
localmodels = importlib.import_module(_pkg.__name__ + ".localmodels")


@router.get("/local-models")
def local_models_view():
    """The runtimes on this machine, Ollama and Hermes's own llama.cpp server, with their models: size, fit, loaded,
    tool check, routes and what else uses them; local upstreams that a window of 0 keeps idle; and the RAM."""
    home = _home()
    return localmodels.cached(home, ("lm-local", str(home)), lambda: localmodels.local_board(
        board.router_config(home), config=board.config(home)), ttl=15.0)


@router.get("/cloud-models")
def cloud_models_view(all: bool = Query(False)):
    """FreeLLMAPI's catalog with its details. Without all: the models a request can use now, and those a route holds."""
    home = _home()
    return localmodels.cached(home, ("lm-cloud", str(home), all), lambda: localmodels.cloud_board(
        board.router_config(home), _key(), everything=all, get=fl.models_get(str(home)), root=_fl_base(home)),
        ttl=30.0)


@router.get("/machine")
def machine_view():
    """RAM, the memory guard's verdict and limits, Hermes's own memory verdict and the last sleep check."""
    home = _home()
    return localmodels.cached(home, ("lm-machine", str(home)), lambda: localmodels.machine(home), ttl=5.0)


@router.get("/ollama/advice")
def ollama_advice(model: str = Query(..., max_length=240), window: int | None = Query(None)):
    """Whether an Ollama model fits this machine before its download, with its context at the window: from
    ollama.com's registry. Without a window, the one the router gives Ollama's models."""
    if not localmodels.model_name(model):
        raise HTTPException(status_code=400, detail="model: expected an Ollama model name, such as qwen3:8b")
    if window is not None and window not in localmodels.WINDOWS:
        raise HTTPException(status_code=400, detail="window: expected 8192, 16384, 32768, 65536 or 131072")
    home = _home()
    cfg = board.router_config(home)
    size = window or localmodels.ollama_window(cfg)
    return localmodels.cached(home, ("lm-advice", str(home), model, size), lambda: localmodels.download_advice(
        home, model, root=localmodels.ollama_root(cfg), window=size), ttl=120.0)
# --- end p2-local-models
# --- p2-live-ui
# The titles of the chats that the live views name (docs/dev/live-ui.md).
from fastapi.responses import JSONResponse as _LiveJSON  # noqa: E402

live_ui = importlib.import_module(_pkg.__name__ + ".live_ui")


@router.get("/sessions/titles")
def session_titles(response: Response, ids: str = Query("", max_length=13_000)):
    """{"titles": {id: title}} for 1 to 100 of this profile's chats, from Hermes's session store; ids as for
    /sessions/models."""
    try:
        wanted = live.session_ids(ids)
    except ValueError as error:
        return _LiveJSON({"error": str(error)}, status_code=400)
    response.headers["Cache-Control"] = "no-store"  # chat titles: not for the browser's disk cache
    return live_ui.titles(_home(), wanted)
# --- end p2-live-ui
# --- p2-memory-ui: the Memory view's answers to Holographic's open questions. Shapes: docs/dev/memory-ui.md.
memory_answers = importlib.import_module(_pkg.__name__ + ".memory_answers")


@router.post("/memory/end")
def memory_end(body: dict = Body(...)):
    """A fact no longer holds: Holographic ends it. It leaves recall; its history stays."""
    store, fact = body.get("store"), body.get("id")
    if not isinstance(store, str) or not _number(fact):
        raise HTTPException(status_code=400, detail="store must be a store's name and id a number")
    home = _home()
    result = _memory_call(lambda: memory_answers.end(home, board.config(home), store, fact))
    board.forget(("status", str(home)))  # one current fact fewer
    return result


@router.post("/memory/merge")
def memory_merge(body: dict = Body(...)):
    """Holographic asked whether two facts say the same, and the person said yes: the copy becomes part of the kept."""
    import re
    store, question, keep, copy = (body.get(k) for k in ("store", "question", "keep", "copy"))
    if (not isinstance(store, str) or not isinstance(question, str) or not re.fullmatch(r"D-\d{1,9}", question)
            or not _number(keep) or not _number(copy) or keep == copy):
        raise HTTPException(status_code=400, detail="store must be a store's name, question a merge question such as "
                                                    "D-1, and keep and copy the numbers of two facts")
    home = _home()
    result = _memory_call(lambda: memory_answers.merge(home, board.config(home), store, question, keep, copy))
    board.forget(("status", str(home)))  # one fact fewer
    return result


@router.get("/memory/merges")
def memory_merges(response: Response, store: str = Query("", max_length=500)):
    """The copies Holographic merged into its facts, for the graph's merged lines. From the cached export."""
    response.headers["Cache-Control"] = "no-store"  # personal data: not for the browser's disk cache
    home = _home()
    return _memory_call(lambda: memory_answers.merges(home, board.config(home), store))
# --- end p2-memory-ui
# --- p2-onboarding
# The Setup view's checklist and the welcome dialog's answer, per profile (docs/dev/onboarding.md).
from fastapi.responses import JSONResponse  # noqa: E402

onboarding = importlib.import_module(_pkg.__name__ + ".onboarding")


def _onb_error(message: str, status_code: int) -> JSONResponse:
    return JSONResponse({"error": message, "detail": message}, status_code=status_code)


@router.get("/onboarding")
def get_onboarding():
    """The welcome's answer and the step marks: {"state": "new" | "seen" | "skipped" | "done", "marks", "updated"}."""
    return onboarding.load(_home())


@router.put("/onboarding")
def put_onboarding(body: Any = Body(None)):
    """{"state": ...}, {"marks": {step: "skipped" | "done" | null}} or both; answers with the saved whole."""
    try:
        return onboarding.save(_home(), body)
    except onboarding.BadChange as error:
        return _onb_error(str(error), 400)
    except OSError as error:
        return _onb_error(f"Polytropos could not save the setup state: {type(error).__name__}", 500)


@router.get("/onboarding/checklist")
def get_onboarding_checklist():
    """Every step's live state, from /status and the parts list, with the saved answer and marks."""
    home = _home()
    try:
        current = status()
    except Exception:  # the steps that need the status say they could not check it
        current = {}
    return onboarding.checklist(home, current)
# --- end p2-onboarding
# --- p2-rtk-graphify: the rtk and graphify panels and the savings card. Thin routes over rtk_panel and graphify_panel;
# docs/dev/rtk-graphify.md is the contract. Errors are {"error": ...}; the actions are in actions_rtk_graphify.py.
import re as _rg_re  # noqa: E402

rg_rtk = importlib.import_module(_pkg.__name__ + ".rtk_panel")
rg_graphify = importlib.import_module(_pkg.__name__ + ".graphify_panel")


def _rg_error(message: str, status: int) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _rg_days(days: str) -> int | None:
    return int(days) if days.isascii() and days.isdigit() and 1 <= int(days) <= 400 else None  # int() refuses "²"


@router.get("/rtk")
def rg_rtk_panel(days: str = "30"):
    """rtk's numbers for the last `days` UTC days and in all, their scope, whether it still rewrites, its settings."""
    if _rg_days(days) is None:
        return _rg_error("days must be a whole number from 1 to 400", 422)
    try:
        return rg_rtk.panel(_home(), int(days))
    except Exception as error:  # never a traceback in the browser
        return _rg_error(f"Polytropos could not read rtk's numbers: {type(error).__name__}", 500)


@router.get("/rtk/projects")
def rg_rtk_projects(days: str = "30"):
    """What rtk saved per folder that Hermes knows, in the last `days` UTC days."""
    if _rg_days(days) is None:
        return _rg_error("days must be a whole number from 1 to 400", 422)
    try:
        return rg_rtk.projects(_home(), int(days))
    except Exception as error:
        return _rg_error(f"Polytropos could not read rtk's numbers: {type(error).__name__}", 500)


@router.get("/graphify")
def rg_graphify_panel():
    """graphify and each project Hermes knows, with its graph or without one yet."""
    try:
        return rg_graphify.panel(_home())
    except Exception as error:
        return _rg_error(f"Polytropos could not read the graphs: {type(error).__name__}", 500)


def _rg_project(project: str):
    """The folder of a project id, or the error to answer: 422 for an id that is not one, 404 for one Hermes does not
    know. Any other query parameter, such as the build time the view adds, is left alone."""
    if not _rg_re.fullmatch(r"[0-9a-f]{12}", project):
        return None, _rg_error("project must be a project id from GET /graphify", 422)
    root = rg_graphify.find(_home(), project)
    if root is None:
        return None, _rg_error("That is not a project Hermes knows in this profile", 404)
    return root, None


# 409, not 404: the graph or report can come later, and the view asks again for a 409 but never for a 404
_RG_NO_GRAPH = "This project has no graph that Polytropos can read: build it first, or it is over 64 MB"


@router.get("/graphify/graph")
def rg_graphify_graph(project: str = ""):
    """A project's graph for the dashboard, its best connected nodes first."""
    try:
        root, error = _rg_project(project)
        if error:
            return error
        data = rg_graphify.graph(root)
    except Exception as error:
        return _rg_error(f"Polytropos could not read the graph: {type(error).__name__}", 500)
    if data is None:
        return _rg_error(_RG_NO_GRAPH, 409)
    return dict(data, id=project, name=root.name)


@router.get("/graphify/report")
def rg_graphify_report(project: str = ""):
    """graphify's GRAPH_REPORT.md of a project as plain text in sections."""
    try:
        root, error = _rg_project(project)
        if error:
            return error
        data = rg_graphify.report(root)
    except Exception as error:
        return _rg_error(f"Polytropos could not read the report: {type(error).__name__}", 500)
    if data is None:
        return _rg_error("This project has no graph report yet: graphify writes one with each build", 409)
    return dict(data, id=project, name=root.name)


@router.get("/graphify/explain")
def rg_graphify_explain(project: str = "", node: str = ""):
    """What one node of a project's graph is and what it connects to, as graphify explain tells it."""
    if not 0 < len(node) <= 512 or any(ord(c) < 32 for c in node):
        return _rg_error("node must be the id of a node of the graph, from GET /graphify/graph", 422)
    try:
        root, error = _rg_project(project)
        if error:
            return error
        data = rg_graphify.explain(root, node)
    except Exception as error:
        return _rg_error(f"Polytropos could not read the graph: {type(error).__name__}", 500)
    if data is None:
        return _rg_error(_RG_NO_GRAPH, 409)
    if not data["found"]:
        return _rg_error("That node is not in this project's graph: it changed since. Close the graph and open it again",
                         404)
    return dict(data, project=project)
# --- end p2-rtk-graphify
# --- p2-achievements
# Badges, levels and unlocks from the tally, the traces and rtk's ledger (docs/dev/achievements.md).
achievements = importlib.import_module(_pkg.__name__ + ".achievements")


@router.get("/achievements")
def achievements_view():
    """This profile's badges, level and unlocks. Asking counts what is new and keeps the unlocks it finds, with their
    time; `news` are the unlocks no page or Desktop has shown yet."""
    home = _home()
    return board.cached(("achievements", str(home)), lambda: achievements.view(home), ttl=20.0)


@router.post("/achievements/seen")
def achievements_seen(body: dict = Body(...)):
    """The unlocks up to {"n"} were shown: they are no news any more, in the dashboard or the Desktop."""
    n = body.get("n")
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise HTTPException(status_code=400, detail='Send {"n": <the number of the newest unlock shown>}.')
    home = _home()
    try:
        seen = achievements.mark_seen(home, n)
    except achievements.Busy:
        raise HTTPException(status_code=409, detail="The achievements are being counted; try again.") from None
    except OSError as error:
        raise HTTPException(status_code=500,
                            detail=f"achievements.json could not be written ({type(error).__name__})") from None
    board.forget(("achievements", str(home)))
    return {"seen": seen}
# --- end p2-achievements
# --- p2-polymetis-ui: the Polymetis view (docs/dev/polymetis-ui.md). Polymetis's own code decides, imported from the
# profile's plugin folder. Its files hold names, scores and hashes; still personal, so never in the browser's cache.
import re as _pm_re  # noqa: E402

polymetis_panel = importlib.import_module(_pkg.__name__ + ".polymetis_panel")
_PM_CHOICES = {"level": ("none", "lean", "full", "undecided"), "tip": ("sent", "not_sent", "none"),
               "loaded": ("yes", "no"), "arm": ("normal", "ablation", "none")}


def _pm(response: Response, call):
    """A Polymetis answer, never cached, with its errors as a sentence to show: never a traceback, never a value."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return call()
    except polymetis_panel.Unavailable as error:
        raise HTTPException(status_code=409, detail=str(error))
    except OSError as error:  # a file another process holds, on Windows
        raise HTTPException(status_code=409, detail=f"Polymetis's files could not be read ({type(error).__name__}). "
                                                    "Try again in a moment.")
    except Exception as error:  # Polymetis's own code
        raise HTTPException(status_code=500, detail=f"Polymetis's code failed ({type(error).__name__}). Run hermes "
                                                    "polytropos doctor.")


@router.get("/polymetis/state")
def polymetis_state(response: Response):
    return _pm(response, lambda: polymetis_panel.state(_home()))


@router.get("/polymetis/decisions")
def polymetis_decisions(response: Response, days: int = Query(7, ge=1, le=90), skip: int = Query(0, ge=0, le=10**6),
                        limit: int = Query(50, ge=1, le=200), platform: str = Query("", max_length=80),
                        level: str = Query(""), tip: str = Query(""), loaded: str = Query(""),
                        outcome: str = Query("", max_length=40), arm: str = Query(""),
                        skill: str = Query("", max_length=80)):
    filters = {"level": level, "tip": tip, "loaded": loaded, "arm": arm}
    for key, value in filters.items():
        if value and value not in _PM_CHOICES[key]:
            raise HTTPException(status_code=400, detail=f"{key} must be one of {', '.join(_PM_CHOICES[key])}")
    for key, value in (("platform", platform), ("skill", skill)):
        if value and not polymetis_panel.NAME.fullmatch(value):
            raise HTTPException(status_code=400, detail=f"{key} must be a {key}'s name")
    if outcome and not _pm_re.fullmatch(r"[a-z_]{1,40}", outcome):
        raise HTTPException(status_code=400, detail="outcome must be an outcome's name, such as completed or failed")
    filters.update(platform=platform, outcome=outcome, skill=skill)
    return _pm(response, lambda: polymetis_panel.decisions(_home(), filters, days=days, skip=skip, limit=limit))


@router.get("/polymetis/report")
def polymetis_report(response: Response, days: int = Query(30, ge=1, le=90)):
    return _pm(response, lambda: polymetis_panel.report(_home(), days))


@router.get("/polymetis/skills")
def polymetis_skills(response: Response, days: int = Query(30, ge=1, le=90)):
    return _pm(response, lambda: polymetis_panel.skills_table(_home(), days))


@router.get("/polymetis/files")
def polymetis_files(response: Response):
    return _pm(response, lambda: polymetis_panel.files(_home()))


@router.post("/polymetis/explain")
def polymetis_explain(response: Response, body: Any = Body(default=None)):
    """[95] Rank a typed message as Polymetis would. The message stays in this process: it is not logged, stored or
    sent anywhere, and no error repeats it."""
    if not isinstance(body, dict) or set(body) - {"message", "platform", "min_score", "max_tips"}:
        raise HTTPException(status_code=400, detail="Send message, and optionally platform, min_score and max_tips")
    message, platform = body.get("message"), body.get("platform") or ""
    if not isinstance(message, str) or not message.strip() or len(message) > polymetis_panel.MESSAGE_MAX:
        raise HTTPException(status_code=400, detail="message must be text of 1 to 4,000 characters")
    if not isinstance(platform, str) or (platform and not polymetis_panel.NAME.fullmatch(platform)):
        raise HTTPException(status_code=400, detail="platform must be a platform's name")
    overrides = {}
    for key, low, high, kinds in (("min_score", 0, 1000, (int, float)), ("max_tips", 0, 5, (int,))):
        value = body.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, kinds) or not low <= value <= high:
            raise HTTPException(status_code=400, detail=f"{key} must be a number from {low} to {high}")
        overrides[key] = value
    return _pm(response, lambda: polymetis_panel.explain(_home(), message, platform.lower(), overrides))
# --- end p2-polymetis-ui
# --- p2-desktop: what the Hermes Desktop half asks beyond the routes above (docs/dev/desktop.md)
dk = importlib.import_module(_pkg.__name__ + ".desktop_view")


@router.get("/desktop/models")
def desktop_models():
    """Where each of the router's models runs, for the marks in the Desktop's model menu."""
    return {"provider": "polytropos-router", "marks": dk.model_marks(board.router_config(_home()))}


@router.get("/desktop/sessions")
def desktop_sessions(ids: str = Query("", max_length=13_000)):
    """/sessions/models for the Desktop's chat list, each chat with the sessions its compactions continued it in."""
    try:
        wanted = live.session_ids(ids)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    home = _home()
    chains = dk.lineages(home / "state.db", wanted)
    every = list(dict.fromkeys(i for root in wanted for i in chains[root]))
    found = live.session_models(board.traces(str(home)), every, board.router_config(home))["sessions"]
    return {"sessions": dk.merge_sessions(found, chains, wanted)}


@router.get("/desktop/glance")
def desktop_glance():
    """Today's counts and the lowest free quota pools, for the Desktop's status bar; the pools also go to the TUI
    widget's file. At most once a minute is enough: the tally and the quota are cached."""
    home = _home()
    try:
        pools = dk.lowest_pools(freellmapi_quota())
    except Exception as error:  # FreeLLMAPI's check failed: the glance says so, the counts still come
        pools = dk.lowest_pools({"available": False, "reason": f"FreeLLMAPI could not be asked: {type(error).__name__}"})
    dk.save_glance(str(home), pools)
    try:
        today = tally.tally(str(home), 1).get("totals")
    except Exception:  # an unreadable tally: unknown, not zero
        today = None
    return {"today": today, "pools": pools}


@router.get("/desktop/dashboard")
def desktop_dashboard():
    """Where `hermes dashboard` runs for this Hermes, for the Desktop's Open in dashboard; {"url": null} when none runs.
    The Desktop's own backend (the gateway, or `hermes serve`) has no web UI."""
    try:  # Hermes's spawn ledger names each running dashboard with its real port
        from hermes_cli.process_identity import ledger_entries
        from hermes_constants import hermes_home_key
        return {"url": dk.dashboard_url(ledger_entries(), hermes_home_key(_home()))}
    except Exception:  # an older Hermes or an unreadable ledger: the Desktop shows the command instead
        return {"url": None}
# --- end p2-desktop
# --- p2-ponytail: the Ponytail view and the Desktop band. Thin routes over ponytail_board, ponytail_card and
# ponytail_debt (docs/dev/ponytail.md); the level switch is the action ponytail.set_level, ponytail_local a router
# setting (PUT /settings/router). Errors are {"detail": "..."}, never a traceback.
import re as _pt_re  # noqa: E402

pt_board = importlib.import_module(_pkg.__name__ + ".ponytail_board")
pt_card = importlib.import_module(_pkg.__name__ + ".ponytail_card")
pt_debt = importlib.import_module(_pkg.__name__ + ".ponytail_debt")
_PT_SESSION = _pt_re.compile(r"[A-Za-z0-9_.:-]{1,128}")


def _pt(what: str, make):
    try:
        return make()
    except HTTPException:
        raise
    except Exception as error:  # one broken source must not show a traceback
        raise HTTPException(status_code=500, detail=f"{what} could not be read ({type(error).__name__})") from None


@router.get("/ponytail/board")
def pt_board_view(response: Response, days: int = Query(30)):
    if days not in pt_board.PERIODS:
        raise HTTPException(status_code=400, detail="days must be 7, 30, 90 or 365")
    response.headers["Cache-Control"] = "no-store"  # chat titles: not for the browser's disk cache
    _pkg._stub_router()  # a router installed after the dashboard started
    home = _home()
    return _pt("The session store", lambda: board.cached(("ponytail-board", str(home), days),
                                                         lambda: pt_board.view(home, days), ttl=180.0))


@router.get("/ponytail/card")
def pt_card_view():
    _pkg._stub_router()
    home = _home()

    def make():  # the install, the level and the router's setting are cheap, and a change must show at once
        # polled every 30 s: a TTL at the interval would miss about every other poll
        out = dict(board.cached(("ponytail-card", str(home)), lambda: pt_card.card(home, _hermes_version()), ttl=90.0))
        return {**out, "install": pt_card.install(home), "level": pt_card.level(home), "local": pt_card.local(home)}
    return _pt("ponytail's state", make)


@router.get("/ponytail/projects")
def pt_projects(response: Response, fresh: bool = Query(False)):
    response.headers["Cache-Control"] = "no-store"
    home = _home()
    if fresh:
        pt_debt.forget(home)
    return _pt("The projects", lambda: pt_debt.view(home))


@router.put("/ponytail/marker")
def pt_marker(body: Any = Body(default=None)):
    if not isinstance(body, dict) or set(body) != {"marker"}:
        raise HTTPException(status_code=400, detail='The body must be {"marker": "<word>"} or {"marker": null}')
    try:
        return pt_debt.set_marker(_home(), body["marker"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except OSError as error:
        raise HTTPException(status_code=500, detail=f"The marker could not be saved ({type(error).__name__})")


@router.get("/ponytail/band")
def pt_band(response: Response, session: str = Query("", max_length=128)):
    if session and not _PT_SESSION.fullmatch(session):
        raise HTTPException(status_code=400, detail="session must be a session id")
    response.headers["Cache-Control"] = "no-store"
    home = _home()  # default: the level of a chat that has no marker yet
    return _pt("The session store", lambda: {**pt_board.band(home, session), "default": pt_card.level(home)["mode"]})
# --- end p2-ponytail
