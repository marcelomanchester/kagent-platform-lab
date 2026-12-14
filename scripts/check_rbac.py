#!/usr/bin/env python3
"""Fail if a service account can do more than read the cluster.

Usage: check_rbac.py system:serviceaccount:<namespace>:<name>

Asks the API server for every rule that applies to the account, in every namespace (the
same API as `kubectl auth can-i --list`), so a new write permission is caught without
having to list it here. Then uses `kubectl auth can-i` to confirm the reads the agents
depend on still work: an account with no permissions at all must not pass.
"""
import json
import subprocess
import sys

READ_VERBS = {"get", "list", "watch"}
# Kubernetes lets every authenticated user ask about its own permissions.
SELF_REVIEWS = {"selfsubjectaccessreviews", "selfsubjectrulesreviews", "selfsubjectreviews"}
# Reading these leaks credentials or, for the subresources, can run commands in pods.
FORBIDDEN_READS = {
    "*", "secrets", "pods/exec", "pods/attach", "pods/portforward", "pods/proxy",
    "services/proxy", "nodes/proxy", "*/exec", "*/attach", "*/portforward", "*/proxy", "*/*",
}
REQUIRED_READS = [
    "pods", "pods --subresource=log", "events", "services", "nodes", "deployments.apps",
    "endpointslices.discovery.k8s.io", "poddisruptionbudgets.policy",
]


def violations(status):
    """Return a sorted list of problems found in a SelfSubjectRulesReview status."""
    found = set()
    if status.get("incomplete"):
        found.add(f"rule list is incomplete: {status.get('evaluationError', 'unknown reason')}")
    for rule in status.get("resourceRules") or []:
        verbs = set(rule.get("verbs") or [])
        for resource in rule.get("resources") or []:
            if resource in SELF_REVIEWS and verbs <= {"create"}:
                continue
            if verbs - READ_VERBS:
                found.add(f"{resource}: {', '.join(sorted(verbs - READ_VERBS))}")
            if resource in FORBIDDEN_READS and verbs & READ_VERBS:
                found.add(f"{resource}: {', '.join(sorted(verbs & READ_VERBS))} (sensitive)")
    for rule in status.get("nonResourceRules") or []:
        extra = set(rule.get("verbs") or []) - {"get"}
        if extra:
            found.add(f"{', '.join(rule.get('nonResourceURLs') or [])}: {', '.join(sorted(extra))}")
    return sorted(found)


def kubectl(*args, stdin=None):
    return subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True)


def rules_for(account, namespace):
    review = {
        "apiVersion": "authorization.k8s.io/v1",
        "kind": "SelfSubjectRulesReview",
        "spec": {"namespace": namespace},
    }
    # Client-side validation would read CRDs as the account, which it may not be allowed to do.
    result = kubectl("create", "--as", account, "--validate=false", "-o", "json", "-f", "-",
                     stdin=json.dumps(review))
    if result.returncode:
        sys.exit(f"cannot list permissions of {account} in {namespace}: {result.stderr.strip()}")
    return json.loads(result.stdout)["status"]


def main(account):
    namespaces = kubectl("get", "namespaces", "-o", "jsonpath={.items[*].metadata.name}")
    if namespaces.returncode:
        sys.exit(f"cannot list namespaces: {namespaces.stderr.strip()}")

    problems = {}
    for namespace in namespaces.stdout.split():
        for problem in violations(rules_for(account, namespace)):
            problems.setdefault(problem, []).append(namespace)
    for problem, where in sorted(problems.items()):
        print(f"FAIL  {problem}  [{', '.join(where)}]")

    # `can-i get pods/log` would ask about a pod named "log"; subresources need the flag.
    missing = [r for r in REQUIRED_READS
               if kubectl("auth", "can-i", "get", *r.split(), "--all-namespaces",
                          "--as", account).stdout.strip() != "yes"]
    for resource in missing:
        print(f"FAIL  cannot read {resource}, which the agents need")

    if problems or missing:
        sys.exit(1)
    print(f"OK  {account} is read-only in every namespace and can read what the agents need")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
