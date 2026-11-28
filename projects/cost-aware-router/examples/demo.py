"""Compare routing policies on a simulated eval set, or on your own JSONL eval results (--data)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # run without installing

from cost_router.data import dump_jsonl, load_jsonl, simulate
from cost_router.experiment import compare, savings, sweep, table


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, help="JSONL eval results (see README for the format)")
    p.add_argument("--n", type=int, default=3000, help="simulated tasks")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--epsilon", type=float, default=0.01, help="allowed accuracy drop vs large")
    p.add_argument("--seeds", type=int, default=50, help="seeds for the simulated sweep")
    p.add_argument("--dump", type=Path, help="write the simulated eval set as JSONL and exit")
    a = p.parse_args()
    if a.n < 3 or a.seeds < 1 or not 0 <= a.epsilon < 1:
        p.error("need --n >= 3, --seeds >= 1, 0 <= --epsilon < 1")

    records = load_jsonl(a.data) if a.data else simulate(a.n, a.seed)
    if a.dump:
        dump_jsonl(records, a.dump)
        return
    label = str(a.data) if a.data else "simulated"
    c = compare(records, a.seed, a.epsilon)
    print(f"{len(records)} tasks ({label}); fit/calibrate/test thirds; epsilon={a.epsilon:.1%}")
    print(f"held-out test split, {len(records) - 2 * (len(records) // 3)} tasks:\n")
    print(table(c))
    router = next(r for r in c.test if r.name == "router")
    orc = next(r for r in c.test if r.name == "oracle")
    print(
        f"\nrouter: {savings(c):.0%} cheaper than always-large, "
        f"{100 * (c.large_test_accuracy - router.accuracy):+.1f} pts accuracy shortfall on test "
        f"(calibration split said {100 * (c.large_calib_accuracy - c.router_on_calib.accuracy):+.1f})"
    )
    print(f"oracle would save {savings(c, 'oracle'):.0%} at {orc.accuracy:.1%} accuracy")

    if not a.data:
        print(f"\nsweep: {a.seeds} fresh simulated eval sets per row (n={a.n} each), means")
        print(
            f"{'epsilon':>8}{'target met':>12}{'calib short':>13}{'test short':>12}"
            f"{'router saves':>14}{'random saves':>14}{'cascade met':>13}{'casc short':>12}"
            f"{'cascade saves':>15}"
        )
        for eps in sorted({0.0, 0.01, 0.02, 0.05, a.epsilon}):
            s = sweep(a.n, a.seeds, eps)
            print(
                f"{eps:>8.0%}{f'{s.target_met}/{s.seeds}':>12}{s.mean_calib_shortfall:>+10.2f}pts"
                f"{s.mean_shortfall:>+9.2f}pts{s.mean_savings:>14.1%}{s.mean_random_savings:>14.1%}"
                f"{f'{s.cascade_target_met}/{s.seeds}':>13}{s.mean_cascade_shortfall:>+9.2f}pts"
                f"{s.mean_cascade_savings:>15.1%}"
            )


if __name__ == "__main__":
    main()
