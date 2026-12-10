"""Check the archived evaluation can be traced to the frozen selection and labels."""
import hashlib
import json
from pathlib import Path

from inferscale.optimize import recommend
from inferscale.workload import CASES, correct

ROOT = Path(__file__).resolve().parents[1]


def test_heldout_evaluation():
    cases = json.loads((ROOT / "inferscale/holdout.json").read_text())
    prompts = {prompt for _, prompt, _ in cases}
    assert len(prompts) == len(cases) == 64
    assert prompts.isdisjoint(prompt for _, prompt, _ in CASES)
    development = json.loads((ROOT / "benchmarks/local.json").read_text())
    selected = recommend(development, 4, 1000, 600, .8)["winner"]
    report = json.loads((ROOT / "benchmarks/heldout.json").read_text())
    assert report["meta"]["workload"] == hashlib.sha256(repr(cases).encode()).hexdigest()
    run, = report["runs"]
    for key, value in run["config"].items():
        assert value == selected[key]
    for trial in run["trials"]:
        rows = trial["requests"]
        assert sorted(row["case"] for row in rows) == list(range(len(cases)))
        for row in rows:
            task, _, answer = cases[row["case"]]
            assert row["task"] == task
            assert row["correct"] == (row["ok"] and correct(row["output"], answer))
