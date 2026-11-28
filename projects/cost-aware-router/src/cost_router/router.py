"""Routing policies: a learned bucket router, a confidence cascade, and reference baselines."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .data import Record

Key = tuple[tuple[str, str], ...]


def bucket(rec: Record, keys: Sequence[str] | None = None) -> Key:
    feats = rec.features if keys is None else {k: rec.features.get(k, "") for k in keys}
    return tuple(sorted(feats.items()))


class BucketRouter:
    """Estimate, per feature bucket, how much accuracy is lost by sending a task to the small model.

    expected_loss = P(large correct) - P(small correct), each rate shrunk toward the global rate
    with `prior_strength` pseudo-observations so that a bucket seen 3 times cannot look perfect.
    Route small when expected_loss <= threshold. Unseen buckets get the global loss.
    """

    def __init__(self, keys: Sequence[str] | None = None, prior_strength: float = 5.0):
        self.keys = keys
        self.m = prior_strength
        self.loss: dict[Key, float] = {}
        self.default = 0.0

    def fit(self, records: Sequence[Record]) -> BucketRouter:
        if not records:
            raise ValueError("cannot fit on zero records")
        counts: dict[Key, list[int]] = defaultdict(lambda: [0, 0, 0])  # n, small_ok, large_ok
        for r in records:
            c = counts[bucket(r, self.keys)]
            c[0] += 1
            c[1] += r.small.correct
            c[2] += r.large.correct
        n = len(records)
        g_small = sum(r.small.correct for r in records) / n
        g_large = sum(r.large.correct for r in records) / n
        self.default = g_large - g_small
        self.loss = {
            k: (ok_l + self.m * g_large) / (cnt + self.m)
            - (ok_s + self.m * g_small) / (cnt + self.m)
            for k, (cnt, ok_s, ok_l) in counts.items()
        }
        return self

    def expected_loss(self, rec: Record) -> float:
        return self.loss.get(bucket(rec, self.keys), self.default)

    def thresholds(self) -> list[float]:
        """Every threshold that changes a decision, plus one that routes nothing small."""
        return [float("-inf")] + sorted(set(self.loss.values()) | {self.default})

    def policy(self, threshold: float) -> Callable[[Record], str]:
        return lambda r: "small" if self.expected_loss(r) <= threshold else "large"


@dataclass(frozen=True)
class Result:
    name: str
    accuracy: float
    cost: float  # mean $ per task
    small_share: float  # fraction of tasks answered by the small model


def run_policy(name: str, records: Sequence[Record], choose: Callable[[Record], str]) -> Result:
    picks = [choose(r) for r in records]
    outs = [r.small if p == "small" else r.large for r, p in zip(records, picks)]
    n = len(records)
    return Result(
        name,
        sum(o.correct for o in outs) / n,
        sum(o.cost for o in outs) / n,
        picks.count("small") / n,
    )


def run_cascade(name: str, records: Sequence[Record], tau: float) -> Result:
    """Always call small; escalate to large if its confidence < tau. Escalation pays for both."""
    n, ok, cost, kept = len(records), 0, 0.0, 0
    for r in records:
        if r.small.confidence is None:
            raise ValueError(f"record {r.id} has no small-model confidence; cascade needs it")
        cost += r.small.cost
        if r.small.confidence >= tau:
            ok += r.small.correct
            kept += 1
        else:
            ok += r.large.correct
            cost += r.large.cost
    return Result(name, ok / n, cost / n, kept / n)


def oracle(records: Sequence[Record]) -> Result:
    """Small whenever it is correct or the large model is wrong too: the best any router can do."""
    return run_policy(
        "oracle", records, lambda r: "small" if r.small.correct or not r.large.correct else "large"
    )


def random_mix(records: Sequence[Record], accuracy: float) -> Result:
    """Expected result of a random small/large split tuned to reach `accuracy`.

    This is the straight line between the two models: what you get for free, with no learning.
    A router is only worth having if it is cheaper than this at the same accuracy.
    """
    s = run_policy("", records, lambda r: "small")
    big = run_policy("", records, lambda r: "large")
    gap = big.accuracy - s.accuracy
    share = 0.0 if gap <= 0 else min(1.0, max(0.0, (big.accuracy - accuracy) / gap))
    return Result(
        "random mix (same acc)",
        share * s.accuracy + (1 - share) * big.accuracy,
        share * s.cost + (1 - share) * big.cost,
        share,
    )


def cheapest_within(results: Sequence[tuple[float, Result]], floor: float) -> tuple[float, Result]:
    """Among (param, result) pairs, the cheapest whose accuracy is >= floor."""
    ok = [pr for pr in results if pr[1].accuracy >= floor - 1e-12]
    if not ok:
        raise ValueError("no candidate meets the accuracy floor")
    return min(ok, key=lambda pr: (pr[1].cost, -pr[1].accuracy))
