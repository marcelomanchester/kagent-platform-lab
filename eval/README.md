# Agent eval

`make eval` asks the `platform-coordinator` every question in [`scenarios.json`](scenarios.json) and scores the answers. It's how this repo measures agent quality instead of assuming it: every change to an agent, model or prompt should show its eval result in the PR.

## What a run checks

| Check | Fails when |
|---|---|
| Task state | The task doesn't reach `completed` (for example `failed`, or `input-required` because an agent asked a human) |
| Delegation | The coordinator didn't call every specialist in `expect_delegation` |
| Root cause | Any `expect_all` group has no match. Each group is a list of case-insensitive regexes; one match per group is enough |
| Forbidden content | Any `forbid` regex matches, such as recommending `nginx:latest` or claiming a fix was applied |
| Applicable advice | An `if_mentioned` rule's `pattern` matches but none of its `require_any` do, such as `runAsNonRoot` on nginx without an unprivileged image ([ADR-0007](../docs/adr/0007-grade-advice-with-conditional-checks.md)) |
| Session isolation | Two runs used the same specialist session, so context from one investigation leaked into the next |

It also reports **latency**, **input/output tokens** and **cost**. Tokens include the specialists' sessions, read from the kagent controller API, not just the coordinator. Cost uses the price of the model in `default-model-config`, from `pricing_usd_per_mtok`.

## Usage

```bash
make eval                               # every scenario once
make eval RUNS=3                        # repeat to measure flakiness
make eval ONLY=catalog-readiness-probe  # one scenario
```

Results are written to `eval/results/latest.json` (git-ignored), including each full answer. In GitHub Actions, run the **eval** workflow manually (Actions → eval → Run workflow). It needs an `ANTHROPIC_API_KEY` repository secret, and the scorecard appears in the job summary.

The grader has unit tests that need no cluster or key; CI runs them on every push:

```bash
python3 -m unittest discover -s scripts
```

## Adding a scenario

1. Add a workload to `demo/` that is broken in exactly **one** way, and document it in `demo/README.md`.
2. Add an entry to `scenarios.json`:
   - `question`: what an on-call engineer would ask
   - `expect_delegation`: specialists the coordinator must call
   - `expect_all`: one group per fact the answer must contain (the root cause, the evidence). Use alternatives in a group for different wordings, and word boundaries (`\\b80\\b`) where a short token could match inside a longer one
   - `forbid`: patterns that must never appear
   - `if_mentioned` (optional): rules of the form `{"pattern": …, "require_any": […]}`. When the answer recommends something that only works with a second change, the rule fails the run if that change is missing
3. Run `make eval ONLY=<id>` a few times. A good scenario passes when the answer is right, and fails when the root cause is wrong. Add a unit test in `scripts/test_eval.py` with one right and one wrong answer.

Why keyword checks instead of an LLM judge: see [ADR-0005](../docs/adr/0005-deterministic-eval-grading.md).

## Latest result

`make eval RUNS=3`, model `claude-haiku-5-5`, kagent 0.10.7, 2026-12-14:

| Scenario | Result | Latency | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| checkout-image-pull | PASS | 38.7s | 30,453 | 7,634 | 0.0069 |
| checkout-image-pull | PASS | 34.5s | 27,935 | 7,322 | 0.0065 |
| checkout-image-pull | PASS | 40.9s | 47,063 | 8,767 | 0.0091 |
| catalog-readiness-probe | PASS | 47.6s | 27,463 | 10,232 | 0.0079 |
| catalog-readiness-probe | PASS | 35.4s | 27,110 | 7,418 | 0.0064 |
| catalog-readiness-probe | PASS | 35.7s | 26,082 | 7,731 | 0.0065 |
| catalog-hardening | PASS | 28.9s | 9,880 | 6,747 | 0.0044 |
| catalog-hardening | PASS | 30.8s | 13,952 | 6,617 | 0.0047 |
| catalog-hardening | PASS | 32.5s | 10,312 | 7,462 | 0.0048 |
| orders-oomkilled | PASS | 40.2s | 33,998 | 8,118 | 0.0075 |
| orders-oomkilled | PASS | 44.2s | 37,987 | 9,375 | 0.0085 |
| orders-oomkilled | PASS | 43.3s | 47,206 | 8,774 | 0.0091 |
| payments-missing-secret | PASS | 45.8s | 63,915 | 9,701 | 0.0112 |
| payments-missing-secret | PASS | 37.0s | 32,133 | 7,683 | 0.0071 |
| payments-missing-secret | PASS | 44.0s | 33,078 | 9,393 | 0.0080 |
| search-pending | PASS | 36.2s | 29,450 | 6,918 | 0.0064 |
| search-pending | PASS | 41.6s | 35,159 | 9,038 | 0.0080 |
| search-pending | PASS | 35.5s | 32,295 | 7,308 | 0.0069 |
| inventory-selector-mismatch | PASS | 38.7s | 27,405 | 7,999 | 0.0067 |
| inventory-selector-mismatch | PASS | 38.5s | 26,472 | 7,864 | 0.0066 |
| inventory-selector-mismatch | PASS | 42.1s | 39,629 | 8,932 | 0.0084 |

**Pass rate 21/21**, median latency 38.7s, about $0.0072 per question. Of the six catalog answers, 6 mentioned `runAsNonRoot`, always with `nginx-unprivileged`, and 5 mentioned a read-only root filesystem, always with `emptyDir` mounts. So the `if_mentioned` rules were exercised, not skipped.

On a laptop, keep the machine awake during a run (on macOS, `caffeinate -i make eval` with the lid open). If it sleeps, model API calls drop and the latency numbers are meaningless.

## Comparing models

To compare models, run the eval once per model on the same cluster. Switch the model with `helm upgrade --reuse-values --set providers.anthropic.model=<model>` (this keeps the stored API key), restart the agent deployments, then run `make eval RUNS=3`. Add the model's prices to `pricing_usd_per_mtok` first.

| Model | Pass rate | Median latency | Input tokens (avg) | Output tokens (avg) | Cost per question (avg) |
|---|---|---|---|---|---|
| `claude-haiku-4-5` | 6/6 | 24.4s | 18,198 | 2,188 | $0.0291 |
| `claude-haiku-5-5` | 6/6 | 37.4s | 27,234 | 7,600 | $0.0065 |

Haiku 5.5 costs a tenth as much per token, but it writes about 3.5x more output, so it ends up about 4.5x cheaper per question, not 10x. Decision and trade-offs: [ADR-0006](../docs/adr/0006-default-model-haiku-5-5.md).

## Fresh evidence for every run

`make eval` restarts the demo workloads first (`make demo-fresh`). Kubernetes keeps events for about an hour, so on a lab that has been up for a while the original `ErrImagePull … not found` event is gone and only `BackOff` events remain. With that weaker evidence, one Haiku 5.5 run correctly refused to claim the tag doesn't exist, and the grader marked it as a failure. CI never saw this because it always starts a fresh cluster. Restarting the demo gives every run, local or in CI, the same evidence.

## What the eval caught on day one

The first repeated run (`RUNS=2`) passed every scenario, but input tokens grew with each run: 93k → 104k → 116k → 126k, while output stayed flat. Both specialists were reusing **one session across all investigations**, so each new question re-sent every earlier one. Cost grew without limit, and earlier answers could leak into later ones.

| | Input tokens per question | Cost per question |
|---|---|---|
| Before (shared specialist sessions) | 70k → 149k, still growing | $0.08 → $0.16 |
| After (`isolateSessions: true` on the coordinator's agent tools) | 14k–21k, flat | $0.02–0.03 |

The session-isolation check now fails any run that shares a specialist session with another run. It was verified red on the unfixed cluster and green after the fix.
