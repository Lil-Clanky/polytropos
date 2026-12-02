"""The FreeLLMAPI view's own backend (docs/dev/freellmapi-ui.md): the request count that FreeLLMAPI's getting-started
checklist reads. It goes through freellmapi_api's dashboard session; nothing here holds or returns a key."""

from . import freellmapi_api as fl


def _unknown(reason: str, session: str = "ok") -> dict:
    return {"available": False, "requests": None, "session": session, "reason": reason}


def setup(base: str, *, call: fl.Call = fl.call) -> dict:
    """The requests FreeLLMAPI served in the last 30 days (its analytics summary's totalRequests), the count its own
    checklist reads: it counts the requests of every client key and does not start again with the month. Unknown,
    with the session's state and the reason, when FreeLLMAPI's dashboard API does not answer."""
    try:
        status, data = fl.api("GET", base, "/api/analytics/summary?range=30d", call=call)
    except fl.Problem as problem:
        return _unknown(str(problem), problem.extra.get("session", "sign_in_needed"))
    if status != 200:
        return _unknown(f"FreeLLMAPI's analytics answered HTTP {status}." if status else "FreeLLMAPI is not running.")
    count = data.get("totalRequests") if isinstance(data, dict) else None
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        return _unknown("FreeLLMAPI's analytics sent no request count.")
    return {"available": True, "requests": count, "session": "ok", "reason": None}
