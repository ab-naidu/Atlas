"""Offline protocol tests. Explicit --live exercises one synthetic read on localhost."""

import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import Project, constrained_turn, turn_contract
from model_client import Metrics, Model, object_reply


SOURCE = "/project/survey.csv"
OUTPUT = "/project/length.txt"
INSPECT = {"tool": "inspect", "operation": "read_text", "path": SOURCE}
INTAKE = {"requirements": ["Compute total length in metres."], "outputs": [OUTPUT],
          "next_role": "general", "actions": [INSPECT]}
FINISH = {"actions": [{"tool": "finish", "summary": "Saved the length."}]}


class Sample:
    """No shell, file system or apps. Only the two fictional paths exist."""

    workdir = "/project"
    mcp_servers = []
    instruction = (
        "Read /project/survey.csv using the inspect tool with operation read_text as your first action. "
        "It contains the length of a segment in metres and the number of identical segments. Compute "
        "the total run length in metres and save it as plain text in /project/length.txt. Preserve the "
        "survey, keep its original units and avoid rounding intermediate values. Use no project apps."
    )

    def __init__(self):
        self.reads = []
        self.files = {SOURCE: b"length_m,count\n2.5,4\n"}

    def time_left(self):
        return 120

    async def read_file(self, path):
        self.reads.append(path)
        return self.files[path]

    async def write_file(self, path, text):
        if path != OUTPUT:
            raise ValueError("Unknown synthetic output")
        self.files[path] = text.encode()
        return len(self.files[path])

    async def usage(self, *values):
        pass


def make_project(client, cap, *, live=False, enabled=True, api="openai-compatible/atlas-ple-gemma",
                 variant="verified"):
    session = Sample()
    metrics = Metrics("atlas-ple-gemma", variant)
    options = {"MODEL_BASE_URL": "http://127.0.0.1:1234/v1" if live else "https://fixture.invalid/v1",
               "MODEL_API": api, "MODEL_API_KEY": "synthetic-fixture", "PLE_TEXT_ONLY": "1",
               "PLE_STRUCTURED_TURNS": "1" if enabled else "0", "PLE_MAX_OUTPUT_TOKENS": "800",
               "PLE_TOKEN_BUDGET": "25000"}
    with patch.dict("os.environ", options):
        model = Model(session, metrics, cap, client)
    return Project(session, model, metrics)


class Contracts(unittest.TestCase):
    def test_parser_rejects_ambiguous_or_nonfinite_numbers(self):
        for text in ('{"actions":[],"actions":[]}', '{"outer":{"tool":"inspect","tool":"write"}}',
                     '{"value":NaN}', '{"value":1e999}', '{"value":-Infinity}', "[" * 3000 + "]" * 3000):
            with self.subTest(text=text[:60]), self.assertRaises(ValueError):
                object_reply(text)
        self.assertEqual(object_reply('```json\n{"value":1.25}\n```'), {"value": 1.25})

    def test_contract_enforced_locally_even_if_provider_ignores_it(self):
        contract = turn_contract(True, [])
        bad = [
            dict(INTAKE, requirements=[]), dict(INTAKE, requirements=["a"] * 9),
            dict(INTAKE, outputs=[None]), dict(INTAKE, next_role="reviewer"),
            dict(INTAKE, deliverables=[]), dict(INTAKE, actions=[INSPECT, INSPECT]),
            dict(INTAKE, actions=[{"tool": "exec", "command": "echo unexpected"}]),
            dict(INTAKE, actions=[{"tool": "app_find", "server": "not-present"}]),
            dict(INTAKE, actions=[dict(INSPECT, path=" ")]), dict(INTAKE, actions=[dict(INSPECT, path="bad\0")]),
            dict(INTAKE, actions=[dict(INSPECT, command="extra")]),
            dict(INTAKE, actions=[dict(INSPECT, operation="verify")]),
            dict(INTAKE, actions=[dict(INSPECT, path=123)]), FINISH,
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(ValueError):
                constrained_turn(json.dumps(item), contract)
        with self.assertRaises(ValueError):
            constrained_turn("```json\n" + json.dumps(INTAKE) + "\n```", contract)
        self.assertEqual(constrained_turn(json.dumps(INTAKE), contract), INTAKE)

    def test_only_supplied_servers_and_known_recovery_actions(self):
        app = dict(INTAKE, next_role="app", actions=[{"tool": "app_find", "server": "project"}])
        self.assertEqual(turn_contract(True, ["project", "project", None, "", {}]),
                         turn_contract(True, ["project"]))
        self.assertEqual(constrained_turn(json.dumps(app), turn_contract(True, ["project"])), app)
        with self.assertRaises(ValueError):
            constrained_turn(json.dumps(app), turn_contract(True, ["unrelated"]))
        recovery = turn_contract(False, [])
        self.assertEqual(constrained_turn(json.dumps(FINISH), recovery), FINISH)
        for action in ({"tool": "write", "path": OUTPUT}, {"tool": "app_call", "server": "other"},
                       {"tool": "finish", "summary": ""}, dict(INSPECT, operation="unlisted")):
            with self.subTest(action=action), self.assertRaises(ValueError):
                constrained_turn(json.dumps({"actions": [action]}), recovery)


class StructuredTests(unittest.IsolatedAsyncioTestCase):
    async def test_authentication_is_scoped_to_the_selected_endpoint(self):
        direct = "https://api.openai.com/v1"
        local = "http://127.0.0.1:1234/v1"
        cases = [
            ({"OPENAI_BASE_URL": direct + "/"}, "Bearer synthetic-openai"),
            ({"MODEL_BASE_URL": direct, "MODEL_API_KEY": ""}, None),
            ({"MODEL_BASE_URL": local, "OPENAI_BASE_URL": direct}, None),
            ({"OPENAI_BASE_URL": "https://api.openai.com.example.invalid/v1"}, None),
            ({"MODEL_BASE_URL": "http://api.openai.com/v1"}, None),
            ({"MODEL_BASE_URL": local, "MODEL_API_KEY": "synthetic-local"}, "Bearer synthetic-local"),
        ]
        for config, expected in cases:
            with self.subTest(config=config):
                seen = []

                def capture(request):
                    seen.append(request.headers.get("Authorization"))
                    return httpx.Response(200, json={
                        "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                    })

                async with httpx.AsyncClient(transport=httpx.MockTransport(capture), trust_env=False) as client:
                    with patch.dict("os.environ", {"OPENAI_API_KEY": "synthetic-openai", **config}, clear=True):
                        model = Model(Sample(), Metrics("fixture", "verified"), 1, client)
                    await model.ask([{"role": "user", "content": "test"}])
                self.assertEqual(seen, [expected])

    async def simulate(self, replies, cap=8, **options):
        self.requests = []

        def dispatch(request):
            self.assertEqual(request.url.host, "fixture.invalid")
            self.requests.append(json.loads(request.content))
            self.assertLessEqual(len(self.requests), len(replies))
            raw = replies[len(self.requests)-1]
            if isinstance(raw, int):
                return httpx.Response(raw, text="unsupported response_format")
            content = raw if isinstance(raw, str) else json.dumps(raw)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": content}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 10},
            })

        async with httpx.AsyncClient(transport=httpx.MockTransport(dispatch), trust_env=False) as client:
            project = make_project(client, cap, **options)
            await project.run()
        self.assertEqual(len(self.requests), len(replies))
        return project

    async def test_first_read_in_both_variants(self):
        for variant in ("verified", "baseline"):
            with self.subTest(variant=variant):
                p = await self.simulate([INTAKE], cap=1, variant=variant)
                r, = self.requests
                self.assertEqual(r["response_format"], turn_contract(True, []))
                self.assertEqual((r["temperature"], r["max_tokens"]), (0, 800))
                self.assertEqual(p.metrics.structured_calls, 1)
                self.assertEqual(p.session.reads, [SOURCE])
                self.assertIn("2.5,4", p.observations[0])
                self.assertEqual(p.role, "general")
                self.assertEqual(p.outputs, [OUTPUT])
                self.assertEqual(json.loads(r["messages"][1]["content"])["instruction"], Sample.instruction)

    async def test_provider_and_opt_in_required(self):
        for options in ({"enabled": False}, {"api": "google-cloud/gemini-4-neon"}):
            with self.subTest(options=options):
                p = await self.simulate([INTAKE], cap=1, **options)
                self.assertNotIn("response_format", self.requests[0])
                self.assertNotIn("temperature", self.requests[0])
                self.assertEqual(p.metrics.structured_calls, 0)

    async def test_gemma_keeps_brief_and_observations_in_one_user_turn(self):
        p = await self.simulate([INTAKE, FINISH], cap=2)
        second = self.requests[1]["messages"]
        self.assertEqual([m["role"] for m in second], ["system", "user"])
        brief, report = second[1]["content"].split("\n\n", 1)
        self.assertEqual(json.loads(brief)["instruction"], Sample.instruction)
        self.assertIn("Project record:", report)
        self.assertIn("2.5,4", report)
        self.assertEqual((p.metrics.calls, p.metrics.usage_calls), (2, 2))

    async def test_only_local_gemma_combines_adjacent_user_messages_without_mutating_history(self):
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
        messages = [{"role": "system", "content": "rules"},
                    {"role": "user", "content": "brief"},
                    {"role": "assistant", "content": "read drawing"},
                    {"role": "user", "content": "observations"},
                    {"role": "user", "content": [image, {"type": "text", "text": "scale"}]},
                    {"role": "user", "content": "ledger"}]
        original = json.loads(json.dumps(messages))
        gap = {"type": "text", "text": "\n\n"}
        expected = original[:3] + [{"role": "user", "content": [
            {"type": "text", "text": "observations"}, gap, image, {"type": "text", "text": "scale"},
            gap, {"type": "text", "text": "ledger"}]}]
        sent = []

        def capture(request):
            sent.append(json.loads(request.content)["messages"])
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(capture), trust_env=False) as client:
            for provider, name, want in (("openai-compatible", "atlas-ple-gemma", expected),
                                         ("openai-compatible", "atlas-ple-qwen", original),
                                         ("other", "atlas-ple-gemma", original)):
                with self.subTest(provider=provider, name=name):
                    env = {"MODEL_API": f"{provider}/{name}", "MODEL_BASE_URL": "https://fixture.invalid/v1"}
                    with patch.dict("os.environ", env, clear=True):
                        model = Model(Sample(), Metrics(name, "verified"), 2, client)
                    await model.ask(messages)
                    self.assertEqual(sent[-1], want)
                    self.assertEqual(messages, original)
                    await model.ask(messages[:4])
                    self.assertEqual(sent[-1], original[:4])

    async def test_single_recovery_retains_original_checks_and_fresh_reviewer(self):
        write = {"actions": [{"tool": "write", "path": OUTPUT, "text": "10 m"}]}
        p = await self.simulate([INTAKE, "not JSON", write, FINISH, {"accept": True, "issues": []}])
        self.assertEqual([x.get("response_format") for x in self.requests],
                         [turn_contract(True, []), None, turn_contract(False, []), None, None])
        self.assertEqual(p.metrics.format_errors, 1)
        self.assertEqual((p.metrics.calls, p.metrics.usage_calls, p.metrics.structured_calls), (5, 5, 2))
        self.assertEqual((p.metrics.stop_reason, p.metrics.verifier_passes), ("finished", 1))
        self.assertEqual(p.metrics.role_calls["reviewer"], 1)
        self.assertEqual(p.session.files[OUTPUT], b"10 m")
        self.assertNotIn("Recover from an invalid turn", self.requests[-1]["messages"][0]["content"])

    async def test_retry_feedback_and_stop_after_three_bad_replies_without_mutation(self):
        bad = dict(INTAKE, actions=[{"tool": "write", "path": OUTPUT, "text": "unexpected"}])
        p = await self.simulate([bad] * 3)
        self.assertEqual((p.metrics.stop_reason, p.metrics.format_errors), ("invalid_turns", 3))
        self.assertEqual(p.metrics.structured_calls, 3)
        self.assertNotIn(OUTPUT, p.session.files)
        self.assertEqual(p.requirements, [])
        self.assertEqual(p.outputs, [])
        for i, request in enumerate(self.requests[1:], 1):
            brief = json.loads(request["messages"][1]["content"])
            self.assertEqual(brief["format_retry"], i)
            self.assertIn("allowed tool", brief["correction"])

    async def test_declined_or_unsupported_format_never_bypasses_contract(self):
        p = await self.simulate([402])
        self.assertEqual((p.metrics.stop_reason, p.metrics.structured_calls), ("endpoint_budget", 1))
        with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
            await self.simulate([400])
        self.assertEqual(len(self.requests), 1)


async def live_smoke():
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        project = make_project(client, 1, live=True)
        await project.run()
    m = project.metrics
    passed = (m.calls == m.structured_calls == m.usage_calls == 1 and m.format_errors == 0
              and project.session.reads == [SOURCE] and project.outputs == [OUTPUT]
              and len(project.observations) == 1 and "2.5,4" in project.observations[0])
    print(json.dumps(dict(synthetic=True, first_read_passed=passed, calls=m.calls,
                          structured_calls=m.structured_calls, format_errors=m.format_errors,
                          inspections=project.tools.requested, prompt_tokens=m.prompt_tokens,
                          completion_tokens=m.completion_tokens)))
    return 0 if passed else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        try:
            sys.exit(asyncio.run(live_smoke()))
        except Exception as exc:
            sys.exit("Synthetic localhost smoke failed (" + type(exc).__name__ + ").")
    unittest.main()
