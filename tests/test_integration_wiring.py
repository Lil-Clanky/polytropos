"""The orchestrator's wiring after phase 1: FreeLLMAPI's actions in the generic registry, its items in /attention."""

from polytropos import actions, attention, freellmapi_api


def test_every_freellmapi_action_is_a_generic_action():
    for action_id in freellmapi_api.ACTIONS:
        assert actions.REGISTRY[action_id].part == "freellmapi"
        assert actions.REGISTRY[action_id].slow


def _item(item_id, part, level):
    return {"id": item_id, "part": part, "level": level, "title": item_id, "detail": "", "fix": None}


def test_freellmapi_health_replaces_the_doctors_freellmapi_items():
    data = {"items": [_item("hermes.version", "polytropos", "warn"), _item("freellmapi.port", "freellmapi", "fail")],
            "checked_at": 1.0}
    extra = [_item("freellmapi.not_running", "freellmapi", "fail"), _item("freellmapi.privacy", "freellmapi", "info")]
    merged = attention.merge(data, extra, unhealthy=True)
    assert [i["id"] for i in merged["items"]] == ["freellmapi.not_running", "hermes.version", "freellmapi.privacy"]
    assert merged["checked_at"] == 1.0


def test_the_doctors_items_stay_while_freellmapi_is_healthy():
    data = {"items": [_item("freellmapi.port", "freellmapi", "warn")]}
    merged = attention.merge(data, [_item("freellmapi.update", "freellmapi", "info")], unhealthy=False)
    assert [i["id"] for i in merged["items"]] == ["freellmapi.port", "freellmapi.update"]
    assert attention.merge(data, []) is data
