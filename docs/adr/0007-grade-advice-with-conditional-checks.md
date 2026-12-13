# ADR-0007: Grade advice with conditional deterministic checks, not an LLM judge

- Status: Proposed
- Date: 2026-12-10

## Context

The manifest reviewer recommended `runAsNonRoot` and `readOnlyRootFilesystem` for stock `nginx` (issue #5). Stock nginx runs as root and writes to root-owned `/var/cache/nginx` and `/var/run`, so either setting alone stops the pod from starting. The advice was plausible but not applicable. The eval passed anyway: its checks only look for facts in the answer, not for whether advice would work. [ADR-0005](0005-deterministic-eval-grading.md) named this case as the trigger to revisit grading, possibly with an LLM judge for advice quality.

## Decision

Add one deterministic check type instead of an LLM judge: `if_mentioned` rules in `eval/scenarios.json`. Each rule has a `pattern` and a `require_any` list; when the answer matches the pattern, it must also match one of `require_any`. For nginx: `runAsNonRoot` requires `unprivileged` (the `nginxinc/nginx-unprivileged` image), and `readOnlyRootFilesystem` requires `emptyDir`. A new `catalog-hardening` scenario asks for hardening directly, so the rules can't pass just because the answer skipped security. The reviewer's system message now states these image constraints.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Conditional regex rules** | Free, reproducible, unit-tested; same grader and CI as ADR-0005; the failure message names the missing change | Only covers pitfalls we already know and can name; wording must match |
| LLM-as-judge for advice | Can judge any advice, including pitfalls we haven't listed | Costs tokens per run; the judge is non-deterministic and needs its own eval; harder to explain a failure |
| Apply the advice and check the pod starts | Proves the advice works, end to end | Needs to parse free-text YAML from the answer, and to mutate the cluster during the eval, against [ADR-0003](0003-read-only-tools-by-default.md)'s spirit |

## Consequences

- Each known pitfall becomes one rule and one unit test. The list grows with the scenarios (#6).
- Rules catch only the pitfalls we encode. A wrong recommendation we haven't thought of still passes.
- Revisit when advice grows beyond what a few rules can express, for example once the remediation agent (#13) proposes full patches. Applying the patch in a throwaway namespace and checking readiness may then be the better test.
