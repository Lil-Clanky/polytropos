"""Ponytail's rules stay out of requests to local models (``ponytail_local: strip``).

Ponytail adds its rules to the user message through Hermes's ``pre_llm_call`` hook: a ``PONYTAIL MODE ACTIVE`` line
with the mode's level, a blank line, and its SKILL.md for that mode, which ends with the mode's row of the levels
table, or a short fallback text when SKILL.md is missing; ``PONYTAIL MODE OFF`` once the mode is off. Hermes sends the
message again with every later request. Ponytail's own benchmark on a small local model (llama3.2) found no stable gain
from the rules, only their tokens."""

import re

_MARK = "PONYTAIL MODE "
BLOCK = re.compile(
    r"(?:\n\n)?(?:PONYTAIL MODE ACTIVE — level: (lite|full|ultra)\n\n"
    r"(?:# Ponytail\n[\s\S]*?^\| \*\*\1\*\* \|[^\n]*\|[ \t]*$\n?"  # SKILL.md, up to the mode's row of the levels table
    r"|You are a lazy senior developer\.[\s\S]*?anything asked for\.)"  # the fallback without SKILL.md
    r"|PONYTAIL MODE OFF$)", re.M)


def strip(kwargs: dict) -> dict:
    """``kwargs`` with ponytail's rules out of its user messages, or ``kwargs`` itself when none holds them. Only new
    dicts and lists: the messages Hermes keeps stay as they are."""
    messages = kwargs.get("messages")
    if not isinstance(messages, list):
        return kwargs
    out = [_message(m) for m in messages]
    if all(a is b for a, b in zip(out, messages)):
        return kwargs
    return {**kwargs, "messages": out}


def _message(message):
    if not (isinstance(message, dict) and message.get("role") == "user"):
        return message
    content = message.get("content")
    if isinstance(content, str):
        text = _cut(content)
        return message if text is content or not text.strip() else {**message, "content": text}
    if not isinstance(content, list):
        return message
    parts = []
    for part in content:  # Hermes puts hook text in a text part of its own when the message has images
        text = _cut(part["text"]) if isinstance(part, dict) and isinstance(part.get("text"), str) else None
        if text is None or text is part["text"]:
            parts.append(part)
        elif text.strip():
            parts.append({**part, "text": text})
    changed = len(parts) != len(content) or any(a is not b for a, b in zip(parts, content))
    return {**message, "content": parts} if changed and parts else message  # a message must not go out empty


def _cut(text: str) -> str:
    """``text`` without ponytail's blocks; ``text`` itself when it holds none."""
    if _MARK not in text:  # the common case, and cheap: most messages never hold the mark
        return text
    out = BLOCK.sub("", text)
    return text if out == text else out.lstrip("\n")
