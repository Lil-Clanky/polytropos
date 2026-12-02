"""Hermes's own llama.cpp server (p2-local-models [174]): where it listens and the key Hermes keeps for it. The router
and the tool check hand that key only to an upstream at that server's address, never to another llama.cpp server on
this machine or on the network."""


def managed() -> tuple[str, str] | None:
    """(root, key) of the llama.cpp server Hermes runs, from Hermes's own resolver; None while none runs, in a Hermes
    before 0.23, or outside Hermes."""
    try:
        from hermes_cli.local_runtime.endpoint import managed_root
        return managed_root() or None
    except Exception:  # an older Hermes, or outside Hermes
        return None


def _root(url: str) -> str:
    root = str(url or "").strip().rstrip("/").lower()
    return root[:-3].rstrip("/") if root.endswith("/v1") else root


def key_for(base_url: str) -> str | None:
    """Hermes's key for an upstream at the address of Hermes's own server, else None."""
    found = managed()
    return (found[1] or None) if found and _root(found[0]) == _root(base_url) else None
