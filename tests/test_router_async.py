"""Hermes awaits chat.completions.create in its asynchronous auxiliary calls, such as reading an image (async_call_llm
in agent/auxiliary_client.py) ([144]). There the router's create returns a coroutine that routes the request on a
worker thread: the request runs once, and the event loop never waits on an upstream. The router has no other
endpoints, so a call to images or embeddings fails at once, before any request."""

import asyncio

from test_router_client import MODEL, acted, cloud, fresh_state, local, router, turn  # noqa: F401
from test_router_live import fresh_live, traced  # noqa: F401


def test_an_awaited_call_routes_once_and_leaves_the_loop_free(local, cloud):
    local.script(MODEL, {"content": "from local", "delay": 0.3})
    rc = router(local, cloud)

    async def main():
        ticks = []

        async def ticker():
            while True:
                await asyncio.sleep(0.01)
                ticks.append(1)

        task = asyncio.create_task(ticker())
        reply = await rc.chat.completions.create(model="simple", messages=turn("what is in this image?"))
        task.cancel()
        return reply, len(ticks)

    reply, ticks = asyncio.run(main())
    assert reply.choices[0].message.content == "from local"
    assert ticks >= 5  # the loop ran on while the upstream took 0.3 s
    assert acted(local) == [MODEL] and acted(cloud) == []


def test_an_awaited_stream_reads_with_async_for(local, cloud):
    local.script(MODEL, {"content": "from local"})
    rc = router(local, cloud)

    async def main():
        stream = await rc.chat.completions.create(model="simple", messages=turn("hoi"), stream=True)
        return "".join([c.choices[0].delta.content or "" async for c in stream if c.choices])

    assert asyncio.run(main()) == "from local"


def test_closing_an_awaited_stream_stops_the_request(local, cloud, tmp_path):
    local.script(MODEL, {"content": "a long answer", "delay": 0.05})
    rc = router(local, cloud, trace_path=tmp_path / "traces.jsonl")

    async def main():
        stream = await rc.chat.completions.create(model="simple", messages=turn("hoi"), stream=True)
        await stream.__anext__()
        stream.close()  # as Hermes's _close_chunk_stream does

    asyncio.run(main())
    (record,) = traced(tmp_path / "traces.jsonl")
    assert record["ended"] == "stopped"


def test_other_endpoints_fail_before_any_request(local, cloud):
    rc = router(local, cloud)
    assert not any(hasattr(rc, name) for name in ("images", "embeddings", "audio", "responses"))
    assert local.requests == cloud.requests == []
