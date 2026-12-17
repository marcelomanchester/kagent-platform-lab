---
name: add-agent
description: Scaffold a new kagent Agent in this lab, wire it into the platform-coordinator, and update docs and validation. Use when the user asks to add, create or register a new agent or specialist.
---

# Add a kagent agent

## Inputs to confirm

- **Name**: kebab-case, ending in `-agent` (for example `cost-insights-agent`)
- **Responsibility**: one sentence. If it needs "and", it is probably two agents.
- **Tools**: which `kagent-tool-server` tools it needs. Default to read-only (see ADR-0003).
- **Delegation**: should `platform-coordinator` be able to call it? (Usually yes.)

## Steps

1. Create `agents/<name>.yaml` from this template:

   ```yaml
   apiVersion: kagent.dev/v1alpha2
   kind: Agent
   metadata:
     name: <name>
     namespace: kagent
     labels:
       app.kubernetes.io/part-of: kagent-platform-lab
   spec:
     description: <one sentence; the coordinator reads this to decide when to delegate>
     type: Declarative
     declarative:
       modelConfig: default-model-config
       systemMessage: |
         You are <role>.
         Scope: <what you handle>.
         You must not: <boundaries, e.g. change cluster state>.
         Output: <format, e.g. findings, evidence, recommended next step>.
       tools:
         - type: McpServer
           mcpServer:
             name: kagent-tool-server
             kind: RemoteMCPServer
             toolNames:
               - k8s_get_resources
   ```

   Leave out `tools` entirely for a reasoning-only agent.

2. Add the file to `resources:` in `agents/kustomization.yaml`.
3. If the coordinator should delegate, add this under `tools:` in `agents/platform-coordinator.yaml`, and mention the new agent in the coordinator's system message:

   ```yaml
   - type: Agent
     agent:
       name: <name>
   ```

4. In `agents/network-policies.yaml`, add the agent's name to `agents-to-tool-server` if it uses `kagent-tool-server`, and to `coordinator-to-specialists` if the coordinator delegates to it. DNS, the controller and the model API are already allowed for every agent.
5. Add a row to the agent table in `README.md` and to the agent section of `docs/architecture.md`.
6. Run `make lint`, then `make validate`. With the agent applied (`make agents`), run `make netpol-check`, then `make eval`. If the agent handles a new kind of problem, add a scenario for it first (see `eval/README.md`).
7. Commit as `feat(agents): add <name>`.

## Checks before finishing

- No mutating tool without an ADR and `requireApproval`
- The system message says what the agent must **not** do
- `kubectl kustomize agents/` renders without errors
