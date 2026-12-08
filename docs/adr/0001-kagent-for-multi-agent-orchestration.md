# ADR-0001: Use kagent for multi-agent orchestration on Kubernetes

- Status: Accepted
- Date: 2026-12-07

## Context

The lab needs several cooperating AI agents that can inspect a Kubernetes cluster. Agents, their tools and their permissions should be managed like every other platform resource: declared in Git, reviewed in PRs, and applied with standard Kubernetes tooling.

## Decision

Use [kagent](https://kagent.dev), a CNCF project. Agents, model configs and tool servers are CRDs. Agents can call other agents as tools, and the built-in `kagent-tool-server` exposes Kubernetes operations over MCP.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **kagent** | Kubernetes-native CRDs, GitOps-friendly, built-in K8s tools over MCP, agent-as-tool | Young project with fast-moving APIs (see ADR-0002) |
| Python framework (LangGraph, CrewAI) in a Deployment | Flexible, large ecosystem | Agents live in code, not as reviewable resources; tool permissions are custom work |
| Hosted agent platform | No infrastructure to run | Not Kubernetes-native; cluster access goes through an external service |

## Consequences

- Agents are reviewed and versioned like any other manifest, and CI can validate them against CRD schemas.
- Tool permissions are explicit per agent (`toolNames`), which makes least privilege visible in review (ADR-0003).
- We depend on kagent's release cadence and API changes. Version pinning is handled in ADR-0002.
