from __future__ import annotations

import pytest
from cost_router.data import Outcome, Record, dump_jsonl, load_jsonl, simulate, split
from cost_router.experiment import compare, savings, sweep
from cost_router.router import (
    BucketRouter,
    cheapest_within,
    oracle,
    random_mix,
    run_cascade,
    run_policy,
)


def rec(i, cat, s_ok, l_ok, s_cost=1.0, l_cost=10.0, conf=None):
    return Record(f"r{i}", {"category": cat}, Outcome(s_ok, s_cost, conf), Outcome(l_ok, l_cost))


def test_simulation_is_deterministic_and_round_trips(tmp_path):
    a, b = simulate(200, seed=7), simulate(200, seed=7)
    assert a == b and a != simulate(200, seed=8)
    path = tmp_path / "evals.jsonl"
    dump_jsonl(a, path)
    assert load_jsonl(path) == a


def test_load_rejects_bad_lines_with_location(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"id": 1, "features": {}}\n')
    with pytest.raises(ValueError, match="bad.jsonl:1"):
        load_jsonl(path)


def test_split_is_a_partition():
    records = simulate(100, seed=0)
    parts = split(records, seed=3)
    assert sorted(r.id for p in parts for r in p) == sorted(r.id for r in records)
    assert [len(p) for p in parts] == [33, 33, 34]


def test_router_learns_which_bucket_is_safe():
    easy = [rec(i, "easy", True, True) for i in range(50)]
    hard = [rec(i, "hard", i % 2 == 0, True) for i in range(50)]
    router = BucketRouter(prior_strength=0).fit(easy + hard)
    assert router.expected_loss(easy[0]) == pytest.approx(0.0)
    assert router.expected_loss(hard[0]) == pytest.approx(0.5)
    choose = router.policy(0.1)
    assert choose(easy[0]) == "small" and choose(hard[0]) == "large"


def test_shrinkage_keeps_a_tiny_bucket_from_looking_perfect():
    bulk = [rec(i, "bulk", i % 2 == 0, True) for i in range(100)]  # global loss 0.5
    lucky = [rec(i, "lucky", True, True) for i in range(2)]  # 2/2 by luck
    raw = BucketRouter(prior_strength=0).fit(bulk + lucky)
    shrunk = BucketRouter(prior_strength=5).fit(bulk + lucky)
    assert raw.expected_loss(lucky[0]) == 0.0
    assert 0.3 < shrunk.expected_loss(lucky[0]) < 0.5


def test_unseen_bucket_gets_global_loss():
    router = BucketRouter().fit([rec(0, "a", False, True), rec(1, "a", True, True)])
    assert router.expected_loss(rec(9, "never-seen", True, True)) == pytest.approx(0.5)


def test_policy_metrics_and_cascade_cost_both_calls():
    rs = [rec(0, "x", True, True, conf=0.9), rec(1, "x", False, True, conf=0.2)]
    small = run_policy("s", rs, lambda r: "small")
    assert (small.accuracy, small.cost, small.small_share) == (0.5, 1.0, 1.0)
    casc = run_cascade("c", rs, tau=0.5)
    assert casc.accuracy == 1.0
    assert casc.cost == pytest.approx((1 + (1 + 10)) / 2)  # escalation pays small + large
    assert casc.small_share == 0.5
    with pytest.raises(ValueError, match="confidence"):
        run_cascade("c", [rec(0, "x", True, True)], tau=0.5)


def test_oracle_and_random_mix_bounds():
    rs = simulate(600, seed=1)
    big = run_policy("", rs, lambda r: "large")
    small = run_policy("", rs, lambda r: "small")
    orc = oracle(rs)
    assert orc.accuracy >= big.accuracy and orc.cost <= big.cost
    mid = (big.accuracy + small.accuracy) / 2
    mix = random_mix(rs, mid)
    assert mix.accuracy == pytest.approx(mid)
    assert mix.cost == pytest.approx((big.cost + small.cost) / 2)
    assert random_mix(rs, 1.0).cost == pytest.approx(big.cost)


def test_cheapest_within_respects_floor():
    a = run_policy("a", [rec(0, "x", True, True)], lambda r: "large")
    b = run_policy("b", [rec(0, "x", False, True)], lambda r: "small")
    assert cheapest_within([(1, a), (2, b)], floor=0.9)[0] == 1
    assert cheapest_within([(1, a), (2, b)], floor=0.0)[0] == 2
    with pytest.raises(ValueError):
        cheapest_within([(2, b)], floor=0.5)


def test_threshold_meets_target_on_the_data_that_chose_it():
    c = compare(simulate(1500, seed=4), seed=4, epsilon=0.02)
    assert c.large_calib_accuracy - c.router_on_calib.accuracy <= 0.02 + 1e-12
    assert 0 <= savings(c) <= savings(c, "oracle")


def test_router_beats_random_mix_at_equal_accuracy_in_simulation():
    s = sweep(1500, seeds=5, epsilon=0.02)
    assert s.mean_savings > s.mean_random_savings
    assert 0 <= s.target_met <= 5 and 0 <= s.cascade_target_met <= 5


def test_records_without_confidence_skip_the_cascade():
    rs = [
        Record(r.id, r.features, Outcome(r.small.correct, r.small.cost), r.large)
        for r in simulate(300, seed=2)
    ]
    names = [r.name for r in compare(rs, seed=0, epsilon=0.01).test]
    assert not any(n.startswith("cascade") for n in names)
    assert "router" in names and "oracle" in names
