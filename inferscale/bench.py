"""Run the same closed-loop workload through a real HTTP gateway for each setting."""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import psutil

from .workload import CASES, correct

GATEWAY = "http://127.0.0.1:8765"
BACKEND = "http://127.0.0.1:8766"


@contextmanager
def process(args, **kwargs):
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            children = psutil.Process(proc.pid).children(recursive=True)
            for child in children:
                child.terminate()
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


async def wait_ready(client, url, proc):
    for _ in range(240):
        if proc.poll() is not None:
            raise RuntimeError(f"Process exited with code {proc.returncode} while starting {url}")
        try:
            if (await client.get(url)).is_success:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.25)
    raise RuntimeError(f"Timed out starting {url}")


async def request(client, case, cache, cases=CASES, structured=False):
    task, prompt, answer = cases[case]
    start = time.perf_counter()
    first = None
    text = ""
    row = dict(case=case, task=task, ok=False)
    try:
        async with client.stream(
            "POST",
            GATEWAY + "/generate",
            json=dict(
                prompt=prompt,
                max_tokens=answer if task == "generation" else 16,
                cache_prompt=cache,
                task=task if structured else None,
            ),
        ) as res:
            res.raise_for_status()
            async for line in res.aiter_lines():
                event = json.loads(line)
                if "text" in event:
                    if first is None:
                        first = time.perf_counter()
                    text += event["text"]
                if event.get("done"):
                    row.update(
                        tokens=event["tokens"],
                        backend_decode_ms=event["backend_decode_ms"],
                        prompt_tokens=event["prompt_tokens"],
                        ok=first is not None,
                    )
        if not row["ok"]:
            row["error"] = "incomplete"
    except httpx.HTTPError as exc:
        row["error"] = type(exc).__name__
    end = time.perf_counter()
    row.update(
        output=text,
        correct=None if task == "generation" else row["ok"] and correct(text, answer),
        latency_ms=1000 * (end - start),
        ttft_ms=1000 * (first - start) if first else None,
    )
    row["tpot_ms"] = (
        1000 * (end - first) / (row["tokens"] - 1)
        if first is not None and row["ok"] and row["tokens"] > 1
        else None
    )
    return row


async def trial(client, processes, clients, repeat, cache, cases, passes, structured=False):
    order = list(range(len(cases))) * passes
    random.Random(71 + repeat).shuffle(order)
    queue = iter(order)
    rows = []
    peak = 0

    async def sample():
        nonlocal peak
        while True:
            peak = max(peak, sum(p.memory_info().rss for p in processes))
            await asyncio.sleep(0.05)

    async def worker():
        for case in queue:
            rows.append(await request(client, case, cache, cases, structured))

    sampler = asyncio.create_task(sample())
    start = time.perf_counter()
    try:
        await asyncio.gather(*(worker() for _ in range(clients)))
    finally:
        elapsed = time.perf_counter() - start
        sampler.cancel()
        await asyncio.gather(sampler, return_exceptions=True)
    return dict(repeat=repeat, elapsed_s=elapsed, peak_mib=peak / 2**20, requests=rows)


async def run(args):
    env = {
        **os.environ,
        "INFER_BACKEND": BACKEND,
        "INFER_STRUCTURED_BACKEND": BACKEND,
        "INFER_PREFIX": args.prefix,
        "INFER_CAPACITY": "8",
        "INFER_QUEUE": "8",
    }
    cases: list = CASES
    settings = [(1, False), (2, False), (2, True)]
    passes = 2
    if args.holdout:
        if args.suite != "generation":
            cases = json.loads(Path(__file__).with_name(args.suite + ".json").read_text(encoding="utf-8"))
        settings = [(args.slots, args.cache)]
        if args.suite == "generation":
            cases = [
                ("generation", f"Explain {topic} in detail.", limit)
                for topic in ("solar panels", "volcanoes", "a bicycle", "a compiler")
                for limit in (8, 24, 48)
            ]
        passes = 2 if args.suite == "generation" else 1
    runs = []
    binary = str(args.server.resolve())
    version = subprocess.run([binary, "--version"], capture_output=True, text=True)
    meta = dict(
        platform=platform.platform(),
        cpu=args.hardware,
        runtime=version.stderr.strip() or version.stdout.strip(),
        python=platform.python_version(),
        workload=hashlib.sha256(repr(cases).encode()).hexdigest(),
        model_revision="7be6f65f1db715fe5dc5a4634c0d459b4eed42ec",
        memory_scope="Sum of sampled gateway and backend process-tree RSS",
        output_limit=[8, 24, 48] if args.suite == "generation" else 16,
        context_per_slot=512,
        threads=args.threads,
        temperature=0,
        seed=7,
    )
    meta.update(structured=args.structured, suite=args.suite if args.holdout else "development")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
        with process(
            [sys.executable, "-m", "uvicorn", "inferscale.api:app", "--port", "8765"], env=env
        ) as gateway:
            await wait_ready(client, GATEWAY + "/health", gateway)
            for model in args.models:
                with model.open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
                if (
                    args.holdout
                    and digest != "2fa3f013dcdd7b99f9b237717fa0b12d75bbb89984cc1274be1471a465bac9c2"
                ):
                    raise ValueError("Holdout requires the original selected Q4_K_M model hash")
                for slots, cache in settings:
                    for concurrency in args.clients:
                        config = dict(
                            model=model.name,
                            sha256=digest,
                            slots=slots,
                            cache=cache,
                            clients=concurrency,
                            threads=args.threads,
                            prefix=args.prefix,
                        )
                        trials = []
                        for repeat in range(args.repeats):
                            with process(
                                [
                                    binary,
                                    "-m",
                                    str(model.resolve()),
                                    "-ngl",
                                    "0",
                                    "-t",
                                    str(args.threads),
                                    "-tb",
                                    str(args.threads),
                                    "-np",
                                    str(slots),
                                    "-c",
                                    str(512 * slots),
                                    "--port",
                                    "8766",
                                ]
                            ) as backend:
                                await wait_ready(client, GATEWAY + "/ready", backend)
                                warm = await request(client, 0, False)
                                if not warm["ok"]:
                                    raise RuntimeError(f"Warm-up failed: {warm}")
                                roots = [psutil.Process(p.pid) for p in (backend, gateway)]
                                meters = roots + [
                                    child for root in roots for child in root.children(recursive=True)
                                ]
                                trials.append(
                                    await trial(
                                        client,
                                        meters,
                                        concurrency,
                                        repeat + getattr(args, "offset", 0),
                                        cache,
                                        cases,
                                        passes,
                                        args.structured,
                                    )
                                )
                        runs.append(dict(config=config, trials=trials))
                        tmp = args.output.with_suffix(".tmp")
                        tmp.write_text(json.dumps(dict(meta=meta, runs=runs), indent=2), encoding="utf-8")
                        tmp.replace(args.output)
                        print(config, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--models", type=Path, nargs="+", required=True)
    parser.add_argument("--clients", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--hardware", required=True)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/local.json"))
    parser.add_argument(
        "--holdout", action="store_true", help="Validate the frozen four-client recommendation"
    )
    parser.add_argument(
        "--structured", action="store_true", help="Send the task type and enable constrained decoding"
    )
    parser.add_argument(
        "--suite", choices=["holdout", "confirmation", "validation", "generation"], default="holdout"
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--slots", type=int, default=2)
    parser.add_argument("--prefix", choices=["original", "compact"], default="original")
    parser.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args()
    if args.output.resolve() == Path("benchmarks/heldout.json").resolve() and (
        args.structured or args.suite != "holdout"
    ):
        parser.error("Use a separate output file for the new experiment")
    if args.holdout:
        if len(args.models) != 1 or args.output.resolve() == Path("benchmarks/local.json").resolve():
            parser.error("Holdout requires one Q4_K_M model and a separate output file")
    if args.repeats < 1 or min(args.clients) < 1:
        parser.error("repeats and clients must be positive")
    asyncio.run(run(args))
