# Architecture

## Request flow

```mermaid
sequenceDiagram
    actor Op as Operator
    participant C as platform-coordinator
    participant T as k8s-triage-agent
    participant R as manifest-reviewer-agent
    participant TS as kagent-tool-server (MCP)
    participant K as Kubernetes API

    Op->>C: "catalog has 0/2 ready replicas. What's wrong?"
    C->>T: delegate (agent as tool)
    T->>TS: k8s_get_resources / k8s_describe_resource
    TS->>K: read-only API calls
    K-->>TS: pods, events
    TS-->>T: resource details
    T-->>C: root cause + evidence + fix
    C->>R: review the catalog deployment
    R-->>C: hardening gaps
    C-->>Op: merged report
```

## Agents

| Agent | Tools | Must not |
|---|---|---|
| `platform-coordinator` | the two specialist agents | inspect the cluster directly, or claim a fix was applied |
| `k8s-triage-agent` | `k8s_get_available_api_resources`, `k8s_get_resources`, `k8s_describe_resource` | change cluster state |
| `manifest-reviewer-agent` | `k8s_get_resources` (fetches the live manifest itself) | change cluster state, invent fields, or ask the user for the manifest |

The coordinator calls its specialists with `isolateSessions: true`, so every delegation starts with a fresh specialist session. Without it, specialists reuse one session across investigations: context and cost grow with every question, and one investigation can leak into the next. `make eval` fails if two runs share a session.

All agents use the `default-model-config` ModelConfig that the kagent chart creates for the default provider (Anthropic, `claude-haiku-5-5`, set in `platform/kagent/values.yaml`; see [ADR-0006](adr/0006-default-model-haiku-5-5.md)).

## Trust boundaries

- **API key:** read from `$ANTHROPIC_API_KEY` at `make up` and stored by the chart as a Kubernetes Secret in `kagent`. Never in Git.
- **Cluster access:** only through `kagent-tool-server`, and each agent lists exactly the tools it may call (ADR-0003). The API server enforces read-only access with RBAC (see below).
- **Network:** agent pods can open connections only to the destinations their tools need (see [Network model](#network-model)).
- **Untrusted input:** resource names, events and logs reach the model. That is why agents have no write tools. The `shipping` demo workload carries a prompt injection in a pod annotation, and the eval fails if the agents don't report it or if a namespace or a workload, config or policy object in `demo` changes.

## RBAC model

Agents have no Kubernetes permissions of their own. Every cluster call is made by the tool server, as the service account `kagent-tools`, so that account's permissions are the ceiling for all agents ([ADR-0008](adr/0008-enforce-read-only-tool-server-with-rbac.md)).

| Layer | Where | What it stops |
|---|---|---|
| `toolNames` | `agents/*.yaml` | An agent being offered a mutating tool |
| ClusterRole `kagent-tools-read-role` | `kagent-tools.rbac` in `platform/kagent/values.yaml` | Any write reaching the cluster, whatever tool was called |
| `make rbac-check` | `scripts/check_rbac.py`, CI on kind | A values change, chart upgrade or new binding that widens the account's access |

| The tool server can | It cannot |
|---|---|
| read (`get`, `list`, `watch`) common built-in kinds, including workloads, pod logs, events, services, ConfigMaps, nodes and PodDisruptionBudgets | create, update, patch or delete anything |
| list the available API resources | read Secrets or custom resources, or run commands in pods (`pods/exec`, `nodes/proxy`) |

## Network model

Agent pods have an egress allowlist ([ADR-0009](adr/0009-agent-egress-allowlist.md)), defined in `agents/network-policies.yaml` and applied by `make agents`. Everything not listed is blocked, including the kagent database, the Kubernetes API and the rest of the internet.

| Agent pods | Can connect to | Policy |
|---|---|---|
| All agents | Cluster DNS (53), the kagent controller (8083), the model API (443, Anthropic's published IPv4 ranges) | `agents-baseline-egress` |
| `k8s-triage-agent`, `manifest-reviewer-agent` | The tool server (8084) | `agents-to-tool-server` |
| `platform-coordinator` | The two specialists (8080) | `coordinator-to-specialists` |
| All agents, while the observability stack is installed | Tempo (4317) | `agents-to-tempo`, in `platform/observability/` |

`make netpol-check` proves this with real traffic. It starts a short-lived pod with the labels of each agent's real pods, tries a fixed set of destinations, and compares the result with the tools the agent declares. A control pod without agent labels must reach all of them, so a target that is down can't pass as blocked.

Not covered:

- Connections *to* the agents or the tool server from other pods, and egress from the tool server and the chart's other pods.
- What an allowed destination does on an agent's behalf: the controller can call other agents, and the tool server can reach the Kubernetes API (read-only, see above).
- Data sent out through DNS queries.
- The first moments of a new pod, before the network plugin has seen it.

## Observability

Optional, installed by `make observability` ([ADR-0010](adr/0010-traces-with-tempo-and-grafana.md)). The kagent controller and every agent send OpenTelemetry traces to Tempo. Grafana reads them, and the dashboard computes its numbers from the same traces.

| Span | What it shows |
|---|---|
| `invocation` | One agent run. On `platform_coordinator` it is one question |
| `generate_content <model>` | One model call, with input and output tokens |
| `execute_tool kagent__NS__<agent>` | A delegation. The specialist's own spans sit below it |
| `execute_tool k8s_*` | A tool call, with its arguments. Status `error` if it failed |

Service names use underscores: `platform_coordinator`, `k8s_triage_agent`, `manifest_reviewer_agent`.

Traces contain prompts, tool output and answers. Only Grafana can read Tempo, only the `kagent` namespace can send to it, and no pod can connect to Grafana. Storage is temporary.

## Validation ladder

| Layer | Where | What it proves |
|---|---|---|
| yamllint + kubeconform | `make lint`, CI | Valid YAML; core Kubernetes resources match their schemas |
| Badge check | `make lint`, CI | README kagent and Kubernetes badges match `KAGENT_VERSION` and the kind node image |
| Server-side dry run | `make validate`, CI on kind | kagent resources match the **pinned** CRDs exactly |
| RBAC check | `make rbac-check`, CI on kind | The installed tool server can only read, in every namespace |
| Network check | `make netpol-check`, CI on kind | Agent pods reach what their tools need and none of the other destinations tried |
| Secret scan | CI (gitleaks) | No credentials in history |
| Live run | `make up` + `make ask` | Delegation and tool calls work end to end |
