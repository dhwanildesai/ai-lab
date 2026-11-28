# ai-lab

Small, rigorous experiments in AI agents and LLM infrastructure. Each project in `projects/` is self-contained and follows the same shape:

| Section | Question it answers |
|---|---|
| **Hypothesis** | What am I testing? |
| **Design** | Architecture and the tradeoffs I chose |
| **Results** | What I measured (evals, latency, cost) |
| **Failure modes** | Where it breaks, honestly |
| **Run it** | One command to reproduce |

## Projects
<!-- INDEX:START -->
| Project | Claim |
|---|---|
| [flight-recorder](projects/flight-recorder) ([live demo](https://dhwanildesai.github.io/ai-lab/flight-recorder/)) | Record/replay and diff LLM agent runs deterministically, offline |
| [tool-description-fuzzer](projects/tool-description-fuzzer) | Wording shifts tool-selection accuracy by up to 31 points on simulated selectors, but not at all on Claude Haiku 5.5 (768 real calls; ceiling effect) |
| [injection-canary-harness](projects/injection-canary-harness) | Split canaries score obedience without a judge; literal canaries flag a quote-only agent as 100% compromised. Plan-then-execute blocks injected tool calls but not injected answer text (simulated agents) |
| [cost-aware-router](projects/cost-aware-router) | A router learned from eval results saves 2.6–3.1x what a random small/large split saves at equal accuracy, but a quality target met on the calibration split held on fresh data in only 32–41 of 50 seeds (simulated eval sets) |
<!-- INDEX:END -->

## Conventions
- Python 3.12, `uv`, `ruff`, `pytest`, type hints required.
- Every project ships with tests and passes CI before merge.
- No secrets in the repo. Config via env vars; see each `.env.example`.
- Start a new project: `make new name=my-idea`.
