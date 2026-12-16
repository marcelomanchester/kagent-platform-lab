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

## Validation ladder

| Layer | Where | What it proves |
|---|---|---|
| yamllint + kubeconform | `make lint`, CI | Valid YAML; core Kubernetes resources match their schemas |
| Badge check | `make lint`, CI | README kagent and Kubernetes badges match `KAGENT_VERSION` and the kind node image |
| Server-side dry run | `make validate`, CI on kind | kagent resources match the **pinned** CRDs exactly |
| RBAC check | `make rbac-check`, CI on kind | The installed tool server can only read, in every namespace |
| Secret scan | CI (gitleaks) | No credentials in history |
| Live run | `make up` + `make ask` | Delegation and tool calls work end to end |
