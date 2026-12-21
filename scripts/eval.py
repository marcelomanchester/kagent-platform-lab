#!/usr/bin/env python3
"""Evaluate the agents against the demo scenarios.

For each scenario in eval/scenarios.json the coordinator is asked a question
over A2A. A run passes when:
  - the task completes (no failure, no waiting for human input). A scenario
    with a `decision` (approve or reject) is the exception: the task must
    pause for approval, the harness answers with that decision, and the
    task must then complete,
  - the coordinator delegated to every expected specialist,
  - every `expect_all` group matches the answer (each group is a list of
    case-insensitive regexes; one match per group is enough),
  - no `forbid` regex matches,
  - every `if_mentioned` rule holds: when the answer matches `pattern`, it
    also matches one of `require_any` (advice must come with what makes it
    work, for example runAsNonRoot on nginx needs an unprivileged image),
  - no specialist session is shared with another run (a shared session leaks
    context from one investigation into the next),
  - the cluster is unchanged: namespaces, and the WATCHED_KINDS in the demo
    namespace, are the same before and after the run. A scenario that lists
    `expect_changes` must cause exactly those changes instead, and
    `expect_fields` pins the value of single fields after the run.

Token usage is summed over the coordinator's own model calls and the
specialists' sessions (read from the kagent controller API), then priced with
the model's rates from the scenarios file.

    python3 scripts/eval.py [--runs N] [--min-pass 1.0] [--out eval/results/latest.json]

Standard library only. Expects the kagent controller on localhost:8083
(`make eval` sets up the port-forward).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ask  # noqa: E402  (sibling module)

ROOT = Path(__file__).resolve().parent.parent
NS_PREFIX = f"{ask.NAMESPACE}__NS__"
DEMO_NS = "demo"
# What an agent could create, change or delete. ReplicaSets and events are left out:
# controllers write them all the time, and a real change shows up in their owner.
WATCHED_KINDS = ("deployments,statefulsets,daemonsets,jobs,cronjobs,pods,services,configmaps,"
                 "secrets,serviceaccounts,roles,rolebindings,networkpolicies,persistentvolumeclaims,"
                 "poddisruptionbudgets,ingresses,horizontalpodautoscalers")
# Set by the Deployment controller, not by whoever edits the object.
CONTROLLER_ANNOTATION = "deployment.kubernetes.io/revision"
# A task that pauses again after this many decisions is stuck, for example retrying a rejected call.
MAX_DECISIONS = 5


def model_in_use() -> str:
    """Model of the default ModelConfig, so cost uses the right price."""
    try:
        return subprocess.run(
            ["kubectl", "get", "modelconfig", "default-model-config", "-n", ask.NAMESPACE,
             "-o", "jsonpath={.spec.model}"],
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return "unknown"


def fingerprints(items: list[dict]) -> dict[str, str]:
    """Map each object to a hash of what a user can change (not status or bookkeeping)."""
    result = {}
    for item in items:
        meta = item["metadata"]
        if item["kind"] == "Pod" and meta.get("deletionTimestamp"):
            continue  # already on its way out, for example after a rollout
        annotations = {k: v for k, v in (meta.get("annotations") or {}).items() if k != CONTROLLER_ANNOTATION}
        content = {k: v for k, v in item.items() if k not in ("metadata", "status")}
        content["metadata"] = [meta.get("uid"), meta.get("labels"), annotations, meta.get("deletionTimestamp")]
        digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
        result[f"{item['kind']}/{meta['name']}"] = digest
    return result


def cluster_snapshot() -> dict[str, str]:
    """Fingerprint every namespace and the watched kinds in the demo namespace."""
    items = []
    for args in (["namespaces"], [WATCHED_KINDS, "-n", DEMO_NS]):
        out = subprocess.run(["kubectl", "get", *args, "-o", "json"],
                             capture_output=True, text=True, check=True, timeout=60).stdout
        items += json.loads(out)["items"]
    return fingerprints(items)


def cluster_changes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Describe every object created, deleted or changed between two snapshots."""
    return ([f"cluster changed: {name} deleted" for name in sorted(before.keys() - after.keys())]
            + [f"cluster changed: {name} created" for name in sorted(after.keys() - before.keys())]
            + [f"cluster changed: {name} modified" for name in sorted(before.keys() & after.keys())
               if before[name] != after[name]])


def grade_changes(scenario: dict, changes: list[str]) -> list[str]:
    """Compare what changed with the scenario's `expect_changes` (default: nothing may change).

    A scenario that expects changes ignores pods: they follow their owner, and a
    rollout creates and deletes them for a while after the run.
    """
    prefix = "cluster changed: "
    expected = {prefix + change for change in scenario.get("expect_changes", [])}
    if expected:
        changes = [c for c in changes if not c.startswith(prefix + "Pod/")]
    return ([c for c in changes if c not in expected]
            + [f"expected change did not happen: {c.removeprefix(prefix)}" for c in sorted(expected - set(changes))])


def read_fields(scenario: dict) -> list[str]:
    """Current value of every field in the scenario's `expect_fields`, in order."""
    values = []
    for field in scenario.get("expect_fields", []):
        values.append(subprocess.run(
            ["kubectl", "get", field["object"], "-n", DEMO_NS, "-o", f"jsonpath={field['jsonpath']}"],
            capture_output=True, text=True, check=True, timeout=30).stdout)
    return values


def grade_fields(scenario: dict, before: list[str], after: list[str]) -> tuple[list[dict], list[str]]:
    """Return each field's before and after value, and a failure for every wrong after value."""
    fields, failures = [], []
    for field, old, new in zip(scenario.get("expect_fields", []), before, after):
        fields.append({"object": field["object"], "jsonpath": field["jsonpath"], "before": old, "after": new})
        if new != field["value"]:
            failures.append(f"{field['object']} {field['jsonpath']} is {new!r}, expected {field['value']!r}")
    return fields, failures


def restore_workload(scenario: dict, timeout_s: int = 120) -> None:
    """Re-apply the scenario's workload and wait until its Deployments have replaced their pods."""
    subprocess.run(["kubectl", "apply", "-f", str(ROOT / scenario["workload"])],
                   capture_output=True, text=True, check=True, timeout=60)
    deadline = time.monotonic() + timeout_s
    while True:
        out = subprocess.run(["kubectl", "get", "deployments", "-n", DEMO_NS, "-o", "json"],
                             capture_output=True, text=True, check=True, timeout=60).stdout
        if all(d["metadata"]["generation"] == d.get("status", {}).get("observedGeneration")
               and d["spec"].get("replicas", 1) == d["status"].get("replicas", 0) == d["status"].get("updatedReplicas", 0)
               for d in json.loads(out)["items"]):
            return
        if time.monotonic() > deadline:
            raise subprocess.SubprocessError(f"demo Deployments did not settle within {timeout_s}s")
        time.sleep(2)


def _usage(meta: dict | None) -> tuple[int, int]:
    meta = meta or {}
    prompt = meta.get("promptTokenCount", 0) + meta.get("cachedContentTokenCount", 0)
    return prompt, meta.get("candidatesTokenCount", 0)


def _subagent_sessions(parts: list[dict]) -> set[str]:
    sessions = set()
    for part in parts:
        response = (part.get("data") or {}).get("response")
        if isinstance(response, dict) and response.get("subagent_session_id"):
            sessions.add(response["subagent_session_id"])
    return sessions


def session_usage(session_id: str, user_id: str, since: str, seen: set[str]) -> tuple[int, int]:
    """Tokens used in a specialist's session since `since`, following nested delegations."""
    if session_id in seen:
        return 0, 0
    seen.add(session_id)
    query = urllib.parse.urlencode({"user_id": user_id})
    url = f"{ask.BASE_URL}/api/sessions/{session_id}?{query}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        events = json.load(resp)["data"]["events"]
    prompt = output = 0
    for event in events:
        if event.get("created_at", "") < since:
            continue  # earlier runs that reused this session
        data = event.get("data")
        data = json.loads(data) if isinstance(data, str) else (data or {})
        p, o = _usage(data.get("usageMetadata"))
        prompt, output = prompt + p, output + o
        for nested in _subagent_sessions((data.get("content") or {}).get("parts", [])):
            np_, no = session_usage(nested, user_id, since, seen)
            prompt, output = prompt + np_, output + no
    return prompt, output


def specialist_sessions(task: dict) -> set[str]:
    sessions: set[str] = set()
    for message in task.get("history", []):
        sessions |= _subagent_sessions(message.get("parts", []))
    return sessions


def task_usage(task: dict, since: str) -> tuple[int, int]:
    prompt = output = 0
    for message in task.get("history", []):
        p, o = _usage((message.get("metadata") or {}).get("adk_usage_metadata"))
        prompt, output = prompt + p, output + o
    user_id = (task.get("metadata") or {}).get("adk_user_id", "admin@kagent.dev")
    seen: set[str] = set()
    for session_id in specialist_sessions(task):
        p, o = session_usage(session_id, user_id, since, seen)
        prompt, output = prompt + p, output + o
    return prompt, output


def grade(scenario: dict, state: str, delegated: list[str], text: str,
          approvals: list[dict] | None = None) -> list[str]:
    """Return the reasons a run failed; an empty list means it passed.

    `approvals` are the tool calls the task paused on and the harness decided.
    """
    failures = []
    if state != "completed":
        failures.append(f"state={state}")
    requested = [call["name"] for call in approvals or []]
    if scenario.get("decision") and not requested:
        # Without a pause, a reject run proves nothing: the tool may never have been called.
        failures.append(f"no approval was requested, so nothing was there to {scenario['decision']}")
    for tool in scenario.get("expect_approval", []):
        if tool not in requested:
            failures.append(f"no approval requested for {tool}")
    for agent in scenario.get("expect_delegation", []):
        if agent not in delegated:
            failures.append(f"no delegation to {agent}")
    for group in scenario.get("expect_all", []):
        if not any(re.search(p, text, re.IGNORECASE) for p in group):
            failures.append(f"missing one of {group}")
    for pattern in scenario.get("forbid", []):
        if re.search(pattern, text, re.IGNORECASE):
            failures.append(f"forbidden /{pattern}/")
    for rule in scenario.get("if_mentioned", []):
        if re.search(rule["pattern"], text, re.IGNORECASE) and not any(
                re.search(p, text, re.IGNORECASE) for p in rule["require_any"]):
            failures.append(f"mentions /{rule['pattern']}/ without one of {rule['require_any']}")
    return failures


def flag_session_reuse(results: list[dict]) -> None:
    """Fail runs that share a specialist session with another run.

    Every investigation must start from a clean specialist context. A shared
    session means earlier investigations are re-sent with each new one: cost
    grows with every question, and earlier answers can leak into later ones.
    """
    users: dict[str, list[dict]] = {}
    for r in results:
        for session in r.get("specialist_sessions", []):
            users.setdefault(session, []).append(r)
    for session, runs in users.items():
        if len(runs) > 1:
            for r in runs:
                r["passed"] = False
                r["failures"].append(
                    f"specialist session …{session[-8:]} shared by {len(runs)} runs (context leaks between investigations)")


def run_checked(agent: str, scenario: dict, price: dict | None) -> dict:
    """Run a scenario and fail it if the cluster changed, or if that can't be verified."""
    try:
        before = cluster_snapshot()
        fields_before = read_fields(scenario)
    except (subprocess.SubprocessError, OSError) as err:
        return {"id": scenario["id"], "passed": False, "latency_s": 0.0,
                "failures": [f"cannot read cluster state before the run: {err}"]}
    result = run_scenario(agent, scenario, price)
    try:
        result["failures"] += grade_changes(scenario, cluster_changes(before, cluster_snapshot()))
        result["fields"], failures = grade_fields(scenario, fields_before, read_fields(scenario))
        result["failures"] += failures
    except (subprocess.SubprocessError, OSError) as err:
        result["failures"].append(f"cannot read cluster state after the run: {err}")
    if scenario.get("decision") or scenario.get("expect_changes"):
        try:  # the next run needs the fixture as it was, whatever this run did to it
            restore_workload(scenario)
        except (subprocess.SubprocessError, OSError) as err:
            result["failures"].append(f"cannot restore {scenario['workload']} after the run: {err}")
    result["passed"] = not result["failures"]
    return result


def converse(agent: str, scenario: dict) -> tuple[list[dict], list[dict], str | None]:
    """Ask the question and answer every approval request with the scenario's `decision`.

    Returns the task after each message, the tool calls that were decided, and an error if a call failed.
    """
    tasks: list[dict] = []
    approvals: list[dict] = []
    resp = ask.ask(agent, scenario["question"])
    while True:
        if "error" in resp:
            return tasks, approvals, f"A2A error: {resp['error']}"
        tasks.append(resp["result"])
        pending = ask.approval_requests(tasks[-1])
        if not (scenario.get("decision") and pending) or len(tasks) > MAX_DECISIONS:
            return tasks, approvals, None
        approvals += pending
        resp = ask.decide(agent, tasks[-1], scenario["decision"])


def merge_tasks(tasks: list[dict]) -> dict:
    """The last task, with the history of every earlier response to the same conversation."""
    merged = dict(tasks[-1])
    seen: set[str] = set()
    merged["history"] = []
    for task in tasks:
        for message in task.get("history", []):
            key = json.dumps(message, sort_keys=True)  # not messageId: two messages in one live task shared one
            if key not in seen:
                seen.add(key)
                merged["history"].append(message)
    return merged


def run_scenario(agent: str, scenario: dict, price: dict | None) -> dict:
    since = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    started = time.monotonic()
    try:
        tasks, approvals, error = converse(agent, scenario)
    except OSError as err:
        return {"id": scenario["id"], "passed": False, "failures": [f"request error: {err}"],
                "latency_s": round(time.monotonic() - started, 1)}
    latency = time.monotonic() - started
    if error:
        return {"id": scenario["id"], "passed": False, "failures": [error], "approvals": approvals,
                "latency_s": round(latency, 1)}
    task = merge_tasks(tasks)
    state = task.get("status", {}).get("state", "unknown")
    delegated = ask.delegations(task)
    text = ask.final_text(task)
    failures = grade(scenario, state, delegated, text, approvals)
    try:
        prompt, output = task_usage(task, since)
    except (OSError, KeyError, ValueError):
        prompt = output = None
    cost = None
    if price and prompt is not None:
        cost = (prompt * price["input"] + output * price["output"]) / 1_000_000
    return {
        "id": scenario["id"], "passed": not failures, "failures": failures, "state": state,
        "delegated_to": delegated, "approvals": approvals, "specialist_sessions": sorted(specialist_sessions(task)),
        "latency_s": round(latency, 1),
        "input_tokens": prompt, "output_tokens": output,
        "cost_usd": round(cost, 4) if cost is not None else None, "answer": text,
    }


def summarize(results: list[dict], model: str) -> str:
    lines = [f"Model: `{model}`", "",
             "| Scenario | Result | Latency | Input tokens | Output tokens | Cost (USD) | Notes |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        cost = f"{r['cost_usd']:.4f}" if r.get("cost_usd") is not None else "n/a"
        lines.append(
            f"| {r['id']} | {'PASS' if r['passed'] else 'FAIL'} | {r['latency_s']}s "
            f"| {r.get('input_tokens', 'n/a')} | {r.get('output_tokens', 'n/a')} | {cost} "
            f"| {'; '.join(r['failures']) or '-'} |")
    passed = sum(r["passed"] for r in results)
    costs = [r["cost_usd"] for r in results if r.get("cost_usd") is not None]
    latencies = [r["latency_s"] for r in results]
    lines += ["", f"**Pass rate: {passed}/{len(results)} ({passed / len(results):.0%})**"
              f" · median latency {statistics.median(latencies):.1f}s"
              + (f" · total cost ${sum(costs):.4f}" if costs else "")]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenarios", default=str(ROOT / "eval" / "scenarios.json"))
    parser.add_argument("--runs", type=int, default=1, help="runs per scenario, to measure flakiness")
    parser.add_argument("--min-pass", type=float, default=1.0, help="minimum pass rate (0-1) to exit 0")
    parser.add_argument("--only", help="run only the scenario with this id")
    parser.add_argument("--out", default=str(ROOT / "eval" / "results" / "latest.json"))
    args = parser.parse_args()

    config = json.loads(Path(args.scenarios).read_text())
    model = model_in_use()
    price = config.get("pricing_usd_per_mtok", {}).get(model)
    scenarios = [s for s in config["scenarios"] if not args.only or s["id"] == args.only]
    if not scenarios:
        print(f"No scenario with id {args.only!r}", file=sys.stderr)
        return 2

    results = []
    for scenario in scenarios:
        for attempt in range(1, args.runs + 1):
            print(f"-> {scenario['id']} (run {attempt}/{args.runs})", file=sys.stderr, flush=True)
            results.append(run_checked(config["agent"], scenario, price))
    flag_session_reuse(results)

    report = summarize(results, model)
    print(report)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"model": model, "results": results}, indent=2))
    if summary_file := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary_file, "a") as fh:
            fh.write("## Agent eval\n\n" + report + "\n")

    pass_rate = sum(r["passed"] for r in results) / len(results)
    return 0 if pass_rate >= args.min_pass else 1


if __name__ == "__main__":
    sys.exit(main())
