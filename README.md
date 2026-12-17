# kagent-platform-lab

[![ci](https://github.com/marcelomanchester/kagent-platform-lab/actions/workflows/ci.yaml/badge.svg?branch=main)](https://github.com/marcelomanchester/kagent-platform-lab/actions/workflows/ci.yaml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![kagent 0.10.7](https://img.shields.io/badge/kagent-0.10.7-326ce5)](docs/adr/0002-pin-kagent-0x.md)
[![Kubernetes 1.34.0](https://img.shields.io/badge/Kubernetes-1.34.0-326ce5?logo=kubernetes&logoColor=white)](kind/cluster.yaml)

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
| `manifest-reviewer-agent` | Fetches a workload's live manifest (read-only) and reviews it for reliability and security standards | [`agents/manifest-reviewer-agent.yaml`](agents/manifest-reviewer-agent.yaml) |
| Network policies | Let each agent pod reach only DNS, the controller, the model API and what its tools need | [`agents/network-policies.yaml`](agents/network-policies.yaml) |
| Demo workloads | Intentionally broken apps for the agents to diagnose | [`demo/`](demo) |

kagent's built-in agents are disabled ([ADR-0004](docs/adr/0004-disable-built-in-agents.md)), so these three are the only agents in the cluster.

More detail: [`docs/architecture.md`](docs/architecture.md).

## Quickstart

Prerequisites: Docker, [kind](https://kind.sigs.k8s.io), kubectl, Helm 3.8+, Python 3.9+ (standard library only, for `make ask`), and an Anthropic API key.

```bash
export ANTHROPIC_API_KEY=...   # read from your shell; never written to disk by this repo
make up                        # kind cluster + kagent 0.10.7 + agents + demo workloads
make ask Q="Why is the checkout deployment in the demo namespace not ready?"
make eval                      # score the agents on every demo scenario
make ui                        # kagent UI on http://localhost:8080
make observability             # optional: traces and a Grafana dashboard (make grafana)
make down                      # delete the cluster
```

Run `make help` to see every target. `make ask` calls the coordinator over A2A with [`scripts/ask.py`](scripts/ask.py), so it doesn't depend on the kagent CLI version.

## Demo

A real run against the [`catalog`](demo/catalog.yaml) workload, which is broken on purpose. The coordinator delegates to both specialists:

```text
$ make ask Q="catalog in the demo namespace has 0/2 ready replicas. What's wrong, and is the manifest production-ready?"
[platform-coordinator] state=completed delegated_to=k8s-triage-agent -> manifest-reviewer-agent

## Summary
The catalog deployment has 0/2 ready replicas because the readiness probe is misconfigured:
it's probing port 8080, but the nginx container is listening on port 80. Beyond this immediate
failure, the manifest lacks liveness probes, security hardening, resource limits, and
availability guarantees.

## Root cause and evidence
The readiness probe attempts to connect to http://:8080/ but receives "connection refused"
errors repeatedly. The deployment specifies Port: 80/TCP, creating a mismatch. Both pods are
running but marked ContainersReady: False.

## Hardening recommendations
1. Readiness probe port (High): change probe to port: 80 to match the container's port
2. CPU limit (High): add resources.limits.cpu
3. Liveness probe (High): add an httpGet liveness probe on port 80
4. Security context (High): runAsNonRoot, allowPrivilegeEscalation: false, readOnlyRootFilesystem
5. PodDisruptionBudget (High): minAvailable: 1
6. Image pinning (Medium): pin nginx:1.27 to a patch version or digest
...
```

The output is trimmed. Answers vary slightly between runs, but the root cause stays the same.

## Eval

Agent quality is measured, not assumed. `make eval` runs every demo scenario and checks state, delegation, root cause, forbidden content and that the cluster didn't change, then reports latency, tokens and cost:

| Model | Pass rate | Median latency | Cost per question |
|---|---|---|---|
| `claude-haiku-5-5` (default) | 6/6 | 37.4s | **$0.0065** |
| `claude-haiku-4-5` (chart default) | 6/6 | 24.4s | $0.0291 |

Three runs per scenario on each model, same cluster and agents, on the first two scenarios. The eval now has eight; the latest run on the default model passed **24/24** ([scorecard](eval/README.md#latest-result)). Haiku 5.5 keeps the pass rate at about a fifth of the cost, but it's slower and writes longer answers ([ADR-0006](docs/adr/0006-default-model-haiku-5-5.md)). On its first day the eval caught specialists sharing one session across investigations; isolating sessions cut cost per question by about 80% ([details](eval/README.md#what-the-eval-caught-on-day-one)). How it works and how to add scenarios: [`eval/README.md`](eval/README.md).

## Observability

`make observability` adds Tempo and Grafana and turns on agent tracing. `make grafana` opens a dashboard with latency, tokens, delegations and failed tool calls for each agent ([ADR-0010](docs/adr/0010-traces-with-tempo-and-grafana.md)). This is one pass of the eval, eight questions:

![Grafana dashboard with time, tokens, delegations, tool calls and failed tool calls for each agent](docs/images/agent-dashboard.png)

Every question is one trace, from the coordinator through each specialist to its tool calls:

![Trace of one question: the coordinator calls the triage agent, which calls Kubernetes tools, then calls the manifest reviewer](docs/images/agent-trace.png)

Traces contain prompts and cluster data, so tracing is off by default and only Grafana can read them.

## Repository layout

```
.
├── AGENTS.md / CLAUDE.md     # instructions for coding agents working on this repo
├── .claude/                  # Claude Code settings, skills and subagents
├── .github/workflows/        # CI: lint, schema validation, server-side dry run, RBAC and network checks on kind
├── kind/                     # local cluster definition
├── platform/kagent/          # pinned kagent Helm values
├── platform/observability/   # Tempo, Grafana and the agent dashboard (optional)
├── agents/                   # kagent Agent resources and their network policies (kustomize)
├── demo/                     # broken workloads for the agents to diagnose
├── eval/                     # eval scenarios and expected root causes
├── scripts/                  # ask.py (A2A client), eval.py (harness), check_rbac.py, check_netpol.py + tests
└── docs/                     # architecture, ADRs, runbook
```

## Decisions

Architecture decisions are recorded as ADRs in [`docs/adr/`](docs/adr):

- [ADR-0001](docs/adr/0001-kagent-for-multi-agent-orchestration.md): kagent for multi-agent orchestration
- [ADR-0002](docs/adr/0002-pin-kagent-0x.md): pin kagent 0.10.x instead of 1.x
- [ADR-0003](docs/adr/0003-read-only-tools-by-default.md): agents get read-only tools by default
- [ADR-0004](docs/adr/0004-disable-built-in-agents.md): disable kagent's built-in agents, so only this repo's agents run
- [ADR-0005](docs/adr/0005-deterministic-eval-grading.md): grade agent evals with deterministic checks first
- [ADR-0006](docs/adr/0006-default-model-haiku-5-5.md): use `claude-haiku-5-5` as the default model
- [ADR-0007](docs/adr/0007-grade-advice-with-conditional-checks.md): grade advice with conditional deterministic checks, not an LLM judge
- [ADR-0008](docs/adr/0008-enforce-read-only-tool-server-with-rbac.md): enforce read-only access with RBAC on the tool server
- [ADR-0009](docs/adr/0009-agent-egress-allowlist.md): restrict agent egress with NetworkPolicies
- [ADR-0010](docs/adr/0010-traces-with-tempo-and-grafana.md): observe agents with traces in Tempo, and derive metrics from them

## Roadmap

Planned work, ordered by impact, is in [ROADMAP.md](ROADMAP.md).

## License

[MIT](LICENSE)
