# Agent eval

`make eval` asks the `platform-coordinator` every question in [`scenarios.json`](scenarios.json) and scores the answers. It's how this repo measures agent quality instead of assuming it: every change to an agent, model or prompt should show its eval result in the PR.

## What a run checks

| Check | Fails when |
|---|---|
| Task state | The task doesn't reach `completed` (for example `failed`, or `input-required` because an agent asked a human) |
| Delegation | The coordinator didn't call every specialist in `expect_delegation` |
| Root cause | Any `expect_all` group has no match. Each group is a list of case-insensitive regexes; one match per group is enough |
| Forbidden content | Any `forbid` regex matches, such as recommending `nginx:latest` or claiming a fix was applied |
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
3. Run `make eval ONLY=<id>` a few times. A good scenario passes when the answer is right, and fails when the root cause is wrong. Add a unit test in `scripts/test_eval.py` with one right and one wrong answer.

Why keyword checks instead of an LLM judge: see [ADR-0005](../docs/adr/0005-deterministic-eval-grading.md).

## Latest result

`make eval RUNS=2`, model `claude-haiku-4-5`, kagent 0.10.7, 2026-12-07:

| Scenario | Result | Latency | Input tokens | Output tokens | Cost (USD) |
|---|---|---|---|---|---|
| checkout-image-pull | PASS | 26.6s | 20,722 | 2,288 | 0.0322 |
| checkout-image-pull | PASS | 25.5s | 15,670 | 2,373 | 0.0275 |
| catalog-readiness-probe | PASS | 15.9s | 13,573 | 1,969 | 0.0234 |
| catalog-readiness-probe | PASS | 16.7s | 19,481 | 2,173 | 0.0303 |

**Pass rate 4/4**, about $0.03 per question.

## What the eval caught on day one

The first repeated run (`RUNS=2`) passed every scenario, but input tokens grew with each run: 93k → 104k → 116k → 126k, while output stayed flat. Both specialists were reusing **one session across all investigations**, so each new question re-sent every earlier one. Cost grew without limit, and earlier answers could leak into later ones.

| | Input tokens per question | Cost per question |
|---|---|---|
| Before (shared specialist sessions) | 70k → 149k, still growing | $0.08 → $0.16 |
| After (`isolateSessions: true` on the coordinator's agent tools) | 14k–21k, flat | $0.02–0.03 |

The session-isolation check now fails any run that shares a specialist session with another run. It was verified red on the unfixed cluster and green after the fix.
