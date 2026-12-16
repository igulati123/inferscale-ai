import argparse
import json
import math
from pathlib import Path
from statistics import median


def percentile(values, q):
    values = sorted(x for x in values if x is not None and math.isfinite(x))
    return values[math.ceil(q * len(values)) - 1] if values else None


def summarize(run):
    trials = run["trials"]
    rows = [r for t in trials for r in t["requests"]]
    if not rows or any(not t["requests"] or t["elapsed_s"] <= 0 for t in trials):
        raise ValueError("Empty or invalid trial")
    successes = [r for r in rows if r["ok"]]
    rates = [sum(r["tokens"] for r in t["requests"] if r["ok"]) / t["elapsed_s"] for t in trials]
    scored = all(isinstance(r.get("correct"), bool) for r in rows)
    quality = (
        {
            task: sum(r["correct"] for r in rows if r["task"] == task) / sum(r["task"] == task for r in rows)
            for task in {r["task"] for r in rows}
        }
        if scored
        else {}
    )
    peaks = [t.get("peak_mib") for t in trials]
    return dict(
        **run["config"],
        samples=len(rows),
        tok_s=median(rates),
        req_s=median(sum(r["ok"] for r in t["requests"]) / t["elapsed_s"] for t in trials),
        peak_mib=max(peaks) if all(p and math.isfinite(p) for p in peaks) else None,
        quality=sum(r["correct"] for r in rows) / len(rows) if scored else None,
        task_accuracy=quality,
        error_rate=1 - len(successes) / len(rows),
        p95_ttft_ms=percentile([r["ttft_ms"] for r in successes], 0.95),
        median_tpot_ms=percentile([r["tpot_ms"] for r in successes], 0.5),
        **{
            f"p{p}_latency_ms": percentile([r["latency_ms"] for r in successes], p / 100)
            for p in (50, 95, 99)
        },
    )


def recommend(report, clients, ttft, memory, quality, max_errors=0):
    eligible, rejected = [], []
    objective = "req_s" if report["meta"].get("structured") else "tok_s"
    for run in report["runs"]:
        row = summarize(run)
        if row["clients"] != clients:
            continue
        reasons = []
        for key, limit, minimum in [
            ("p95_ttft_ms", ttft, False),
            ("peak_mib", memory, False),
            ("quality", quality, True),
            ("error_rate", max_errors, False),
        ]:
            value = row[key]
            if value is None or not math.isfinite(value):
                reasons.append(f"Missing {key}")
            elif value < limit if minimum else value > limit:
                reasons.append(f"{key}={value:.3f} outside limit {limit}")
        if reasons:
            rejected.append(dict(config=run["config"], reasons=reasons))
        else:
            eligible.append(row)
    return dict(
        workload=report["meta"]["workload"],
        hardware=report["meta"]["cpu"],
        objective=objective,
        winner=max(eligible, key=lambda r: r[objective], default=None),
        matching_configurations=len(rejected) + len(eligible),
        rejected=rejected,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Maximize measured throughput within one hardware/workload report"
    )
    parser.add_argument("report", type=Path)
    parser.add_argument("--clients", type=int, required=True)
    parser.add_argument("--ttft-ms", type=float, required=True)
    parser.add_argument("--memory-mib", type=float, required=True)
    parser.add_argument("--min-quality", type=float, required=True)
    args = parser.parse_args(argv)
    if not (
        args.clients >= 1
        and 0 <= args.min_quality <= 1
        and all(math.isfinite(v) and v > 0 for v in (args.ttft_ms, args.memory_mib))
    ):
        parser.error("Provide positive budgets and a quality floor between 0 and 1")
    print(
        json.dumps(
            recommend(
                json.loads(args.report.read_text()),
                args.clients,
                args.ttft_ms,
                args.memory_mib,
                args.min_quality,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
