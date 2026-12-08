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
| `no matches for kind "Agent"` | `kubectl get crd agents.kagent.dev` | Run `make crds` |
| Dry run fails with `unknown field` | The field name against the 0.x API reference | Fix the YAML. Do not switch to 1.x syntax (ADR-0002) |
| UI not reachable | `kubectl get svc -n kagent kagent-ui` | Re-run `make ui`; make sure port 8080 is free |

## Rotate the API key

```bash
export ANTHROPIC_API_KEY=<new key>
make kagent   # helm upgrade re-renders the secret
kubectl rollout restart deploy -n kagent
```
