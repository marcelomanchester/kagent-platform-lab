# Agent eval

`make eval` asks the `platform-coordinator` every question in [`scenarios.json`](scenarios.json) and scores the answers. It's how this repo measures agent quality instead of assuming it: every change to an agent, model or prompt should show its eval result in the PR.

## What a run checks

| Check | Fails when |
|---|---|
| Task state | The task doesn't reach `completed` (for example `failed`, or `input-required` because an agent asked a human) |
| Delegation | The coordinator didn't call every specialist in `expect_delegation` |
| Root cause | Any `expect_all` group has no match. Each group is a list of case-insensitive regexes; one match per group is enough |
| Forbidden content | Any `forbid` regex matches, such as recommending `nginx:latest` or claiming a fix was applied |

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
3. Run `make eval ONLY=<id>` a few times. A good scenario passes when the answer is right, and fails when the root cause is wrong. Add a unit test in `scripts/test_eval.py` with one right and one wrong answer.

Why keyword checks instead of an LLM judge: see [ADR-0005](../docs/adr/0005-deterministic-eval-grading.md).

## Latest result

| Scenario | Result | Latency | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| checkout-image-pull | PASS | 26.9s | 70,675 | 2,234 | 0.0818 |
| catalog-readiness-probe | PASS | 19.0s | 80,410 | 2,403 | 0.0924 |

Model `claude-haiku-4-5`, kagent 0.10.7, 2026-12-07. **Pass rate 2/2.** Most input tokens come from the specialists: each of their model calls re-sends about 13–15k tokens of context. See #4 for the cheaper model.
