import json

import httpx
from fastapi.testclient import TestClient

from inferscale.api import create_app


def test_backend_failure_and_recovery():
    online = False

    def backend(req):
        if not online:
            raise httpx.ConnectError("offline")
        if req.url.path == "/health":
            return httpx.Response(200)
        body = json.loads(req.content)
        assert body["stream"] and body["temperature"] == 0
        data = [{"content": "Paris"}, {"stop": True, "tokens_evaluated": 5,
                                       "timings": {"predicted_n": 1, "predicted_ms": 4}}]
        return httpx.Response(200, text="".join("data: "+json.dumps(v)+"\n\n" for v in data))

    with TestClient(create_app(capacity=1, transport=httpx.MockTransport(backend))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        assert client.post("/generate", json={"prompt":"hi"}).status_code == 503
        online = True
        assert client.get("/ready").status_code == 200
        lines = client.post("/generate", json={"prompt":"hi"}).text.splitlines()
        assert json.loads(lines[0]) == {"text":"Paris"}
        assert json.loads(lines[-1])["tokens"] == 1
        assert 'outcome="ok"' in client.get("/metrics").text
        assert client.post("/generate", json={"prompt":"", "max_tokens":0}).status_code == 422


def test_broken_stream_releases_slot():
    backend = httpx.MockTransport(lambda req: httpx.Response(200, text="data: invalid\n"))
    with TestClient(create_app(capacity=1, transport=backend)) as client:
        for _ in range(2):
            res = client.post("/generate", json={"prompt": "hello"})
            assert json.loads(res.text)["error"]
