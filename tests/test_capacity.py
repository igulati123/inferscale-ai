import asyncio

import httpx

from inferscale.api import create_app


class DelayedStream(httpx.AsyncByteStream):
    def __init__(self):
        self.entered = asyncio.Event()
        self.closed = asyncio.Event()

    async def __aiter__(self):
        yield b'data: {"content":"started"}\n\n'
        self.entered.set()
        await asyncio.Event().wait()

    async def aclose(self):
        self.closed.set()


def test_slow_stream_deadline_and_overload():
    async def scenario():
        stream = DelayedStream()
        backend = httpx.MockTransport(lambda req: httpx.Response(200, stream=stream))
        app = create_app(capacity=1, deadline=.25, transport=backend)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
                slow = asyncio.create_task(client.post("/generate", json={"prompt":"hi"}))
                await asyncio.wait_for(stream.entered.wait(), timeout=2)
                assert (await client.post("/generate", json={"prompt":"waiting"})).status_code == 429
                assert "incomplete inference stream" in (await slow).text
                assert stream.closed.is_set()
                assert (await client.post("/generate", json={"prompt":"again"})).status_code == 200

    asyncio.run(scenario())


def test_cancelled_client_closes_upstream():
    async def scenario():
        stream = DelayedStream()
        backend = httpx.MockTransport(lambda req: httpx.Response(200, stream=stream))
        app = create_app(capacity=1, transport=backend)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
                task = asyncio.create_task(client.post("/generate", json={"prompt":"hi"}))
                await asyncio.wait_for(stream.entered.wait(), timeout=2)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                assert stream.closed.is_set()
                assert 'outcome="cancelled"} 1' in (await client.get("/metrics")).text

    asyncio.run(scenario())

