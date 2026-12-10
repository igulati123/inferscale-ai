import asyncio
import json
import logging
import os
import time
import uuid
from typing import Literal
from collections import Counter
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from .structured import task_options

log = logging.getLogger("uvicorn.error")


class Generation(BaseModel):
    prompt: str = Field(min_length=1, max_length=8192)
    max_tokens: int = Field(default=24, ge=1, le=256)
    cache_prompt: bool = False
    task: Literal["polarity", "extraction"] | None = None


def create_app(backend=None, capacity=8, deadline=90.0, transport=None):
    endpoint = backend or os.getenv("INFER_BACKEND", "http://127.0.0.1:8081")

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url=endpoint, transport=transport, timeout=deadline,
                                     trust_env=False) as client:
            app.state.client = client
            yield

    app = FastAPI(title="InferScale AI", lifespan=lifespan)
    slots = asyncio.Semaphore(capacity)
    counts = Counter()

    @app.get("/health")
    async def health():
        return {"status": "alive"}

    @app.get("/ready")
    async def ready():
        try:
            response = await app.state.client.get("/health", timeout=2)
            response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(503, "Inference backend unavailable")
        return {"status": "ready"}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics():
        return "".join(f'inferscale_requests_total{{outcome="{k}"}} {v}\n'
                       for k, v in sorted(counts.items()))

    @app.post("/generate")
    async def generate(request: Generation):
        try:
            options = task_options(request.task, request.prompt) if request.task else {}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if slots.locked():
            counts["overload"] += 1
            raise HTTPException(429, "Inference capacity reached")
        await slots.acquire()
        client = app.state.client
        start = time.monotonic()
        request_id = uuid.uuid4().hex
        prompt = f"<|im_start|>user\n{request.prompt}<|im_end|>\n<|im_start|>assistant\n"
        body = dict(prompt=prompt, n_predict=request.max_tokens, stream=True, temperature=0,
                    seed=7, cache_prompt=request.cache_prompt, stop=["<|im_end|>"])
        body.update(options)
        try:
            async with asyncio.timeout(deadline):
                upstream = await client.send(client.build_request("POST", "/completion", json=body),
                                             stream=True)
            if upstream.status_code != 200:
                await upstream.aclose()
                raise HTTPException(502, "Inference backend rejected request")
        except BaseException as exc:
            counts["backend_error"] += 1
            slots.release()
            if isinstance(exc, (httpx.HTTPError, TimeoutError)):
                raise HTTPException(503, "Inference backend unavailable") from exc
            raise

        async def events():
            outcome = "cancelled"
            try:
                async with asyncio.timeout_at(asyncio.get_running_loop().time() +
                                              max(0, deadline - (time.monotonic() - start))):
                    async for line in upstream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = json.loads(line[5:].strip())
                        if data.get("content"):
                            yield json.dumps({"text": data["content"]}) + "\n"
                        if data.get("stop"):
                            timing = data["timings"]
                            yield json.dumps({"done": True, "tokens": timing["predicted_n"],
                                              "prompt_tokens": data.get("tokens_evaluated"),
                                              "backend_decode_ms": timing["predicted_ms"]}) + "\n"
                            outcome = "ok"
                            return
                    raise ValueError("stream ended early")
            except (httpx.HTTPError, ValueError, KeyError, TimeoutError):
                outcome = "stream_error"
                yield '{"error":"incomplete inference stream"}\n'
            finally:
                slots.release()
                counts[outcome] += 1
                await upstream.aclose()
                log.info(json.dumps(dict(request_id=request_id, outcome=outcome,
                                         elapsed_ms=round((time.monotonic()-start)*1000, 1))))

        return StreamingResponse(events(), media_type="application/x-ndjson",
                                 headers={"X-Request-ID": request_id})

    return app


app = create_app()
