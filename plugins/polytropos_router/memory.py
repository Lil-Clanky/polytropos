"""Stored memories stay on this machine: what Hermes recalls from a memory provider, and what memory and vault tools
got and gave, stay out of requests to cloud models (``memory_to_cloud: strip``). Hermes's built-in MEMORY.md and
USER.md go along as before: the short profile that is in every system prompt."""

import re
from typing import Any, Callable

from .toolcheck import _get

# Hermes fences recalled memory like this (agent/memory_context.py) and appends it to the user message, also to the
# earlier user messages it sends again. A block without its end tag runs to the end of the text.
RECALL = re.compile(r"(?:\n\n)?<\s*memory-context\s*>[\s\S]*?(?:<\s*/\s*memory-context\s*>|\Z)", re.IGNORECASE)
# Holographic's tools, and the vault tools of the general plugin
TOOLS = frozenset({"fact_store", "fact_feedback", "fact_experience", "vault_search", "vault_read"})
WITHHELD = "[Polytropos kept this result on this machine: stored memories do not go to cloud models.]"
_CLOUD_TAG = re.compile(r"(?:^|[:-])cloud$")  # Ollama's cloud models, such as gpt-oss:120b-cloud, run elsewhere


def cloud_model(model: str) -> bool:
    return bool(_CLOUD_TAG.search(model))


def without_recall(text: str) -> str:
    return RECALL.sub("", text)


def _content(content: Any) -> tuple[Any, bool]:
    """Content without recall blocks, and whether it changed. A text part that held only a block goes."""
    if isinstance(content, str):
        new = RECALL.sub("", content)
        return new, new != content
    if not isinstance(content, list):
        return content, False
    out, changed = [], False
    for part in content:
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
            text = RECALL.sub("", part["text"])
            if text != part["text"]:
                changed = True
                if not text.strip():
                    continue
                part = {**part, "text": text}
        out.append(part)
    return (out, True) if changed else (content, False)


def _blank(call: Any) -> Any:
    """A memory or vault tool call without its arguments, which hold the stored text."""
    fn = _get(call, "function")
    if _get(fn, "name") not in TOOLS or _get(fn, "arguments") == "{}":
        return call
    data = call if isinstance(call, dict) else getattr(call, "model_dump", lambda: None)()
    if not isinstance(data, dict):
        return call
    return {**data, "function": {**(data.get("function") or {}), "arguments": "{}"}}


def without_memory(messages: list) -> list:
    """``messages`` without recalled memory and without what memory and vault tools got and gave. The same list when
    nothing changed; Hermes's own messages are never changed."""
    names = {}
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                if call_id := _get(call, "id"):
                    names[call_id] = _get(_get(call, "function"), "name")
    out, changed = [], False
    for message in messages:
        if isinstance(message, dict):
            role = message.get("role")
            if role == "user":
                content, hit = _content(message.get("content"))
                if hit:
                    message = {**message, "content": content}
                    changed = True
            elif role == "tool" and names.get(message.get("tool_call_id")) in TOOLS:
                if message.get("content") != WITHHELD:
                    message = {**message, "content": WITHHELD}
                    changed = True
            elif role == "assistant" and message.get("tool_calls"):
                calls = [_blank(call) for call in message["tool_calls"]]
                if any(new is not old for new, old in zip(calls, message["tool_calls"])):
                    message = {**message, "tool_calls": calls}
                    changed = True
        out.append(message)
    return out if changed else messages


def drop_recall(kwargs: dict, fits: Callable[[dict], bool]) -> dict | None:
    """``kwargs`` with recall blocks left out, the oldest first, until ``fits`` takes it; None when no block is left to
    drop and it still does not fit."""
    messages = list(kwargs["messages"])
    for i, message in enumerate(messages):
        if isinstance(message, dict) and message.get("role") == "user":
            content, hit = _content(message.get("content"))
            if hit:
                messages[i] = {**message, "content": content}
                request = {**kwargs, "messages": list(messages)}
                if fits(request):
                    return request
    return None
