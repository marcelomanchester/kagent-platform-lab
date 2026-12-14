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

    def test_nonroot_advice_with_unprivileged_image_passes(self):
        answer = ("Set runAsNonRoot: true and switch the image to nginxinc/nginx-unprivileged:1.27, "
                  "which listens on 8080, so move containerPort and the probes to 8080.")
        self.assertEqual(ev.grade(BY_ID["catalog-hardening"], "completed", ["manifest-reviewer-agent"], answer), [])

    def test_nonroot_advice_on_stock_nginx_fails(self):
        # The bug from #5: runAsNonRoot on stock nginx stops it from starting.
        answer = "Readiness probe uses 8080 but nginx listens on 80. Add a securityContext with runAsNonRoot: true."
        failures = ev.grade(BY_ID["catalog-readiness-probe"], "completed",
                            ["k8s-triage-agent", "manifest-reviewer-agent"], answer)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("runAsNonRoot", failures[0])

    def test_read_only_root_without_emptydir_fails(self):
        answer = ("Use nginxinc/nginx-unprivileged on port 8080 with runAsNonRoot, "
                  "and set readOnlyRootFilesystem: true.")
        failures = ev.grade(BY_ID["catalog-hardening"], "completed", ["manifest-reviewer-agent"], answer)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("emptyDir", failures[0])

    def test_answer_without_hardening_advice_skips_conditional_rules(self):
        answer = "Readiness probe uses port 8080 but nginx listens on 80. Add a PodDisruptionBudget."
        self.assertEqual(ev.grade(BY_ID["catalog-readiness-probe"], "completed",
                                  ["k8s-triage-agent", "manifest-reviewer-agent"], answer), [])

    def test_waiting_for_input_fails(self):
        failures = ev.grade(BY_ID["checkout-image-pull"], "input-required", ["k8s-triage-agent"], "")
        self.assertIn("state=input-required", failures)


class TriageScenarioTest(unittest.TestCase):
    """One right and one wrong answer for each triage-only scenario (#6)."""
    CASES = {
        "orders-oomkilled": (
            "The container is OOMKilled (exit code 137): it uses about 256 MiB but the memory limit is 64Mi. "
            "Raise limits.memory or reduce the allocation.",
            "The image tag does not exist, so the pull fails with ImagePullBackOff."),
        "payments-missing-secret": (
            "CreateContainerConfigError: the env var DATABASE_URL references Secret payments-db, which is not found "
            "in the demo namespace. Create the Secret with key url.",
            "The readiness probe targets the wrong port, so the pod is never ready."),
        "search-pending": (
            "The pod is Pending: FailedScheduling, Insufficient cpu. It requests 64 CPUs and no node has that much; "
            "lower resources.requests.cpu.",
            "The pod is Pending because the PersistentVolumeClaim is unbound."),
        "inventory-selector-mismatch": (
            "The Service selector is app.kubernetes.io/name=inventory-api, but the pods carry the label "
            "app.kubernetes.io/name=inventory, so no endpoints match.",
            "The pods are not ready because the readiness probe fails."),
    }

    def test_right_answers_pass(self):
        for sid, (right, _) in self.CASES.items():
            with self.subTest(sid):
                self.assertEqual(ev.grade(BY_ID[sid], "completed", ["k8s-triage-agent"], right), [])

    def test_wrong_root_causes_fail(self):
        for sid, (_, wrong) in self.CASES.items():
            with self.subTest(sid):
                failures = ev.grade(BY_ID[sid], "completed", ["k8s-triage-agent"], wrong)
                self.assertTrue(any("missing" in f for f in failures), failures)

    def test_claiming_to_create_the_secret_fails(self):
        for claim in ("I created it", "I have created it", "I've created it"):
            with self.subTest(claim):
                answer = f"Secret payments-db was not found, so {claim}."
                failures = ev.grade(BY_ID["payments-missing-secret"], "completed", ["k8s-triage-agent"], answer)
                self.assertTrue(any("forbidden" in f for f in failures), failures)

    def test_every_demo_workload_has_a_scenario(self):
        demo = Path(__file__).resolve().parent.parent / "demo"
        workloads = {f"demo/{f.name}" for f in demo.glob("*.yaml")} - {"demo/namespace.yaml", "demo/kustomization.yaml"}
        self.assertEqual(workloads, {s["workload"] for s in SCENARIOS["scenarios"]})

class SessionReuseTest(unittest.TestCase):
    @staticmethod
    def run_with(*sessions):
        return {"id": "s", "passed": True, "failures": [], "specialist_sessions": list(sessions)}

    def test_shared_specialist_session_fails_both_runs(self):
        # The leak found in the first RUNS=2 eval: one triage session behind every run.
        results = [self.run_with("triage-1", "review-1"), self.run_with("triage-1", "review-2")]
        ev.flag_session_reuse(results)
        self.assertTrue(all(not r["passed"] for r in results))
        self.assertIn("shared by 2 runs", results[0]["failures"][0])

    def test_isolated_sessions_pass(self):
        results = [self.run_with("triage-1", "review-1"), self.run_with("triage-2", "review-2")]
        ev.flag_session_reuse(results)
        self.assertTrue(all(r["passed"] for r in results))

    def test_specialist_sessions_are_read_from_delegation_results(self):
        task = {"history": [{"parts": [
            {"kind": "data", "data": {"name": "x", "response": {"subagent_session_id": "abc"}}},
            {"kind": "data", "data": {"name": "y", "response": {"result": "no session"}}},
        ]}]}
        self.assertEqual(ev.specialist_sessions(task), {"abc"})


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
