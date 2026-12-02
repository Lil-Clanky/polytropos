import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for sub in ("shared", "plugins", "scripts", "tests"):
    sys.path.insert(0, str(ROOT / sub))

from fake_openai import FakeOpenAI  # noqa: E402
from sync_shared import sync  # noqa: E402


def pytest_sessionstart(session):
    sync(ROOT)


@pytest.fixture(autouse=True)
def _traces_in_tmp(tmp_path_factory, monkeypatch):
    """Router traces are on by default: no test writes them into your own state folder."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("state")))


@pytest.fixture(autouse=True)
def _tally_written_on_call(monkeypatch):
    """The router writes its daily tally from a thread seconds after a request. In tests tally.drain() writes it, so
    no write lands in a later test that patches os.replace."""
    from polytropos_router import tally
    monkeypatch.setattr(tally, "_wake", lambda: None)


@pytest.fixture
def fake_openai():
    with FakeOpenAI() as fake:
        yield fake


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Path.home() on Windows
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))  # Windows default of Hermes and Polytropos
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))  # ponytail, rtk and FreeLLMAPI configs on Windows
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / ".hermes"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".local" / "share"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / ".local" / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / ".cache"))
    monkeypatch.setattr("polytropos.cli._ollama_here", lambda: None)  # no test asks a real Ollama on 11434
    return tmp_path
