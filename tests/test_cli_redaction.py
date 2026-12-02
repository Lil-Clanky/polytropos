"""[171] The key shapes Polytropos registers with Hermes's redaction: fake keys are found whole, ordinary text is not."""

import re

import polytropos
import pytest
from polytropos import redaction
from test_cli import FakeCtx, restore_hook_config  # noqa: F401 - a fixture

HEX, LOWER = "0123456789abcdef", "abcdefghijklmnopqrstuvwxyz0123456789"
ALNUM = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def filler(length, chars=ALNUM):
    """Low-entropy filler, as FreeLLMAPI's own tests build theirs, so no file here holds anything like a real key."""
    return "".join(chars[(i * 7 + 3) % len(chars)] for i in range(length))


FAKE = {  # lengths and characters as FreeLLMAPI's log-redaction test gives them for each vendor
    "unified": "freellmapi-" + filler(48, HEX),
    "Cerebras": "csk-" + filler(48, LOWER),
    "NVIDIA": "nvapi-" + filler(64),
    "Chutes": f"cpk_{filler(32, HEX)}.{filler(32, HEX)}.{filler(32)}",
    "Vercel": "vck_" + filler(56),
    "Cloudflare": "cfut_" + filler(44),
    "Aion": "alv2_" + filler(43),
}
ORDINARY = [
    "routed groq/llama-3.3-70b in 412ms (attempt 1, 250 tokens)",
    "npm install -g freellmapi-cli@0.4.2, then run freellmapi-cli setup-hermes",
    "the csk- prefix is Cerebras, nvapi-docs are NVIDIA's, and cfut_ marks Cloudflare",
    "ponytail is at 7801d061243d7b753bad0e0b3c057cd250b11755, session 20261202_101500_ab12",
    "freellmapi-" + filler(47, HEX),  # one digit short of a unified key
    "freellmapi-" + filler(48, HEX) + "0",  # one digit too many: a longer word, not this key
    "freellmapi-" + filler(48, HEX).upper(),  # the server writes its keys in lower case
]


def hermes(patterns):
    """Hermes's prefix matcher in short (agent/redact.py): a key touches no word character or - on either side."""
    return re.compile(r"(?<![A-Za-z0-9_-])(" + "|".join(f"(?:{p})(?![A-Za-z0-9])" for p in patterns) + ")")


def literal_prefix(pattern):
    """The leading literal characters, as Hermes counts them before it accepts a pattern."""
    return re.match(r"[^\[(\\.?*+|{^$]*", pattern).group(0)


def test_every_pattern_has_the_shape_hermes_accepts():
    for pattern in redaction.PATTERNS:
        re.compile(pattern)
        assert len(literal_prefix(pattern)) >= 2 and "|" not in pattern, pattern


@pytest.mark.parametrize("name", FAKE)
def test_a_fake_key_is_found_whole_in_a_sentence(name):
    key = FAKE[name]
    for text in (f"request failed with key {key} on attempt 2", f'{{"key": "{key}"}}', f"{key}."):
        assert [m.group(0) for m in hermes(redaction.PATTERNS).finditer(text)] == [key], (name, text)


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_text_stays(text):
    assert hermes(redaction.PATTERNS).search(text) is None


def test_the_plugin_registers_the_patterns_when_hermes_offers_it(tmp_home, restore_hook_config):
    class Ctx(FakeCtx):
        def register_redaction_patterns(self, patterns):
            self.patterns = patterns
            return len(patterns)
    ctx = Ctx()
    polytropos.register(ctx)
    assert ctx.patterns == list(redaction.PATTERNS)
    polytropos.register(FakeCtx())  # a Hermes without it: nothing to register, no error
