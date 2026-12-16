from inferscale.structured import task_options


def test_polarity_allows_both_labels():
    options = task_options("polarity", "I enjoyed the workshop.")
    assert '"positive" | "negative"' in options["grammar"]


def test_extraction_includes_distractors():
    options = task_options("extraction", "The train leaves Bristol for Leeds.")
    for word in ("train", "Bristol", "Leeds"):
        assert f'"{word}"' in options["grammar"]
    assert '"Oxford"' not in options["grammar"]

def test_confirmation_reports_use_same_unseen_prompts_and_scoring():
    import json
    from pathlib import Path

    from inferscale.workload import CASES, correct

    root = Path(__file__).resolve().parents[1]
    cases = json.loads((root / "inferscale/confirmation.json").read_text())
    earlier = json.loads((root / "inferscale/holdout.json").read_text()) + list(CASES)
    prompts = {row[1] for row in cases}
    assert len(cases) == len(prompts) == 64
    assert prompts.isdisjoint(row[1] for row in earlier)
    configs = []
    for mode in ("plain", "structured"):
        report = json.loads((root / f"benchmarks/confirmation-{mode}.json").read_text())
        assert report["meta"]["structured"] == (mode == "structured")
        run, = report["runs"]
        configs.append(run["config"])
        assert len(run["trials"]) == 2
        for trial in run["trials"]:
            assert sorted(row["case"] for row in trial["requests"]) == list(range(64))
            for row in trial["requests"]:
                task, _, answer = cases[row["case"]]
                assert row["task"] == task
                assert row["correct"] == (row["ok"] and correct(row["output"], answer))
    assert configs[0] == configs[1]
