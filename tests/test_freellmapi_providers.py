"""The vendored FreeLLMAPI provider list: how it is copied from FreeLLMAPI's sources, and Polytropos's corrections."""

import sys
from pathlib import Path

import pytest

from polytropos import freellmapi_providers as providers

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_updates as cu  # noqa: E402
import vendor_freellmapi as vendor  # noqa: E402

SHARED_TSX = """import { foo } from 'bar'
export const PLATFORMS: { value: Platform; label: string; url: string; keyless?: boolean; hidden?: boolean }[] = [
  { value: 'google', label: 'Google AI Studio', url: 'https://aistudio.google.com/apikey' },
  { value: 'kilo', label: 'Kilo Gateway (no key needed)', url: 'https://app.kilo.ai', keyless: true },
  { value: 'old', label: 'Tash\\'s old one', url: 'https://old.example', hidden: true },
]
export const OTHER = 1
"""
SEARCH_TS = """export const SEARCH_PROVIDERS = [
  { value: 'brave', label: 'Brave Search (free monthly credits)', url: 'https://brave.example/keys' },
]
"""


def fetch_from(files: dict[str, str]):
    def fetch(url: str) -> bytes:
        for path, text in files.items():
            if url == vendor.RAW.format(tag="v9.9.9", path=path):
                return text.encode()
        raise AssertionError(f"unexpected fetch: {url}")
    return fetch


def test_parse_reads_freellmapis_rows_and_stops_on_a_new_layout():
    assert vendor.parse(SHARED_TSX, "PLATFORMS") == [
        ("google", "Google AI Studio", "https://aistudio.google.com/apikey", False, False),
        ("kilo", "Kilo Gateway (no key needed)", "https://app.kilo.ai", True, False),
        ("old", "Tash's old one", "https://old.example", False, True)]
    changed = SHARED_TSX.replace("keyless: true }", "keyless: true, tier: 'free' }")
    with pytest.raises(ValueError, match="layout"):
        vendor.parse(changed, "PLATFORMS")  # a row it cannot read: stop rather than drop it


def test_vendor_rewrites_only_the_generated_block(tmp_path):
    module = tmp_path / "freellmapi_providers.py"
    module.write_text('"""doc"""\nKEEP = 1\n' + vendor.START + "\nold\n" + vendor.END + "\nNOT_FREE = {}\n")
    fetch = fetch_from({vendor.SOURCES["PLATFORMS"]: SHARED_TSX, vendor.SOURCES["SEARCH_PROVIDERS"]: SEARCH_TS})
    assert vendor.vendor("v9.9.9", fetch, module) is True
    text = module.read_text()
    assert text.startswith('"""doc"""\nKEEP = 1\n') and text.endswith(vendor.END + "\nNOT_FREE = {}\n")
    assert 'TAG = "v9.9.9"' in text and '("old", "Tash\'s old one", "https://old.example", False, True),' in text
    space = {}
    exec(compile(text, str(module), "exec"), space)
    assert space["SEARCH_PROVIDERS"] == (("brave", "Brave Search (free monthly credits)", "https://brave.example/keys",
                                          False, False),)
    assert vendor.vendor("v9.9.9", fetch, module) is False  # nothing new


def test_a_freellmapi_bump_vendors_the_list_of_the_new_release(tmp_path, monkeypatch):
    lock = tmp_path / "versions.lock"
    lock.write_text('[freellmapi]\ntag = "v0.16.36"\ncommit = "aaaa"\ncli_version = "0.8.2"\n')
    vendored = []
    monkeypatch.setattr(cu.vendor_freellmapi, "vendor", lambda tag, fetch: vendored.append(tag))
    fetch = lambda url: b'{"sha": "' + b"b" * 40 + b'"}'  # noqa: E731
    cu.apply_update(lock, tmp_path / "none.yaml", {"component": "freellmapi", "current": "v0.16.36",
                                                   "latest": "v0.16.57"}, fetch)
    assert vendored == ["v0.16.57"] and 'tag = "v0.16.57"' in lock.read_text()


def test_the_vendored_list_reads_and_the_corrections_apply():
    assert len(providers.PLATFORMS) > 50 and providers.TAG.startswith("v")
    groq = providers.info("groq")
    assert groq["name"] == "Groq" and groq["signup_url"] == "https://console.groq.com/keys" and groq["free"] is True
    kilo = providers.info("kilo")
    assert kilo["name"] == "Kilo Gateway" and kilo["free_tier"] == "no key needed" and kilo["keyless"] is True
    assert kilo["privacy"]["trains"] is True and kilo["off_by_default"] is True
    for platform in ("mistral", "cerebras", "huggingface", "ollama", "opencode", "reka", "sail"):
        assert providers.info(platform)["free"] is False, platform
    assert providers.info("sambanova")["retired"] is True and providers.info("github")["retired"] is True
    assert providers.info("brave")["search"] is True
    unknown = providers.info("brandnew", "Brand New")
    assert unknown == {**unknown, "name": "Brand New", "signup_url": None, "key_help": None, "free": True}
    assert providers.name("ovh") == "OVH AI Endpoints" and providers.name("brandnew") == "brandnew"
    assert set(providers.OFF_BY_DEFAULT) == {"kilo", "aihorde", "ovh"}
    texts = [p["key_help"] or "" for p in providers.all_providers()] + [p["note"] for p in providers.PRIVACY.values()]
    assert not [t for t in texts if "—" in t]  # no em dashes in the tab's text
    assert all(p["key_help"] for p in providers.all_providers())  # every listed provider says how to get a key


def test_the_module_carries_freellmapis_license():
    text = (ROOT / "plugins" / "polytropos" / "freellmapi_providers.py").read_text(encoding="utf-8")
    assert "MIT License" in text and "Copyright (c) 2026 Tashfeen Ahmed" in text
    assert "FreeLLMAPI" in (ROOT / "THIRD_PARTY_NOTICES").read_text(encoding="utf-8")
