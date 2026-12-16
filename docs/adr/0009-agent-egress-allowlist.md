# ADR-0009: Restrict agent egress with NetworkPolicies

- Status: Accepted
- Date: 2026-12-16

## Context

[ADR-0003](0003-read-only-tools-by-default.md) and [ADR-0008](0008-enforce-read-only-tool-server-with-rbac.md) limit what agents can do through their tools. Nothing limited what an agent pod could connect to. Before this change every agent could open connections to the kagent database, the Kubernetes API, the other agents and any address on the internet. Agents read untrusted cluster content and hold the model API key, so a compromised agent pod should have as few places to go as possible.

## Decision

Give agent pods an egress allowlist with standard `NetworkPolicy` resources, in `agents/network-policies.yaml`, applied by `make agents`:

- Every pod labelled `app: kagent`, so also any agent added later: cluster DNS, the kagent controller and the model API.
- Agents that use `kagent-tool-server`: the tool server.
- The coordinator: its specialists, because kagent agents call each other directly.

The model API is allowed by address, using the inbound IPv4 ranges [Anthropic publishes](https://platform.claude.com/docs/en/api/ip-addresses), because `NetworkPolicy` cannot match host names.

A network plugin without `NetworkPolicy` support ignores these resources silently. `make netpol-check` therefore sends real traffic from pods carrying the labels of each agent's real pods, and compares the result with the tools the agent declares. CI runs it on every PR.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Standard NetworkPolicy with the provider's ranges** | Works with kind's default network plugin, nothing to install | Must be updated if the provider's ranges change |
| NetworkPolicy allowing port 443 to any address | Never needs updating | Leaves the internet and any in-cluster HTTPS endpoint open |
| Cilium with host name rules | Allows `api.anthropic.com` by name | Replaces the cluster's network plugin for one rule |
| Egress proxy or agentgateway | Host name rules, authentication and logs in one place | Another component to run. Planned separately (#17) |

## Consequences

- A new agent works with the baseline alone. If it uses the tool server, or the coordinator delegates to it, add its name to the matching policy; `make netpol-check` fails until you do.
- A new model provider (#15) or telemetry backend (#10) needs its own egress rule.
- DNS stays open, so data could still leave through DNS queries.
- The policies limit direct connections, not what an allowed destination does on an agent's behalf. The controller can call other agents, and the tool server can reach the Kubernetes API, where ADR-0008 keeps it read-only. Per-agent authorization belongs in a gateway (#17).
- This covers egress from agent pods only. Other pods can still connect to the agents and the tool server, and the chart's own pods are not restricted.
- The policies apply to the kind cluster's default plugin. On another cluster, run `make netpol-check` before relying on them.
