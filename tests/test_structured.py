from inferscale.structured import task_options


def test_polarity_allows_both_labels():
    options = task_options("polarity", "I enjoyed the workshop.")
    assert '"positive" | "negative"' in options["grammar"]


def test_extraction_includes_distractors():
    options = task_options("extraction", "The train leaves Bristol for Leeds.")
    for word in ("train", "Bristol", "Leeds"):
        assert f'"{word}"' in options["grammar"]
    assert '"Oxford"' not in options["grammar"]
