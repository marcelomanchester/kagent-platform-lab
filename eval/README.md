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

`make eval RUNS=3`, model `claude-haiku-5-5`, kagent 0.10.7, 2026-12-10:

| Scenario | Result | Latency | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| checkout-image-pull | PASS | 39.3s | 28,791 | 7,642 | 0.0067 |
| checkout-image-pull | PASS | 38.9s | 23,072 | 8,041 | 0.0063 |
| checkout-image-pull | PASS | 33.6s | 26,414 | 6,572 | 0.0059 |
| catalog-readiness-probe | PASS | 38.1s | 29,672 | 7,538 | 0.0067 |
| catalog-readiness-probe | PASS | 43.0s | 31,456 | 8,573 | 0.0074 |
| catalog-readiness-probe | PASS | 40.3s | 29,667 | 7,937 | 0.0069 |
| catalog-hardening | PASS | 56.6s | 50,710 | 11,429 | 0.0108 |
| catalog-hardening | PASS | 28.0s | 9,738 | 5,927 | 0.0039 |
| catalog-hardening | PASS | 55.3s | 28,232 | 11,101 | 0.0084 |

**Pass rate 9/9**, about $0.0070 per question. Every catalog answer recommended `runAsNonRoot` and `readOnlyRootFilesystem`, so the `if_mentioned` rules applied in all six catalog runs, and each paired them with `nginx-unprivileged` (port 8080) and `emptyDir` mounts.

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
