#!/usr/bin/env bash
# Fail if the README version badges drift from their sources of truth:
# KAGENT_VERSION in the Makefile and the kindest/node image in kind/cluster.yaml.
#   scripts/check-badges.sh <kagent-version> [readme] [kind-config]
set -euo pipefail
kagent="$1"
readme="${2:-README.md}"
kind_config="${3:-kind/cluster.yaml}"

grep -q "badge/kagent-${kagent}-" "$readme" \
  || { echo "README kagent badge does not match KAGENT_VERSION=${kagent}" >&2; exit 1; }

versions=$(sed -n 's|.*kindest/node:v\([0-9.]*\)@sha256:.*|\1|p' "$kind_config" | sort -u)
[ "$(printf '%s\n' "$versions" | grep -c .)" = 1 ] \
  || { echo "every kind node must use the same digest-pinned kindest/node image" >&2; exit 1; }

grep -q "badge/Kubernetes-${versions}-" "$readme" \
  || { echo "README Kubernetes badge does not match kind node v${versions}" >&2; exit 1; }
