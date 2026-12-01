"""Stored memories stay on this machine: what Hermes recalls from a memory provider, what a provider adds before a
compression, and what memory and vault tools got and gave, stay out of requests to cloud models
(``memory_to_cloud: strip``). Hermes's built-in MEMORY.md and USER.md go along as before: the short profile that is
in every system prompt."""

import json
import re
from typing import Any, Callable

from .toolcheck import _get

# The block Hermes appends to user messages, and to the earlier ones it sends again (build_memory_context_block in
# agent/memory_context.py). Only a block that starts with Hermes's own note counts, so a tag that you type yourself
# stays; a block that a cut left without its end runs to the end of the text. Hermes takes `</memory-context>` out
# of recalled text, so the first one ends the block.
RECALL = re.compile(r"(?:\n\n)?<\s*memory-context\s*>\s*\[System note: The following is recalled memory context"
                    r"[\s\S]*?(?:</\s*memory-context\s*>|\Z)", re.IGNORECASE)
# What a memory provider adds to the summarizer's request before a compression (context_compressor.py)
PROVIDER = re.compile(r"(?:\n\n)?<\s*memory-provider-context\s*>[\s\S]*?(?:</\s*memory-provider-context\s*>|\Z)",
                      re.IGNORECASE)
# Holographic's tools, obsidian-rag's vault tools, and the notes tools of Polytropos's memory part
TOOLS = frozenset({"fact_store", "fact_feedback", "fact_experience", "vault_search", "vault_read", "vault_list",
                   "vault_write", "notes_search", "notes_read"})
# Hermes's tool search hides plugin tools behind this one (tools/tool_search.py): the model calls notes_search as
# tool_call {"calls": [{"name": "notes_search", "arguments": …}]}, or the older {"name": …, "arguments": …}
BRIDGE = "tool_call"
WITHHELD = "[Polytropos kept this result on this machine: stored memories do not go to cloud models.]"
WITHHELD_ARGS = '{"withheld": "kept on this machine"}'
EMPTY = "(recalled memory, kept on this machine)"  # a user message that held only recall must not go out empty
_CLOUD_TAG = re.compile(r"(?:^|[:-])cloud$")  # Ollama's cloud models, such as gpt-oss:120b-cloud, run elsewhere


def cloud_model(model: str) -> bool:
    return bool(_CLOUD_TAG.search(model))


def without_recall(text: str) -> str:
    return PROVIDER.sub("", RECALL.sub("", text))


def _content(content: Any) -> tuple[Any, bool]:
    """Content without recall blocks, and whether it changed. A text part that held only a block goes."""
    if isinstance(content, str):
        new = without_recall(content)
        return (new if new.strip() or not content.strip() else EMPTY), new != content
    if not isinstance(content, list):
        return content, False
    out, changed = [], False
    for part in content:
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
            text = without_recall(part["text"])
            if text != part["text"]:
                changed = True
                if not text.strip():
                    continue
                part = {**part, "text": text}
        out.append(part)
    if not changed:
        return content, False
    return (out or [{"type": "text", "text": EMPTY}]), True


def _json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def _memory_call(call: Any) -> bool:
    """A call of a memory or vault tool, directly or through Hermes's tool search."""
    fn = _get(call, "function")
    name, arguments = _get(fn, "name"), _get(fn, "arguments")
    if name in TOOLS or arguments == WITHHELD_ARGS:
        return True
    if name != BRIDGE or not isinstance(args := _json(arguments), dict):
        return False  # arguments that do not parse run nothing: Hermes answers with an error
    calls = args.get("calls")
    inner = args if calls is None else _json(calls)  # "calls": null is Hermes's older single shape too
    inner = [inner] if isinstance(inner, dict) else inner if isinstance(inner, list) else []
    return any(isinstance(entry, dict) and str(entry.get("name") or "").strip() in TOOLS for entry in inner)


def _blank(call: Any) -> Any:
    """A memory or vault tool call whose arguments, which hold the stored text, say that they stayed here."""
    fn = _get(call, "function")
    if _get(fn, "arguments") == WITHHELD_ARGS or not _memory_call(call):
        return call
    data = call if isinstance(call, dict) else getattr(call, "model_dump", lambda: None)()
    if not isinstance(data, dict):  # another kind of object: rebuild what an API needs from it
        data = {"id": _get(call, "id"), "type": _get(call, "type") or "function",
                "function": {"name": _get(fn, "name")}}
    return {**data, "function": {**(data.get("function") or {}), "arguments": WITHHELD_ARGS}}


def without_memory(messages: list) -> list:
    """``messages`` without recalled memory and without what memory and vault tools got and gave. A tool result
    counts by the call it answers in the assistant message before it. The same list when nothing changed; Hermes's own
    messages are never changed."""
    out, changed, calls = [], False, {}
    for message in messages:
        if isinstance(message, dict):
            role = message.get("role")
            if role == "user":
                content, hit = _content(message.get("content"))
                if hit:
                    message = {**message, "content": content}
                    changed = True
            elif role == "assistant" and message.get("tool_calls"):
                calls = {_get(c, "id"): _memory_call(c) for c in message["tool_calls"]}
                blanked = [_blank(call) for call in message["tool_calls"]]
                if any(new is not old for new, old in zip(blanked, message["tool_calls"])):
                    message = {**message, "tool_calls": blanked}
                    changed = True
            elif role == "tool" and calls.get(message.get("tool_call_id")):
                if message.get("content") != WITHHELD:
                    message = {**message, "content": WITHHELD}
                    changed = True
        out.append(message)
    return out if changed else messages


def drop_recall(kwargs: dict, fits: Callable[[dict], bool]) -> dict | None:
    """``kwargs`` with the fewest recall blocks left out, the oldest first, that ``fits`` takes; None when it does not
    fit even without any. Each try costs a measure of the whole request, so the count is found by halving."""
    messages = kwargs["messages"]
    holders = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "user"
               and _content(m.get("content"))[1]]

    def without(count: int) -> dict:
        trimmed = list(messages)
        for i in holders[:count]:
            trimmed[i] = {**messages[i], "content": _content(messages[i].get("content"))[0]}
        return {**kwargs, "messages": trimmed}

    if not holders or not fits(without(len(holders))):
        return None
    lo, hi = 1, len(holders)  # the smallest count that fits lies in [lo, hi]
    while lo < hi:
        mid = (lo + hi) // 2
        if fits(without(mid)):
            hi = mid
        else:
            lo = mid + 1
    return without(lo)
