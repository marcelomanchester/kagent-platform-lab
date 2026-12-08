# ADR-0002: Pin kagent 0.10.x (kagent.dev/v1alpha2) instead of 1.x

- Status: Accepted
- Date: 2026-12-07

## Context

kagent currently ships two generations:

- **0.x** (0.10.7): resources in `kagent.dev/v1alpha2`. Declarative agents use `spec.declarative`. Agent-as-tool is documented. Installs with two Helm charts on any recent Kubernetes, kind included.
- **1.x** (1.0.1): resources in `api.kagent.dev/v1alpha3` (`AgentTemplate`, `Harness`, `Agent`). Requires Agent Substrate and PostgreSQL, and recommends Kubernetes 1.37+. At the time of writing, the 1.x docs do not cover agent-as-tool, which is the core of this lab.

## Decision

Pin kagent **0.10.7**, set once as `KAGENT_VERSION` in the `Makefile`, and write all resources against `kagent.dev/v1alpha2`.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **0.10.x** | Documented multi-agent pattern, light install, runs on kind | Older API line; a migration will be needed later |
| 1.x | Current major, new runtime model | Heavier install (Substrate, PostgreSQL), high Kubernetes version floor, multi-agent pattern not documented yet |
| Unpinned / latest | No maintenance | Breaks without warning when a chart changes API group |

## Consequences

- `make validate` and CI check every resource against the exact pinned CRDs, so schema drift fails fast.
- Coding agents must not "upgrade" resources to `v1alpha3` (rule in AGENTS.md).
- Revisit when the 1.x docs cover agent-as-tool, or when 0.x stops getting releases. Supersede this ADR with a migration plan then.
