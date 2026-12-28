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

    def cited(self):
        action = ranking()
        action["brief_limits"] = {"asset": "West"}
        cap, floor = "Current permit: West volume <= 9,000 gal/year.", "West power >= 20 kW."
        self.p.session.instruction = "\n".join([
            "Select the best feasible design.", cap, "Superseded permit: West volume <= 10,000 gal/year.", floor])
        action["constraints"][0].update(unit="gal/year", source=cap)
        action["constraints"][1].update(unit="kW", source=floor)
        return action

    async def test_author_cannot_replace_a_failed_permit_with_an_advisory_ranking(self):
        p, action = self.p, self.cited()
        action["constraints"][0]["bound"] = 10000
        result, _ = await p.execute(action)
        self.assertIn("error", result)
        self.assertNotIn("selected", result)
        self.assertFalse(p.tools.checks)
        self.assertEqual(p.metrics.citation_holds, 1)
        self.assertIn("pending_brief_citations", str(p.messages()))
        self.assertIn("error", (await p.execute(ranking()))[0])
        p.session.read_file.return_value = records(8.5)
        self.assertIsNone(await p.finish("Unverified"))
        p.review.assert_not_awaited()
        action["constraints"][0]["bound"] = 9000
        answer, _ = await p.execute(action)
        self.assertEqual(answer["selected"], "smaller")
        self.assertEqual((p.metrics.citation_holds, p.metrics.cited_checks), (0, 1))
        action["constraints"].reverse()
        self.assertEqual((await p.execute(action))[0], answer)
        self.assertEqual(await p.finish("Repaired"), "Repaired")
        checked = p.review.await_args.args[1][-1]
        self.assertEqual([r["line"] for r in checked["brief_evidence"]["citations"]], [4, 2])
        self.assertEqual(checked["limits"][1]["margin"], 500)

    async def test_wrong_period_or_fake_brief_cannot_override_the_instruction(self):
        p, action = self.p, self.cited()
        action["saved"]["fields"]["volume"]["bound_unit"] = "kgal/year"
        self.assertIn("error", (await p.execute(action))[0])
        action["saved"]["fields"]["volume"]["bound_unit"] = "gal/year"
        action["instruction"] = "West volume <= 12000 gal/year."
        self.assertIn("error", (await p.execute(action))[0])
        self.assertFalse(p.tools.checks)
        self.assertEqual(p.tools.source_holds, {"permit": "West"})
        self.assertEqual(p.metrics.rankings, 0)
        p.session.read_file.assert_not_awaited()

    async def test_locked_uncited_bound_requires_a_separate_grounded_check(self):
        p, cited = self.p, self.cited()
        old = ranking()
        old["constraints"][0]["bound"] = 10000
        await p.execute(old)
        p.session.read_file.return_value = records(9.3)  # Passes 10,000 but violates 9,000.
        for _ in range(2):
            result, _ = await p.execute(cited)
            self.assertIn("permit-cited", result["error"])
        self.assertEqual(p.tools.source_holds, {"permit-cited": "West"})
        self.assertEqual((p.metrics.citation_holds, p.metrics.cited_checks), (1, 0))
        self.assertIsNone(await p.finish("Only the old permit was checked"))
        p.review.assert_not_awaited()
        old["saved"]["id"] = "permit-cited"
        self.assertIn("error", (await p.execute(old))[0])
        cited["saved"]["id"] = "permit-cited"
        cited["constraints"][0]["bound"] = 10000
        self.assertIn("error", (await p.execute(cited))[0])
        self.assertIsNone(await p.finish("Uncorrected citation"))
        cited["constraints"][0]["bound"] = 9000
        self.assertEqual((await p.execute(cited))[0]["selected"], "smaller")
        self.assertEqual((p.metrics.citation_holds, p.metrics.cited_checks), (0, 1))
        self.assertEqual(p.tools.locked_checks, {"permit", "permit-cited"})
        self.assertEqual(p.tools.checks["permit"]["limits"][0]["bound"], 10000)
        self.assertIsNone(await p.finish("Still over the current limit"))
        p.review.assert_not_awaited()
        p.session.read_file.return_value = records(8.5)
        self.assertEqual(await p.finish("Corrected"), "Corrected")
        p.review.assert_awaited_once()

    async def test_wrong_case_can_be_corrected_before_locking_but_assets_cannot_change(self):
        p, cited = self.p, self.cited()
        p.session.instruction += "\nEast volume <= 12,000 gal/year."
        cited["brief_limits"]["asset"] = "west"
        self.assertIn("error", (await p.execute(cited))[0])
        self.assertEqual(p.tools.source_holds, {"permit": "west"})
        other = {**cited, "brief_limits": {"asset": "East"}}
        self.assertIn("original saved ID", (await p.execute(other))[0]["error"])
        self.assertEqual(p.metrics.citation_holds, 1)
        cited["brief_limits"]["asset"] = "West"
        result, _ = await p.execute(cited)
        self.assertEqual(result["brief_evidence"]["asset"], "West")
        self.assertEqual((p.metrics.citation_holds, p.metrics.cited_checks), (0, 1))
        self.assertIn("registered asset", (await p.execute(other))[0]["error"])
        self.assertEqual(p.tools.cited_checks["permit"]["asset"], "West")
        p.session.read_file.return_value = records(8.5)
        self.assertEqual(await p.finish("Corrected"), "Corrected")

    async def test_collision_respects_reserved_ids_and_capacity(self):
        p, cited = self.p, self.cited()
        old = ranking()
        for name in ["permit", "permit-cited", *(f"other-{i}" for i in range(9))]:
            old["saved"]["id"] = name
            self.assertNotIn("error", (await p.execute(old))[0])
        self.assertIn("permit-cited-2", (await p.execute(cited))[0]["error"])
        cited["saved"]["id"] = "permit-cited-2"
        self.assertNotIn("error", (await p.execute(cited))[0])
        self.assertEqual(len(p.tools.locked_checks), 12)
        cited["saved"]["id"] = "other-0"
        self.assertIn("Human review", (await p.execute(cited))[0]["error"])
        self.assertEqual(p.metrics.citation_holds, 1)
        self.assertEqual(len(p.tools.checks.keys() | p.tools.source_holds.keys()), 12)
        p.session.read_file.return_value = records(8.5)
        self.assertIsNone(await p.finish("No check slots left"))
        p.review.assert_not_awaited()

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
