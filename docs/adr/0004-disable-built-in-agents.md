# ADR-0004: Disable kagent's built-in agents

- Status: Accepted
- Date: 2026-12-07

## Context

By default the kagent 0.10.7 chart installs 10 agents (`k8s-agent`, `helm-agent`, `istio-agent`, `promql-agent`, `observability-agent`, `argo-rollouts-conversion-agent`, `kgateway-agent` and three Cilium agents), plus the `grafana-mcp` tool server. Some of them have broad, mutating tools. They are not declared in this repo, so they would not go through review, CI validation or the rules in ADR-0003.

## Decision

Set `<agent>.enabled: false` for every built-in agent, and `grafana-mcp.enabled: false`, in `platform/kagent/values.yaml`. Keep `kagent-tools`, which provides the `kagent-tool-server` that `k8s-triage-agent` uses. Every agent running in the lab must be declared in `agents/`.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Disable all built-ins** | Every agent is reviewed and versioned here; smaller footprint (10 fewer pods) | Built-in examples are not available to experiment with |
| Keep the built-ins | Useful references, ready to use | Unreviewed agents with mutating tools in the cluster, which contradicts ADR-0003 |
| Use `kagent install --profile minimal` | One flag | Ties the lab to the CLI installer instead of pinned Helm values |

## Consequences

- `kubectl get agents -n kagent` shows exactly the agents in `agents/kustomization.yaml`.
- A new kagent version may add built-in agents. Check `helm show values` when bumping `KAGENT_VERSION`, and disable any new ones.
- To use a built-in agent, copy its definition into `agents/` and review it like any other agent.
