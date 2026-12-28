"""Exercise solve(), the model client and real file verification without a live endpoint."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import harness
from taskbridge import TaskError


SOURCE = "/project/takeoff.csv"
OUTPUT = "/project/materials.json"
BRIEF = (
    "The survey lists identical conduit segments. Write /project/materials.json "
    "with the total length in centimetres. Use /project/takeoff.csv."
)
FINISH = {"tool": "finish", "summary": "Saved the conduit total to /project/materials.json."}


class TaskFiles:
    instruction = BRIEF
    workdir = "/project"
    mcp_servers = []

    def __init__(self, folder):
        self.paths = {SOURCE: folder / "takeoff.csv", OUTPUT: folder / "materials.json"}
        self.paths[SOURCE].write_bytes(b"piece_length_m,count\n2.5,4\n")
        self.reads = []
        self.usage_frames = []

    async def read_file(self, path):
        local = self.paths[path]
        if not local.exists():
            raise TaskError(f"Missing task file {path}")
        data = local.read_bytes()
        self.reads.append((path, data))
        return data

    async def write_file(self, path, text):
        self.paths[path].write_bytes(text.encode("utf-8"))
        return self.paths[path].stat().st_size

    async def usage(self, *counts):
        self.usage_frames.append(counts)

    def time_left(self):
        return 120


def save_total(cm):
    return {"tool": "write", "path": OUTPUT, "text": json.dumps({"length_cm": cm})}


def compare_length():
    return {
        "tool": "reconcile", "id": "conduit_length", "formula": "length * count",
        "inputs": {
            "length": {"path": SOURCE, "row": 1, "column": "piece_length_m", "unit": "m"},
            "count": {"path": SOURCE, "row": 1, "column": "count", "unit": "dimensionless"},
        },
        "target": {"path": OUTPUT, "keys": ["length_cm"], "unit": "cm"}, "rtol": 0.00001,
    }


class HarnessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.task = TaskFiles(Path(self.directory.name))

    async def simulate(self, replies, cap=None, variant="verified"):
        received = []

        def dispatch(req):
            self.assertEqual(req.url.host, "fixture.invalid")
            self.assertFalse(req.headers.get("authorization", "").removeprefix("Bearer ").strip())
            payload = json.loads(req.content)
            self.assertEqual(payload["model"], "fixture")
            index = len(received)
            received.append(payload["messages"])
            self.assertLess(index, len(replies), "unexpected model call")
            reply = replies[index]
            if isinstance(reply, int):
                return httpx.Response(reply, text="unsupported parameter max_completion_tokens")
            content = reply if isinstance(reply, str) else json.dumps(reply)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": "stop", "message": {"content": content}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            })

        client = httpx.AsyncClient(transport=httpx.MockTransport(dispatch), trust_env=False)
        env = {"MODEL_NAME": "fixture", "MODEL_BASE_URL": "https://fixture.invalid/v1",
               "MODEL_API_KEY": "", "OPENAI_API_KEY": "",
               "PLE_VARIANT": variant, "PLE_MAX_CALLS": str(cap or len(replies))}
        log = io.StringIO()
        with patch.dict("os.environ", env), patch("harness.httpx.AsyncClient", return_value=client):
            with contextlib.redirect_stderr(log):
                final = await harness.solve(self.task)
        self.assertEqual(len(received), len(replies))
        successful = sum(not isinstance(reply, int) for reply in replies)
        self.assertEqual(self.task.usage_frames, [("fixture", 10, 3, 0)] * successful)
        marker = [line for line in log.getvalue().splitlines() if line.startswith("PLE_METRICS ")]
        self.assertEqual(len(marker), 1)
        return final, json.loads(marker[0].split(" ", 1)[1]), received

    async def test_role_trace_tracks_the_requester_without_copying_project_content(self):
        finding = "private-survey-number"
        replies = [
            {"outputs": [OUTPUT], "next_role": "spreadsheet",
             "evidence": [{"source": SOURCE, "finding": finding}],
             "actions": [{"tool": "inspect", "path": SOURCE, "operation": "read_text"}]},
            {"next_role": "drawing", "actions": [save_total(1000)]},
            {"actions": [FINISH]},
            {"accept": True, "issues": []},
        ]
        _, metrics, chats = await self.simulate(replies, cap=10)
        self.assertEqual(metrics["role_path"], ["intake", "spreadsheet", "drawing", "reviewer"])
        self.assertEqual(metrics["role_actions"], {"intake": {"inspect": 1},
                                                  "spreadsheet": {"write": 1}, "drawing": {"finish": 1}})
        for chat in chats[1:]:
            self.assertIn(finding, json.dumps(chat))
        self.assertNotIn(finding, json.dumps(metrics))
        self.assertNotIn(SOURCE, json.dumps(metrics))
        self.task.usage_frames.clear()
        _, second, fresh = await self.simulate([{"actions": [FINISH]}], variant="baseline")
        self.assertEqual(second["role_path"], ["intake"])
        self.assertNotIn(finding, json.dumps(fresh))

    async def test_saved_unit_error_is_repaired_and_reviewed_from_fresh_evidence(self):
        inspect = {"tool": "inspect", "path": SOURCE, "operation": "read_text"}
        replies = [
            {"requirements": ["Report the survey total in centimetres"], "outputs": [OUTPUT],
             "actions": [inspect]},
            {"evidence": [{"source": SOURCE + " row 1", "finding": "Four 2.5 m segments"}],
             "actions": [save_total(10), compare_length(), FINISH]},
            {"actions": [save_total(1000), FINISH]},
            {"actions": [inspect]},
            {"accept": True, "issues": []},
        ]
        final, metrics, chats = await self.simulate(replies)
        self.assertIn("materials.json", final)
        self.assertEqual(json.loads(self.task.paths[OUTPUT].read_bytes())["length_cm"], 1000)
        self.assertEqual(self.task.paths[SOURCE].read_bytes(), b"piece_length_m,count\n2.5,4\n")
        target_reads = [json.loads(data)["length_cm"] for path, data in self.task.reads if path == OUTPUT]
        self.assertGreaterEqual(target_reads.count(10), 2)
        # Reopening and numerical verification share one post-repair snapshot.
        self.assertEqual(target_reads.count(1000), 1)
        self.assertIn("mismatch", chats[2][-1]["content"])
        self.assertIn("1000", chats[2][-1]["content"])
        # Fresh review gets machine observations rather than the worker's conversation.
        self.assertEqual([m["role"] for m in chats[3]], ["system", "user"])
        packet = json.loads(chats[3][1]["content"])
        self.assertEqual(packet["instruction"], BRIEF)
        results = packet["reopened_files_and_checks"]
        self.assertIn('1000', next(r["preview"] for r in results if r.get("path") == OUTPUT))
        check = next(r for r in results if r.get("reconciliation") == "conduit_length")
        self.assertEqual((check["status"], check["expected"], check["observed"]), ("pass", 1000, 1000))
        self.assertIn("2.5,4", json.dumps(chats[4][-1]["content"]))
        self.assertEqual((metrics["calls"], metrics["usage_calls"], metrics["checks"], metrics["repairs"]),
                         (5, 5, 4, 1))
        self.assertEqual(metrics["stop_reason"], "finished")

    async def test_exhausted_budget_preserves_a_deliverable_and_its_outstanding_mismatch(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(10), compare_length(), FINISH]}]
        final, metrics, _ = await self.simulate(replies)
        self.assertEqual(metrics["stop_reason"], "budget")
        self.assertIn(OUTPUT, final)
        self.assertIn("mismatch", final)
        self.assertIn("Most recent provisional conclusion: " + FINISH["summary"], final)
        self.assertIn("Outstanding checks:", final)
        self.assertEqual(json.loads(self.task.paths[OUTPUT].read_bytes())["length_cm"], 10)

    async def test_reviewer_cannot_redefine_a_check_or_modify_a_file(self):
        tools = harness.TaskTools(self.task)
        await tools.run(save_total(1000))
        original = compare_length()
        await tools.run(original)
        with self.assertRaisesRegex(ValueError, "Existing check"):
            await tools.run({**original, "formula": "length"}, reviewing=True)
        with self.assertRaisesRegex(ValueError, "Review only"):
            await tools.run(save_total(10), reviewing=True)
        self.assertEqual(tools.checks[original["id"]], original)
        self.assertEqual((await tools.run(original, reviewing=True))["status"], "pass")

    async def test_clean_file_at_last_call_reports_that_the_review_was_skipped(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(1000), FINISH]}]
        final, metrics, _ = await self.simulate(replies)
        self.assertIn("review", final.lower())
        self.assertEqual(metrics["stop_reason"], "review_budget")
        self.assertEqual((metrics["checks"], metrics["calls"]), (1, 1))

    async def test_malformed_model_json_retries_then_checks_the_saved_output(self):
        replies = [
            "Here is an unfinished {",
            {"outputs": [OUTPUT], "actions": [save_total(1000), FINISH]},
            {"accept": True, "issues": []},
        ]
        final, metrics, chats = await self.simulate(replies)
        self.assertIn("format error", chats[1][-1]["content"].lower())
        self.assertEqual(final, FINISH["summary"])
        self.assertEqual((metrics["calls"], metrics["checks"], metrics["repairs"]), (3, 1, 0))

    async def test_repeated_invalid_replies_trigger_recovery_without_executing_text(self):
        replies = [
            "Here is an unfinished {",
            "I would run a command",
            {"outputs": [OUTPUT], "actions": [save_total(1000)]},
            {"actions": [FINISH]},
            {"accept": True, "issues": []},
        ]
        final, metrics, chats = await self.simulate(replies, cap=9)
        self.assertEqual(metrics["format_errors"], 2)
        self.assertIn("2 consecutive invalid responses", chats[2][-1]["content"])
        self.assertNotIn("consecutive invalid responses", chats[3][-1]["content"])
        self.assertEqual(final, FINISH["summary"])

    async def test_invalid_action_loop_ends_with_unverified_partial_and_preserves_saved_file(self):
        replies = [
            {"outputs": [OUTPUT], "actions": [save_total(1000)]},
            "not an action",
            {"actions": [{}]},
            {"actions": ["invalid"]},
        ]
        final, metrics, _ = await self.simulate(replies, cap=36)
        self.assertEqual(metrics["format_errors"], 3)
        self.assertEqual(metrics["stop_reason"], "invalid_turns")
        self.assertEqual(metrics["calls"], 4)
        self.assertEqual(metrics["verifier_passes"], 0)
        self.assertIn("Human review required", final)
        self.assertIn(OUTPUT, final)
        self.assertEqual(json.loads(self.task.paths[OUTPUT].read_bytes())["length_cm"], 1000)

    async def test_baseline_keeps_the_same_tools_and_bypasses_the_completion_checks(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(10), FINISH]}]
        final, metrics, _ = await self.simulate(replies, variant="baseline")
        self.assertEqual(final, FINISH["summary"])
        self.assertEqual((metrics["calls"], metrics["checks"], metrics["repairs"]), (1, 0, 0))
        self.assertFalse(self.task.reads)

    async def test_intake_routes_specialists_and_holds_three_calls_for_review_and_repair(self):
        inspect = {"tool": "inspect", "path": SOURCE, "operation": "read_text"}
        replies = [
            {"requirements": ["cm"], "outputs": [OUTPUT], "actions": [inspect]},
            {"next_role": "drawing", "actions": [inspect]},
            {"actions": [save_total(10)]},  # Worker forgot finish.
            {"accept": False, "issues": ["Convert metres into cm."]},
            {"actions": [save_total(1000), FINISH]},
            {"accept": True},
        ]
        final, metrics, chats = await self.simulate(replies)
        self.assertEqual(final, FINISH["summary"])
        self.assertIn("Current role: intake", chats[0][0]["content"])
        self.assertIn("Current role: spreadsheet", chats[1][0]["content"])
        self.assertIn("Current role: drawing", chats[2][0]["content"])
        self.assertIn("Last drafting request", chats[2][-1]["content"])
        self.assertIn("Convert metres into cm", chats[4][-1]["content"])
        self.assertEqual(metrics["reserve_checks"], 1)
        self.assertEqual(metrics["role_calls"]["reviewer"], 2)
        self.assertEqual(json.loads(self.task.paths[OUTPUT].read_text())["length_cm"], 1000)

    async def test_endpoint_denial_during_review_stops_without_repeating_or_approving(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(1000), FINISH]}, 402]
        final, metrics, _ = await self.simulate(replies, cap=10)
        self.assertIn("Human review required", final)
        self.assertNotIn(FINISH["summary"], final)
        self.assertEqual(metrics["preflights"], 1)
        self.assertEqual(metrics["stop_reason"], "endpoint_budget")
        self.assertEqual(metrics["last_http_error"], 402)
        self.assertEqual(metrics["role_calls"]["reviewer"], 1)

    async def test_endpoint_declines_worker_reopens_incorrect_file_without_inference(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(10), compare_length()]}, 402]
        final, metrics, _ = await self.simulate(replies, cap=10)
        self.assertIn("Human review required", final)
        self.assertIn("mismatch", final)
        self.assertEqual(metrics["stop_reason"], "endpoint_budget")
        self.assertEqual(metrics["verifier_passes"], 0)
        self.assertEqual(metrics["preflights"], 1)
        self.assertNotIn("reviewer", metrics["role_calls"])

    async def test_http_fallback_cannot_spend_the_workers_reserve(self):
        replies = [
            {"outputs": [OUTPUT], "actions": [save_total(1000)]},
            400,
            {"accept": True},
        ]
        final, metrics, chats = await self.simulate(replies, cap=4)
        self.assertIn("checkpoint", final)
        self.assertIn("reopened_files_and_checks", chats[2][-1]["content"])
        self.assertEqual((metrics["calls"], metrics["usage_calls"]), (3, 2))

    async def test_repair_cannot_drop_csv_contract_by_resetting_outputs(self):
        path = "/project/issued.csv"
        self.task.paths[path] = Path(self.directory.name) / "issued.csv"
        contract = {"path": path, "columns": ["caseref", "load"], "min_data_rows": 1}
        header = {"tool": "write", "path": path, "text": "caseref,load\n"}
        replies = [
            {"deliverables": [contract], "actions": [header, FINISH]},
            {"outputs": [], "deliverables": [], "actions": [FINISH]},
            {"actions": [{**header, "text": "caseref,load\nA,10\n"}, FINISH]},
            {"accept": True},
        ]
        final, metrics, chats = await self.simulate(replies, cap=8)
        self.assertEqual(metrics["checks"], 3)
        self.assertEqual(metrics["repairs"], 2)
        self.assertEqual(final, FINISH["summary"])
        self.assertIn("issued.csv", chats[2][-1]["content"])
        self.assertEqual(metrics["role_calls"]["reviewer"], 1)

    async def test_inconclusive_numerical_check_needs_a_repair_before_review(self):
        check = compare_length()
        check["target"]["keys"] = ["absent"]
        replies = [
            {"outputs": [OUTPUT], "actions": [save_total(1000), check, FINISH]},
            {"actions": [compare_length(), FINISH]},
            {"accept": True},
        ]
        final, metrics, chats = await self.simulate(replies)
        self.assertEqual(final, FINISH["summary"])
        self.assertIn("inconclusive", chats[1][-1]["content"])
        self.assertEqual(metrics["repairs"], 1)

    async def test_token_threshold_stops_subsequent_calls_and_keeps_saved_paths(self):
        with patch.dict("os.environ", {"PLE_TOKEN_BUDGET": "13"}):
            replies = [{"outputs": [OUTPUT], "actions": [save_total(1000)]}]
            final, metrics, _ = await self.simulate(replies, cap=12)
        self.assertEqual(metrics["stop_reason"], "token_budget")
        self.assertIn(OUTPUT, final)
        self.assertEqual(metrics["calls"], 1)

    async def test_substantive_intake_rejects_writes_without_requirements(self):
        self.task.instruction = BRIEF * 4
        replies = [
            {"actions": [save_total(10)]},
            {"requirements": ["cm"], "outputs": [OUTPUT], "actions": [save_total(1000), FINISH]},
            {"accept": True},
        ]
        with patch.object(self.task, "write_file", wraps=self.task.write_file) as write:
            _, _, chats = await self.simulate(replies)
        self.assertIn("acceptance requirements", chats[1][-1]["content"])
        write.assert_awaited_once()
