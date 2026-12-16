"""Regenerate the comparison table and plot from the request traces."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .optimize import summarize


def render(path):
    doc = json.loads(path.read_text())
    rows = [summarize(run) for run in doc["runs"]]
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        columns = [k for k in rows[0] if k != "task_accuracy"] + ["extraction", "polarity"]
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, row["task_accuracy"].get(k)) for k in columns})
    fig, axes = plt.subplots(1, 2, figsize=(9, 4), layout="constrained")
    groups = sorted({(r["model"], r["slots"], r["cache"]) for r in rows})
    colors = ["#16588b", "#bd581e"]
    models = sorted({r["model"] for r in rows})
    for model, slots, cache in groups:
        group = sorted((r for r in rows if (r["model"], r["slots"], r["cache"]) == (model, slots, cache)),
                       key=lambda r: r["clients"])
        label = f"{model.split('Instruct-')[1][:-5]} · {slots} slot{'s' if slots > 1 else ''}" + (" · cache" if cache else "")
        for axis, metric in zip(axes, ["tok_s", "p95_ttft_ms"]):
            axis.plot([r["clients"] for r in group], [r[metric] for r in group], label=label,
                      color=colors[models.index(model) % len(colors)], marker="o",
                      linestyle=":" if cache else "--" if slots == 2 else "-")
    for axis, title in zip(axes, ["Output tokens per second", "p95 time to first token (ms)"]):
        axis.set(title=title, xlabel="Concurrent clients", xticks=sorted({r["clients"] for r in rows}))
        axis.grid(axis="y", alpha=.25)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=3, fontsize=8)
    fig.savefig(path.with_suffix(".png"), dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    render(parser.parse_args().report)
