import unittest

from check_netpol import (deployment_of, expected, parse, probe_pod, problems, targets,
                          tracing_on)


def agent(name, *tools):
    return {"metadata": {"name": name}, "spec": {"declarative": {"tools": list(tools)}}}


TOOLS = {"type": "McpServer", "mcpServer": {"name": "kagent-tool-server"}}
DELEGATE = {"type": "Agent", "agent": {"name": "triage"}}


class ExpectedTest(unittest.TestCase):
    def test_needs_follow_the_declared_tools(self):
        self.assertEqual(expected(agent("plain")), {"controller", "model-api"})
        self.assertEqual(expected(agent("triage", TOOLS)),
                         {"controller", "model-api", "tool-server"})
        self.assertEqual(expected(agent("lead", DELEGATE)),
                         {"controller", "model-api", "agent/triage"})

    def test_other_tool_server_is_a_need(self):
        other = {"type": "McpServer", "mcpServer": {"name": "grafana"}}
        self.assertIn("mcp/grafana", expected(agent("a", other)))


class ProblemsTest(unittest.TestCase):
    needs = {"controller"}
    control = {"controller": True, "database": True}

    def check(self, reached, control=None):
        return problems("a", self.needs, reached, control or self.control)

    def test_exact_access_passes(self):
        self.assertEqual(self.check({"controller": True, "database": False}), [])

    def test_extra_access_fails(self):
        self.assertEqual(self.check({"controller": True, "database": True}),
                         ["a: can reach database, which it does not need"])

    def test_missing_access_fails(self):
        self.assertEqual(self.check({"controller": False, "database": False}),
                         ["a: cannot reach controller, which it needs"])

    def test_missing_result_fails(self):
        self.assertEqual(self.check({"controller": True}), ["a: no result for database"])

    def test_need_without_a_target_fails(self):
        found = problems("a", {"controller", "agent/typo"},
                         {"controller": True, "database": False}, self.control)
        self.assertEqual(found, ["a: needs agent/typo, which this check has no target for"])


class ProbeTest(unittest.TestCase):
    def test_parse_ignores_other_output(self):
        self.assertEqual(parse("ui open\ndatabase blocked\nsome error text\n"),
                         {"ui": True, "database": False})

    def test_agent_without_a_deployment_fails(self):
        deployment = {"metadata": {"name": "triage"}}
        self.assertIs(deployment_of([deployment], "triage"), deployment)
        with self.assertRaises(RuntimeError):
            deployment_of([deployment], "missing")

    def test_tracing_is_read_from_the_pod_environment(self):
        def deployment(value):
            env = [{"name": "KEY", "valueFrom": {}}, {"name": "OTEL_TRACING_ENABLED", "value": value}]
            return {"spec": {"template": {"spec": {"containers": [{"env": env}]}}}}
        self.assertTrue(tracing_on(deployment("true")))
        self.assertFalse(tracing_on(deployment("false")))

    def test_probe_has_the_given_labels_and_is_never_ready(self):
        where = targets("kagent", [agent("triage")])
        pod = probe_pod("kagent", "p", {"kagent": "triage"}, where)
        self.assertEqual(pod["metadata"]["labels"], {"kagent": "triage"})
        container = pod["spec"]["containers"][0]
        self.assertEqual(container["readinessProbe"]["exec"]["command"], ["false"])
        self.assertIn("nc -z -w 5 triage.kagent 8080", container["command"][2])


if __name__ == "__main__":
    unittest.main()
