# ADR-0008: Enforce read-only access with RBAC on the tool server

- Status: Proposed
- Date: 2026-12-14

## Context

[ADR-0003](0003-read-only-tools-by-default.md) gives agents read-only tools by listing them in `toolNames`. That limits what an agent is offered, not what the tool server can do. The kagent chart binds the `kagent-tools` service account to a `*`/`*`/`*` ClusterRole, so every call reaches the API server as cluster-admin. One wrong entry in `toolNames`, or any other client that reaches the tool server, could change or delete anything, and could read Secrets, including the model API key.

## Decision

Set `kagent-tools.rbac.readOnly: true` in `platform/kagent/values.yaml`, with no access to Secrets. Add read access to the kinds the agents need and the chart's role leaves out: nodes, resource quotas, limit ranges, EndpointSlices and PodDisruptionBudgets. `make rbac-check` asks the API server for every rule that applies to the account, in every namespace, and fails on any verb other than `get`, `list` or `watch`, on access to Secrets, and on subresources that can run commands (`pods/exec`, `nodes/proxy`). CI installs the chart, the agents and the demo on kind, then runs the check on every PR.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Chart's `readOnly` role plus extra rules** | Maintained upstream, a few lines of values, no second RBAC source | A chart upgrade can change the role; the CI check covers that |
| Own ClusterRole with `rbac.create: false` | Full control over every rule | More YAML to maintain, and to keep in step with the chart's service account |
| Built-in `view` ClusterRole | No rules to write | Namespaced kinds only: no nodes. Aggregated, so any installed operator can widen it |
| Tool server `--read-only` flag only | Hides mutating tools from every agent | Enforced by the tool server, not the API server. Can be added later as another layer |

## Consequences

- The API server refuses a mutating tool call, whatever the prompt or `toolNames` say. The tool server reports it to the agent only as `exit status 1`, without the reason.
- Agents cannot read Secrets or custom resources. A scenario that needs a new kind adds it to `additionalRules`, read verbs only.
- The remediation agent (#13) needs write access. It should get its own service account and ADR, not a wider role here.
- This covers the tool server only. The kagent controller keeps the write access it needs to run agents.
