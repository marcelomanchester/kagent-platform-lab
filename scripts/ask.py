#!/usr/bin/env python3
"""Ask a kagent agent a question over A2A (JSON-RPC message/send).

Uses only the standard library, so it works whatever kagent CLI version is
installed. Expects the kagent controller on localhost:8083 (`make ask` sets up
the port-forward).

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


def ask(agent: str, question: str) -> dict:
    body = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "kind": "message",
                "role": "user",
                "messageId": str(uuid.uuid4()),
                "parts": [{"kind": "text", "text": question}],
            }
        },
    }
    req = urllib.request.Request(
        f"{BASE_URL}/api/a2a/{NAMESPACE}/{agent}/",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.load(resp)


def delegations(task: dict) -> list[str]:
    """Names of the agents and tools the agent called, in order, without duplicates."""
    names: list[str] = []
    for message in task.get("history", []):
        for part in message.get("parts", []):
            data = part.get("data") or {}
            name = data.get("name", "").removeprefix(f"{NAMESPACE}__NS__").replace("_", "-")
            if part.get("kind") == "data" and name and name not in names:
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
    return 0 if state == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
