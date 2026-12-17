# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, and others) working in this repository. Humans should read it too: it is the short version of how the repo works.

## What this repo is

A local lab that runs a multi-agent system on Kubernetes with kagent. Everything is declarative: Kubernetes YAML, a kind cluster config, Helm values and a Makefile. There is no application code to compile.

## Golden rules

1. **Never commit secrets.** LLM API keys come from the shell environment (`ANTHROPIC_API_KEY`) and reach the cluster through `make`. Never write a key into YAML, Helm values, docs or commit messages. If you find one, stop and tell the human.
2. **Agents get read-only tools by default.** Do not give an agent a mutating tool (`k8s_apply_manifest`, `k8s_delete_resource`, `k8s_patch_resource`, and similar) unless an ADR says so and the tool sets `requireApproval`. See [ADR-0003](docs/adr/0003-read-only-tools-by-default.md). The tool server's RBAC is read-only too: never widen `kagent-tools.rbac` beyond `get`, `list` and `watch`. See [ADR-0008](docs/adr/0008-enforce-read-only-tool-server-with-rbac.md). Agent egress is an allowlist: never open it to all addresses. See [ADR-0009](docs/adr/0009-agent-egress-allowlist.md).
3. **Keep kagent pinned.** The version lives in one place: `KAGENT_VERSION` in the [`Makefile`](Makefile). When you bump it, update the kagent badge in `README.md`; `make lint` fails until you do. Resources use `kagent.dev/v1alpha2`. Do not upgrade to 1.x (`api.kagent.dev/v1alpha3`) without a new ADR. See [ADR-0002](docs/adr/0002-pin-kagent-0x.md).
4. **Only this repo's agents run in the cluster.** The chart's built-in agents are disabled in `platform/kagent/values.yaml`. When bumping `KAGENT_VERSION`, check `helm show values` for new built-in agents and disable them too. See [ADR-0004](docs/adr/0004-disable-built-in-agents.md).
5. **Validate before you finish.** Run `make lint` (yamllint, kubeconform and a check that the README version badges match the pins). If you changed anything under `agents/`, `demo/` or `platform/`, also run `make validate`, a server-side dry run against the real kagent CRDs on kind. If you changed an agent's tools or the network policies, run `make netpol-check` on a running lab.
6. **Keep the eval green.** Any change to an agent, prompt, model or demo scenario must pass `make eval` (needs a running lab with a key). Paste the scorecard into the PR. New scenarios follow [`eval/README.md`](eval/README.md).
7. **Small, conventional commits.** Use `feat:`, `fix:`, `docs:`, `ci:`, `chore:` and `refactor:`, one logical change per commit.

## Layout and ownership

| Path | Contents | Notes |
|---|---|---|
| `agents/` | kagent `Agent` resources, `network-policies.yaml` and `kustomization.yaml` | One agent per file, named after `metadata.name` |
| `demo/` | Intentionally broken workloads in namespace `demo` | Keep each one broken in exactly **one** documented way |
| `platform/kagent/` | Helm values for the kagent chart | No secrets here |
| `platform/observability/` | Tempo, Grafana and the agent dashboard | Optional. Traces hold prompts and cluster data: keep its network policies closed. See [ADR-0010](docs/adr/0010-traces-with-tempo-and-grafana.md) |
| `kind/` | kind cluster config | Kubernetes version pinned through the node image, by digest. Keep the README badge and the kind version in CI in step |
| `docs/adr/` | Architecture Decision Records | Next number = highest + 1; never rewrite an accepted ADR, supersede it |
| `.github/workflows/` | CI | CI must stay green; do not skip jobs |

## Writing a new agent

Use the `add-agent` skill in [`.claude/skills/add-agent/SKILL.md`](.claude/skills/add-agent/SKILL.md). Coding agents that don't read Claude skills can still follow it as a checklist. In short:

- `apiVersion: kagent.dev/v1alpha2`, `kind: Agent`, `namespace: kagent`, `spec.type: Declarative`
- `spec.description` is required in practice: the coordinator uses it to decide when to delegate
- The system message states the agent's scope, what it must **not** do, and the output format
- Kubernetes tools come from the `kagent-tool-server` `RemoteMCPServer`, listed by name under `toolNames`
- Add the file to `agents/kustomization.yaml`, and register the agent as a tool in `platform-coordinator` if the coordinator should delegate to it
- Add the agent to the policies it needs in `agents/network-policies.yaml`: one for tool server access, one for agents the coordinator calls
- Update the agent table in `README.md`

## Commands

```bash
make help       # list targets
make lint       # yamllint + kubeconform + badge check (no cluster needed)
make validate   # kind + kagent CRDs + server-side dry run of agents and demo
make up         # full lab (needs ANTHROPIC_API_KEY)
make ask Q="…"  # invoke the coordinator
make eval       # score agents on every scenario (RUNS=3, ONLY=<id>)
python3 -m unittest discover -s scripts   # script tests, no cluster needed
make rbac-check # fail if the installed tool server can do more than read
make netpol-check # fail if an agent pod can reach more, or less, than it needs
make observability # Tempo + Grafana + agent tracing (then: make grafana)
make down       # delete the cluster
```

## Style

- YAML: 2-space indent, explicit `namespace` on every namespaced resource, labels `app.kubernetes.io/part-of: kagent-platform-lab`
- Docs in English, short sentences, tables over long lists
- Prefer editing existing files over adding new ones
