"""Aggregate CPU studies without pooling unlike workloads."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .optimize import summarize


def render(folder: Path):
    rows = []
    requests = []
    for stage in ("tune", "validate", "load", "generation", "slots"):
        report = json.loads((folder / f"{stage}.json").read_text())
        cpu = report["meta"]["cpu"]
        for run in report["runs"]:
            for trial in run["trials"]:
                for req in trial["requests"]:
                    requests.append(
                        dict(
                            stage=stage,
                            cpu=cpu,
                            **run["config"],
                            repeat=trial["repeat"],
                            elapsed_s=trial["elapsed_s"],
                            peak_mib=trial["peak_mib"],
                            **req,
                        )
                    )
            row = summarize(run)
            scores = row.pop("task_accuracy")
            rows.append(
                dict(
                    stage=stage,
                    cpu=cpu,
                    **row,
                    extraction=scores.get("extraction"),
                    polarity=scores.get("polarity"),
                )
            )
    with (folder / "requests.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in requests for k in r)))
        writer.writeheader()
        writer.writerows(requests)
    with (folder / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for stage, label, color in [
        ("load", "Short answers", "#006a72"),
        ("generation", "Generation", "#b04b16"),
    ]:
        group = sorted((r for r in rows if r["stage"] == stage), key=lambda r: r["clients"])
        for ax, key in zip(axes, ["req_s", "p95_ttft_ms"]):
            ax.plot(
                [r["clients"] for r in group], [r[key] for r in group], marker="o", label=label, color=color
            )
            ax.set(xlabel="Configured clients", xticks=[1, 2, 4, 8, 16])
            ax.grid(axis="y", alpha=0.2)
    for ax in axes:
        ax.set_ylim(bottom=0)
    fig.suptitle("Two serving slots  |  Four CPU threads  |  Prompt cache enabled", fontsize=12, weight="bold")
    axes[0].set_title("Completed requests per second")
    axes[1].set_title("p95 time to first token (ms)")
    axes[1].axhline(1000, linestyle="--", color="gray", label="1 s budget")
    axes[1].legend()
    fig.savefig(folder / "performance.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    render(parser.parse_args().folder)
