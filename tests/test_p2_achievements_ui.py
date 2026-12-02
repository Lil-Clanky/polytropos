"""P2-achievements, the pages: the answers of GET /achievements that the dashboard's smoke test renders
(tests/smoke/achievements.js) have the server's shape, the manifest offers the pre-main and overlay slots, and the
Desktop half says new unlocks once (tests/data/desktop/p2_achievements.mjs, with the stand-ins for React and the SDK).
The parts that need node skip without it."""

import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from polytropos import achievements as ach
from polytropos._shared import tallyfile

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD = ROOT / "plugins" / "polytropos" / "dashboard"
DESKTOP_PLUGIN = ROOT / "plugins" / "polytropos" / "desktop" / "plugin.js"
STAND_INS = Path(__file__).resolve().parent / "data" / "desktop"
SMOKE = Path(__file__).resolve().parent / "smoke" / "achievements.js"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not on PATH")


def _node(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([NODE, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=60)


def _paths(value, path: str = "") -> set[str]:
    """Every key of a JSON value as a path, lists as []: {"a": [{"b": 1}]} -> {"a", "a[].b"}."""
    if isinstance(value, dict):
        return set().union(set(), *({path + key} | _paths(item, path + key + ".") for key, item in value.items()))
    if isinstance(value, list):
        return set().union(set(), *(_paths(item, path[:-1] + "[].") for item in value))
    return set()


def _server_answer(tmp_path: Path) -> dict:
    """GET /achievements of a profile with two days of routing, a local chat in the log and rtk's ledger, after a look
    that took in the past, with every unlock still news."""
    home, state = tmp_path / "home", tmp_path / "state"
    (home / "plugins" / "polytropos-router").mkdir(parents=True)
    (home / "plugins" / "polytropos-router" / "plugin.yaml").write_text("name: polytropos-router\n")
    now = dt.datetime(2026, 12, 2, 18, 0).timestamp()
    days = {}
    for back, local in ((2, 3), (1, 120)):
        day = (dt.date(2026, 12, 2) - dt.timedelta(days=back)).isoformat()
        days[day] = {"requests": local + 1, "local": local, "cloud": 1,
                     "served_by": {"ollama/qwen3:8b": local, "groq/llama": 1},
                     "providers": {"ollama": local, "groq": 1}, "models": {"auto": local, "local": 1},
                     "memory": {"stripped": 1, "dropped": 0}, "local_streak": local, "first": f"{day}T09:00:00+00:00",
                     "last": f"{day}T17:00:00+00:00"}
    file = tallyfile.path(str(home), state)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"v": 1, "profile": str(home), "streak": 0, "days": days}))
    (state / "router-traces.jsonl").write_text(json.dumps(
        {"time": now - 3600, "profile": str(home), "session": "s1", "slot": "ollama/qwen3:8b", "local": True}) + "\n")
    rtk = lambda home: {"saved": 25_000, "scope": "machine", "problem": None}  # noqa: E731
    graphs = lambda home: {"fresh": ["0123456789ab"], "problem": None}  # noqa: E731
    ach.view(home, state=state, now=now, gain=rtk, graphs=graphs)
    record = json.loads(ach.path(home).read_text())
    record["seen"] = 0
    ach.path(home).write_text(json.dumps(record))
    return ach.view(home, state=state, now=now, gain=rtk, graphs=graphs)


@needs_node
def test_the_smoke_answers_have_the_servers_shape(tmp_path):
    server = _server_answer(tmp_path)
    assert server["news"] and any(u["kind"] == "level" for u in server["recent"])
    script = (f"const a = require({json.dumps(str(SMOKE))}).answer;"
              "console.log(JSON.stringify([a(1764694800, { fresh: 10 }),"
              " a(1764694800, { counts: {}, xp: 0, recording: false })]));")
    done = _node("-e", script)
    assert done.returncode == 0, done.stderr
    full, empty = json.loads(done.stdout)
    assert _paths(full) == _paths(server)
    assert set(empty) == set(server) and empty["news"] == [] and empty["recording"] is False


def test_the_manifest_offers_the_pre_main_and_overlay_slots():
    manifest = json.loads((DASHBOARD / "manifest.json").read_text(encoding="utf-8"))
    assert {"pre-main", "overlay"} <= set(manifest["slots"])
    bundle = (DASHBOARD / "dist" / "index.js").read_text(encoding="utf-8")
    assert ('POLY.slots.push({ slot: "pre-main", Component: AchPageSection }, '
            '{ slot: "overlay", Component: AchMoment });') in bundle
    assert 'POLY.views.push({ id: "achievements", label: "Achievements", order: 85, Component: AchView });' in bundle


def test_the_share_card_keeps_the_dialogs_inset():
    # Hermes's DialogContent has no padding of its own: without this the card image touches both edges
    css = (DASHBOARD / "dist" / "style.css").read_text(encoding="utf-8")
    assert ".poly-ach-share:not(.poly-ach-share-panel) > .poly-ach-share-body { padding: 8px 16px 0; }" in css


@needs_node
def test_the_desktop_says_new_unlocks_once(tmp_path):
    source = DESKTOP_PLUGIN.read_text(encoding="utf-8")
    for name, stand_in in (("react", "./react.mjs"), ("@hermes/plugin-sdk", "./sdk.mjs")):
        assert source.count(f'from "{name}"') == 1
        source = source.replace(f'from "{name}"', f'from "{stand_in}"')
    (tmp_path / "plugin.mjs").write_text(source, encoding="utf-8")
    for name in ("react.mjs", "sdk.mjs", "p2_achievements.mjs"):
        shutil.copyfile(STAND_INS / name, tmp_path / name)
    done = _node("p2_achievements.mjs", cwd=tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    assert "desktop achievements ok" in done.stdout
