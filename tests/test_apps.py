"""App-only task over the bundled MCP JSON-RPC client with an in-memory task app."""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

from harness import Project
from model_client import Metrics


def action(tool, name, **fields):
    return {"tool": tool, "server": "register", "name": name, **fields}


class AppReviewTest(unittest.IsolatedAsyncioTestCase):
    async def test_app_only_revision_is_read_back_and_reviewer_cannot_modify_it(self):
        write, read = "record_set", "record_lookup"
        endpoint = "http://register.invalid/mcp"
        schema = {"type": "object", "properties": {"record": {"type": "string"}},
                  "required": ["record"]}
        writer_schema = deepcopy(schema)
        writer_schema["properties"]["revision"] = {"type": "string"}
        writer_schema["required"].append("revision")
        catalog = [
            {"name": write, "description": "Set a record revision.", "inputSchema": writer_schema},
            {"name": read, "description": "Get one record revision.", "inputSchema": schema,
             "annotations": {"readOnlyHint": True}},
        ]
        calls, methods, conversations = [], [], []
        state = {"D-17": "A"}

        async def http(url, method, headers, body, timeout_sec):
            # Real MCPClient sends these requests through the evaluator's session.http interface.
            self.assertEqual((url, method), (endpoint, "POST"))
            message = json.loads(body)
            op, params = message["method"], message.get("params", {})
            methods.append(op)
            reply_headers = {}
            if op == "initialize":
                result = {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}}}
                reply_headers["Mcp-Session-Id"] = "local-session"
            else:
                self.assertEqual(headers["Mcp-Session-Id"], "local-session")
                if op == "notifications/initialized":
                    return {"status": 202, "headers": {}, "body": b""}
                if op == "tools/list":
                    # Both pages are required for worker readback and independent review.
                    result = ({"tools": catalog[:1], "nextCursor": "page-two"} if not params
                              else {"tools": catalog[1:]})
                else:
                    self.assertEqual(op, "tools/call")
                    name, args = params["name"], params["arguments"]
                    calls.append((name, args))
                    if name == write:
                        state[args["record"]] = args["revision"]
                    else:
                        self.assertEqual(name, read)
                    result = {"content": [{"type": "text", "text": json.dumps(state)}]}
            encoded = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()
            return {"status": 200, "headers": reply_headers, "body": encoded}

        assignment = "Update the drawing register for D-17 to revision B and confirm the saved revision."
        session = SimpleNamespace(instruction=assignment, workdir="/project", http=http,
                                  mcp_servers=[{"name": "register", "url": endpoint}])
        read_args = {"record": "D-17"}
        edit_args = {"record": "D-17", "revision": "B"}
        blocked_args = {"record": "D-17", "revision": "C"}
        summary = "The register shows drawing D-17 at revision B."
        replies = [
            {"requirements": ["Confirm revision B in the register"], "outputs": [],
             "actions": [{"tool": "app_find", "server": "register", "query": "record"}]},
            {"actions": [action("app_find", write), action("app_find", read)]},
            {"actions": [action("app_call", write, arguments=edit_args),
                         action("app_call", read, arguments=read_args),
                         {"tool": "finish", "summary": summary}]},
            {"actions": [action("app_call", write, arguments=blocked_args),
                         action("app_read", write, arguments=blocked_args),
                         action("app_read", read, arguments=read_args)]},
            {"accept": True, "issues": []},
        ]
        metrics = Metrics("fixture", "verified")

        async def ask(messages):
            conversations.append(deepcopy(messages))
            metrics.calls += 1
            return json.dumps(replies[metrics.calls - 1])

        model = SimpleNamespace(max_calls=len(replies), remaining=lambda: 120, ask=ask)
        final = await Project(session, model, metrics).run()
        self.assertEqual(final, summary)
        self.assertEqual(state, {"D-17": "B"})
        self.assertEqual(calls, [(write, edit_args), (read, read_args), (read, read_args)])
        self.assertEqual(methods[:4], ["initialize", "notifications/initialized", "tools/list", "tools/list"])
        for name in (read, write):
            self.assertIn(name, conversations[1][-1]["content"])
        for token in ("inputSchema", "readOnlyHint", "revision"):
            self.assertIn(token, conversations[2][-1]["content"])
        self.assertEqual([m["role"] for m in conversations[3]], ["system", "user"])
        packet = json.loads(conversations[3][1]["content"])
        self.assertEqual(packet["instruction"], assignment)
        self.assertEqual([obs["name"] for obs in packet["app_responses"]], [write, read])
        verdict_inputs = [part["text"] for part in conversations[4][-1]["content"]]
        self.assertTrue(all(isinstance(text, str) for text in verdict_inputs))
        self.assertIn("read-only", verdict_inputs[1])
        self.assertIn("read-only", verdict_inputs[2])
        self.assertIn("D-17", verdict_inputs[3])
        self.assertEqual(metrics.stop_reason, "finished")
