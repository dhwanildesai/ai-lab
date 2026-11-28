# cost-aware-router

> Learn from eval results when a small model is good enough, pick the routing threshold on held-out
> data to meet a quality target, and report $/task vs. accuracy against honest baselines.

**Every number below is from a simulated eval set.** No live model was run for this project. The
code takes real eval results through `--data` (JSONL, format below), but that path has only been
tested on simulated data written to JSONL and read back. The simulated world's accuracies, prices
and confidence noise are made up. They give the problem a realistic *shape*. They say nothing about
any real model.

## Hypothesis
1. A router learned from per-task eval results (which tasks the small model got right) saves money
   at a fixed quality target, compared with the free baseline: a random small/large split tuned to
   the same accuracy.
2. A quality target ("lose at most ε accuracy points vs. always-large") that is met on the data
   used to pick the threshold will be missed on fresh data more often than people assume. The
   in-sample number is optimistic.

## Design
```
eval results (task features, small/large correct?, cost, small confidence)
      │ shuffle into thirds
      ├─ fit ──────► BucketRouter: per-bucket expected loss = P(large ok) - P(small ok), shrunk
      ├─ calibrate ► cheapest threshold whose accuracy >= always-large - ε  (also: cascade tau)
      └─ test ─────► accuracy, $/task, % small, saved — for every policy
```
- **Router.** Buckets tasks by features known *before* any call (here `category` x `length`).
  It scores each bucket by expected accuracy lost when the small model answers, and routes small if
  that loss is at or under a threshold. Each bucket's rates are shrunk toward the global rate with 5
  pseudo-observations, so a bucket seen twice and right twice does not look free.
- **Thresholds are picked on a separate split** from the one the bucket stats were fit on, and
  scored on a third. The demo prints both the calibration-split shortfall and the test-split
  shortfall, so the optimism is visible.
- **Baselines.**
  `always small`/`always large`; `random mix (same acc)`, the straight line between the two at the
  router's test accuracy, which shows what routing buys over doing nothing clever; `oracle`, small
  whenever it is right or both are wrong, the ceiling for any router; and a **cascade**: always call
  small, escalate if its self-reported confidence < τ. An escalation pays for both calls.
- **Tradeoff: buckets, not a classifier.** A lookup table is auditable ("math/long → large") and
  needs a few hundred evals. It cannot tell two tasks apart inside one bucket. That is why the
  per-task cascade can beat it, if per-task confidence is any good.
- **Tradeoff: loss, not loss per dollar.** The router ranks buckets by accuracy loss alone and
  ignores that long tasks save more money. Ranking by loss per dollar saved would be a better
  knapsack, and is left for next time.
- **Simulated world** (`data.py`): six categories, with small/large accuracy from 95/96%
  (classify) down to 45/80% (math). Long inputs cost the small model 10 points and the large 3.
  Errors are correlated (70% shared difficulty draw). Prices are 1 vs. 15 $/Mtok. Small-model
  confidence is N(0.82, 0.15) when right and N(0.62, 0.15) when wrong.

## Results
Simulated. `python examples/demo.py` (Python 3.9, about 10 s), real output:

```console
3000 tasks (simulated); fit/calibrate/test thirds; epsilon=1.0%
held-out test split, 1000 tasks:

policy                   accuracy  $/1k tasks  % small   saved
always small                70.5%       2.012     100%     93%
always large                87.9%      30.182       0%      0%
router                      87.0%      25.333      29%     16%
random mix (same acc)       87.0%      28.725       5%      5%
cascade (tau=0.81)          86.6%      21.648      41%     28%
oracle                      89.8%       8.522      81%     72%

router: 16% cheaper than always-large, +0.9 pts accuracy shortfall on test (calibration split said +0.7)
oracle would save 72% at 89.8% accuracy

sweep: 50 fresh simulated eval sets per row (n=3000 each), means
 epsilon  target met  calib short  test short  router saves  random saves  cascade met  casc short  cascade saves
      0%       40/50     -0.02pts    +0.11pts          1.8%          0.6%        23/50    +0.09pts          15.3%
      1%       35/50     +0.67pts    +0.85pts         13.3%          4.5%        28/50    +1.04pts          31.5%
      2%       32/50     +1.60pts    +1.79pts         28.7%          9.2%        29/50    +2.01pts          40.1%
      5%       41/50     +3.55pts    +3.59pts         48.6%         18.4%        31/50    +4.73pts          56.7%
```
"short" = always-large accuracy minus policy accuracy, in points. "target met" = seeds where the test
shortfall was <= ε. "random saves" = savings of a random split at the router's test accuracy.

What this shows (all simulated):
- **Learning helps: 2.6–3.1x over random.** At every ε the router saves 2.6–3.1x what a random
  split saves at the same accuracy (13.3% vs. 4.5% at ε=1%, 48.6% vs. 18.4% at ε=5%).
- **It captures little of what is possible at tight targets.** At ε=1% on seed 0 the router saves
  16%, while the oracle would save 72% *and* be more accurate. By construction of the simulation,
  everything inside a bucket looks the same to the router: the small model gets most "math" tasks
  wrong but not all of them, and a bucket table cannot tell which ones it gets right. (I did not
  measure how much of the gap that accounts for.)
- **A target met in-sample is missed out-of-sample 18–36% of the time.** The threshold always meets
  ε on the calibration split, by construction. On fresh test data it met ε in only 32–41 of 50
  seeds, and the mean test shortfall is above the calibration one at every ε. With 1,000
  calibration tasks, a 1-point target is inside sampling noise (one binomial SE at 88% is about 1
  point). The ε you set is not the ε you get unless you add a margin or calibrate on far more data.
- **The cascade saves more but misses its target more.** It saves 15–57% vs. the router's 2–49%,
  but met ε in only 23–31 of 50 seeds, and at ε=5% it fell 4.73 points short on average. Its edge
  comes from per-task confidence, and the size of that signal (a 0.2 gap in mean confidence) was
  chosen by me. On a real model that is poorly calibrated, the cascade could be worse than the
  router.

## Failure modes
- **No real model, no real prices.** The categories, accuracies, correlation, token counts, prices
  and confidence distribution are all invented. The router-vs-random and in-sample-vs-held-out
  results are about the *method* and should carry over in shape. The cascade-vs-router ordering
  depends almost entirely on the made-up confidence signal and may not carry over.
- **The quality target is not a guarantee.** It is a point estimate on one calibration split, with
  no confidence bound. The sweep shows it fails often. A real deployment would need a margin, e.g.
  pick the threshold against a lower confidence bound on accuracy.
- **Two models only**, with binary correctness. No graded quality, no latency, no third tier.
- **Features must be known before the call**, and are categorical. Raw prompt text or embeddings
  are out of scope, and continuous features have to be bucketed first.
- **Distribution shift is not modeled.** Fit, calibration and test are i.i.d. thirds of one set.
  Production traffic whose category mix drifts would break the threshold choice in ways this does
  not measure.
- **The cascade's cost model assumes the small call's full cost is paid before escalating**, and it
  ignores the added latency of two sequential calls.
- **The "oracle" needs both models' answers** to every task. It is a ceiling, not a policy.

## Run it
```bash
python examples/demo.py                          # simulated, offline
python examples/demo.py --epsilon 0.02 --seed 3  # another target / split
python examples/demo.py --dump evals.jsonl       # write the simulated set to see the format
python examples/demo.py --data my_evals.jsonl    # your own eval results (no sweep)
pip install pytest && pytest
```
Each `--data` line is one task run on both models (wrapped here; one line per task in the file):
```json
{"id": "t1", "features": {"category": "math", "length": "short"},
 "small": {"correct": false, "cost": 0.0007, "confidence": 0.55},
 "large": {"correct": true, "cost": 0.0105, "confidence": null}}
```
`confidence` on the small model is optional. Without it the cascade row is skipped.
