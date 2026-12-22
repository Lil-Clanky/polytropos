"""The README and the reference against the code they describe: views, slots, Overview cards, environment variables,
the files in plugin-data, the outside hosts and programs, and the tab's actions that write outside Polytropos's folders.
Each test reads names from the code, so a new view, slot, file or action that the docs leave out fails here."""

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from polytropos import (achievements, actions, cli, desktop_view, graphify_panel, localmodels, onboarding,
                        ponytail_debt, ponytail_ledger, rtk_panel)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "plugins" / "polytropos" / "dashboard" / "src"
README = (ROOT / "README.md").read_text(encoding="utf-8")
REFERENCE = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """The text under a Markdown heading, up to the next heading of the same or a higher level."""
    level = heading.split(" ")[0]
    start = text.index(heading + "\n")
    end = re.search(rf"^#{{1,{len(level)}}} ", text[start + len(heading):], re.M)
    return text[start:start + len(heading) + (end.start() if end else len(text))]


def _js() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(SRC.glob("*.js")))


def test_the_readme_names_every_view_of_the_tab():
    views = re.findall(r'POLY\.views\.push\(\{ id: "[^"]+", label: "([^"]+)"([^}]*)\}', _js())
    labels = [label for label, rest in views if "hidden: true" not in rest]
    assert "Token savers" in labels and "Polymetis" in labels
    assert [label for label in labels if f"**{label}" not in README] == []
    assert "- **Skills.**" not in README  # the view is called Polymetis


def test_the_reference_names_every_slot_of_the_manifest():
    slots = json.loads((SRC.parent / "manifest.json").read_text(encoding="utf-8"))["slots"]
    cards = _section(REFERENCE, "### Cards and theme")
    assert [s for s in slots if f"`{s}`" not in cards] == []


def test_the_dashboard_contract_gives_the_overview_cards_their_orders():
    orders = {int(n) for n in re.findall(r"POLY\.overviewCards\.push\(\{ id: \"[^\"]+\", order: (\d+)", _js())}
    contract = (ROOT / "docs" / "dev" / "dashboard.md").read_text(encoding="utf-8")
    line = re.search(r"Orders now: (.*)", contract)[1]
    assert {int(n) for n in re.findall(r"\b(\d+)\b", line)} == orders
    example = int(re.search(r'overviewCards\.push\(\{ id: "low-quota", order: (\d+)', contract)[1])
    assert example not in orders  # an example to copy must not collide with a real card


def test_the_reference_lists_the_environment_variables_polytropos_sets():
    table = _section(REFERENCE, "### Environment variables")
    names = [rtk_panel.LEDGER_KEY, graphify_panel.LOG_KEY, rtk_panel.TELEMETRY_OFF, cli.NO_KEY_VAR]
    names += re.findall(r'env\["(POLYTROPOS_[A-Z_]+)"\]', (ROOT / "plugins" / "polytropos" / "cli.py").read_text())
    assert "POLYTROPOS_RUNTIME_KEY" in names
    assert [n for n in names if f"`{n}`" not in table] == []


def test_the_reference_lists_the_files_polytropos_keeps_in_the_profile(tmp_path):
    table = _section(REFERENCE, "## Files and paths")
    files = [achievements.FILE, onboarding.FILE, ponytail_ledger.LEDGER, ponytail_debt.HISTORY, ponytail_debt.SETTINGS,
             rtk_panel.ledger_path(tmp_path).name, graphify_panel.log_path(tmp_path).name,
             desktop_view.widget_file(tmp_path).name, desktop_view.glance_file("p", tmp_path).parent.name + "/"]
    assert [f for f in files if f not in table] == []


def test_the_readme_names_every_outside_host_and_system_program():
    stays = _section(README, "## What stays on this machine")
    assert urlparse(localmodels.REGISTRY).hostname in stays
    runs = _section(README, "## What Polytropos runs and changes")
    sleep = (ROOT / "plugins" / "polytropos" / "sleepcheck.py").read_text(encoding="utf-8")
    programs = set(re.findall(r'_output\(ctx, \["(\w+)"', sleep)) | {"vm_stat"}
    assert {"powercfg", "systemctl", "gsettings", "busctl"} <= programs
    assert [p for p in sorted(programs) if f"`{p}`" not in runs] == []


def test_the_readme_names_the_tab_actions_that_write_outside_polytropos():
    runs = _section(README, "## What Polytropos runs and changes")
    ids = ["graphify.build", "graphify.hook.on", "graphify.hint.on", "graphify.log.on", "rtk.ledger.on",
           "rtk.repair", "ollama.start", "ollama.delete", "polymetis.clear_decisions"]
    assert [i for i in ids if actions.REGISTRY[i].label.split(" and ")[0] not in runs] == []


def test_the_docs_say_how_the_tab_restarts_the_gateway():
    assert "restartGateway" in _js()  # the tab restarts it through Hermes, after a question
    assert "never restarts the gateway" not in README
    assert "Polytropos prints the command and leaves the restart to you" not in REFERENCE
