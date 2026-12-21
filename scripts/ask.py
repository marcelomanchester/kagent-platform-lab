#!/usr/bin/env python3
"""Ask a kagent agent a question over A2A (JSON-RPC message/send).

Uses only the standard library, so it works whatever kagent CLI version is
installed. Expects the kagent controller on localhost:8083 (`make ask` sets up
the port-forward).

A tool listed under `requireApproval` pauses the task in `input-required`. The
pending tool calls are printed, and `decide()` answers them (kagent's
human-in-the-loop protocol on top of A2A).

    python3 scripts/ask.py <agent> "<question>"
"""
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE_URL = os.environ.get("KAGENT_URL", "http://localhost:8083")
NAMESPACE = os.environ.get("KAGENT_NS", "kagent")


CONFIRMATION = "adk_request_confirmation"
DECISIONS = ("approve", "reject")


def send(agent: str, parts: list[dict], task: dict | None = None) -> dict:
    """Send one user message. With `task`, the message continues that task."""
    message = {"kind": "message", "role": "user", "messageId": str(uuid.uuid4()), "parts": parts}
    if task:
        message["taskId"] = task["id"]
        if task.get("contextId"):
            message["contextId"] = task["contextId"]
    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send", "params": {"message": message}}
    req = urllib.request.Request(
        f"{BASE_URL}/api/a2a/{NAMESPACE}/{agent}/",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.load(resp)


def ask(agent: str, question: str) -> dict:
    return send(agent, [{"kind": "text", "text": question}])


def decide(agent: str, task: dict, decision: str) -> dict:
    """Approve or reject every tool call the paused task is waiting on."""
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}, not {decision!r}")
    return send(agent, [{"kind": "data", "data": {"decision_type": decision}, "metadata": {}},
                        {"kind": "text", "text": decision}], task)


def approval_requests(task: dict) -> list[dict]:
    """Tool calls a paused task wants approved, as {"name", "args", "id"}.

    When a specialist asked, the coordinator's request wraps the specialist's
    tool calls in `hitl_parts`; those inner calls are what a human approves.
    """
    if task.get("status", {}).get("state") != "input-required":
        return []
    calls = []
    for part in (task["status"].get("message") or {}).get("parts", []):
        data = part.get("data") or {}
        if part.get("kind") != "data" or data.get("name") != CONFIRMATION:
            continue
        args = data.get("args") or {}
        inner = ((args.get("toolConfirmation") or {}).get("payload") or {}).get("hitl_parts") or []
        for call in [p.get("originalFunctionCall") for p in inner] or [args.get("originalFunctionCall")]:
            if call:
                calls.append({"name": call.get("name", ""), "args": call.get("args") or {}, "id": call.get("id")})
    return calls


def delegations(task: dict) -> list[str]:
    """Names of the agents and tools the agent called, in order, without duplicates."""
    names: list[str] = []
    for message in task.get("history", []):
        for part in message.get("parts", []):
            data = part.get("data") or {}
            name = data.get("name", "").removeprefix(f"{NAMESPACE}__NS__").replace("_", "-")
            if part.get("kind") == "data" and name and name not in names and data.get("name") != CONFIRMATION:
                names.append(name)
    return names


def final_text(task: dict) -> str:
    parts = (task.get("status", {}).get("message") or {}).get("parts", [])
    for artifact in task.get("artifacts", []):
        parts += artifact.get("parts", [])
    return "\n".join(p["text"] for p in parts if p.get("kind") == "text")


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    agent, question = sys.argv[1], sys.argv[2]
    try:
        resp = ask(agent, question)
    except urllib.error.URLError as err:
        print(f"Cannot reach kagent at {BASE_URL}: {err.reason}", file=sys.stderr)
        return 1
    if "error" in resp:
        print(f"A2A error: {resp['error']}", file=sys.stderr)
        return 1
    task = resp["result"]
    state = task.get("status", {}).get("state")
    print(f"[{agent}] state={state} delegated_to={' -> '.join(delegations(task)) or 'none'}\n")
    print(final_text(task))
    for call in approval_requests(task):
        print(f"waiting for approval: {call['name']} {json.dumps(call['args'], sort_keys=True)}")
    return 0 if state == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
