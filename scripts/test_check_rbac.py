"""Unit tests for the read-only RBAC check. No cluster needed."""
import unittest

from check_rbac import violations


def status(resources, verbs, **extra):
    return {"resourceRules": [{"apiGroups": [""], "resources": resources, "verbs": verbs}], **extra}


class ViolationsTest(unittest.TestCase):
    def test_reads_pass(self):
        self.assertEqual(violations(status(["pods", "pods/log"], ["get", "list", "watch"])), [])

    def test_self_reviews_pass(self):
        self.assertEqual(violations(status(["selfsubjectaccessreviews"], ["create"])), [])

    def test_each_write_verb_fails(self):
        for verb in ("create", "update", "patch", "delete", "deletecollection", "impersonate", "*"):
            with self.subTest(verb=verb):
                self.assertEqual(violations(status(["pods"], ["get", verb])), [f"pods: {verb}"])

    def test_cluster_admin_fails(self):
        self.assertTrue(violations(status(["*"], ["*"])))

    def test_sensitive_reads_fail(self):
        for resource in ("secrets", "pods/exec", "nodes/proxy", "*"):
            with self.subTest(resource=resource):
                self.assertEqual(violations(status([resource], ["get"])), [f"{resource}: get (sensitive)"])

    def test_non_resource_writes_fail(self):
        rules = {"nonResourceRules": [{"nonResourceURLs": ["*"], "verbs": ["*"]}]}
        self.assertEqual(violations(rules), ["*: *"])

    def test_incomplete_rule_list_fails(self):
        self.assertTrue(violations(status(["pods"], ["get"], incomplete=True, evaluationError="webhook")))


if __name__ == "__main__":
    unittest.main()
