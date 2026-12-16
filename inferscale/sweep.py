"""Seeded, interleaved CPU trials. Each job restarts both processes."""

import argparse
import asyncio
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from .bench import run


async def sweep(args):
    jobs: list[tuple] = []
    for repeat in range(2):
        block = []
        if args.stage == "tune":
            block = [
                (4, 4, 2, True, "original"),
                (4, 4, 2, True, "compact"),
                (4, 3, 2, True, "compact"),
                (4, 4, 4, True, "compact"),
            ]
        elif args.stage == "slots":
            block = [
                (4, 4, 2, True, "compact"),
                (4, 4, 4, True, "compact"),
                (4, 4, 4, True, "original"),
            ]
        elif args.stage == "validate":
            block = [
                (4, 4, 2, True, "original"),
                (4, args.threads, args.slots, False, "compact"),
                (4, args.threads, args.slots, True, "compact"),
            ]
        else:
            block = [(n, args.threads, args.slots, True, "compact") for n in (1, 2, 4, 8, 16)]
        random.Random(841 + repeat).shuffle(block)
        jobs.extend((repeat, *item) for item in block)
    report: dict = {"runs": [], "order": []}
    groups = {}
    with TemporaryDirectory() as tmp:
        for repeat, clients, threads, slots, cache, prefix in jobs:
            output = Path(tmp) / "run.json"
            suite = {"tune": "confirmation", "generation": "generation"}.get(args.stage, "validation")
            options = argparse.Namespace(
                server=args.server,
                models=[args.model],
                hardware=args.hardware,
                holdout=True,
                structured=suite != "generation",
                suite=suite,
                repeats=1,
                clients=[clients],
                slots=slots,
                threads=threads,
                cache=cache,
                prefix=prefix,
                output=output,
                offset=repeat,
            )
            await run(options)
            result = json.loads(output.read_text())
            report["meta"] = result["meta"]
            report["meta"].pop("threads")
            item = result["runs"][0]
            key = (clients, threads, slots, cache, prefix)
            report["order"].append([repeat, *key])
            if key not in groups:
                groups[key] = item
                report["runs"].append(item)
            else:
                groups[key]["trials"].extend(item["trials"])
            path = args.output
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(report, indent=2))
            temp.replace(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["tune", "validate", "load", "generation", "slots"])
    parser.add_argument("--hardware", required=True)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--slots", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(sweep(parser.parse_args()))

