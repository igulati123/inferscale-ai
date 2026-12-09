from inferscale.optimize import recommend, summarize


def sample():
    row = dict(tokens=4, ok=True, correct=True, ttft_ms=10, latency_ms=100, tpot_ms=30, task="test")
    return {"meta":{"cpu":"cpu", "workload":"suite"}, "runs":[{
        "config":{"clients":1}, "trials":[{"elapsed_s":2, "peak_mib":100, "requests":[row]}]}]}


def test_feasibility():
    report = sample()
    assert recommend(report, 1, 10, 100, 1)["winner"]["tok_s"] == 2
    for constraints in [(2,10,100,1), (1,9,100,1), (1,10,99,1)]:
        assert recommend(report, *constraints)["winner"] is None
    report["runs"][0]["trials"][0]["peak_mib"] = None
    assert recommend(report, 1, 10, 100, 1)["winner"] is None


def test_failed_requests_count_against_quality_and_reliability():
    run = sample()["runs"][0]
    run["trials"][0]["requests"].append(dict(ok=False, correct=False, task="test"))
    row = summarize(run)
    assert row["quality"] == row["error_rate"] == .5
