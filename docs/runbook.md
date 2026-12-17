# Runbook

## Start and stop

```bash
export ANTHROPIC_API_KEY=...
make up      # ~5 min on first run (image pulls)
make down
```

## Common problems

| Symptom | Check | Fix |
|---|---|---|
| `make kagent` exits with "ANTHROPIC_API_KEY is not set" | `echo ${ANTHROPIC_API_KEY:+set}` | Export the key in the same shell and re-run |
| Agent not `Ready` | `kubectl get agents -n kagent`, then `kubectl describe agent <name> -n kagent` | Usually a missing model secret: re-run `make kagent` with the key set |
| `make ask` hangs or errors | `kubectl get pods -n kagent` | Wait for the controller and the agent pods; check `kubectl logs -n kagent deploy/kagent-controller` |
| `make ask` ends with `state=failed` and `401 invalid x-api-key` | The stored key's length: `kubectl get secret -n kagent kagent-anthropic -o jsonpath='{.data.ANTHROPIC_API_KEY}' \| base64 -d \| wc -c` | A real key is ~100 characters. Re-run `make kagent` with the right key (see "Rotate the API key") |
| `make ask` ends with `state=input-required` | `kubectl logs -n kagent deploy/<agent>` and look for `ask_user` | An agent is asking a human for input. Give it a read-only tool to look the data up, and tell it never to ask |
| `make eval` fails with `specialist session … shared by N runs`, or input tokens grow with every question | `kubectl get agent platform-coordinator -n kagent -o yaml` and look for `isolateSessions` | Set `isolateSessions: true` on every `type: Agent` tool and re-apply `agents/` |
| `kagent invoke` fails with `invalid params` | `kagent version` | The CLI and server versions differ. Use `make ask`, which talks A2A directly |
| `no matches for kind "Agent"` | `kubectl get crd agents.kagent.dev` | Run `make crds` |
| Dry run fails with `unknown field` | The field name against the 0.x API reference | Fix the YAML. Do not switch to 1.x syntax (ADR-0002) |
| An agent reports `get <resource> … failed: exit status 1` (the tool server hides the `Forbidden` message) | `kubectl auth can-i list <resource> -A --as system:serviceaccount:kagent:kagent-tools` | If agents should read that kind, add it to `kagent-tools.rbac.additionalRules` in `platform/kagent/values.yaml` (read verbs only), then run `make kagent` and `make rbac-check` |
| `make rbac-check` fails on a lab created before ADR-0008 | `kubectl get clusterrolebinding \| grep kagent-tools` | Re-run `make kagent`: Helm replaces the cluster-admin role with the read-only one |
| A target stops with `current kubectl context is …` | `kubectl config current-context` | The lab targets only run against the kind cluster: `kubectl config use-context kind-kagent-lab` |
| `make eval` fails with `cluster changed: …` | `kubectl get events -n demo --sort-by=.lastTimestamp` | Find out who made the change. If it was you or a controller, run the eval again without touching `demo`. If it was an agent, check its `toolNames` and run `make rbac-check` |
| `make netpol-check` says an agent `cannot reach` something it needs | `kubectl get networkpolicy -n kagent` | Add the agent to the matching policy in `agents/network-policies.yaml`, then run `make agents` |
| `make netpol-check` says an agent `can reach` everything | `kubectl get networkpolicy -n kagent` | If the policies are missing, run `make agents`. If they are there, the cluster's network plugin doesn't enforce them: recreate the lab with the pinned kind image |
| `make netpol-check` says the `control` pod cannot reach a target | `kubectl get pods -n kagent`, and the machine's own internet access | Fix the target first; the check can't tell blocked from down |
| Every agent fails to reach the model API, and `make netpol-check` agrees | [Anthropic's published ranges](https://platform.claude.com/docs/en/api/ip-addresses) | Update the `ipBlock` entries in `agents/network-policies.yaml` |
| Dashboard shows "No data" | `kubectl get configmap kagent-controller -n kagent -o yaml`, and look for `OTEL_TRACING_ENABLED` | Ask a question first, and check the time range. If tracing is `"false"`, `make kagent` turned it off: run `make observability` |
| Dashboard panels show an error | `kubectl logs -n observability deploy/tempo` | `empty ring` means Tempo's metrics generator is not running: check `metrics_generator` in `platform/observability/config/tempo.yaml` |
| "Failed tool calls" is not zero | Open the span and read the call's arguments | A refused read (for example a Secret) is ADR-0008 working. Otherwise the object doesn't exist, or the agent called the tool wrongly |
| UI not reachable | `kubectl get svc -n kagent kagent-ui` | Re-run `make ui`; make sure port 8080 is free |

## Turn tracing off

`make kagent` (with the API key set) applies the default values, which turns tracing off. Then delete the stack and the policy it added for the agents:

```bash
kubectl delete -k platform/observability
```

## Rotate the API key

Copy the key to your clipboard, then run the command below. `$(pbpaste)` keeps the key out of your shell history; `pbcopy < /dev/null` clears the clipboard afterwards (macOS):

```bash
ANTHROPIC_API_KEY="$(pbpaste)" make kagent && kubectl rollout restart deploy -n kagent && pbcopy < /dev/null
```
