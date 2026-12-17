SHELL := /usr/bin/env bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

CLUSTER        ?= kagent-lab
KAGENT_VERSION ?= 0.10.7
KAGENT_NS      ?= kagent
CHART_REPO     := oci://ghcr.io/kagent-dev/kagent/helm
COORDINATOR    ?= platform-coordinator
HELM_WAIT      ?= --wait --timeout 10m

.PHONY: help
help: ## List targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-13s\033[0m %s\n", $$1, $$2}'

.PHONY: lab-context
# kubectl talks to whatever context is current. Stop before a target reaches another cluster.
lab-context:
	@ctx="$$(kubectl config current-context 2>/dev/null || true)"; \
	  test "$$ctx" = 'kind-$(CLUSTER)' || { \
	    echo "current kubectl context is '$$ctx', not 'kind-$(CLUSTER)'."; \
	    echo "Run: kubectl config use-context kind-$(CLUSTER)"; exit 1; } >&2

.PHONY: cluster
cluster: ## Create the kind cluster (idempotent)
	@kind get clusters | grep -qx '$(CLUSTER)' || kind create cluster --config kind/cluster.yaml
	@kubectl config use-context kind-$(CLUSTER) >/dev/null

.PHONY: crds
crds: cluster ## Install the pinned kagent CRDs
	helm upgrade --install kagent-crds $(CHART_REPO)/kagent-crds \
	  --version $(KAGENT_VERSION) --namespace $(KAGENT_NS) --create-namespace --wait

.PHONY: kagent
kagent: crds ## Install kagent (needs ANTHROPIC_API_KEY in the environment)
	@test -n "$${ANTHROPIC_API_KEY:-}" || { echo "ANTHROPIC_API_KEY is not set"; exit 1; }
	@helm upgrade --install kagent $(CHART_REPO)/kagent \
	  --version $(KAGENT_VERSION) --namespace $(KAGENT_NS) \
	  -f platform/kagent/values.yaml \
	  --set providers.anthropic.apiKey="$${ANTHROPIC_API_KEY}" \
	  $(HELM_WAIT)

.PHONY: agents
agents: lab-context ## Apply the lab agents and their network policies
	kubectl apply -k agents/

.PHONY: demo
demo: lab-context ## Apply the broken demo workloads
	kubectl apply -k demo/

.PHONY: up
up: kagent agents demo ## Full lab: cluster + kagent + agents + demo
	@echo "Lab is up. Try: make ask Q=\"Why is checkout in the demo namespace not ready?\""

.PHONY: ask
ask: lab-context ## Ask the coordinator a question: make ask Q="..."
	@test -n "$(Q)" || { echo 'usage: make ask Q="your question"'; exit 1; }
	@kubectl port-forward -n $(KAGENT_NS) svc/kagent-controller 8083:8083 >/dev/null 2>&1 & pf=$$!; \
	  trap 'kill $$pf 2>/dev/null' EXIT; sleep 2; \
	  python3 scripts/ask.py $(COORDINATOR) "$(Q)"

.PHONY: demo-fresh
# Kubernetes keeps events for about an hour. On a lab that has been up longer, the
# original pull and probe errors are gone and only BackOff events remain, so the
# agents see weaker evidence than in CI (fresh cluster). Restart the demo so every
# eval starts from the same evidence, and wait for the image pull error to show up.
demo-fresh: demo ## Restart the demo workloads so their failure events are recent
	@kubectl rollout restart deployment -n demo >/dev/null
	@# Wait until every Deployment has replaced its pods (ready or not), so the eval's
	@# before/after comparison of the cluster doesn't catch the end of this restart.
	@for i in $$(seq 1 60); do \
	  kubectl get deployments -n demo -o jsonpath='{range .items[*]}{.metadata.generation}/{.spec.replicas}/{.spec.replicas} {.status.observedGeneration}/{.status.replicas}/{.status.updatedReplicas}{"\n"}{end}' \
	    | awk '$$1 != $$2 {bad=1} END {exit bad}' && exit 0; sleep 2; \
	done; echo "demo Deployments did not finish replacing their pods after 120s" >&2; exit 1
	@for i in $$(seq 1 30); do \
	  kubectl get events -n demo --field-selector reason=Failed -o jsonpath='{range .items[*]}{.message}{"\n"}{end}' \
	    | grep -q 'pull image.*not found' && exit 0; sleep 2; \
	done; echo "warning: no fresh image pull error in namespace demo after 60s" >&2

.PHONY: eval
eval: demo-fresh ## Score the agents on every demo scenario: make eval [RUNS=3] [ONLY=<scenario-id>]
	@kubectl port-forward -n $(KAGENT_NS) svc/kagent-controller 8083:8083 >/dev/null 2>&1 & pf=$$!; \
	  trap 'kill $$pf 2>/dev/null' EXIT; sleep 2; \
	  python3 scripts/eval.py --runs $(or $(RUNS),1) $(if $(ONLY),--only $(ONLY))

.PHONY: observability
# --reuse-values keeps the stored API key, so this needs no ANTHROPIC_API_KEY.
observability: lab-context ## Install Tempo and Grafana, and turn on agent tracing (needs kagent installed)
	kubectl apply -k platform/observability
	kubectl rollout status deployment/tempo deployment/grafana -n observability --timeout=5m
	@helm upgrade kagent $(CHART_REPO)/kagent \
	  --version $(KAGENT_VERSION) --namespace $(KAGENT_NS) \
	  --reuse-values -f platform/kagent/tracing-values.yaml $(HELM_WAIT)
	@echo "Tracing is on. Ask a question, then run: make grafana"

.PHONY: grafana
grafana: lab-context ## Port-forward the agent dashboard to http://localhost:3000
	kubectl port-forward -n observability svc/grafana 3000:3000

.PHONY: ui
ui: lab-context ## Port-forward the kagent UI to http://localhost:8080
	kubectl port-forward -n $(KAGENT_NS) svc/kagent-ui 8080:8080

.PHONY: lint
lint: ## yamllint + kubeconform + README badge check (no cluster needed)
	yamllint -s .
	kubeconform -strict -summary -ignore-missing-schemas \
	  -skip Kustomization kind agents demo
	kubeconform -strict -summary -skip Kustomization \
	  -ignore-filename-pattern 'platform/observability/config/' platform/observability
	@scripts/check-badges.sh $(KAGENT_VERSION)

.PHONY: validate
validate: crds ## Server-side dry run of agents, demo and observability against the real kagent CRDs
	kubectl apply --dry-run=server -k agents/
	kubectl apply -f demo/namespace.yaml  # dry runs cannot target a namespace that does not exist yet
	kubectl apply --dry-run=server -k demo/
	kubectl apply -f platform/observability/namespace.yaml
	kubectl apply --dry-run=server -k platform/observability

.PHONY: rbac-check
rbac-check: lab-context ## Fail if the installed tool server can do more than read (needs kagent installed)
	python3 scripts/check_rbac.py system:serviceaccount:$(KAGENT_NS):kagent-tools

.PHONY: netpol-check
netpol-check: lab-context ## Fail if an agent pod can reach more, or less, than it needs (needs a running lab)
	python3 scripts/check_netpol.py $(KAGENT_NS)

.PHONY: down
down: ## Delete the kind cluster
	kind delete cluster --name $(CLUSTER)
