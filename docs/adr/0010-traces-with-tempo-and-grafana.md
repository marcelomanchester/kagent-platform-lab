# ADR-0010: Observe agents with traces in Tempo, and derive metrics from them

- Status: Accepted
- Date: 2026-12-17

## Context

`make eval` scores answers, but nothing showed what happened inside one: which specialist was called, how long each model call took, who used the tokens, or which tool calls failed. kagent 0.10.x can export OpenTelemetry traces and leaves it off by default. Each agent is its own service, and the trace context follows a delegation, so one question becomes one trace: coordinator, specialist, tool calls. Model calls carry their token counts as span attributes.

The traces also contain content: prompts, tool arguments, tool output and answers.

## Decision

`make observability` installs Tempo and Grafana in the `observability` namespace and turns on tracing through the kagent chart. The dashboard computes latency, tokens, delegations and failed tool calls from the traces with TraceQL metrics, so there is no separate metrics store.

- **Opt-in.** `make up` stays small, and nothing records prompts unless asked to.
- **Traces are treated as sensitive.** Network policies let only Grafana read Tempo, only the `kagent` namespace send to it, and no pod connect to Grafana. Grafana has no login and no admin user, so there is no password to manage; people reach it with `make grafana`, which needs cluster access.
- **Averages and maximums, not percentiles.** Tempo estimates percentiles from power-of-two buckets. In testing it reported a median of 46s where the eval measured 37.8s.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| **Tempo + Grafana, TraceQL metrics** | Two pods, one source of truth, dashboard and traces in one UI | Coarse percentiles; metrics live only as long as the traces |
| Jaeger | One pod, good trace view | No token or per-agent dashboard without a metrics store |
| OpenTelemetry Collector + Prometheus + Tempo + Grafana | Real percentiles, long retention, alerting | Four components to run and pin for a laptop lab |
| A hosted LLM observability service | Purpose-built views | Sends prompts and cluster data to a third party, and needs an account |

## Consequences

- Storage is temporary: traces are lost when the Tempo pod restarts, and kept 48 hours at most.
- `make kagent` and `make up` apply only `values.yaml`, so they turn tracing off again. Re-run `make observability` afterwards.
- Alerting (#12) needs Prometheus. Add it then, and reconsider percentiles.
- Agents get one more egress destination, Tempo on 4317, only while the stack is installed ([ADR-0009](0009-agent-egress-allowlist.md)). `make netpol-check` covers it.
- The tool server hides the API server's reason, so a refused call and a missing object look the same in a trace (`exit status 1`). The call's arguments usually tell them apart.
- The dashboard depends on kagent's span names. Check it when bumping `KAGENT_VERSION`.
