import threading
from typing import Any, Callable, Iterable

from .toolcheck import broken_tool_calls, _get


_PAYLOAD = ("content", "reasoning_content", "reasoning", "reasoning_details")


def _delta(chunk):
    choices = _get(chunk, "choices") or []
    return _get(choices[0], "delta") if choices else None


class GuardedStream:
    """Pass text through, hold tool calls until the end, and retry once when they are broken. ``lead`` gets the first
    chunk with text or tool calls, and whether reasoning went out before it, and returns chunks to send before that
    chunk: the router's steps, made once the model is known. A stream of reasoning alone gets none. ``on_usage`` gets
    the token counts of a chunk that carries them, the last one when the caller asked for ``include_usage``.
    ``on_phase`` gets "thinking" at the first reasoning chunk and "answering" at the first chunk with text or tool
    calls. When ``on_close`` runs, ``ended`` says how the stream ended: "done", "cut" (it broke off after something
    reached the caller, or ended without a finish reason), "failed" (it broke off before), or None when the caller
    closed it before its end; ``error`` holds what broke it, and ``retry_cause`` what made it retry."""

    def __init__(self, upstream: Iterable, *, tools: list[dict] | None,
                 retry: Callable[[], Iterable] | None, on_close: Callable[[], None] | None = None,
                 lead: Callable[[Any, bool], list] | None = None, on_usage: Callable[[Any], None] | None = None,
                 on_phase: Callable[[str], None] | None = None):
        self._upstream = upstream
        self._tools = tools
        self._retry = retry
        self._on_close = on_close
        self._lead = lead
        self._on_usage = on_usage
        self._on_phase = on_phase or (lambda kind: None)
        self._closed = threading.Lock()
        self._done = False
        self._answering = False  # "answering" went out for the model being read
        self.retried = False
        self.ended: str | None = None
        self.error: BaseException | None = None
        self.retry_cause: BaseException | None = None

    def close(self) -> None:
        with self._closed:
            if self._done:
                return
            self._done = True
        try:
            if hasattr(self._upstream, "close"):
                self._upstream.close()  # the active stream: the retry stream once a retry started
        finally:
            if self._on_close:
                self._on_close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __iter__(self):
        reasoned = answered = finished = False
        try:
            for chunk in self._run():
                choices = _get(chunk, "choices") or []
                delta = _get(choices[0], "delta") if choices else None
                finished = finished or bool(choices and _get(choices[0], "finish_reason"))
                if delta is not None and not answered:
                    if _get(delta, "content") or _get(delta, "tool_calls"):  # an answer, not reasoning alone
                        answered = True
                        self._answer()
                        if self._lead is not None:
                            yield from self._lead(chunk, reasoned)
                    elif not reasoned and any(_get(delta, k) for k in _PAYLOAD):
                        reasoned = True
                        self._on_phase("thinking")
                if self._on_usage is not None and (usage := _get(chunk, "usage")):
                    self._on_usage(usage)
                yield chunk
            self.ended = "done" if finished else "cut"
        except Exception as error:
            self.ended, self.error = ("cut" if reasoned or answered else "failed"), error
            raise
        finally:
            self.close()

    def _answer(self) -> None:
        """Send "answering" once per model, also at its first tool-call part, which is held until the end."""
        if not self._answering:
            self._answering = True
            self._on_phase("answering")

    def _retry_chunks(self):
        if self._done:
            return
        self.retried = True
        self._answering = False  # the next model answers anew
        inner = GuardedStream(self._retry(), tools=self._tools, retry=None)
        self._upstream = inner
        if self._done:  # closed while the retry request was being made
            inner.close()
            return
        yield from inner

    def _run(self):
        # A retry is allowed only while nothing has reached the caller. Chunks without payload
        # (the role delta) wait in `pending` and go out together with the first chunk that has any.
        pending, held, calls, released = [], [], {}, False
        try:
            for chunk in self._upstream:
                delta = _delta(chunk)
                parts = _get(delta, "tool_calls") if delta is not None else None
                for part in parts or []:
                    slot = calls.setdefault(_get(part, "index") or 0, {"function": {"name": "", "arguments": ""}})
                    fn = _get(part, "function")
                    slot["function"]["name"] += _get(fn, "name") or ""
                    slot["function"]["arguments"] += _get(fn, "arguments") or ""
                if calls:
                    self._answer()  # the answer began, though its tool calls wait for the end
                    held.append(chunk)
                elif delta is not None and any(_get(delta, k) for k in _PAYLOAD):
                    yield from pending
                    pending, released = [], True
                    yield chunk
                elif released:
                    yield chunk
                else:
                    pending.append(chunk)
        except Exception as error:
            if released or self._retry is None or self._done:
                raise
            self.retry_cause = error
            yield from self._retry_chunks()
            return
        if (not released and self._retry is not None and calls and not self._done
                and broken_tool_calls([calls[i] for i in sorted(calls)], self._tools)):
            yield from self._retry_chunks()
            return
        yield from pending
        yield from held
