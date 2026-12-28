"""ZIP destination checks work before a detailed member schema is available."""
from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from harness import Project
from model_client import Metrics


DIRECTIVE = "You are working in `/work/team`. Write the final deliverable to `/work/team/issue.zip`."
LAYOUT = """Produce `issue.zip` containing, for each station S in {RED, BLUE}:
1. `Meter_S.xlsx` - the operating table, at least 2 rows, every column numeric.

### `Meter_S.xlsx`
`Report` is a two-column key/value sheet, the key in column A and a number in column B.
`Data` is a table with a header row.

| sheet | required keys / columns |
|---|---|
| `Report` | `Annual_kWh` |
| `Data` | `Hours`, `Lights_kW`, `Drive_kW`, `Total_kW` |
"""


def project(text=DIRECTIVE, workdir="/work", variant="verified"):
    session = SimpleNamespace(workdir=workdir, instruction=text, mcp_servers=[], read_file=AsyncMock())
    p = Project(session, SimpleNamespace(max_calls=12, remaining=lambda: 100), Metrics("fixture", variant))
    p.review = AsyncMock(return_value=[])
    return p


def zipped(content=None):
    payload = BytesIO()
    with ZipFile(payload, "w") as z:
        if content:
            z.writestr("result.json", content)
    return payload.getvalue()


class ArchiveWorkflow(IsolatedAsyncioTestCase):
    async def test_target_locked_without_inventing_a_schema(self):
        p = project()
        self.assertEqual(p.outputs, ["/work/team/issue.zip"])
        self.assertIsNone(p.package_path)
        self.assertEqual(p.metrics.brief_package_members, 0)
        self.assertIn("destination only", p.messages()[0]["content"])
        p.update({"outputs": ["team/issue.zip"], "actions": []})
        p.update({"outputs": [], "actions": []})
        self.assertEqual(p.outputs, ["/work/team/issue.zip"])
        for raw in (b"broken", zipped(), zipped("invalid")):
            p.session.read_file.return_value = raw
            self.assertIsNone(await p.finish("Ready"))
            p.review.assert_not_awaited()
            self.assertEqual(p.metrics.archive_target_status, "hold")
        p.session.read_file.return_value = zipped('{"result": 1}')
        self.assertEqual(await p.finish("Repaired"), "Repaired")
        self.assertEqual(p.metrics.archive_target_status, "verified_zip")
        self.assertEqual(p.metrics.brief_package_status, "unmatched")
        p.review.assert_awaited_once()

    async def test_partial_remote_inspection_requires_review(self):
        p = project()
        p.tools.reopen = AsyncMock(return_value={"ok": True, "members": ["file"]})
        self.assertIsNone(await p.finish("Ready"))
        self.assertEqual(p.metrics.archive_target_status, "partial")
        p.review.assert_not_awaited()

    async def test_root_and_appendix_are_bound_to_the_same_location(self):
        p = project(DIRECTIVE + "\n" + LAYOUT)
        self.assertEqual(p.package_path, "/work/team/issue.zip")
        self.assertEqual(p.metrics.brief_package_members, 2)
        self.assertEqual({d["path"] for d in p.deliverables}, {p.archive_target})
        p.session.read_file.return_value = zipped('{"result": 1}')
        self.assertIsNone(await p.finish("Missing required members"))
        self.assertEqual(p.metrics.brief_package_status, "hold")
        p.review.assert_not_awaited()

    async def test_disagreeing_layout_cannot_apply_to_another_archive(self):
        p = project(DIRECTIVE + "\n" + LAYOUT.replace("issue.zip", "different.zip"))
        self.assertTrue(p.unresolved_intake())
        self.assertFalse(p.deliverables)
        self.assertEqual(p.outputs, ["/work/team/issue.zip"])

    async def test_wrong_root_never_rebases_the_relative_appendix(self):
        p = project(DIRECTIVE + "\n" + LAYOUT, "/elsewhere")
        self.assertEqual(p.metrics.archive_target_status, "outside_workdir")
        self.assertFalse(p.outputs)
        self.assertFalse(p.deliverables)
        self.assertEqual(await p.preflight(), [])
        p.session.read_file.assert_not_awaited()

    async def test_conflicting_explicit_targets_get_no_guess(self):
        p = project(DIRECTIVE + "\nWrite the final deliverable to `/work/team/second.zip`.")
        self.assertEqual(p.metrics.archive_target_status, "conflict")
        self.assertFalse(p.outputs)
        self.assertIn("No archive path", p.messages()[0]["content"])

    async def test_no_automatic_baseline_changes(self):
        p = project(variant="baseline")
        self.assertFalse(p.outputs)
        self.assertIsNone(p.archive_target)
        self.assertEqual(p.metrics.archive_target_status, "inactive")
