"""The client the router provider hands to Hermes: one tier per turn, then the first usable model."""

import asyncio
import contextlib
import copy
import functools
import logging
import os
import re
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import urlsplit

import openai
from openai.types.chat import ChatCompletionChunk

from . import live, memory, ponytail, tally, trace
from ._shared import canary, guard, livefiles
from ._shared.bridge import PLATFORM_HEADER, SESSION_HEADER, TURN_HEADER, TurnInfo, lookup_turn
from ._shared.paths import build_id, state_dir
from .classifier import classify
from .config import FLOOR, PINNED, RouterConfig, Slot, Upstream, chain, models, on_machine, pinned, window
from .decisions import SAME_ROUTES, Decision, DecisionCache, decide, last_user
from .streams import GuardedStream
from .tokens import estimate_tokens
from .toolcheck import _get, broken_tool_calls

DECISIONS = DecisionCache()  # shared by every client: Hermes builds several per session
WATCHDOG_INTERVAL_S = 2.0
RESTART_WAIT_S = 2.0  # how long the router waits before it tries upstreams that refused the connection once more
MATRIX_TTL_S = 300.0  # a failed matrix fetch can take 10 s, so all clients together try at most this often
HOOKS_MODULE = "polytropos_router_hooks"  # where other plugins, such as Polymetis, put request hooks
VARIANT = re.compile(r"[A-Za-z0-9_.-]{1,32}")  # a hook's name for its request, as traces take it: no message text
STEPS_TITLE = "Polytropos router"  # first line of the steps block; the router takes the block out of replayed messages
_NAMES = {"freellmapi": "FreeLLMAPI", "ollama": "Ollama"}  # upstream names as the default settings spell them
LOCAL_ONLY = "polytropos_local_only"  # set on an error of the model local: Hermes must not take the turn elsewhere
MAX_HOPS = 10  # FreeLLMAPI names at most ten hops in its headers
TRAIL_CAP = 1024  # and cuts X-Fallback-Trail at this length (TRAIL_HEADER_MAX_LENGTH)
# FreeLLMAPI's fallback headers (server/src/lib/fallback-loop.ts): "; "-joined hops, maybe ending in "+N more"
_TRAIL = re.compile(r"(?P<model>.+) key(?P<key>[0-9]+)=(?P<why>[a-z_]+)")
_DETAIL = re.compile(r"(?P<model>.+?) key(?P<key>[0-9]+)=(?P<why>[a-z_]+) t=(?P<t>[0-9]+)\+(?P<ms>[0-9]+)ms"
                     r"(?: msg=.*)?")
logger = logging.getLogger("hermes_plugins.polytropos_router")
_matrices: dict[Callable[[], canary.Matrix], tuple[float, canary.Matrix]] = {}  # loader -> (loaded at, matrix)
_matrices_lock = threading.Lock()


def _version() -> str:
    """The router's version from its plugin.yaml, for traces: the dashboard shows which router wrote them."""
    try:  # runs when the router loads, so nothing here may raise
        text = (Path(__file__).parent / "plugin.yaml").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return "?"
    found = re.search(r"^version:\s*['\"]?([^'\"\s]+)", text, re.M)
    return found.group(1) if found else "?"


VERSION = _version()
BUILD = build_id(Path(__file__).parent)[0]  # the code this process loaded: the doctor finds a gateway that runs older
# FreeLLMAPI files requests by client (server/src/lib/client-classifier.ts), Hermes's under hermes-agent
USER_AGENT = f"hermes-agent polytropos-router/{VERSION}"


class RouterError(RuntimeError):
    pass


class UpstreamDown(RouterError):
    """Every model the router tried refused the connection: nothing listens at its upstream, so a retry fails too."""


class LocalOnly(RouterError):
    """No model on this machine can take a request of the model ``local``. ``overflow``: the request is too big for
    every local window, and Hermes knows the largest one as the window of ``local``, so a compressed conversation
    fits. Hermes takes no window below FLOOR, so with smaller ones it would compress toward FLOOR in vain."""

    def __init__(self, message: str, overflow: bool = False):
        super().__init__(message)
        self.overflow = overflow


class _Refused(Exception):
    """The guard refused a local slot right before its call."""


@dataclass
class _Call:
    """One create() call, as the trace and the steps record it."""
    decision: Decision
    kwargs: dict
    slot: Slot | None = None
    retried: bool = False
    fell_back_from: list[str] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    shaped: dict[str, tuple[dict, str | None]] = field(default_factory=dict)  # local slot -> (request, variant)
    started: float = field(default_factory=time.monotonic)
    notes: list[str] = field(default_factory=list)  # the steps so far, one short line each, no message text
    via: str | None = None  # FreeLLMAPI's X-Routed-Via of the answer: the provider and model behind `auto`
    turn: Any = None  # the TurnInfo the hooks left for this request's last user message: session, platform, turn
    error: Exception | None = None  # what ended a stream whose retry failed
    failed: list[dict] = field(default_factory=list)  # {slot, why} of each model that failed, why without message text
    usage: dict | None = None  # the tokens the upstream counted: {"in", "out"}
    classifier_ms: int | None = None
    private: dict[str, dict] = field(default_factory=dict)  # slot -> the request without stored memories
    stripped: set[str] = field(default_factory=set)  # slots whose request lost stored memories: cloud models
    dropped: set[str] = field(default_factory=set)  # local slots that left recalled memory out to fit their window
    live: Any = field(default_factory=lambda: live.Request(None))  # the request in its live turn (docs/dev/live.md)
    tripped: dict[str, str] = field(default_factory=dict)  # slot -> the pressure at which the memory guard stopped it
    classifier_why: str | None = None  # why the classifier gave no tier
    first_reasoning: float | None = None  # a stream's first reasoning and first answer chunk, monotonic
    first_answer: float | None = None
    ended: str | None = None  # done, cut, stopped or failed
    ended_why: str | None = None  # why a stream was cut
    pressure: str | None = None  # the pressure at which the memory guard cut the stream
    attempt: float = 0.0  # when the latest model was tried, monotonic
    model: str = "auto"  # what Hermes asked for: auto, local, cloud or a route's name
    ponytail: set[str] = field(default_factory=set)  # local slots whose request lost ponytail's rules
    hops: list[dict] | None = None  # FreeLLMAPI's failed attempts before its answer, from its headers
    hops_total: int | None = None  # how many attempts failed, by its X-Fallback-Attempts

    def ms(self, since: float | None = None) -> int:
        return int((time.monotonic() - (self.started if since is None else since)) * 1000)

    def failure(self, label: str, why: str, pressure: str | None) -> dict:
        """A failed attempt, as the trace keeps it: when it started (ms from the start of the request), how long it
        ran, and the pressure at which the memory guard stopped it."""
        entry = {"slot": label, "why": why, "t": int((self.attempt - self.started) * 1000), "ms": self.ms(self.attempt)}
        return {**entry, "pressure": pressure} if pressure else entry

    def timing(self) -> dict:
        """A stream's ms to its first answer chunk, and how long it reasoned before it (or to its end)."""
        out = {}
        if self.first_answer is not None:
            out["ttft_ms"] = int((self.first_answer - self.started) * 1000)
        if self.first_reasoning is not None:
            out["thinking_ms"] = int(((self.first_answer or time.monotonic()) - self.first_reasoning) * 1000)
        return out


def _label(slot: Slot) -> str:
    return f"{slot.upstream}/{slot.model}"


def _runtime_key(up: Any) -> str | None:
    """p2-local-models [174]: Hermes's own llama.cpp server takes the key Hermes keeps for it, so config.yaml holds
    no key for it; Hermes's resolver hands it to this process, for that server's address only."""
    if up.runtime != "llamacpp" or up.api_key_env:
        return None
    from ._shared import hermes_runtime
    return hermes_runtime.key_for(up.base_url)


def _identity(kwargs: dict) -> TurnInfo | None:
    """The session and turn that the polytropos plugin named in its headers, taken out of the request: they are for
    the router alone and must never reach an upstream. None without them."""
    headers = kwargs.get("extra_headers")
    if not isinstance(headers, dict):
        return None
    ours = {k.lower(): v for k, v in headers.items() if isinstance(k, str) and k.lower().startswith("x-polytropos-")}
    if not ours:
        return None
    rest = {k: v for k, v in headers.items() if not (isinstance(k, str) and k.lower() in ours)}
    if rest:
        kwargs["extra_headers"] = rest
    else:
        del kwargs["extra_headers"]

    def value(name: str, cap: int = 128) -> str:
        return str(ours.get(name.lower()) or "")[:cap]
    # Hermes's turn id is <session>:<task>:<8 hex>, 150 characters in a "local-" session; Polymetis, the live files and
    # the Desktop key on the whole id, so its cap only bounds a broken header
    session, turn = value(SESSION_HEADER), value(TURN_HEADER, 512)
    return TurnInfo(session, value(PLATFORM_HEADER), "", time.time(), turn) if session and turn else None


def _refused(error: BaseException | None) -> bool:
    """The connection was refused: nothing listens there (the OpenAI SDK wraps httpx's ConnectError)."""
    seen = set()
    while error is not None and id(error) not in seen:
        if isinstance(error, ConnectionRefusedError):
            return True
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return False


def _down(cfg: RouterConfig, slots: list[Slot]) -> UpstreamDown:
    """The error for an upstream that is not running, with the URL the router tried and the fix."""
    names = {u: _NAMES.get(u, u) for u in dict.fromkeys(s.upstream for s in slots)}
    where = "; ".join(f"{name} at {_shown(cfg.upstreams[u].base_url)}" for u, name in names.items())
    return UpstreamDown(f"polytropos-router: no answer from {where}. Start {' and '.join(names.values())} there, "
                        "or run `hermes polytropos doctor` to check the setup.")


def _shown(url: str) -> str:
    """A URL without the parts that can hold a secret: user info, query and fragment."""
    parts = urlsplit(url)
    return parts._replace(netloc=parts.netloc.rpartition("@")[2], query="", fragment="").geturl()


def _failure(error: BaseException) -> str:
    if _refused(error):
        return "connection refused"
    if isinstance(error, openai.APITimeoutError):
        return "timed out"
    status = getattr(error, "status_code", None)
    return f"HTTP {status}" if status else type(error).__name__


def _error_kind(error: BaseException) -> str:
    """Why a request failed, as its trace line and its live turn say it: never the error's text."""
    return type(error).__name__ if isinstance(error, RouterError) else _failure(error)


def _stopped(label: str, pressure: str) -> str:
    return f"{label} stopped by the memory guard: {pressure}"


def _attempt(entry: dict, will_retry: bool) -> dict:
    """A failed attempt's details for its live step."""
    return {"will_retry": will_retry, **{k: entry[k] for k in ("ms", "pressure") if k in entry}}


def _left_out(call: "_Call", label: str) -> dict | None:
    """What the router left out of a model's request, for its live step."""
    out = {"memory": "dropped"} if label in call.dropped else {"memory": "stripped"} if label in call.stripped else {}
    if label in call.ponytail:
        out["ponytail"] = "stripped"
    return out or None


def _routed(call: "_Call") -> dict:
    """What FreeLLMAPI said about its answer, for the live step ``routed``."""
    return {k: v for k, v in (("via", call.via), ("hops", call.hops), ("hops_total", call.hops_total)) if v}


def _hops(headers: Any) -> tuple[list[dict] | None, int | None]:
    """FreeLLMAPI's own fallback before its answer: each failed attempt as {model, key, why}, with ``t`` and ``ms``
    when it sent the detail header, and how many attempts failed. Never the error messages the detail header holds."""
    attempts = headers.get("x-fallback-attempts") or ""
    total = int(attempts) if re.fullmatch(r"[0-9]{1,6}", attempts) else None
    hops = _parse_hops(headers.get("x-fallback-detail"), _DETAIL) or \
        _parse_hops(headers.get("x-fallback-trail"), _TRAIL)
    return hops or None, total


def _parse_hops(text: str | None, pattern: re.Pattern) -> list[dict]:
    parts = (text or "").split("; ")
    if pattern is _TRAIL and len(text or "") >= TRAIL_CAP - 3:  # FreeLLMAPI cut the header: maybe in its last hop
        parts = parts[:-1]
    hops = []
    for part in parts[:MAX_HOPS]:  # a detail part cut off before its timing matches no pattern
        found = pattern.fullmatch(part)
        if found:
            hop = {"model": found["model"][:100], "key": int(found["key"]), "why": found["why"]}
            if pattern is _DETAIL:
                hop.update(t=int(found["t"]), ms=int(found["ms"]))
            hops.append(hop)
    return hops


def _no_local(skipped: list[dict]) -> LocalOnly:
    """The error of the model local when the filters left no model on this machine."""
    if not skipped:
        return LocalOnly("polytropos-router: the model local needs a model on this machine in the routes, and there "
                         "is none. Add one to the router settings, or pick another model.")
    whys = sorted({s["why"] for s in skipped})
    if whys == ["window"]:
        need, size = max(s["need"] for s in skipped), max(s["window"] for s in skipped)
        return LocalOnly(f"polytropos-router: this request needs about {round(need / 1000)}k tokens, more than the "
                         f"largest local window ({round(size / 1000)}k). Compress the conversation, or pick another "
                         "model.", overflow=size >= FLOOR)
    reasons = {"window": "too big for its window", "guard": "the memory guard refused it",
               "fit": "it does not fit in free memory"}
    return LocalOnly("polytropos-router: no model on this machine can take this request now ("
                     + "; ".join(reasons[w] for w in whys) + "). Try again later, or pick another model.")


def _local_only(error: BaseException) -> None:
    with contextlib.suppress(AttributeError, TypeError):
        setattr(error, LOCAL_ONLY, True)


def _decided(decision: Decision, seconds: float, why: str | None = None, classifier: str = "") -> str:
    if decision.reason == "classifier":
        return f"Classifier: {decision.tier} ({seconds:.1f} s)"
    if decision.reason == "classifier_error":
        who = " ".join(filter(None, ("Classifier", classifier)))
        what = "gave no clear answer" if why in (None, "ambiguous") else f"failed: {why}"
        return f"{who} {what} ({seconds:.1f} s), so the default route: {decision.tier}"
    if decision.reason.startswith("hint:"):
        return f"Route {decision.tier} for turns from {decision.reason[5:]}"
    if decision.reason.startswith("model:"):
        name = decision.reason[6:]
        return {"local": "Model local: models on this machine only",
                "cloud": "Model cloud: cloud models only"}.get(name, f"Model {name}: the {name} route, no classifier")
    if why == SAME_ROUTES:
        return f"Classifier skipped: routes identical, so the default route: {decision.tier}"
    return f"Default route: {decision.tier}"


def _steps(call: _Call) -> str:
    """The steps block Hermes shows as reasoning: one short line per step, no message text and no keys."""
    label = _label(call.slot)
    kept = ["Recalled memory left out to fit the window"] if label in call.dropped else \
        ["Stored memories stayed on this machine"] if label in call.stripped else []
    if label in call.ponytail:
        kept.append("Ponytail rules left out for the local model")
    if call.hops:
        shown = call.hops[:3]
        more = max(call.hops_total or 0, len(call.hops)) - len(shown)
        kept.append("FreeLLMAPI tried first: " + ", ".join(f"{h['model']} {h['why']}" for h in shown)
                    + (f" and {more} more" if more > 0 else ""))
    lines = [*call.notes, *kept, f"Model: {label}" + (f" → {call.via}" if call.via else "")]
    return STEPS_TITLE + "".join(f"\n- {line}" for line in lines)


def _usage(usage: Any) -> dict | None:
    """The upstream's token counts, when it sent them."""
    counts = {"in": _get(usage, "prompt_tokens"), "out": _get(usage, "completion_tokens")}
    return counts if all(isinstance(n, int) for n in counts.values()) else None


def _add_steps(result: Any, steps: str) -> None:
    """Put the steps before the reasoning of a reply with text or tool calls, in each reasoning field the upstream
    filled, so that Hermes, which joins unequal fields, shows them once. An empty reply gets none: Hermes then falls
    back to the reasoning as text in some places."""
    message = result.choices[0].message if getattr(result, "choices", None) else None
    if message is None or not (message.content or message.tool_calls):
        return
    for key in [k for k in ("reasoning_content", "reasoning") if isinstance(getattr(message, k, None), str)] or [
            "reasoning_content"]:
        old = getattr(message, key, None)
        setattr(message, key, f"{steps}\n\n{old}" if old else steps)


def _steps_chunks(like: Any, text: str) -> list:
    """A stream chunk with only ``text`` as reasoning, shaped like the upstream's chunk ``like``, or none when that
    chunk's fields do not fit: the steps must never cost the reply."""
    try:
        return [ChatCompletionChunk(id=str(_get(like, "id") or "polytropos"), object="chat.completion.chunk",
                                    created=int(_get(like, "created") or 0), model=str(_get(like, "model") or "auto"),
                                    choices=[{"index": 0, "delta": {"reasoning_content": text}}])]
    except Exception:  # pydantic's ValidationError, or a created that is no number
        return []


def _no_block(text: str) -> str:
    """``text`` without the router's step blocks, also one after reasoning that ended with a newline."""
    return "\n\n".join(p for p in text.split("\n\n") if not p.lstrip("\n").startswith(STEPS_TITLE + "\n- "))


def _without_steps(messages: list) -> list:
    """Hermes sends the reasoning of earlier replies back: leave the router's steps out of what models get. Content
    too, in case Hermes ever took the reasoning of a reply as its text."""
    out, changed = [], False
    for message in messages:
        if isinstance(message, dict) and message.get("role") == "assistant":
            found = {k: _no_block(text) for k in ("reasoning_content", "reasoning", "content")
                     if isinstance(text := message.get(k), str) and STEPS_TITLE in text}
            if found:
                # an emptied reasoning field goes; content stays, as an assistant message needs it
                message = {k: v for k, v in {**message, **found}.items()
                           if k not in found or k == "content" or v.strip()}
                changed = True
        out.append(message)
    return out if changed else messages


def _need(kwargs: dict) -> int:
    """The tokens a request needs: its estimate and room for the reply. A request without a list of messages
    raises, as the router cannot size it and the SDK would refuse it."""
    return estimate_tokens(kwargs["messages"], kwargs.get("tools")) + (kwargs.get("max_tokens") or 1024)


@functools.lru_cache(maxsize=32)
def _warn_hook(name: str, error: str) -> None:
    logger.warning("polytropos-router: the local_request hook %s failed: %s", name, error)


def _shape(kwargs: dict, slot: Slot, size: int) -> tuple[dict, str | None]:
    """A local slot's request after the ``local_request`` hooks, and the variant the hook named. The
    first hook that returns a request wins; a hook that fails, or returns a request the router cannot
    size, is skipped. Each hook gets a copy, so what it changes reaches no other slot."""
    hooks = getattr(sys.modules.get(HOOKS_MODULE), "local_request", None)
    if not isinstance(hooks, dict) or not hooks:
        return kwargs, None
    info = {"upstream": slot.upstream, "model": slot.model, "window": size,
            "fits": lambda request: _need(request) <= size}
    for name, hook in list(hooks.items()):
        try:
            out = hook(copy.deepcopy(kwargs), info)
            request = out.get("request") if isinstance(out, dict) else None
            if not isinstance(request, dict):
                continue
            request = {k: v for k, v in request.items() if k != "stream"}  # the router streams as the caller asked
            if "stream" in kwargs:
                request["stream"] = kwargs["stream"]
            _need(request)
        except Exception as error:  # a hook must never stop a request
            _warn_hook(str(name), type(error).__name__)
            continue
        variant = out.get("variant")
        return request, variant if isinstance(variant, str) and VARIANT.fullmatch(variant) else str(name)
    return kwargs, None


def _falls_back(error: Exception) -> bool:
    # APITimeoutError is an APIConnectionError
    return (isinstance(error, (openai.RateLimitError, openai.APIConnectionError))
            or isinstance(error, openai.APIStatusError) and error.status_code >= 500)


def _tool_calls(result: Any) -> list:
    return (result.choices[0].message.tool_calls or []) if result.choices else []


def _ollama_version(up: Upstream) -> str | None:
    if up.runtime != "ollama":
        return None
    try:
        return guard._call(f"{guard.ollama_root(up.base_url)}/api/version", None, 2.0).get("version")
    except guard._LOOKUP_ERRORS:
        return None


def _ollama_fit(up: Upstream, model: str) -> bool | None:
    if up.runtime != "ollama":
        return None
    return guard.ollama_fit(up.base_url, model, up.context_window, total_ram=guard.total_ram_bytes())


def _matrix(loader: Callable[[], canary.Matrix]) -> canary.Matrix:
    with _matrices_lock:  # held during the load: other threads wait for this fetch instead of making their own
        loaded = _matrices.get(loader)
        if loaded is None or time.monotonic() - loaded[0] >= MATRIX_TTL_S:
            loaded = _matrices[loader] = (time.monotonic(), loader())
        return loaded[1]


@functools.cache  # once per process
def _warn_abort_lost() -> None:
    logger.warning("polytropos-router: an upstream request could not be aborted: its socket was not found")


def _socket_of(conn: Any) -> Any:
    """The socket under a pooled connection, None while it connects. A proxy connection wraps another one."""
    while conn is not None and not hasattr(conn, "_network_stream"):
        conn = conn._connection
    return None if conn is None else conn._network_stream.get_extra_info("socket")


def _abort(client: Any) -> None:
    """Abort the client's requests in flight: their calls raise APIConnectionError."""
    # shutdown(), not close(): close() leaves a read that blocks on another thread hanging, or waiting on
    # a recycled fd (both seen on macOS). A dropped client closes itself once no request holds it any
    # more (openai closes its client on garbage collection), like Hermes's retired shared clients.
    # shortcut: reads private httpx attributes and only warns if they move; replace when httpx
    # gets a public way to abort a request
    try:
        http = client._client
        # a proxy (environment or system settings) puts a transport on a mount; a mounted proxy can be the pool
        pools = [getattr(t, "_pool", t) for t in (http._transport, *http._mounts.values()) if t is not None]
        sockets = [_socket_of(conn) for pool in pools for conn in list(pool._connections)]
    except AttributeError:
        sockets = [None]  # the internals moved
    if None in sockets:
        _warn_abort_lost()
    for sock in sockets:
        if sock is not None:
            with contextlib.suppress(OSError):  # already closed
                sock.shutdown(socket.SHUT_RDWR)
                if sys.platform == "win32":  # there shutdown() does not wake a blocked read; closesocket() cancels it
                    sock.close()


_END = object()


def _loop_running() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class _AsyncStream:
    """A routed stream for ``async for``: each chunk is read on a worker thread, so the event loop never waits."""

    def __init__(self, stream: GuardedStream):
        self._stream, self._chunks = stream, iter(stream)

    def __aiter__(self):
        return self

    async def __anext__(self):
        chunk = await asyncio.to_thread(next, self._chunks, _END)
        if chunk is _END:
            raise StopAsyncIteration
        return chunk

    def close(self) -> None:  # Hermes closes a stream with close() when it has one (_close_chunk_stream)
        self._stream.close()


class RouterClient:
    """OpenAI-shaped client. Upstream clients are made on first use, one per upstream."""

    HERMES_SKIP_TRANSPORT_WRAP = True
    HERMES_SKIP_ASYNC_WRAP = True
    base_url = "polytropos://router"

    def __init__(self, cfg: RouterConfig, *, api_key: str | None = None,
                 openai_factory: Callable[..., Any] = openai.OpenAI,
                 guard_read: Callable[[], guard.Signals] = guard.read_signals,
                 matrix_loader: Callable[[], canary.Matrix] = canary.load_matrix,
                 local_results: Callable[[], dict[str, str]] = canary.load_local_results,
                 runtime_version: Callable[[Upstream], str | None] = _ollama_version,
                 fit_check: Callable[[Upstream, str], bool | None] = _ollama_fit,
                 env_lookup: Callable[[str], str | None] = os.environ.get,
                 trace_path: Path | None = None, sleep: Callable[[float], None] = time.sleep,
                 profile: str | None = None):
        # No I/O before create: Hermes builds this client about four times per turn.
        self.cfg, self.api_key, self._profile = cfg, api_key, profile  # profile: the Hermes home, as state.json keys it
        self._factory, self._guard_read, self._env_lookup = openai_factory, guard_read, env_lookup
        self._matrix_loader, self._local_results = matrix_loader, local_results
        self._runtime_version, self._fit_check, self._trace_path = runtime_version, fit_check, trace_path
        self._sleep = sleep
        self._clients: dict[str, Any] = {}
        self._lock = threading.Lock()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.is_closed = False

    def close(self) -> None:
        with self._lock:
            clients, self._clients = list(self._clients.values()), {}
            self.is_closed = True
        for client in clients:
            _abort(client)  # each closes itself once no request holds it

    def _upstream(self, name: str) -> Any:  # not `_client`: Hermes probes that name for an http client
        with self._lock:
            if self.is_closed:
                raise RouterError("polytropos-router: the client is closed")
            if name not in self._clients:
                up = self.cfg.upstreams[name]
                extra = {}
                if up.api_key_env == "FREELLMAPI_API_KEY":
                    extra["default_headers"] = {"User-Agent": USER_AGENT}
                if up.api_key_env == "FREELLMAPI_API_KEY" and self.api_key:
                    key = self.api_key
                else:
                    key = (up.api_key_env and self._env_lookup(up.api_key_env)) or _runtime_key(up) or "none"
                self._clients[name] = self._factory(base_url=up.base_url, api_key=key, max_retries=0, **extra)
            return self._clients[name]

    def _create(self, **kwargs: Any) -> Any:
        """chat.completions.create. Hermes awaits it in its asynchronous auxiliary calls, such as reading an image
        (async_call_llm in agent/auxiliary_client.py): on a thread with a running event loop it returns a coroutine
        that routes the request on a worker thread, so the loop never waits on an upstream."""
        if _loop_running():
            return self._acreate(kwargs)
        return self._route(**kwargs)

    async def _acreate(self, kwargs: dict) -> Any:
        result = await asyncio.to_thread(self._route, **kwargs)
        return _AsyncStream(result) if isinstance(result, GuardedStream) else result

    def _route(self, **kwargs: Any) -> Any:
        started = time.monotonic()  # the trace's duration counts the choice of the tier too
        exact = _identity(kwargs)  # first: the plugin's headers must never reach an upstream
        if isinstance(kwargs.get("messages"), list):
            kwargs["messages"] = _without_steps(kwargs["messages"])
        messages = kwargs.get("messages") or []
        found = last_user(messages)
        model = kwargs.get("model")
        model = model if isinstance(model, str) and model in models(self.cfg) else "auto"
        # per request: the plugin's headers name the turn; without them the hooks' guess from the last user message,
        # which two sessions can share. Hooks that store Hermes's turn id also put the headers on each request of that
        # turn, so a request without them is one of Hermes's own calls, such as a title: a turn of its own
        guess = lookup_turn(found[1]) if found and not exact else None
        turn = exact or (None if getattr(guess, "turn_id", "") else guess)
        request = live.begin(self._live_folder(), self._profile, turn)
        try:
            decision, fresh, why = self._decision(messages, turn, request, model)
        except BaseException as error:
            request.end("failed", why=_error_kind(error))  # else the turn looks busy until it goes stale
            raise
        call = _Call(decision, kwargs, started=started, turn=turn, live=request, model=model)
        request.route(decision.tier, decision.reason, model)
        if fresh:
            seconds = time.monotonic() - started
            classifier = _label(self.cfg.classifier) if self.cfg.classifier else ""
            call.notes.append(_decided(decision, seconds, why, classifier))
            if decision.reason.startswith("classifier"):
                call.classifier_ms, call.classifier_why = int(seconds * 1000), why
            elif why:  # the router skipped the classifier
                call.classifier_why = why
            detail = {"tier": decision.tier, "reason": decision.reason, "classifier_ms": call.classifier_ms,
                      "model": None if model == "auto" else model}
            request.step("decided", why=why, detail={k: v for k, v in detail.items() if v is not None})
        try:
            slots = self._candidates(call)
            i, result, watchdog = self._first(call, slots)
        except BaseException as error:
            if model == "local":
                _local_only(error)
            self._finish(call, "failed", error)  # a request that no model took is traced too
            raise
        slot, rest = slots[i], slots[i + 1:]
        if kwargs.get("stream"):
            return self._stream(call, slot, result, watchdog, rest)
        if rest and broken_tool_calls(_tool_calls(result), kwargs.get("tools")):
            entry = call.failure(_label(slot), "broken tool call", None)
            call.retried = True
            call.slot = slot  # it answered, so a refused connection now is no UpstreamDown
            call.fell_back_from.append(_label(slot))
            call.failed.append(entry)
            call.notes.append(f"{_label(slot)} sent a broken tool call")
            call.live.step("failed", _label(slot), self._local(slot), "broken tool call", _attempt(entry, True))
            try:
                j, second, _ = self._first(call, rest)
                slot, result = rest[j], second
            except (openai.OpenAIError, RouterError):
                pass  # no other model answered: keep the first answer
        call.slot = call.decision.pinned = slot
        call.usage = _usage(getattr(result, "usage", None))
        if self.cfg.show_steps:
            _add_steps(result, _steps(call))
        self._finish(call, "done")
        return result

    def _stream(self, call: _Call, slot: Slot, result: Any, watchdog: contextlib.ExitStack,
                rest: list[Slot]) -> GuardedStream:
        stream: GuardedStream

        def retry():
            watchdog.close()  # the slot being left needs no watchdog; the close in on_close is then a no-op
            label = _label(call.slot)
            pressure = call.tripped.pop(label, None)
            cause = stream.retry_cause
            entry = call.failure(label, "guard_stop" if pressure else _failure(cause) if cause else "broken tool call",
                                 pressure)
            call.retried = True
            call.fell_back_from.append(label)
            call.failed.append(entry)
            call.notes.append(_stopped(label, pressure) if pressure else f"{label} gave no usable answer")
            call.live.step("failed", label, self._local(call.slot), entry["why"], _attempt(entry, True))
            try:
                i, upstream, retry_watchdog = self._first(call, rest)
            except Exception as error:
                if call.model == "local":
                    _local_only(error)
                call.error = error  # the trace that on_close writes says how the stream ended
                raise
            call.slot = call.decision.pinned = rest[i]
            # its own close stops its watchdog, also when the outer stream was closed during the retry
            return GuardedStream(upstream, tools=None, retry=None, on_close=retry_watchdog.close)

        def on_close():
            watchdog.close()
            if call.model == "local" and stream.error is not None:  # nor a stream of local that broke off
                _local_only(stream.error)
            self._finish(call, stream.ended or "stopped", stream.error)  # no end yet: the caller stopped reading

        def on_phase(kind: str) -> None:  # the first reasoning chunk, then the first answer chunk
            setattr(call, "first_reasoning" if kind == "thinking" else "first_answer", time.monotonic())
            call.live.step(kind, _label(call.slot), self._local(call.slot))

        call.slot = call.decision.pinned = slot
        def lead(chunk: Any, reasoned: bool) -> list:  # after the model's own reasoning, as a paragraph of its own
            return _steps_chunks(chunk, ("\n\n" if reasoned else "") + _steps(call) + "\n\n")

        def on_usage(usage: Any) -> None:  # the last chunk, when Hermes asked for it with include_usage
            call.usage = _usage(usage) or call.usage

        stream = GuardedStream(result, tools=call.kwargs.get("tools"), retry=retry if rest else None,
                               on_close=on_close, lead=lead if self.cfg.show_steps else None, on_usage=on_usage,
                               on_phase=on_phase)
        return stream

    def _live_folder(self) -> Path | None:
        """Where the live turn files go: next to the traces, and only with traces on, as with them off the user
        wants no record of requests on disk."""
        if not self.cfg.save_traces:
            return None
        return livefiles.folder(self._trace_path.parent if self._trace_path else state_dir())

    def _local(self, slot: Slot) -> bool:
        """The model runs on this machine: a local upstream, and not one of Ollama's cloud models."""
        return on_machine(self.cfg, slot)

    def _decision(self, messages: list, turn: Any = None, request: Any = None,
                  model: str = "auto") -> tuple[Decision, bool, str | None]:
        """The turn's decision; whether it was made now rather than taken from the cache; and why the classifier gave
        no tier, or why the router did not ask it. A turn from another session with the same words gets its own, so
        its channel hint counts."""
        key = DECISIONS.key_for(messages, session=getattr(turn, "session_id", "") or "",
                                model="" if model == "auto" else model)
        decision = DECISIONS.get(key) if key else None
        if decision is not None:
            return decision, False, None
        why: list[str] = []
        decision = decide(self.cfg, messages, classify_fn=lambda text: self._classify(text, why, request), turn=turn,
                          model=model)
        if key:
            DECISIONS.put(key, decision)
        return decision, True, (why[0] if why else None) if decision.reason == "classifier_error" else decision.why

    def _classify(self, text: str, why: list | None = None, request: Any = None) -> str | None:
        """The classifier's tier, or None; then ``why`` gets the reason: ``guard`` or ``fit`` for a local classifier
        that its checks left out, its failure, ``guard_stop``, or ``ambiguous`` for an answer that names no tier."""
        slot, why = self.cfg.classifier, [] if why is None else why
        if slot is None:
            return None
        unusable = self._unusable(slot, 0)  # a local classifier passes the guard and fit checks too
        if unusable:
            why.append(unusable)
            return None
        probe = SimpleNamespace(via=None, tripped={})  # what the memory guard did to the classifier's own call

        def create(**kw):  # a local classifier also runs under the watchdog
            try:
                return self._start(kw, slot, probe)[0]
            except _Refused:
                why.append("guard")
                raise
            except Exception as error:
                why.append("guard_stop" if probe.tripped else _failure(error))
                raise

        if request is not None:
            request.step("classifying", _label(slot), self._local(slot))
        # recalled memory and ponytail's rules say nothing about the tier; the classifier is a cloud model by default
        verdict = classify(create, slot, ponytail._cut(memory.without_recall(text)),
                           max_tokens=self.cfg.classifier_max_tokens, timeout_s=self.cfg.classifier_timeout_s)
        if verdict is None and not why:
            why.append("ambiguous")
        return verdict

    def _candidates(self, call: _Call) -> list[Slot]:
        cfg, decision, tools = self.cfg, call.decision, call.kwargs.get("tools")
        hard = []
        # local and cloud: every route's models on this machine, or elsewhere; else the chain of the turn's route
        for s in pinned(cfg, call.model) if call.model in PINNED else chain(cfg, decision.tier):
            local = self._local(s)  # only models on this machine have hard filters
            need = local and _need(self._kwargs_for(call, s))
            why = local and self._unusable(s, need)
            if why:
                sizes = {"need": need, "window": window(cfg, s)} if why == "window" else {}
                call.skipped.append({"slot": _label(s), "why": why, **sizes, "t": call.ms()})
                call.notes.append(f"{_label(s)} skipped: " + {
                    "window": f"needs {round(need / 1000)}k tokens, window {round(window(cfg, s) / 1000)}k",
                    "guard": "the memory guard refused it", "fit": "it does not fit in free memory"}[why])
                call.live.step("skip", _label(s), self._local(s), why, sizes or None)
            else:
                hard.append(s)
        if not hard and call.model == "local":
            raise _no_local(call.skipped)  # never on to a cloud model
        matrix, results = functools.partial(_matrix, self._matrix_loader), functools.cache(self._local_results)
        slots = [s for s in hard if not tools or self._canary_ok(s, matrix, results)] or hard
        for s in [s for s in hard if s not in slots]:  # kept as the last resort
            call.skipped.append({"slot": _label(s), "why": "canary", "t": call.ms()})
            call.notes.append(f"{_label(s)} moved to the end: it failed its tool check")
            call.live.step("skip", _label(s), self._local(s), "canary", {"last": True})
        if decision.pinned in slots:  # only among the slots that pass, so a demoted one stays last
            slots.remove(decision.pinned)
            slots.insert(0, decision.pinned)
        return slots + [s for s in hard if s not in slots]  # a failing canary demotes a slot to the last resort

    def _unusable(self, slot: Slot, need: int) -> str | None:
        """Why a local slot fails the hard filters (``window``, ``guard`` or ``fit``), else None."""
        up = self.cfg.upstreams[slot.upstream]
        if not self._local(slot):  # an Ollama cloud model takes no memory here, and its window is a cloud one
            return None
        if need > window(self.cfg, slot):
            return "window"
        if not guard.judge(self._guard_read()).allowed:
            return "guard"
        return "fit" if self._fit_check(up, slot.model) is False else None

    def _kwargs_for(self, call: _Call, slot: Slot) -> dict:
        """The request a slot gets: for a local slot, what the ``local_request`` hooks made of it, with recalled memory
        left out when only that makes it fit; for a cloud model, without stored memories (``memory_to_cloud``)."""
        up, label = self.cfg.upstreams[slot.upstream], _label(slot)
        private = self.cfg.memory_to_cloud == "strip" and (not up.local or memory.cloud_model(slot.model))
        request = call.kwargs
        if self._local(slot):
            if label not in call.shaped:
                # The hooks see the request whole: Polymetis knows its session by the full text of the user messages.
                size = window(self.cfg, slot)
                shaped, variant = _shape(call.kwargs, slot, size)
                if self.cfg.ponytail_local == "strip":
                    lighter = ponytail.strip(shaped)
                    if lighter is not shaped:
                        shaped = lighter
                        call.ponytail.add(label)
                # A model whose memories are stripped anyway needs no drop; a window of 0 takes nothing at all.
                if (not private and size > 0 and _need(shaped) > size
                        and (lighter := memory.drop_recall(shaped, lambda r: _need(r) <= size))):
                    shaped = lighter
                    call.dropped.add(label)
                call.shaped[label] = (shaped, variant)
            request = call.shaped[label][0]
        if private:
            if label not in call.private:
                messages = request.get("messages")
                private = memory.without_memory(messages) if isinstance(messages, list) else messages
                call.private[label] = request if private is messages else {**request, "messages": private}
                if private is not messages:
                    call.stripped.add(label)
            request = call.private[label]
        return request

    def _canary_ok(self, slot: Slot, matrix: Callable[[], canary.Matrix],
                   results: Callable[[], dict[str, str]]) -> bool:
        up = self.cfg.upstreams[slot.upstream]
        if not up.local:
            return results().get(_label(slot)) != "fail"
        if (tested := results().get(_label(slot))) in ("pass", "fail"):  # p2-local-models: a test here wins [7]
            return tested == "pass"
        version = self._runtime_version(up)
        return version is None or matrix().verdict(version, slot.model) != "fail"

    def _first(self, call: _Call, slots: list[Slot], wait: float = RESTART_WAIT_S) -> tuple[
            int, Any, contextlib.ExitStack | None]:
        """Start the request on the first slot that takes it, or raise the last error. When every slot that was tried
        refused the connection and no model answered earlier in this call, try them once more after ``wait`` seconds,
        then raise UpstreamDown, which Hermes does not retry."""
        last: Exception | None = None
        failed: list[tuple[Slot, Exception]] = []
        for i, slot in enumerate(slots):
            label, local, call.attempt = _label(slot), self._local(slot), time.monotonic()
            try:
                kwargs = self._kwargs_for(call, slot)
                call.live.step("trying", label, local, detail=_left_out(call, label))
                call.attempt = time.monotonic()
                started = self._start(kwargs, slot, call)
                if call.via or call.hops_total or call.hops:
                    call.live.step("routed", label, local, detail=_routed(call))
                return (i, *started)
            except _Refused:
                call.skipped.append({"slot": label, "why": "guard", "t": call.ms()})
                call.notes.append(f"{label} skipped: the memory guard refused it")
                call.live.step("skip", label, local, "guard")
                continue
            except Exception as error:
                if self.is_closed:
                    raise
                # a request that a hook changed and that the local model (400, 422) or the SDK before sending refused
                # says nothing about the request as it came
                refused = isinstance(error, (openai.BadRequestError, openai.UnprocessableEntityError)) or \
                    not isinstance(error, openai.OpenAIError)
                changed = (call.shaped.get(label, (None, None))[1] is not None or label in call.dropped
                           or label in call.ponytail) and refused
                falls = _falls_back(error) or changed
                pressure = call.tripped.pop(label, None)  # the memory guard stopped this model
                entry = call.failure(label, "guard_stop" if pressure else _failure(error), pressure)
                if falls:
                    failed.append((slot, error))
                more = falls and (i + 1 < len(slots) or bool(
                    wait and call.slot is None and all(_refused(e) for _, e in failed)))
                call.live.step("failed", label, local, entry["why"], _attempt(entry, more))
                if not falls:
                    raise
                last = error
                call.fell_back_from.append(label)
                call.failed.append(entry)
                call.notes.append(_stopped(label, pressure) if pressure else f"{label} failed: {entry['why']}")
        if failed and call.slot is None and all(_refused(e) for _, e in failed):
            if wait:  # an upstream that restarts, as after `hermes polytropos update`, answers again within seconds
                call.live.step("waiting", why="connection refused", detail={"seconds": wait})
                self._sleep(wait)
                call.notes.append(f"Tried again after {wait:g} s")
                return self._first(call, slots, wait=0)
            raise _down(self.cfg, [s for s, _ in failed]) from last
        raise last or RouterError("polytropos-router: no model in the route can take this request")

    def _start(self, kwargs: dict, slot: Slot, call: _Call | None = None) -> tuple[Any, contextlib.ExitStack | None]:
        """Send the request to one slot. A stream gets back the stack that stops its watchdog. The upstream's
        X-Routed-Via and fallback headers go to ``call``."""
        local = self._local(slot)
        if local and not guard.judge(self._guard_read()).allowed:  # fresh signals right before a local call
            raise _Refused
        client = self._upstream(slot.upstream)
        completions = client.chat.completions
        raw = getattr(completions, "with_raw_response", None)  # the headers; test doubles have none
        with contextlib.ExitStack() as stack:
            if local:
                stack.enter_context(guard.Watchdog(interval_s=WATCHDOG_INTERVAL_S, read=self._guard_read,
                                                   on_trip=lambda reason: self._trip(slot, client, call, reason)))
            request = {**kwargs, "model": slot.model}
            if raw is None:
                result = completions.create(**request)
            else:
                response = raw.create(**request)
                result = response.parse()
                if call is not None:
                    call.via = (response.headers.get("x-routed-via") or "")[:100] or None
                    call.hops, call.hops_total = _hops(response.headers)
            return result, (stack.pop_all() if kwargs.get("stream") else None)

    def _trip(self, slot: Slot, client: Any, call: Any = None, reason: str = "") -> None:
        if call is not None:  # first: the request's thread reads it once the abort reaches it
            call.tripped[_label(slot)] = reason or "memory pressure"
        with self._lock:
            if self._clients.get(slot.upstream) is client:
                del self._clients[slot.upstream]
        _abort(client)
        up = self.cfg.upstreams[slot.upstream]
        if up.runtime == "ollama":
            guard.ollama_unload(up.base_url, slot.model)

    def _finish(self, call: _Call, kind: str, error: BaseException | None = None) -> None:
        """The request's end, once: its last live step and its trace line. ``kind``: done; cut, a stream that broke off
        after something reached the caller or ended without a finish reason; stopped, when Hermes stopped the turn;
        failed, when no model answered. ``error``: what ended it."""
        if call.ended is not None:
            return
        error = error or call.error
        if kind != "done" and self.is_closed:
            kind = "stopped"  # Hermes closes the client to stop a turn
        label = _label(call.slot) if call.slot else None
        pressure = call.tripped.pop(label, None) if label else None
        why = None
        if kind == "failed":
            if label and error is not None and call.error is None:  # a stream that broke off, no model left to try
                entry = call.failure(label, "guard_stop" if pressure else _failure(error), pressure)
                call.failed.append(entry)
                call.live.step("failed", label, self._local(call.slot), entry["why"], _attempt(entry, False))
            label, pressure, why = None, None, error and _error_kind(error)
        elif kind == "cut":
            why = call.ended_why = "guard_stop" if pressure else _failure(error) if error else "no finish reason"
            call.pressure = pressure
        call.ended = kind
        call.live.end(kind, label, self._local(call.slot) if label else None, why, usage=call.usage, **call.timing(),
                      **({"pressure": pressure} if pressure else {}))
        self._trace(call, error if kind == "failed" else None)  # a stop is no failure, also before any answer

    def _trace(self, call: _Call, error: BaseException | None = None) -> None:
        """One line per request, without message text. ``error``: no model took the request, and the line says why."""
        if not self.cfg.save_traces:
            return
        path, record = self._trace_path or state_dir() / "router-traces.jsonl", None
        try:  # a trace must never fail the turn, nor replace the error that ended it
            label = _label(call.slot) if call.slot and call.ended != "failed" else None
            turn = call.turn
            record = {"time": time.time(), "v": VERSION, "build": BUILD, "profile": self._profile,
                      "session": turn.session_id if turn else None, "platform": turn.platform if turn else None,
                      "turn": (getattr(turn, "turn_id", "") or None) if turn else None,
                      "tier": call.decision.tier, "reason": call.decision.reason, "slot": label,
                      "served_by": call.via, "retried": call.retried, "fell_back_from": call.fell_back_from,
                      "failed": call.failed, "skipped": call.skipped, "memory_mode": self.cfg.memory_to_cloud,
                      "duration_ms": int((time.monotonic() - call.started) * 1000), "model": call.model}
            if label:
                sent = self._kwargs_for(call, call.slot)
                record["tokens_est"] = estimate_tokens(sent.get("messages") or [], sent.get("tools"))
                record["local"] = self._local(call.slot)
            for key, value in (("usage", call.usage), ("classifier_ms", call.classifier_ms),
                               ("classifier_why", call.classifier_why),
                               ("shaped", call.shaped.get(label, (None, None))[1]),
                               ("memory", "dropped" if label in call.dropped else
                                "stripped" if label in call.stripped else None),
                               ("ponytail", "stripped" if label in call.ponytail else None),
                               ("hops", call.hops), ("hops_total", call.hops_total),
                               ("ended", call.ended), ("ended_why", call.ended_why), ("pressure", call.pressure),
                               *call.timing().items(),
                               ("error", error and _error_kind(error))):
                if value is not None:
                    record[key] = value
            trace.write_trace(path, record)
        except Exception as problem:
            logger.debug("polytropos-router: trace not written: %s", type(problem).__name__)
        if record is not None:
            tally.count(path.parent, self._profile, record)  # never raises
