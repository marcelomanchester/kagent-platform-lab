#!/usr/bin/env python3
"""Fail if an agent pod can reach more, or less, than its Agent resource needs.

Usage: check_netpol.py <namespace>

Network plugins that don't implement NetworkPolicy ignore it silently, so this sends real
traffic. For every Agent it starts a short-lived pod with the labels of that agent's real
pods, which makes the same policies apply, and opens TCP connections to a fixed set of
targets: a sample of what must be blocked, not every possible destination. What should
work is derived from the Agent's tools. A control pod with no agent labels must reach every
target: otherwise "blocked" could just mean the target is down.
"""
import json
import subprocess
import sys
import time

IMAGE = "busybox:1.37.0"
CONTROL = "control"
BASELINE = {"controller", "model-api"}
TOOL_SERVER = "kagent-tool-server"
TRACES = "traces"  # only a target while `make observability` has tracing on
TIMEOUT = 180


def targets(namespace, agents):
    """Map a target name to the host and port to connect to."""
    found = {
        "controller": (f"kagent-controller.{namespace}", 8083),
        "tool-server": (f"kagent-tools.{namespace}", 8084),
        "database": (f"kagent-postgresql.{namespace}", 5432),
        "ui": (f"kagent-ui.{namespace}", 8080),
        "kubernetes-api": ("kubernetes.default", 443),
        "model-api": ("api.anthropic.com", 443),
        "internet": ("1.1.1.1", 443),
        "internet-http": ("1.1.1.1", 80),
        # Other ports on pods the agents may otherwise talk to.
        "tool-server-metrics": (f"kagent-tools-metrics.{namespace}", 8085),
        "dns-metrics": ("kube-dns.kube-system", 9153),
    }
    for agent in agents:
        name = agent["metadata"]["name"]
        found[f"agent/{name}"] = (f"{name}.{namespace}", 8080)
    return found


def tracing_on(deployment):
    """True if the controller configured this agent's pods to export traces."""
    return any(env["name"] == "OTEL_TRACING_ENABLED" and env.get("value") == "true"
               for container in deployment["spec"]["template"]["spec"]["containers"]
               for env in container.get("env") or [])


def expected(agent):
    """Return the targets an Agent needs, from its declared tools."""
    needs = set(BASELINE)
    for tool in agent["spec"].get("declarative", {}).get("tools") or []:
        if tool["type"] == "Agent":
            needs.add(f"agent/{tool['agent']['name']}")
        elif tool["type"] == "McpServer":
            server = tool["mcpServer"]["name"]
            # Another server has no target here, so problems() reports it until it gets one.
            needs.add("tool-server" if server == TOOL_SERVER else f"mcp/{server}")
    return needs


def parse(log):
    """Turn "<target> open|blocked" lines into a dict of target to bool."""
    lines = [line.split() for line in log.splitlines()]
    return {line[0]: line[1] == "open" for line in lines
            if len(line) == 2 and line[1] in ("open", "blocked")}


def problems(agent, needs, reached, control):
    """Compare what a probe reached with what its agent needs."""
    found = [f"{agent}: needs {target}, which this check has no target for"
             for target in sorted(needs - control.keys())]
    for target in sorted(control):
        if target not in reached:
            found.append(f"{agent}: no result for {target}")
        elif not control[target]:
            continue  # reported once, for the control pod
        elif target in needs and not reached[target]:
            found.append(f"{agent}: cannot reach {target}, which it needs")
        elif target not in needs and reached[target]:
            found.append(f"{agent}: can reach {target}, which it does not need")
    return found


def deployment_of(deployments, agent):
    """Return an agent's Deployment, which holds its real pod labels and settings."""
    for deployment in deployments:
        if deployment["metadata"]["name"] == agent:
            return deployment
    raise RuntimeError(f"agent {agent} has no Deployment, so its pod labels are unknown")


def probe_pod(namespace, name, labels, where):
    # A new pod can have a moment of open network before the plugin sees it, hence the sleep.
    script = "sleep 10\n" + "\n".join(
        f"if nc -z -w 5 {host} {port} 2>/dev/null; then echo '{target} open'; "
        f"else echo '{target} blocked'; fi"
        for target, (host, port) in where.items())
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": name, "namespace": namespace, "labels": labels},
        "spec": {
            "restartPolicy": "Never",
            "automountServiceAccountToken": False,
            "terminationGracePeriodSeconds": 0,
            "containers": [{
                "name": "probe", "image": IMAGE, "command": ["sh", "-c", script],
                # Never ready: the labels match the agent's Service, which must not
                # send it real traffic.
                "readinessProbe": {"exec": {"command": ["false"]}},
                "resources": {"requests": {"cpu": "10m", "memory": "16Mi"},
                              "limits": {"memory": "32Mi"}},
                "securityContext": {
                    "runAsNonRoot": True, "runAsUser": 65534,
                    "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                    "capabilities": {"drop": ["ALL"]},
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
            }],
        },
    }


def kubectl(*args, stdin=None):
    result = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"kubectl {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def run_probes(namespace, labels, where):
    """Run one probe per entry in labels, and return their results by the same name."""
    suffix = str(int(time.time()))
    pods = {name: f"netpol-check-{i}-{suffix}" for i, name in enumerate(labels)}
    manifests = [probe_pod(namespace, pod, labels[name], where) for name, pod in pods.items()]
    try:
        kubectl("create", "-f", "-",
                stdin=json.dumps({"apiVersion": "v1", "kind": "List", "items": manifests}))
        kubectl("wait", "pod", *pods.values(), "-n", namespace,
                "--for=jsonpath={.status.phase}=Succeeded", f"--timeout={TIMEOUT}s")
        return {name: parse(kubectl("logs", pod, "-n", namespace)) for name, pod in pods.items()}
    except RuntimeError:
        status = subprocess.run(["kubectl", "get", "pod", *pods.values(), "-n", namespace],
                                capture_output=True, text=True)
        print(status.stdout + status.stderr, file=sys.stderr)
        raise
    finally:
        try:
            kubectl("delete", "pod", *pods.values(), "-n", namespace, "--ignore-not-found")
        except RuntimeError as error:  # don't hide the result, or the first error
            print(f"warning: probe pods left behind: {error}", file=sys.stderr)


def main(namespace):
    agents = json.loads(kubectl("get", "agents.kagent.dev", "-n", namespace, "-o", "json"))["items"]
    if not agents:
        sys.exit(f"no agents in namespace {namespace}: nothing to check")
    deployments = json.loads(kubectl("get", "deployments", "-n", namespace, "-o", "json"))["items"]
    labels = {CONTROL: {"app.kubernetes.io/part-of": "kagent-platform-lab"}}
    needs = {}
    for agent in agents:
        name = agent["metadata"]["name"]
        deployment = deployment_of(deployments, name)
        labels[name] = deployment["spec"]["template"]["metadata"].get("labels") or {}
        needs[name] = expected(agent) | ({TRACES} if tracing_on(deployment) else set())
    where = targets(namespace, agents)
    if any(TRACES in need for need in needs.values()):
        where[TRACES] = ("tempo.observability", 4317)
    results = run_probes(namespace, labels, where)
    control = {target: results[CONTROL].get(target, False) for target in where}

    failures = [f"{CONTROL}: cannot reach {target}, so a blocked agent proves nothing"
                for target, is_open in control.items() if not is_open]
    for agent in agents:
        name = agent["metadata"]["name"]
        failures += problems(name, needs[name], results[name], control)
        print(f"{name} reaches: {', '.join(sorted(t for t, o in results[name].items() if o))}")
    for failure in failures:
        print(f"FAIL  {failure}")
    if failures:
        sys.exit(1)
    print(f"OK  {len(agents)} agents reach what they need and no other target; the control pod "
          f"reaches all {len(where)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        main(sys.argv[1])
    except RuntimeError as error:
        sys.exit(str(error))
