# ADR-0005: Grade agent evals with deterministic checks first

- Status: Accepted
- Date: 2026-12-07

## Context

Agent answers change from run to run, so "it worked when I tried it" says little. The lab needs a repeatable score for every change to agents, prompts or models (issue #3). The scenarios have a known, single root cause each, because every demo workload is broken in exactly one documented way.

## Decision

Grade each run with deterministic checks:

- the task state (`completed`)
- the delegations the coordinator made
- `expect_all` regex groups for the facts the answer must contain
- `forbid` regexes for content that must never appear

The grader is plain Python with unit tests, so it runs in CI without a cluster or an API key. Latency, tokens and cost are reported alongside the pass/fail result.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Deterministic checks** | Free, fast, reproducible, unit-testable; failures say exactly what was missing | Can miss a correct answer worded in an unexpected way; can't judge advice quality |
| LLM-as-judge | Handles any wording; can score quality of recommendations | Costs tokens; the judge itself is non-deterministic and needs its own evaluation |
| Manual review | Most accurate | Doesn't scale; no score to compare across PRs |

## Consequences

- Scenarios must have a clear, checkable root cause. That's already the rule for `demo/` workloads.
- Wording alternatives go into the regex groups; unit tests cover one right and one wrong answer per scenario.
- Revisit when we need to grade advice quality, for example the hardening advice in #5. An LLM judge could then score that part only, next to these checks.
