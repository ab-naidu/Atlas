"""Offline candidate screening and persisted, source-bound workbook checks."""

from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from openpyxl import Workbook

from harness import Project
from model_client import Metrics


PATH = "/work/options.zip"


def ranking():
    return {
        "tool": "rank_options", "source": "Request section 1", "objective": "yield", "direction": "max",
        "constraints": [
            {"name": "volume", "op": "<=", "bound": 9000, "source": "Revised permit section 2"},
            {"name": "power", "op": ">=", "bound": 20, "source": "Service agreement section 1"},
        ],
        "options": [
            {"id": "larger", "values": {"yield": 10, "volume": 9300, "power": 25}},
            {"id": "smaller", "values": {"yield": 8, "volume": 8500, "power": 20}},
            {"id": "unknown", "values": {"yield": 15, "power": 20}},
        ],
        "saved": {"id": "permit", "path": PATH, "member": "record.xlsx", "fields": {
            "volume": {"sheet": "Meter", "key": "Annual", "unit": "kgal/year", "bound_unit": "gal/year"},
            "power": {"sheet": "Meter", "cell": "B3", "unit": "kW"},
        }},
    }


def records(annual, power=20):
    wb = Workbook()
    wb.active.title = "Meter"
    wb.active.append(["Metric", "Amount"])
    wb.active.append(["Annual", annual])
    wb.active.append(["Delivered", power])
    content, package = BytesIO(), BytesIO()
    wb.save(content)
    wb.close()
    with ZipFile(package, "w") as z:
        z.writestr("record.xlsx", content.getvalue())
    return package.getvalue()


class FeasibilityFlow(IsolatedAsyncioTestCase):
    def setUp(self):
        session = SimpleNamespace(workdir="/work", instruction="Choose feasible equipment.",
                                  mcp_servers=[], read_file=AsyncMock())
        self.p = Project(session, SimpleNamespace(max_calls=10, remaining=lambda: 90), Metrics("fixture", "verified"))
        self.p.outputs = [PATH]
        self.p.review = AsyncMock(return_value=[])

    async def test_issued_numbers_must_pass_even_if_ranked_candidate_passed(self):
        p = self.p
        action = ranking()
        answer, _ = await p.execute(action)
        self.assertEqual(answer["selected"], "smaller")
        self.assertEqual(answer["pending_saved_check"], "permit")
        self.assertEqual((p.metrics.rankings, p.metrics.options_rejected, p.metrics.options_incomplete), (1, 1, 1))
        self.assertIn("smaller", str(p.messages()))
        p.session.read_file.assert_not_awaited()
        action["constraints"][0]["bound"] = 12000
        self.assertIn("Existing check", (await p.execute(action))[0]["error"])
        self.assertEqual(p.tools.checks["permit"]["limits"][0]["bound"], 9000)
        for i, data in enumerate((records(9.3), records(8.5, 19)), 1):
            p.session.read_file.return_value = data
            self.assertIsNone(await p.finish("Ready"))
            self.assertEqual(p.session.read_file.await_count, i)
            self.assertEqual((p.metrics.resource_status, p.metrics.resource_limits), ("hold", 2))
            p.review.assert_not_awaited()
        p.session.read_file.return_value = records(8.5)
        self.assertEqual(await p.finish("Repaired"), "Repaired")
        self.assertEqual(p.metrics.resource_status, "pass")
        self.assertFalse(p.metrics.first_pass)
        self.assertTrue(p.metrics.post_repair_pass)
        p.review.assert_awaited_once()

    async def test_invalid_mapping_never_registers_and_review_cannot_rank(self):
        p = self.p
        for variant in ("missing", "extra", "wrong period", "override"):
            action = ranking()
            fields = action["saved"]["fields"]
            if variant == "missing":
                del fields["power"]
            elif variant == "extra":
                fields["other"] = fields["power"]
            elif variant == "wrong period":
                fields["volume"]["unit"] = "gal/day"
            else:
                fields["power"]["bound"] = 0
            self.assertIn("error", (await p.execute(action))[0])
        self.assertIn("Review only", (await p.execute(ranking(), reviewing=True))[0]["error"])
        self.assertFalse(p.tools.checks)
        self.assertFalse(p.tools.locked_checks)
        self.assertFalse(p.rank_history)
        p.session.read_file.assert_not_awaited()

    async def test_cannot_verify_only_a_scratch_file(self):
        p = self.p
        action = ranking()
        action["saved"]["path"] = "/work/other.zip"
        await p.execute(action)
        p.session.read_file.return_value = records(8.5)
        self.assertIsNone(await p.finish("Issued"))
        self.assertEqual(p.metrics.resource_status, "hold")
        self.assertIn("undeclared", str(p.last_findings))
        p.review.assert_not_awaited()

    async def test_no_feasible_choice_still_locks_the_supplied_bounds(self):
        p = self.p
        action = ranking()
        action["options"] = action["options"][:1]
        result, _ = await p.execute(action)
        self.assertEqual(result["decision"], "no_feasible")
        self.assertIsNone(result["selected"])
        self.assertIn("permit", p.tools.locked_checks)
        p.session.read_file.return_value = records(9.3)
        item = (await p.preflight())[-1]["limits"][0]
        self.assertEqual(item["margin"], -300)
        self.assertEqual(item["source"], "Revised permit section 2")

    async def test_advisory_ranking_leaves_files_alone(self):
        action = ranking()
        del action["saved"]
        result, _ = await self.p.execute(action)
        self.assertEqual(result["selected"], "smaller")
        self.assertNotIn("pending_saved_check", result)
        self.assertFalse(self.p.tools.checks)
        self.p.session.read_file.assert_not_awaited()

    async def test_missing_workbook_cannot_weaken_direct_limit(self):
        p = self.p
        spec = {"tool": "verify_design", "kind": "resource_limits", "id": "capacity", "source": "Service",
                "path": PATH, "member": "record.xlsx", "limits": [
                    {"sheet": "Meter", "cell": "B3", "unit": "kW", "op": ">=", "bound": 20,
                     "bound_unit": "kW", "source": "Schedule 2"}]}
        p.session.read_file.side_effect = FileNotFoundError("missing file")
        self.assertIn("missing file", (await p.execute(spec))[0]["error"])
        spec["limits"][0]["bound"] = 10
        self.assertIn("Existing check", (await p.execute(spec))[0]["error"])
        self.assertEqual(p.tools.checks["capacity"]["limits"][0]["bound"], 20)

    async def test_invalid_direct_check_stays_on_hold_and_can_be_fixed(self):
        p = self.p
        p.session.read_file.return_value = records(8.5)
        malformed = {"tool": "verify_design", "kind": "resource_limits", "id": "permit", "source": "Permit"}
        self.assertIn("error", (await p.execute(malformed))[0])
        self.assertIsNone(await p.finish("Premature"))
        self.assertEqual(p.metrics.resource_status, "hold")
        self.assertFalse(p.tools.locked_checks)
        await p.execute(ranking())
        self.assertEqual(await p.finish("Fixed"), "Fixed")
