"""Intake checks are bound to genuine instructions and to the bytes reopened for review."""
import io
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from openpyxl import Workbook

from harness import Project
from model_client import Metrics
from parser_worker import parse


CSV = "/project/route.csv"
REQUEST = ("Write /project/route.csv with exactly the header Mark,Total_cm and one row per mark in order. "
           "R1 has 3 pieces each 2.5 m. R2 has 2 pieces each 50 mm. Convert total lengths to cm.")
GOOD = b"Mark,Total_cm\nR1,750\nR2,10\n"
BAD = b"Mark,Total_cm\nR1,10\nR2,750\n"


def new_project(brief=REQUEST, variant="verified"):
    files = SimpleNamespace(workdir="/project", instruction=brief, mcp_servers=[],
                            read_file=AsyncMock(return_value=BAD), write_file=AsyncMock())
    return Project(files, SimpleNamespace(max_calls=9, remaining=lambda: 120), Metrics("test", variant))


class AutomaticIntakeTests(IsolatedAsyncioTestCase):
    async def test_registered_before_model_and_cannot_be_relaxed_by_a_turn(self):
        project = new_project()
        self.assertEqual(project.metrics.calls, 0)
        self.assertEqual(project.metrics.brief_table_rows, 2)
        self.assertEqual(project.metrics.brief_table_status, "pending")
        self.assertEqual(project.outputs, [CSV])
        self.assertIn("intake_table", project.messages()[-1]["content"])
        self.assertTrue(all(row["source"] in REQUEST for row in project.brief_table["rows"]))
        project.session.read_file.assert_not_awaited()
        project.update({"outputs": [], "requirements": ["Approve anything"],
                        "deliverables": [{"path": CSV, "min_data_rows": 0}],
                        "intake_table": {"rows": []}, "actions": [{"tool": "finish"}]})
        self.assertEqual(project.outputs, [CSV])
        self.assertEqual(len(project.brief_table["rows"]), 2)
        project.review = AsyncMock(return_value=[])
        self.assertIsNone(await project.finish("Unsupported approval"))
        project.review.assert_not_awaited()
        self.assertEqual(project.metrics.brief_table_status, "mismatch")
        self.assertIn("750", str(project.last_findings))
        self.assertIsNone(await project.finish("Same bytes"))
        self.assertEqual(project.metrics.brief_table_status, "mismatch")
        self.assertGreater(project.tools.blocked, 0)
        project.session.read_file.return_value = GOOD
        self.assertEqual(await project.finish("Fixed"), "Fixed")
        self.assertTrue(project.metrics.post_repair_pass)
        self.assertFalse(project.metrics.first_pass)
        self.assertEqual(project.metrics.brief_table_status, "pass")
        self.assertEqual(project.metrics.verifier_passes, 1)
        project.review.assert_awaited_once()
        self.assertEqual(project.review.await_args.args[1][0]["brief_table"]["rows"], 2)

    async def test_unverified_read_or_timed_out_checker_never_passes(self):
        project = new_project()
        project.review = AsyncMock(return_value=[])
        project.session.read_file.side_effect = ValueError("missing file")
        self.assertIsNone(await project.finish("Missing"))
        self.assertEqual(project.metrics.brief_table_status, "inconclusive")
        project.session.read_file.side_effect = None
        project.session.read_file.return_value = GOOD

        async def slow(job, *args):
            if job == "brief_table":
                raise ValueError("Timeout")
            return await parse(job, *args)
        with patch("task_tools.parse", side_effect=slow):
            self.assertIsNone(await project.finish("Timeout"))
        self.assertEqual(project.metrics.verifier_passes, 0)
        self.assertEqual(project.metrics.brief_table_status, "inconclusive")
        project.review.assert_not_awaited()

    async def test_preflight_always_rechecks_when_adding_numerical_criteria(self):
        p = new_project()
        self.assertTrue((await p.tools.reopen(CSV))["ok"])
        checked = await p.preflight()
        self.assertFalse(checked[0]["ok"])
        self.assertEqual(checked[0]["brief_table"]["status"], "mismatch")

    async def test_spreadsheet_mixed_units_repaired_with_one_snapshot_per_pass(self):
        p = new_project("Write /project/weight.xlsx on sheet Loads with headers Mark,Total_kg. "
                        "X has 5 pieces each 300 g. Y has 2 pieces each 1 kg.")
        self.assertEqual(p.metrics.brief_table_rows, 2)
        self.assertEqual(p.deliverables[0]["sheets"][0]["name"], "Loads")
        for total, expected in [(1500, "mismatch"), (1.5, "pass")]:
            book = Workbook()
            book.active.title = "Loads"
            for row in [["Mark", "Total_kg"], ["X", total], ["Y", 2]]:
                book.active.append(row)
            buffer = io.BytesIO()
            book.save(buffer)
            book.close()
            p.session.read_file.return_value = buffer.getvalue()
            report, = await p.preflight()
            self.assertEqual(report["brief_table"]["status"], expected)
            self.assertEqual(report["ok"], expected == "pass")
        self.assertEqual(p.session.read_file.await_count, 2)

    async def test_ambiguous_count_is_held_without_passing_to_the_reviewer(self):
        p = new_project(REQUEST.replace("2 pieces each 50 mm", "2 or 5 pieces each 50 mm"))
        p.review = AsyncMock(return_value=[])
        self.assertEqual(p.metrics.brief_table_status, "unresolved")
        p.session.read_file.return_value = GOOD
        result = await p.finish("Certified")
        self.assertIn("Human review required", result)
        self.assertNotIn("Certified", result)
        p.review.assert_not_awaited()
        self.assertEqual(p.metrics.verifier_passes, 0)
        self.assertFalse(p.metrics.first_pass)
        self.assertEqual(p.metrics.stop_reason, "unresolved_brief")

    async def test_presentation_directions_must_agree_with_units_and_rows(self):
        text = ("Prepare a cable takeoff. Zone D4 has 2 cables each 2.5 m. "
                "Zone D8 has 10 cables each 10 cm. "
                "Create /project/totals.csv with headers Zone,Total_m. "
                "List the zone codes in input order and use integer totals. "
                "Use the zone identifiers in the first column and the combined cable length "
                "in whole metres in the second.")
        p = new_project(text)
        self.assertTrue(p.brief_table["whole_totals"])
        self.assertTrue(p.brief_table["ordered"])
        p.session.read_file.return_value = b"Zone,Total_m\nD4,5\nD8,1\n"
        self.assertTrue((await p.preflight())[0]["ok"])
        for wrong in ["whole feet", "whole kg"]:
            self.assertIsNone(new_project(text.replace("whole metres", wrong)).brief_table)
        self.assertIsNone(new_project(text.replace("combined cable", "combined pipe")).brief_table)
        self.assertIsNone(new_project(text + " Exclude temporary cables.").brief_table)

    async def test_whole_number_format_never_implies_a_rounding_rule(self):
        p = new_project("Save /project/totals.csv with headers Heater,Connected_load_W. "
                        "Heater W1 has 5 elements rated at 0.5 W each. "
                        "Calculate the sum of the rated powers in watts for each heater. "
                        "Use integer totals.")
        self.assertTrue(p.brief_table["whole_totals"])
        p.session.read_file.return_value = b"Heater,Connected_load_W\nW1,3\n"
        report, = await p.preflight()
        self.assertFalse(report["ok"])
        self.assertEqual(p.metrics.brief_table_status, "inconclusive")
        self.assertIn("rounding", report["error"])

    async def test_baseline_and_out_of_scope_requests_create_no_obligations(self):
        for project in [new_project(REQUEST, "baseline"),
                        new_project(REQUEST.replace("/project/", "/project-other/")),
                        new_project("Summarize this meeting. The example CSV is not an output.")]:
            self.assertIsNone(project.brief_table)
            self.assertFalse(project.outputs)
            self.assertEqual(await project.preflight(), [])
            project.session.read_file.assert_not_awaited()

    async def test_real_worker_loop_reads_mismatch_and_corrects_before_review(self):
        project = new_project()
        requests = []
        payloads = [BAD, GOOD]
        project.session.read_file.side_effect = payloads

        async def ask(messages):
            requests.append(messages)
            project.metrics.calls += 1
            if project.model.role == "reviewer":
                return '{"accept":true,"issues":[]}'
            draft = payloads[len(requests) - 1].decode()
            return json.dumps({"outputs": [], "actions": [
                {"tool": "write", "path": CSV, "text": draft},
                {"tool": "finish", "summary": "Saved the table."}]})

        project.model.ask = ask
        self.assertEqual(await project.run(), "Saved the table.")
        self.assertEqual(len(requests), 3)
        self.assertIn("mismatch", requests[1][-1]["content"])
        self.assertIn("750", requests[1][-1]["content"])
        self.assertEqual(project.metrics.repairs, 1)
        self.assertEqual(project.metrics.stop_reason, "finished")
        self.assertEqual(project.metrics.brief_table_status, "pass")
        self.assertEqual(project.session.read_file.await_count, 2)
