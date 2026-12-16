import csv
import hashlib
import json
from pathlib import Path

from inferscale.optimize import summarize
from inferscale.workload import CASES, correct

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "benchmarks/v2"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_extended_validation():
    cases = read(ROOT / "inferscale/validation.json")
    prior = list(CASES) + read(ROOT / "inferscale/confirmation.json") + read(ROOT / "inferscale/holdout.json")
    prompts = {p for _, p, _ in cases}
    assert len(prompts) == len(cases) == 80
    assert prompts.isdisjoint(p for _, p, _ in prior)
    for stage in ("validate", "load", "slots"):
        report = read(DATA / f"{stage}.json")
        assert report["meta"]["workload"] == hashlib.sha256(repr(cases).encode()).hexdigest()
        for run in report["runs"]:
            assert len(run["trials"]) == 2
            for trial in run["trials"]:
                assert sorted(r["case"] for r in trial["requests"]) == list(range(len(cases)))
                for r in trial["requests"]:
                    task, _, label = cases[r["case"]]
                    assert task == r["task"]
                    assert r["correct"] == (r["ok"] and correct(r["output"], label))


def test_published_report_matches_traces():
    with (DATA / "summary.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    expected = 0
    for stage in ("tune", "validate", "load", "generation", "slots"):
        runs = read(DATA / f"{stage}.json")["runs"]
        group = [row for row in rows if row["stage"] == stage]
        assert len(group) == len(runs)
        for run, row in zip(runs, group):
            summary = summarize(run)
            expected += summary["samples"]
            if stage == "generation":
                assert summary["quality"] is None
                assert all(len(t["requests"]) >= summary["clients"] for t in run["trials"])
            for name, value in summary.items():
                if name != "task_accuracy":
                    assert row[name] == ("" if value is None else str(value))
    with (DATA / "requests.csv").open(encoding="utf-8") as f:
        assert sum(1 for _ in csv.DictReader(f)) == expected
