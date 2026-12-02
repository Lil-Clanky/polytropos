"""What the Hermes Desktop half asks beyond the dashboard's routes (docs/dev/desktop.md): where the router's models run,
the models of each chat across its compactions, and a glance at the lowest free quota pools, which it also leaves in a
file for the TUI widget [180]. Plain functions, so the tests need no Hermes."""

import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path

from ._shared import livefiles, paths

MAX_SEGMENTS = 50  # compactions followed per chat; a longer chain keeps its first 50 segments
GLANCE_KEEP = 3  # pools in the glance: the lowest ones

# The session a compaction continued a chat in, as Hermes v0.23.3 finds it (_CHAIN_STEP_SQL in
# persistence/sqlite/conversation/_store/compression.py): a child of the session, which ended by compression, that no
# marker makes a branch, a delegate or a reset, and that no tool runs; a malformed model_config counts as no marker.
_UNMARKED = "json_extract(CASE WHEN json_valid(model_config) THEN model_config ELSE '{}' END, '$.%s') IS NULL"
_CONTINUATION = ("SELECT id FROM sessions WHERE parent_session_id = ? AND "
                 + " AND ".join(_UNMARKED % m for m in ("_branched_from", "_delegate_from", "_reset_from"))
                 + " AND COALESCE(source, '') != 'tool' ORDER BY CASE WHEN end_reason = 'compression' THEN 0"
                 " WHEN ended_at IS NULL THEN 1 ELSE 2 END, started_at DESC, id DESC LIMIT 1")


def model_marks(cfg) -> dict:
    """{model: "local" | "cloud" | "mixed" | "none"} for each model the router offers Hermes: where its requests can
    run. ``auto`` can take every route, a route also its fallbacks (``simple`` continues with ``complex``)."""
    if cfg is None:
        return {}
    try:
        from polytropos_router.config import chain, models, on_machine, pinned
    except ImportError:  # no router in this profile
        return {}
    every = tuple(dict.fromkeys(s for slots in cfg.routes.values() for s in slots))
    marks = {}
    for name in models(cfg):
        slots = pinned(cfg, name) if name in ("local", "cloud") else every if name == "auto" else chain(cfg, name)
        kinds = {on_machine(cfg, s) for s in slots}
        marks[name] = "none" if not kinds else "mixed" if len(kinds) == 2 else "local" if True in kinds else "cloud"
    return marks


def lineages(db: Path, ids: list[str]) -> dict[str, list[str]]:
    """Each chat's session ids, oldest first, from Hermes's state.db: the id the Desktop shows, then the session each
    compaction continued it in, as Hermes's own session routes follow them. Read-only; a store that cannot be read
    leaves each id alone."""
    chains = {i: [i] for i in ids}
    if not db.is_file():
        return chains
    try:
        con = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=1.0)
    except sqlite3.Error:
        return chains
    try:
        for root in ids:
            chain, current = [root], root
            while len(chain) < MAX_SEGMENTS:
                row = con.execute("SELECT end_reason FROM sessions WHERE id = ?", (current,)).fetchone()
                if not row or row[0] != "compression":
                    break
                child = con.execute(_CONTINUATION, (current,)).fetchone()
                if not child or child[0] in chain:
                    break
                chain.append(current := child[0])
            chains[root] = chain
    except sqlite3.Error:  # a store this Hermes laid out otherwise, or locked: the plain ids still count
        pass
    finally:
        con.close()
    return chains


def merge_sessions(found: dict, chains: dict, wanted: list[str]) -> dict:
    """live.session_models' answer for every segment, summed per chat under the id the Desktop asked for."""
    out = {}
    for root in wanted:
        parts = [found[i] for i in chains.get(root, [root]) if i in found]
        if not parts:
            continue  # unknown: no answered request in the traces
        models = {}
        for part in parts:
            for m in part["models"]:
                models.setdefault(m["model"], {"model": m["model"], "local": m["local"], "requests": 0})[
                    "requests"] += m["requests"]
        rows = sorted(models.values(), key=lambda m: (-m["requests"], m["model"]))
        total = sum(m["requests"] for m in rows)
        out[root] = {"models": rows, "last": parts[-1]["last"], "segments": len(parts),
                     "local_share": round(sum(m["requests"] for m in rows if m["local"]) / total, 3)}
    return out


def lowest_pools(quota) -> dict:
    """The pools with the least left, from GET /freellmapi/quota's answer, as the Desktop and the TUI widget show them."""
    if not isinstance(quota, dict) or not quota.get("available"):
        reason = quota.get("reason") or quota.get("error") if isinstance(quota, dict) else None
        return {"available": False, "reason": reason if isinstance(reason, str) else "FreeLLMAPI could not be asked",
                "pools": [], "low": 0}
    known = [p for p in quota.get("pools") or [] if isinstance(p, dict) and isinstance(p.get("remaining_pct"), (int, float))]
    known.sort(key=lambda p: (p["remaining_pct"], str(p.get("name"))))
    keep = ("name", "platform", "pool", "metric", "remaining", "limit", "remaining_pct", "reset_at", "minutes_left",
            "low_balance", "runs_out_soon")
    return {"available": True, "pools": [{k: p.get(k) for k in keep} for p in known[:GLANCE_KEEP]],
            "low": sum(1 for p in known if p.get("low_balance") or p.get("runs_out_soon")), "checked": time.time()}


def glance_file(profile: str, state: Path | None = None) -> Path:
    """Where the TUI widget reads the lowest pools: one file per profile, named as the live turn files are."""
    return (state or paths.state_dir()) / "glance" / f"{livefiles.prefix(profile)}.json"


def save_glance(profile: str, pools: dict, state: Path | None = None) -> None:
    """Leave the lowest pools for the TUI widget, replaced whole. Names and numbers only: never a key."""
    if not pools.get("available"):
        return  # the last good glance stays, with its time
    path, tmp = glance_file(profile, state), None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".glance.")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"v": 1, "time": pools.get("checked") or time.time(), "pools": pools["pools"]}, handle)
        os.replace(tmp, path)
    except OSError:  # a read-only state folder: the widget says the pools are unknown
        if tmp:
            Path(tmp).unlink(missing_ok=True)


def widget_source() -> str:
    """The TUI widget that install copies into $HERMES_HOME/tui-widgets."""
    return (Path(__file__).resolve().parent / "tui" / "polytropos.mjs").read_text(encoding="utf-8")


def install_widget(state, profile: str, home: Path) -> str:
    """Write the TUI widget, recorded in the profile's file changes, so uninstall removes it [180]. A line to print."""
    from . import filechanges
    target = home / "tui-widgets" / "polytropos.mjs"
    source = widget_source()
    if filechanges.read(target) == source:
        return "The TUI widget is up to date. Open it in hermes with /polytropos-glance."
    filechanges.change(state, profile, target, source)
    return f"Installed the TUI widget in {target}. Open it in hermes with /polytropos-glance."
