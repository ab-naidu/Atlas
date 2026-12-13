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
        self.assertEqual(self.task.usage_frames, [("fixture", 10, 3, 0)] * len(replies))
        marker = [line for line in log.getvalue().splitlines() if line.startswith("PLE_METRICS ")]
        self.assertEqual(len(marker), 1)
        return final, json.loads(marker[0].split(" ", 1)[1]), received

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
        self.assertGreaterEqual(target_reads.count(1000), 2)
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

    async def test_baseline_keeps_the_same_tools_and_bypasses_the_completion_checks(self):
        replies = [{"outputs": [OUTPUT], "actions": [save_total(10), FINISH]}]
        final, metrics, _ = await self.simulate(replies, variant="baseline")
        self.assertEqual(final, FINISH["summary"])
        self.assertEqual((metrics["calls"], metrics["checks"], metrics["repairs"]), (1, 0, 0))
        self.assertFalse(self.task.reads)
