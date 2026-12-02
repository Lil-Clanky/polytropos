"""What needs the user's attention in a profile, for the dashboard to poll: the doctor's quick checks, run in this
process at most every 15 seconds, and the failures and warnings of the last full doctor run."""

import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from . import actions, board, cli, doctor, programs

TTL = 15.0
LEVELS = ("fail", "warn", "info")


def _here(home: Path) -> bool:
    """Whether the router reaches FreeLLMAPI on this machine."""
    try:
        return doctor.loopback(doctor.freellmapi_root(home))
    except Exception:  # an unreadable router config: the check itself says what is wrong
        return True


def quick_checks(home: Path, hermes_version: str | None) -> tuple:
    """The quick checks for this profile. Without a Hermes version there is nothing to compare, and a FreeLLMAPI on
    another machine is the full run's to check: its answer can take seconds."""
    here = _here(home)
    return tuple(c for c in doctor.QUICK if (hermes_version or c is not doctor.check_hermes)
                 and (here or c is not doctor.check_freellmapi))


def quick(home: Path, hermes_version: str | None) -> list[dict]:
    """The quick checks' results."""
    path = cli._repo_file("versions.lock")
    lock = programs.load_lock(path) if path else {}
    ctx = cli.doctor_context(home, lock, cli.Effects(), hermes_version)
    return [asdict(r) for r in doctor.run_checks(ctx, quick_checks(home, hermes_version))]


def _item(result: dict, home: Path) -> dict:
    return {"id": result.get("id") or "", "part": result.get("part") or "polytropos", "level": result.get("status"),
            "title": result.get("label") or "", "detail": result.get("detail") or "",
            "fix": actions.fix_of(result.get("fix") or "", home)}


def view(home: Path, hermes_version: str | None = None, *, now: Callable[[], float] = time.monotonic) -> dict:
    """{"items": [...], "checked_at": when the quick checks ran, "doctor_at": when the last full run ran or null}."""
    fresh = board.cached(("attention", str(home)), lambda: {
        "results": quick(home, hermes_version), "checked_at": time.time(),
        "ran": {doctor.check_name(c) for c in quick_checks(home, hermes_version)}}, ttl=TTL, now=now)
    items = [_item(r, home) for r in fresh["results"] if r.get("status") in LEVELS]
    last, titles = board.last_doctor(home), {item["title"] for item in items}
    # What only the full run sees; the quick checks are newer. A run from before 0.4.0 has no ids, so nothing
    # tells which of its results the quick checks replaced: it shows on the Doctor card only.
    for r in (last or {}).get("results") or []:
        if isinstance(r, dict) and r.get("id") and r.get("status") in ("fail", "warn") \
                and r.get("label") not in titles and str(r["id"]).split(".")[0] not in fresh["ran"]:
            items.append(_item(r, home))
    items.sort(key=lambda item: LEVELS.index(item["level"]))
    return {"items": items, "checked_at": fresh["checked_at"], "doctor_at": last.get("time") if last else None}


def merge(data: dict, extra: list[dict], *, unhealthy: bool = False) -> dict:
    """/attention with FreeLLMAPI's own items added. While its health names a problem, the doctor's FreeLLMAPI items
    go, so one cause shows once; the doctor's stay when FreeLLMAPI's check gave nothing."""
    if not extra:
        return data
    items = [i for i in data["items"] if not (unhealthy and i.get("part") == "freellmapi")]
    known = {i["id"] for i in items}
    items += [i for i in extra if i["id"] not in known]
    items.sort(key=lambda i: LEVELS.index(i["level"]) if i["level"] in LEVELS else len(LEVELS))
    return {**data, "items": items}
