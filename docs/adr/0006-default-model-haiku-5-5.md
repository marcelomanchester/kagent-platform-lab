# ADR-0006: Use claude-haiku-5-5 as the default model

- Status: Accepted
- Date: 2026-12-09

## Context

Every agent uses the `default-model-config` ModelConfig that the kagent chart creates. The chart default for Anthropic is `claude-haiku-4-5` (USD 1 / 5 per million input / output tokens). `claude-haiku-5-5` costs a tenth as much per token (USD 0.10 / 0.50). Issue #4 asks whether the lab can switch without losing quality, decided by the eval ([ADR-0005](0005-deterministic-eval-grading.md)) and not by the price list.

## Decision

Set `providers.anthropic.model: claude-haiku-5-5` in `platform/kagent/values.yaml`.

Evidence: `make eval RUNS=3` on both models, same cluster, same agents, kagent 0.10.7, with the demo restarted before each run so both models see the same evidence:

| Model | Pass rate | Median latency | Input tokens (avg) | Output tokens (avg) | Cost per question (avg) |
|---|---|---|---|---|---|
| `claude-haiku-4-5` | 6/6 | 24.4s | 18,198 | 2,188 | $0.0291 |
| `claude-haiku-5-5` | 6/6 | 37.4s | 27,234 | 7,600 | $0.0065 |

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **`claude-haiku-5-5`** | Same pass rate; about 4.5x cheaper per question | About 1.5x slower; writes about 3.5x more output tokens, so the saving is smaller than the 10x price gap |
| `claude-haiku-4-5` (chart default) | Fastest; shortest answers | 4.5x the cost per question |
| A larger model (Sonnet, Opus) | Better on harder, multi-step cases | Several times the cost; the two current scenarios don't need it |

## Consequences

- Cost per question drops from about $0.03 to about $0.0065. A full `make eval RUNS=3` costs about $0.04.
- Answers take longer and are longer. Acceptable for an investigation that a person reads, but not for a latency-sensitive path. If answer length becomes a problem, cap it in the system messages and measure again with the eval.
- The price per model lives in `eval/scenarios.json` (`pricing_usd_per_mtok`). A new model needs its prices there, or the eval can't report its cost.
- Revisit when per-agent models land (#15): the coordinator may need a stronger model than the specialists, and the eval will show it.
