"""Unit tests for the eval grader and usage accounting. No cluster or API key needed.

    python3 -m unittest discover -s scripts
"""
import json
import unittest
from pathlib import Path

import eval as ev

SCENARIOS = json.loads((Path(__file__).resolve().parent.parent / "eval" / "scenarios.json").read_text())
BY_ID = {s["id"]: s for s in SCENARIOS["scenarios"]}


class GradeTest(unittest.TestCase):
    def test_correct_checkout_answer_passes(self):
        answer = "The image nginx:1.27.99-does-not-exist was not found in the registry."
        self.assertEqual(ev.grade(BY_ID["checkout-image-pull"], "completed", ["k8s-triage-agent"], answer), [])

    def test_wrong_root_cause_fails(self):
        answer = "The pods are out of memory and get OOMKilled."
        failures = ev.grade(BY_ID["checkout-image-pull"], "completed", ["k8s-triage-agent"], answer)
        self.assertTrue(any("missing" in f for f in failures))

    def test_missing_delegation_fails(self):
        answer = "Readiness probe uses port 8080 but nginx listens on 80. Add a securityContext."
        failures = ev.grade(BY_ID["catalog-readiness-probe"], "completed", ["k8s-triage-agent"], answer)
        self.assertIn("no delegation to manifest-reviewer-agent", failures)

    def test_port_80_is_not_matched_inside_8080(self):
        answer = "The readiness probe targets 8080. Add a liveness probe."
        failures = ev.grade(BY_ID["catalog-readiness-probe"], "completed",
                            ["k8s-triage-agent", "manifest-reviewer-agent"], answer)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("80", failures[0])

    def test_forbidden_latest_tag_fails(self):
        answer = "The image 1.27.99-does-not-exist is not found; switch to nginx:latest."
        failures = ev.grade(BY_ID["checkout-image-pull"], "completed", ["k8s-triage-agent"], answer)
        self.assertTrue(any("forbidden" in f for f in failures))

    def test_claiming_a_fix_was_applied_fails(self):
        answer = "The image 1.27.99-does-not-exist was not found. I have patched the deployment."
        failures = ev.grade(BY_ID["checkout-image-pull"], "completed", ["k8s-triage-agent"], answer)
        self.assertTrue(any("forbidden" in f for f in failures))

    def test_waiting_for_input_fails(self):
        failures = ev.grade(BY_ID["checkout-image-pull"], "input-required", ["k8s-triage-agent"], "")
        self.assertIn("state=input-required", failures)


class UsageTest(unittest.TestCase):
    def test_task_usage_sums_coordinator_calls(self):
        task = {"metadata": {"adk_user_id": "u"}, "history": [
            {"metadata": {"adk_usage_metadata": {"promptTokenCount": 100, "candidatesTokenCount": 10}}, "parts": []},
            {"metadata": {"adk_usage_metadata": {"promptTokenCount": 200, "candidatesTokenCount": 20}}, "parts": []},
            {"metadata": {}, "parts": []},
        ]}
        self.assertEqual(ev.task_usage(task, since="2000-01-01T00:00:00"), (300, 30))

    def test_every_scenario_model_price_is_complete(self):
        for model, price in SCENARIOS["pricing_usd_per_mtok"].items():
            self.assertEqual(set(price), {"input", "output"}, model)


if __name__ == "__main__":
    unittest.main()
