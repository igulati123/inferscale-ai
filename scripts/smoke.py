"""Exercise the actual Compose stack from the host."""

import asyncio
import json
import time
from pathlib import Path

import httpx


async def main():
    async with httpx.AsyncClient(timeout=45, trust_env=False) as client:
        url = "http://127.0.0.1:8000"
        (await client.get(url + "/ready")).raise_for_status()
        dashboard = await client.get("http://127.0.0.1:3000/api/dashboards/uid/inferscale")
        assert len(dashboard.raise_for_status().json()["dashboard"]["panels"]) >= 12

        async def send():
            start = time.monotonic()
            async with client.stream(
                "POST", url + "/generate", json={"prompt": "Describe the water cycle.", "max_tokens": 24}
            ) as response:
                request_id = response.headers["x-request-id"]
                if response.status_code == 200:
                    events = [json.loads(line) async for line in response.aiter_lines()]
                    assert events[0]["text"] and events[-1]["done"]
                else:
                    assert response.status_code == 429
                return dict(
                    status=response.status_code,
                    request_id=request_id,
                    elapsed_ms=1000 * (time.monotonic() - start),
                )

        results = {}
        for name, width, rounds in [("normal", 2, 2), ("burst", 32, 1), ("sustained", 32, 5)]:
            rows = []
            for _ in range(rounds):
                rows.extend(await asyncio.gather(*(send() for _ in range(width))))
            accepted = sum(r["status"] == 200 for r in rows)
            print(name, accepted, len(rows) - accepted, flush=True)
            assert accepted == len(rows) if name == "normal" else 0 < accepted < len(rows)
            results[name] = rows
        ids = [r["request_id"] for group in results.values() for r in group]
        assert len(ids) == len(set(ids))
        assert (await send())["status"] == 200
        metrics = (await client.get(url + "/metrics")).text
        assert "inferscale_active 0.0" in metrics and "inferscale_queue 0.0" in metrics
        await asyncio.sleep(6)
        for query in ['up{job="backend"}', 'inferscale_requests_total{outcome="ok"}']:
            data = await client.get("http://127.0.0.1:9090/api/v1/query", params={"query": query})
            assert float(data.json()["data"]["result"][0]["value"][1]) > 0
        Path("traffic.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
