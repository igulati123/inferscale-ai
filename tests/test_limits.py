import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from inferscale.api import create_app
from inferscale.optimize import recommend, summarize
from inferscale.workload import correct


def test_limits_and_metrics(monkeypatch):
    monkeypatch.setenv("INFER_RPM", "1")
    monkeypatch.setenv("INFER_STRUCTURED_BACKEND", "http://short")

    def handle(req):
        assert req.url.host == "short"
        assert req.headers["x-request-id"]
        return httpx.Response(
            200,
            text='data: {"content":"blue"}\n'
            + 'data: {"stop":true,"timings":{"predicted_n":2,"predicted_ms":6}}\n',
        )

    with TestClient(create_app(transport=httpx.MockTransport(handle))) as client:
        assert client.post("/generate", json={"task": "extraction", "prompt": "!"}).status_code == 422
        first = client.post("/generate", json={"task": "extraction", "prompt": "blue"})
        assert first.status_code == 200
        second = client.post("/generate", json={"prompt": "hi"})
        assert second.status_code == 429 and int(second.headers["retry-after"]) > 0
        assert first.headers["x-request-id"] != second.headers["x-request-id"]
        assert "inferscale_tpot_seconds_count 1" in client.get("/metrics").text


def test_queue_cancel_and_recover():
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()

        async def handle(req):
            started.set()
            await release.wait()
            return httpx.Response(503)

        app = create_app(capacity=1, queue_size=1, transport=httpx.MockTransport(handle))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:

                def send():
                    return client.post("/generate", json={"prompt": "hi"})

                active = asyncio.create_task(send())
                await asyncio.wait_for(started.wait(), 2)
                queued = asyncio.create_task(send())
                await asyncio.sleep(0)
                assert "inferscale_queue 1.0" in (await client.get("/metrics")).text
                assert (await send()).status_code == 429
                queued.cancel()
                await asyncio.gather(queued, return_exceptions=True)
                release.set()
                assert (await active).status_code == 502
                assert (await send()).status_code == 502
                assert "inferscale_queue 0.0" in (await client.get("/metrics")).text

    asyncio.run(run())


def test_optimizer_and_scoring(capsys):
    assert correct(" Paris! ", "paris") and not correct("Paris France", "Paris")
    with pytest.raises(ValueError):
        create_app(capacity=0)
    with pytest.raises(ValueError):
        summarize({"trials": []})
    report = json.load(open("benchmarks/confirmation-structured.json"))
    report["meta"]["structured"] = True
    assert recommend(report, 4, 2000, 600, 0.90)["objective"] == "req_s"
    for trial in report["runs"][0]["trials"]:
        for row in trial["requests"]:
            row["correct"] = None
    assert recommend(report, 4, 2000, 600, 0.90)["winner"] is None
    from inferscale.optimize import main

    main(
        [
            "benchmarks/local.json",
            "--clients",
            "4",
            "--ttft-ms",
            "1000",
            "--memory-mib",
            "600",
            "--min-quality",
            "0.8",
        ]
    )
    assert json.loads(capsys.readouterr().out)["winner"]["cache"]


def test_cancellation_before_headers_restores_capacity():
    async def run():
        started = asyncio.Event()

        async def backend(req):
            if not started.is_set():
                started.set()
                await asyncio.Event().wait()
            return httpx.Response(503)

        app = create_app(capacity=1, transport=httpx.MockTransport(backend))
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://test"
            ) as client:
                pending = asyncio.create_task(client.post("/generate", json={"prompt": "test"}))
                await asyncio.wait_for(started.wait(), timeout=2)
                pending.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await pending
                metrics = (await client.get("/metrics")).text
                assert 'inferscale_requests_total{outcome="cancelled"} 1.0' in metrics
                assert "inferscale_active 0.0" in metrics
                assert (await client.post("/generate", json={"prompt": "next"})).status_code == 502

    asyncio.run(run())
