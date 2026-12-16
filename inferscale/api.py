import asyncio
import json
import math
import os
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse, StreamingResponse
from prometheus_client import generate_latest
from pydantic import BaseModel, Field

from .monitor import Monitor
from .structured import task_options


class Generation(BaseModel):
    prompt: str = Field(min_length=1, max_length=8192)
    max_tokens: int = Field(default=24, ge=1, le=256)
    cache_prompt: bool = False
    task: Literal["polarity", "extraction"] | None = None


def create_app(backend=None, capacity=None, deadline=None, transport=None, queue_size=None):
    endpoint = backend or os.getenv("INFER_BACKEND", "http://127.0.0.1:8081")

    capacity = int(os.getenv("INFER_CAPACITY", "8")) if capacity is None else capacity
    deadline = float(os.getenv("INFER_TIMEOUT", "90")) if deadline is None else deadline
    queue_size = int(os.getenv("INFER_QUEUE", "0")) if queue_size is None else queue_size
    if capacity < 1 or queue_size < 0 or not math.isfinite(deadline) or deadline <= 0:
        raise ValueError("Invalid capacity, deadline or queue size")
    structured_endpoint = os.getenv("INFER_STRUCTURED_BACKEND", endpoint)

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            base_url=endpoint, transport=transport, timeout=deadline, trust_env=False
        ) as client:
            app.state.client = client
            yield

    app = FastAPI(title="InferScale AI", lifespan=lifespan)
    slots = asyncio.Semaphore(capacity)
    monitor = Monitor()
    waiting = 0
    rpm = int(os.getenv("INFER_RPM", "0"))
    if rpm < 0:
        raise ValueError("INFER_RPM must be nonnegative")
    arrivals: deque[float] = deque()

    @app.get("/health")
    async def health():
        return {"status": "alive"}

    @app.get("/ready")
    async def ready():
        try:
            for url in {endpoint, structured_endpoint}:
                response = await app.state.client.get(url.rstrip("/") + "/health", timeout=2)
                response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(503, "Inference backend unavailable")
        return {"status": "ready"}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def metrics():
        return generate_latest(monitor.registry)

    @app.post("/generate")
    async def generate(request: Generation):
        try:
            options = (
                task_options(request.task, request.prompt, os.getenv("INFER_PREFIX") == "compact")
                if request.task
                else {}
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        nonlocal waiting
        start = time.monotonic()
        request_id = uuid.uuid4().hex
        headers = {"X-Request-ID": request_id}
        if rpm:
            while arrivals and arrivals[0] <= start - 60:
                arrivals.popleft()
            if len(arrivals) >= rpm:
                monitor.record(request_id, start, "rate_limited")
                headers["Retry-After"] = str(math.ceil(arrivals[0] + 60 - start))
                raise HTTPException(429, "Rate limit reached", headers=headers)
            arrivals.append(start)
        if slots.locked() and waiting >= queue_size:
            monitor.record(request_id, start, "overload")
            raise HTTPException(429, "Inference capacity reached", headers=headers)
        waiting += 1
        monitor.waiting.inc()
        try:
            async with asyncio.timeout(deadline):
                await slots.acquire()
        except TimeoutError:
            monitor.record(request_id, start, "timeout")
            raise HTTPException(504, "Queue deadline exceeded", headers=headers)
        except asyncio.CancelledError:
            monitor.record(request_id, start, "cancelled")
            raise
        finally:
            waiting -= 1
            monitor.waiting.dec()
        monitor.active.inc()
        client = app.state.client
        target = structured_endpoint if request.task else endpoint
        prompt = f"<|im_start|>user\n{request.prompt}<|im_end|>\n<|im_start|>assistant\n"
        body = dict(
            prompt=prompt,
            n_predict=request.max_tokens,
            stream=True,
            temperature=0,
            seed=7,
            cache_prompt=request.cache_prompt,
            stop=["<|im_end|>"],
        )
        body.update(options)
        try:
            async with asyncio.timeout(deadline - (time.monotonic() - start)):
                upstream = await client.send(
                    client.build_request(
                        "POST", target.rstrip("/") + "/completion", json=body, headers=headers
                    ),
                    stream=True,
                )
            if upstream.status_code != 200:
                await upstream.aclose()
                raise HTTPException(502, "Inference backend rejected request", headers=headers)
        except BaseException as exc:
            monitor.active.dec()
            timed_out = isinstance(exc, (TimeoutError, httpx.TimeoutException))
            outcome = "timeout" if timed_out else "backend_error"
            monitor.record(
                request_id, start, "cancelled" if isinstance(exc, asyncio.CancelledError) else outcome
            )
            slots.release()
            if timed_out:
                raise HTTPException(504, "Backend deadline exceeded", headers=headers) from exc
            if isinstance(exc, httpx.HTTPError):
                raise HTTPException(503, "Inference backend unavailable", headers=headers) from exc
            raise

        async def events():
            outcome = "cancelled"
            first = None
            try:
                async with asyncio.timeout_at(
                    asyncio.get_running_loop().time() + max(0, deadline - (time.monotonic() - start))
                ):
                    async for line in upstream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = json.loads(line[5:].strip())
                        if not isinstance(data, dict):
                            raise ValueError("Invalid event")
                        if data.get("content"):
                            if first is None:
                                first = time.monotonic()
                                monitor.ttft.observe(first - start)
                            yield json.dumps({"text": data["content"]}) + "\n"
                        if data.get("stop"):
                            timing = data["timings"]
                            count = timing["predicted_n"]
                            if first is not None and count > 1:
                                monitor.tpot.observe((time.monotonic() - first) / (count - 1))
                            monitor.tokens.labels("output").inc(count)
                            monitor.tokens.labels("input").inc(data.get("tokens_evaluated") or 0)
                            yield (
                                json.dumps(
                                    {
                                        "done": True,
                                        "tokens": timing["predicted_n"],
                                        "prompt_tokens": data.get("tokens_evaluated"),
                                        "backend_decode_ms": timing["predicted_ms"],
                                    }
                                )
                                + "\n"
                            )
                            outcome = "ok"
                            return
                    raise ValueError("stream ended early")
            except (httpx.HTTPError, ValueError, KeyError, TypeError, TimeoutError) as exc:
                outcome = (
                    "timeout" if isinstance(exc, (TimeoutError, httpx.TimeoutException)) else "stream_error"
                )
                yield '{"error":"incomplete inference stream"}\n'
            finally:
                slots.release()
                monitor.active.dec()
                monitor.record(request_id, start, outcome)
                await upstream.aclose()

        return StreamingResponse(
            events(), media_type="application/x-ndjson", headers={"X-Request-ID": request_id}
        )

    return app


app = create_app()
