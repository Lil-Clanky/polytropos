"""Key shapes that Hermes's redaction does not know [171]: FreeLLMAPI's unified key and the keys of providers that
FreeLLMAPI pools, as FreeLLMAPI's own log redaction lists them (server/src/lib/log-redaction.ts). Hermes masks a bare
key of these shapes in its logs, session transcripts and tool output once a plugin registers them.

Hermes puts each pattern between its own boundary guards, so none matches inside a longer word, and refuses a pattern
that does not compile, starts with fewer than two literal characters, has a top-level | or nests unbounded repeats."""

PATTERNS = (
    r"freellmapi-[0-9a-f]{48}",  # FreeLLMAPI's unified key: 24 random bytes as hex, server/src/db/index.ts
    r"csk-[A-Za-z0-9]{32,}",  # Cerebras
    r"nvapi-[A-Za-z0-9_-]{32,}",  # NVIDIA
    r"cpk_[A-Za-z0-9]{16,}(?:\.[A-Za-z0-9]{16,}){0,2}",  # Chutes: id.id.secret
    r"vck_[A-Za-z0-9]{32,}",  # Vercel
    r"cfut_[A-Za-z0-9]{32,}",  # Cloudflare
    r"alv2_[A-Za-z0-9]{32,}",  # Aion Labs
)


def register(ctx) -> None:
    """Hermes v0.23.2 and later offer register_redaction_patterns; an older Hermes masks without them."""
    add = getattr(ctx, "register_redaction_patterns", None)
    if callable(add):
        add(list(PATTERNS))
