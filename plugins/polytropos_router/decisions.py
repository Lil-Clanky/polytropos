import hashlib
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

from ._shared.bridge import lookup_turn, message_text
from .config import PINNED, RouterConfig, Slot, chain

SAME_ROUTES = "routes identical"  # why the router did not ask the classifier


@dataclass
class Decision:
    tier: str
    reason: str  # "classifier" | "default" | "classifier_error" | "hint:<platform>" | "model:<model>"
    pinned: Slot | None = None
    why: str | None = None  # SAME_ROUTES when the router skipped the classifier


def last_user(messages: list) -> tuple[int, str] | None:
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].get("role") == "user":
            return i, message_text(messages[i].get("content"))
    return None


def is_new_turn(messages: list) -> bool:
    return bool(messages) and messages[-1].get("role") == "user"


class DecisionCache:
    def __init__(self, max_entries: int = 256):
        self._max = max_entries
        self._data: OrderedDict[str, Decision] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

    def key_for(self, messages: list, session: str = "", model: str = "") -> str | None:
        # every user message up to the last one, so two chats that end alike do not share a decision; with the session
        # when the hooks named it, so two sessions with the same words do not either; with the model asked for
        pairs = [f"{i}:{message_text(m.get('content'))}" for i, m in enumerate(messages) if m.get("role") == "user"]
        if not pairs:
            return None
        head = ([f"session:{session}"] if session else []) + ([f"model:{model}"] if model else [])
        return hashlib.sha256("\0".join(head + pairs).encode()).hexdigest()

    def get(self, key: str) -> Decision | None:
        with self._lock:
            decision = self._data.get(key)
            if decision is not None:
                self._data.move_to_end(key)
            return decision

    def put(self, key: str, decision: Decision) -> None:
        with self._lock:
            self._data[key] = decision
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)


def same_routes(cfg: RouterConfig) -> bool:
    """Every route the classifier can lead to starts with the same model and none holds a model on a local upstream,
    so its answer cannot change which model gets the turn."""
    chains = [chain(cfg, t) for t in dict.fromkeys(("simple", "complex", cfg.default_route)) if t in cfg.routes]
    return len({c[:1] for c in chains}) == 1 and not any(cfg.upstreams[s.upstream].local for c in chains for s in c)


def decide(cfg: RouterConfig, messages: list, *, classify_fn: Callable[[str], str | None], turn=None,
           model: str = "auto") -> Decision:
    """``turn``: the request's TurnInfo when the router knows it, else the hooks' guess from the message text.
    ``model``: what Hermes asked for; ``local``, ``cloud`` and a route's name never ask the classifier."""
    if model in PINNED:
        return Decision(cfg.default_route, f"model:{model}")
    if model != "auto" and model in cfg.routes:
        return Decision(model, f"model:{model}")
    found = last_user(messages)
    text = found[1] if found else ""
    info = turn if turn is not None else lookup_turn(text)
    if info and info.platform in cfg.channel_hints:
        return Decision(cfg.channel_hints[info.platform], f"hint:{info.platform}")
    if cfg.classifier is None:
        return Decision(cfg.default_route, "default")
    if same_routes(cfg):
        return Decision(cfg.default_route, "default", why=SAME_ROUTES)
    verdict = classify_fn(text)
    if verdict in cfg.routes:
        return Decision(verdict, "classifier")
    return Decision(cfg.default_route, "classifier_error")
