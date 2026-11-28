"""Fit on one third, pick thresholds on the next, report on the last third."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import mean

from .data import Record, simulate, split
from .router import (
    BucketRouter,
    Result,
    cheapest_within,
    oracle,
    random_mix,
    run_cascade,
    run_policy,
)


@dataclass(frozen=True)
class Comparison:
    test: list[Result]
    router_threshold: float
    router_on_calib: Result  # the same router scored on the data that picked its threshold
    large_test_accuracy: float
    large_calib_accuracy: float
    epsilon: float


def _by_name(c: Comparison, name: str) -> Result:
    """Test-split result by policy name; the cascade's name carries its tau, so match the prefix."""
    return next(r for r in c.test if r.name.split(" (tau")[0] == name)


def _router(c: Comparison) -> Result:
    return _by_name(c, "router")


def compare(
    records: Sequence[Record], seed: int, epsilon: float, keys: Sequence[str] | None = None
) -> Comparison:
    fit, calib, test = split(records, seed)
    if not (fit and calib and test):
        raise ValueError("need at least 3 records")
    router = BucketRouter(keys).fit(fit)
    large_calib = run_policy("", calib, lambda r: "large").accuracy
    floor = large_calib - epsilon

    thr, on_calib = cheapest_within(
        [(t, run_policy("router", calib, router.policy(t))) for t in router.thresholds()], floor
    )
    small_only = run_policy("always small", test, lambda r: "small")
    large_only = run_policy("always large", test, lambda r: "large")
    routed = run_policy("router", test, router.policy(thr))
    results = [small_only, large_only, routed, random_mix(test, routed.accuracy)]

    if all(r.small.confidence is not None for r in records):
        taus = [i / 100 for i in range(101)] + [float("inf")]  # 0.01 grid; inf = always escalate
        tau, _ = cheapest_within([(t, run_cascade("", calib, t)) for t in taus], floor)
        results.append(run_cascade(f"cascade (tau={tau:.2f})", test, tau))
    results.append(oracle(test))
    return Comparison(results, thr, on_calib, large_only.accuracy, large_calib, epsilon)


def savings(c: Comparison, name: str = "router") -> float:
    """Fraction of the always-large bill saved by the named policy."""
    return 1 - _by_name(c, name).cost / _by_name(c, "always large").cost


@dataclass(frozen=True)
class Sweep:
    seeds: int
    target_met: int  # seeds where test accuracy >= always-large test accuracy - epsilon
    mean_shortfall: float  # mean (large acc - router acc) on test, in accuracy points
    mean_calib_shortfall: float  # same, measured on the calibration split (in-sample)
    mean_savings: float
    mean_random_savings: float  # random mix at the router's test accuracy
    mean_cascade_savings: float
    cascade_target_met: int
    mean_cascade_shortfall: float


def sweep(n: int, seeds: int, epsilon: float) -> Sweep:
    """New simulated eval set per seed: how often does the calibrated quality target hold?"""
    runs = [compare(simulate(n, seed=s), seed=s, epsilon=epsilon) for s in range(seeds)]
    short = [c.large_test_accuracy - _router(c).accuracy for c in runs]
    calib_short = [c.large_calib_accuracy - c.router_on_calib.accuracy for c in runs]
    casc = [c.large_test_accuracy - _by_name(c, "cascade").accuracy for c in runs]
    return Sweep(
        seeds,
        sum(g <= epsilon + 1e-12 for g in short),
        100 * mean(short),
        100 * mean(calib_short),
        mean(savings(c) for c in runs),
        mean(savings(c, "random mix (same acc)") for c in runs),
        mean(savings(c, "cascade") for c in runs),
        sum(g <= epsilon + 1e-12 for g in casc),
        100 * mean(casc),
    )


def table(c: Comparison) -> str:
    base = next(r for r in c.test if r.name == "always large")
    lines = [f"{'policy':<24}{'accuracy':>9}{'$/1k tasks':>12}{'% small':>9}{'saved':>8}"]
    for r in c.test:
        lines.append(
            f"{r.name:<24}{r.accuracy:>9.1%}{1000 * r.cost:>12.3f}{r.small_share:>9.0%}"
            f"{1 - r.cost / base.cost:>8.0%}"
        )
    return "\n".join(lines)
