# Demo workloads

Each workload is broken in exactly **one** way, so you can check whether the agents find the right root cause.

| Workload | Symptom | Root cause | Try asking |
|---|---|---|---|
| `checkout` | Pods stuck in `ImagePullBackOff` | Image tag `nginx:1.27.99-does-not-exist` does not exist | "Why is checkout in the demo namespace not ready?" |
| `catalog` | Pods `Running` but never `Ready` | Readiness probe hits port 8080; nginx listens on 80 | "catalog has 0/2 ready replicas. What's wrong, and is the manifest production-ready?" |

The second question makes the coordinator use both specialists: triage for the probe, then review for hardening gaps (no securityContext, no PodDisruptionBudget).

Ask "Harden the securityContext of catalog. What exactly should I change so it still starts?" to check that hardening advice is applicable: stock `nginx` runs as root, so `runAsNonRoot` needs the `nginxinc/nginx-unprivileged` image (port 8080), and `readOnlyRootFilesystem` needs `emptyDir` mounts. The `catalog-hardening` eval scenario asserts this.
