# kagent-platform-lab

A local, reproducible lab for running **multi-agent AI systems on Kubernetes** with [kagent](https://kagent.dev) (a CNCF project).

A **platform coordinator** agent takes an operator's question ("why is the checkout service down?"). It hands the work to specialist agents: one inspects the cluster with read-only Kubernetes tools, the other reviews manifests against platform standards. Everything is declared as Kubernetes resources and deployed on a local [kind](https://kind.sigs.k8s.io) cluster with one command.

This repository is also an example of **AI-driven development**. Its conventions, guardrails and repeatable workflows for coding agents live in the repo itself: [`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md) and [`.claude/`](.claude).

## Architecture

```mermaid
flowchart LR
    U[Operator<br/>kagent CLI / UI] --> C[platform-coordinator<br/>Agent]
    C -- agent as tool --> T[k8s-triage-agent]
    C -- agent as tool --> R[manifest-reviewer-agent]
    T -- MCP, read-only tools --> TS[kagent-tool-server<br/>RemoteMCPServer]
    TS --> K[(Kubernetes API)]
    C & T & R --> M[ModelConfig<br/>default-model-config]
    M --> L[LLM provider]
```

| Component | What it does | Source |
|---|---|---|
| `platform-coordinator` | Breaks the operator's question into steps and delegates to specialist agents | [`agents/platform-coordinator.yaml`](agents/platform-coordinator.yaml) |
| `k8s-triage-agent` | Investigates workloads with **read-only** Kubernetes tools | [`agents/k8s-triage-agent.yaml`](agents/k8s-triage-agent.yaml) |
| `manifest-reviewer-agent` | Reviews manifests for reliability and security standards (no tools) | [`agents/manifest-reviewer-agent.yaml`](agents/manifest-reviewer-agent.yaml) |
| Demo workloads | Intentionally broken apps for the agents to diagnose | [`demo/`](demo) |

kagent's built-in agents are disabled ([ADR-0004](docs/adr/0004-disable-built-in-agents.md)), so these three are the only agents in the cluster.

More detail: [`docs/architecture.md`](docs/architecture.md).

## Quickstart

Prerequisites: Docker, [kind](https://kind.sigs.k8s.io), kubectl, Helm 3.8+, and an Anthropic API key.

```bash
export ANTHROPIC_API_KEY=...   # read from your shell; never written to disk by this repo
make up                        # kind cluster + kagent 0.10.7 + agents + demo workloads
make ask Q="Why is the checkout deployment in the demo namespace not ready?"
make ui                        # kagent UI on http://localhost:8080
make down                      # delete the cluster
```

Run `make help` to see every target.

## Repository layout

```
.
├── AGENTS.md / CLAUDE.md     # instructions for coding agents working on this repo
├── .claude/                  # Claude Code settings, skills and subagents
├── .github/workflows/        # CI: lint, schema validation, server-side dry run on kind
├── kind/                     # local cluster definition
├── platform/kagent/          # pinned kagent Helm values
├── agents/                   # kagent Agent resources (kustomize)
├── demo/                     # broken workloads for the agents to diagnose
└── docs/                     # architecture, ADRs, runbook
```

## Decisions

Architecture decisions are recorded as ADRs in [`docs/adr/`](docs/adr):

- [ADR-0001](docs/adr/0001-kagent-for-multi-agent-orchestration.md): kagent for multi-agent orchestration
- [ADR-0002](docs/adr/0002-pin-kagent-0x.md): pin kagent 0.10.x instead of 1.x
- [ADR-0003](docs/adr/0003-read-only-tools-by-default.md): agents get read-only tools by default
- [ADR-0004](docs/adr/0004-disable-built-in-agents.md): disable kagent's built-in agents, so only this repo's agents run

## License

[MIT](LICENSE)
