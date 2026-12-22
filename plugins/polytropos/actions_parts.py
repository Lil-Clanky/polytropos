"""The Parts and Doctor views' actions (docs/dev/parts.md): switch a plugin of the pack on or off in this profile through
Hermes's own switch, check one part again in the doctor, and download stack-canary's newest verdicts [22] [34] [50]."""

import time
from dataclasses import asdict
from pathlib import Path

from . import actions, board, cli, doctor, jobs, parts, parts_details, programs
from ._shared import canary, paths
from .jobs import JobError

# --- switch a plugin on or off: Hermes's dashboard switch, run for the profile this request serves

# part -> the Hermes plugin that switches it on and off in this profile. Polytropos itself, its router, Holographic
# (Hermes's memory provider setting) and context7 (an MCP server) are switched where Hermes manages them.
TOGGLES = {"polymetis": "polymetis", "ponytail": "ponytail", "superpowers": "superpowers",
           "whatsapp-human-pace": "whatsapp-human-pace", "rtk": "rtk-rewrite"}


def present(home: Path, name: str) -> bool:
    """Whether this profile has the plugin, so Hermes's switch can find it."""
    return (home / "plugins" / name).is_dir() or board._plugin_folder(home, name) is not None


def _hermes_switch():
    from hermes_cli.plugins_cmd import dashboard_set_agent_plugin_enabled  # Hermes 0.23.2 and later
    return dashboard_set_agent_plugin_enabled


def _switch_here(home: Path) -> str | None:
    try:
        _hermes_switch()
    except Exception:  # an older Hermes, or none: the command still works in a terminal
        return "This Hermes cannot switch plugins from here. Use hermes plugins enable or hermes plugins disable"
    return None


def _forget_hermes_cache() -> None:
    """Hermes's Plugins page keeps its list a while; its own switch drops it, so this one does too."""
    try:
        from hermes_cli.web_routers.dashboard_ui import _invalidate_plugins_hub_cache
        _invalidate_plugins_hub_cache()
    except Exception:  # another Hermes: its page catches up on its own
        pass


def _switch(on: bool):
    def run(args: dict, job: jobs.Job) -> dict:
        part = args.get("part")
        if part not in TOGGLES:
            raise JobError("Name the part to switch: " + ", ".join(TOGGLES))
        name = TOGGLES[part]
        if not present(job.home, name):
            raise JobError(f"{name} is not installed in this profile")
        job.say(f"Switching {name} {'on' if on else 'off'} in this profile")
        result = _hermes_switch()(name, enabled=on)
        if not isinstance(result, dict) or not result.get("ok"):
            raise JobError(str((result or {}).get("error") or f"Hermes did not switch {name}"))
        _forget_hermes_cache()
        restart = bool(result.get("restart_required"))
        if result.get("unchanged"):
            message = f"{name} was {'on' if on else 'off'} already."
        elif on:
            message = f"{name} is on. " + (f"Restart the gateway to load it in the chats: {parts_details.GATEWAY_RESTART}"
                                           if restart else "The running gateway loaded it.")
        else:
            message = (f"{name} is off in this profile. A running gateway keeps it until it restarts: "
                       f"{parts_details.GATEWAY_RESTART}")
        job.say(message)
        return {"part": part, "plugin": name, "on": on, "unchanged": bool(result.get("unchanged")),
                "restart_required": restart, "gateway_reloaded": bool(result.get("gateway_reloaded")),
                "message": message}
    return run


_PARTS = {"part": tuple(TOGGLES)}
actions.action("parts.enable", "Turn on", "polytropos", args=_PARTS, available=_switch_here)(_switch(True))
actions.action("parts.disable", "Turn off", "polytropos",
               "This turns the plugin off in this profile. A running gateway keeps using it until it restarts.",
               args=_PARTS, available=_switch_here)(_switch(False))


# --- check one part again: its checks in this process, merged into the last full run


def _rerun_why(home: Path) -> str | None:
    job = jobs.latest(home, "doctor.run")
    if job is not None and job.state == "running":
        return "The doctor is running for this profile. Check a part again when it ends"
    if board.last_doctor(home) is None:
        return "Run the whole doctor first, so there is a run to add to"
    return None


class _PartIds:
    """parts.PARTS's ids, read when an argument is checked: a process that imports parts.py first loads this module
    while parts.py is still loading (parts imports actions, which imports this)."""

    def __contains__(self, value) -> bool:
        return value in parts.PARTS

    def __iter__(self):
        return iter(parts.PARTS)


@actions.action("doctor.part", "Check again", "polytropos", args={"part": _PartIds()}, available=_rerun_why)
def _rerun(args: dict, job: jobs.Job) -> dict:
    """[50] Run the checks that report on one part, and put their results in place of theirs in the last run. Its
    time stays the full run's; "rechecked" says when each part ran again. The checks run in the dashboard's process;
    ponytail's PONYTAIL_DEFAULT_MODE from that process's environment counts only for the profile it started in, as in
    the full run, which reads the served profile's environment."""
    part, home = args.get("part"), job.home
    last = board.last_doctor(home)
    if part is None:
        raise JobError("Name the part to check again")
    if last is None:
        raise JobError("Run the whole doctor first, so there is a run to add to")
    checks = parts_details.checks_for(part, last["results"])
    if not checks:
        raise JobError(f"The doctor has no checks for {part}")
    names = {doctor.check_name(c) for c in checks}
    job.say("Checking again: " + ", ".join(sorted(names)))
    path = cli._repo_file("versions.lock")
    lock = programs.load_lock(path) if path else {}
    ctx = cli.doctor_context(home, lock, cli.Effects(yes=True), parts_details.hermes_version())
    fresh = [asdict(r) for r in doctor.run_checks(ctx, checks)]
    for r in fresh:
        job.say(f"{r['status']:<5} {r['label']}" + (f": {r['detail']}" if r["detail"] else ""))
    # Read again just before the write: a full run that ended meanwhile is the one to add to. One check of a part
    # runs at a time per profile (jobs.Busy), it does not start while doctor.run runs (_rerun_why), and doctor.run
    # does not start while it runs (actions.py, the p2-parts block).
    # shortcut: a run from a terminal that saves between this read and the write is lost, a window of milliseconds;
    # a lock around board.save_doctor would close it.
    current = board.last_doctor(home) or last
    order = {doctor.check_name(c): i for i, c in enumerate(doctor.CHECKS)}
    kept = [r for r in current["results"] if isinstance(r, dict) and str(r.get("id") or "").split(".")[0] not in names]
    results = sorted(kept + fresh, key=lambda r: order.get(str(r.get("id") or "").split(".")[0], len(order)))
    again = current.get("rechecked") if isinstance(current.get("rechecked"), dict) else {}
    parts_details._write_json(board.doctor_file(home), {"time": current["time"], "results": results,
                                                        "rechecked": {**again, part: time.time()}})
    return actions.report(home, fresh)


# --- stack-canary's published verdicts [34]


@actions.action("canary.refresh", "Download the newest verdicts", "stack-canary")
def _refresh_matrix(args: dict, job: jobs.Job, fetch=None) -> dict:
    """Download the published matrix now, whatever its age, also within the hour that a failed download waits."""
    path = paths.cache_dir() / "canary-matrix.json"
    stamp = path.with_name(path.name + ".failed")
    stamp.unlink(missing_ok=True)
    job.say("Downloading the stack-canary matrix from GitHub")
    canary.load_matrix(cache_path=path, fetch=fetch, max_age_s=0)
    if stamp.exists():
        raise JobError("GitHub did not answer or sent no matrix, so the verdicts stay as they were")
    cells = len(parts_details._matrix_cells())
    job.say(f"The matrix holds {cells} verdicts")
    return {"cells": cells, "fetched": parts_details._mtime(path)}
