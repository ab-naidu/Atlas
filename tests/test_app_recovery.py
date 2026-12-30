"""An App-role format retry can use only a discovered task app tool."""

import json
from types import SimpleNamespace
import unittest

from harness import Project, constrained_turn, turn_contract
from model_client import Metrics


class RecoveryContractTests(unittest.TestCase):
    def test_discovered_app_call_decodes_bounded_arguments(self):
        contract = turn_contract(False, ["register"],
                                 {"register": {"record_set": {}}})
        reply = {"actions": [{"tool": "app_call", "server": "register",
                              "name": "record_set",
                              "arguments": '{"record":"D-17","revision":"B"}'}]}
        parsed = constrained_turn(json.dumps(reply), contract)
        self.assertEqual(parsed["actions"][0]["arguments"],
                         {"record": "D-17", "revision": "B"})

    def test_undiscovered_tools_and_ambiguous_arguments_remain_blocked(self):
        known = {"register": {"record_set": {}}, "drawing": {"sheet_read": {}}}
        contract = turn_contract(False, ["register", "drawing"], known)
        cases = [
            ("other", "record_set", "{}"),
            ("register", "unlisted", "{}"),
            ("drawing", "record_set", "{}"),
            ("register", "record_set", '{"record":1,"record":2}'),
            ("register", "record_set", "[]"),
            ("register", "record_set", '{"value":NaN}'),
            ("register", "record_set", "{" + " " * 4097 + "}"),
        ]
        for server, name, arguments in cases:
            with self.subTest(server=server, name=name, arguments=arguments[:20]):
                reply = {"actions": [{"tool": "app_call", "server": server,
                                      "name": name, "arguments": arguments}]}
                with self.assertRaises(ValueError):
                    constrained_turn(json.dumps(reply), contract)
        with self.assertRaises(ValueError):
            constrained_turn(json.dumps({"actions": [{"tool": "app_call",
                                                   "server": "register", "name": "record_set",
                                                   "arguments": "{}"}]}),
                             turn_contract(False, ["register"]))
        with self.assertRaises(ValueError):
            constrained_turn(json.dumps({"requirements": ["Check register"], "outputs": [],
                                         "next_role": "app", "actions": [{"tool": "app_call",
                                         "server": "register", "name": "record_set",
                                         "arguments": "{}"}]}),
                             turn_contract(True, ["register"], known))


class AppRecoveryFixture(unittest.IsolatedAsyncioTestCase):
    async def test_recovery_continues_from_catalog_to_real_app_call(self):
        state = {"D-17": "A"}
        called = []

        class InMemoryApp:
            async def call_tool(self, name, arguments):
                called.append((name, arguments))
                if name == "record_set":
                    state[arguments["record"]] = arguments["revision"]
                return {"content": [{"type": "text", "text": json.dumps(state)}]}

        class FixtureModel:
            max_calls = 8
            structured_turns = True
            role = "intake"
            reserved_calls = 0

            def __init__(self, metrics):
                self.metrics = metrics
                self.requests = []
                self.roles = []
                self.prompts = []
                self.replies = [
                    {"requirements": ["Set D-17 to revision B and read it back"],
                     "outputs": [], "next_role": "app",
                     "actions": [{"tool": "app_find", "server": "register"}]},
                    "not JSON",
                    {"actions": [{"tool": "app_call", "server": "register",
                                  "name": "record_set",
                                  "arguments": '{"record":"D-17","revision":"B"}'}]},
                    {"actions": [{"tool": "app_call", "server": "register",
                                  "name": "record_lookup", "arguments": {"record": "D-17"}},
                                 {"tool": "finish", "summary": "D-17 is revision B."}]},
                    {"accept": True, "issues": []},
                ]

            def remaining(self):
                return 120

            async def ask(self, messages, response_format=None):
                self.requests.append(response_format)
                self.roles.append(self.role)
                self.prompts.append(messages[0]["content"])
                self.metrics.calls += 1
                return json.dumps(self.replies[self.metrics.calls - 1]) if isinstance(
                    self.replies[self.metrics.calls - 1], dict) else self.replies[self.metrics.calls - 1]

        session = SimpleNamespace(
            instruction="Set drawing register D-17 to revision B and confirm the saved value.",
            workdir="/project", mcp_servers=[{"name": "register", "url": "http://fixture.invalid/mcp"}],
        )
        metrics = Metrics("fixture", "verified")
        model = FixtureModel(metrics)
        project = Project(session, model, metrics)
        project.tools.schemas["register"] = {
            "record_set": {"name": "record_set", "description": "Set one revision"},
            "record_lookup": {"name": "record_lookup", "description": "Read one revision",
                              "annotations": {"readOnlyHint": True}},
        }
        project.tools.clients["register"] = InMemoryApp()
        result = await project.run()
        self.assertEqual(result, "D-17 is revision B.")
        self.assertEqual(state["D-17"], "B")
        self.assertEqual(called[:2], [
            ("record_set", {"record": "D-17", "revision": "B"}),
            ("record_lookup", {"record": "D-17"}),
        ])
        self.assertEqual(metrics.format_errors, 1)
        self.assertEqual(metrics.calls, 5)
        self.assertEqual(model.roles[-1], "reviewer")
        self.assertIn("app_call (a discovered server and tool name", model.prompts[2])
        self.assertEqual(model.requests[2], turn_contract(False, ["register"],
                                                           project.tools.schemas))


if __name__ == "__main__":
    unittest.main()
