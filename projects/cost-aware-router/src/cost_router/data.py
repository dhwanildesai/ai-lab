"""Eval records (one task, both models' outcomes), JSONL I/O, and a simulated eval set."""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Outcome:
    correct: bool
    cost: float  # dollars for this one call
    confidence: float | None = None  # model's self-reported confidence, if any


@dataclass(frozen=True)
class Record:
    """One eval task, run on both the small and the large model."""

    id: str
    features: dict[str, str]  # things known *before* calling a model
    small: Outcome
    large: Outcome


def load_jsonl(path: Path) -> list[Record]:
    records = []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            records.append(
                Record(
                    id=str(raw["id"]),
                    features={k: str(v) for k, v in raw["features"].items()},
                    small=Outcome(**raw["small"]),
                    large=Outcome(**raw["large"]),
                )
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ValueError(f"{path}:{n}: bad record ({e})") from e
    return records


def dump_jsonl(records: Sequence[Record], path: Path) -> None:
    Path(path).write_text("".join(json.dumps(asdict(r)) + "\n" for r in records))


def split(records: Sequence[Record], seed: int) -> tuple[list[Record], list[Record], list[Record]]:
    """Shuffle into equal thirds: fit / calibrate the threshold / test."""
    shuffled = list(records)
    random.Random(seed).shuffle(shuffled)
    a, b = len(shuffled) // 3, 2 * len(shuffled) // 3
    return shuffled[:a], shuffled[a:b], shuffled[b:]


# Simulated world. Category -> (P(small correct), P(large correct), mean tokens).
# The numbers are made up to have a realistic *shape*: the small model is nearly as good on
# extraction-style work and much worse on multi-step reasoning. They describe no real model.
CATEGORIES = {
    "classify": (0.95, 0.96, 400),
    "extract": (0.92, 0.95, 900),
    "summarize": (0.86, 0.91, 1800),
    "code": (0.62, 0.86, 1500),
    "math": (0.45, 0.80, 700),
    "reasoning": (0.55, 0.83, 1100),
}
LONG_PENALTY = (0.10, 0.03)  # long inputs hurt the small model more
PRICE_PER_MTOK = {"small": 1.0, "large": 15.0}  # simulated prices, $ per million tokens
SHARED_DIFFICULTY = 0.7  # how often both models see the same latent difficulty draw


def simulate(n: int, seed: int) -> list[Record]:
    rng = random.Random(seed)
    names = sorted(CATEGORIES)
    records = []
    for i in range(n):
        cat = rng.choice(names)
        long = rng.random() < 0.3
        p_small, p_large, tokens = CATEGORIES[cat]
        if long:
            p_small, p_large, tokens = (
                p_small - LONG_PENALTY[0],
                p_large - LONG_PENALTY[1],
                tokens * 4,
            )
        tokens *= rng.uniform(0.6, 1.4)
        # Correlated errors: a hard task is usually hard for both models.
        u = rng.random()
        u_large = u if rng.random() < SHARED_DIFFICULTY else rng.random()
        small_ok, large_ok = u < p_small, u_large < p_large
        # Self-confidence is informative but noisy, and over-confident when wrong.
        conf = min(1.0, max(0.0, rng.gauss(0.82 if small_ok else 0.62, 0.15)))
        records.append(
            Record(
                id=f"t{i:05d}",
                features={"category": cat, "length": "long" if long else "short"},
                small=Outcome(small_ok, tokens * PRICE_PER_MTOK["small"] / 1e6, round(conf, 3)),
                large=Outcome(large_ok, tokens * PRICE_PER_MTOK["large"] / 1e6),
            )
        )
    return records
