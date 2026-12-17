---
name: validate-lab
description: Run this lab's validation ladder (lint, schema, server-side dry run) and explain any failure with a concrete fix. Use after changing YAML, before committing, or when CI fails.
---

# Validate the lab

Run the cheapest checks first and stop at the first failure.

| Step | Command | Needs | Catches |
|---|---|---|---|
| 1 | `make lint` | nothing | YAML syntax/style (yamllint), core Kubernetes schemas (kubeconform) |
| 2 | `kubectl kustomize agents/` | kubectl | Broken kustomization, missing files |
| 3 | `make validate` | Docker, kind, Helm | Wrong kagent CRD fields: a server-side dry run against the real pinned CRDs |
| 4 | `python3 -m unittest discover -s scripts` | Python 3 | Grader regressions in the eval harness |
| 5 | `make up` then `make netpol-check` | `ANTHROPIC_API_KEY` | Agent pods that can reach more, or less, than their tools need |
| 6 | `make eval` | `ANTHROPIC_API_KEY` | Agent quality: state, delegation, root cause, forbidden content, plus latency and cost |

## Reading failures

- **kubeconform `could not find schema for Agent`**: expected. kagent CRDs are skipped in step 1 and checked in step 3.
- **`strict decoding error: unknown field "spec.declarative.X"`** in step 3: the field is not in kagent `v1alpha2` at the pinned version. Check the 0.x API reference, not the 1.x docs.
- **`no matches for kind "Agent" in version "kagent.dev/v1alpha2"`**: the CRDs chart is not installed. Re-run `make validate`; it installs them.
- **Eval `state=input-required`**: an agent asked a human (`ask_user` in its logs). Give it a read-only tool to look the data up, and tell it never to ask.
- **Eval `missing one of [...]`**: open `eval/results/latest.json` and read the answer. Either the agent got the root cause wrong (fix the prompt), or it worded a correct answer differently (add an alternative to the regex group, plus a unit test).
- **Agent stuck not `Ready` after `make up`**: run `kubectl describe agent <name> -n kagent`. Usually the ModelConfig secret is missing because `ANTHROPIC_API_KEY` was empty during install.

## Report back

Report which steps passed, the first failing step with the exact error line, and the fix you applied or propose.
