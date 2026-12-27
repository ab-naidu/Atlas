"""End-to-end package validation with a small fictional project."""
from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from openpyxl import Workbook

from harness import Project
from model_client import Metrics

BRIEF = """Produce `deliverables/issue.zip` containing, for each of two lines Q in {EAST, WEST}:

1. `READINGS_Q.xlsx` - the readings table (at least 2 rows, every required column numeric).
2. `register.csv` - columns `id, ref`

### `READINGS_Q.xlsx`

`Design` is a two-column key/value sheet, the key in column A and a **number** (or an allowed token) in column B.
`Readings` is a table with a header row.

| sheet | required keys / columns |
|---|---|
| `Design` | `Flow`, `Mode` (**`fast` or `slow`**) |
| `Readings` | `Hours`, `Power` |
"""


def package(*, register=True, flow=4, mode="fast", power=6):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for line in ("EAST", "WEST"):
            file = BytesIO()
            book = Workbook()
            book.active.title = "Design"
            book.active.append(["Flow", flow if line == "WEST" else 2])
            book.active.append(["Mode", mode if line == "WEST" else "slow"])
            table = book.create_sheet("Readings")
            for row in (["Hours", "Power"], [1, 7], [2, 4], [3, power if line == "WEST" else 3]):
                table.append(row)
            book.save(file)
            book.close()
            archive.writestr(f"READINGS_{line}.xlsx", file.getvalue())
        if register:
            archive.writestr("register.csv", "id,ref\nA,10\nB,20\n")
    return output.getvalue()


def project(brief=BRIEF):
    session = SimpleNamespace(workdir="/project", instruction=brief, mcp_servers=[], read_file=AsyncMock())
    p = Project(session, SimpleNamespace(max_calls=12, remaining=lambda: 120), Metrics("test", "verified"))
    p.review = AsyncMock(return_value=[])
    return p


class PackageTests(IsolatedAsyncioTestCase):
    async def test_locked_members_and_late_row_repair(self):
        p = project()
        self.assertEqual(p.metrics.brief_package_members, 3)
        self.assertEqual(p.metrics.calls, 0)
        self.assertIn("package_instruction_lines", p.messages()[-1]["content"])
        p.update({"requirements": ["Accept anything"], "outputs": ["deliverables/issue.zip"],
                  "deliverables": [], "actions": [{"tool": "finish"}]})
        self.assertEqual(p.outputs, ["/project/deliverables/issue.zip"])
        self.assertEqual(len(p.deliverables), 3)
        p.session.read_file.return_value = package(power="TBD")
        self.assertIsNone(await p.finish("Premature"))
        self.assertEqual(p.metrics.brief_package_status, "hold")
        self.assertIn("row 4", str(p.last_findings))
        p.review.assert_not_awaited()
        p.session.read_file.return_value = package()
        self.assertEqual(await p.finish("Repaired"), "Repaired")
        self.assertEqual(p.metrics.brief_package_status, "pass")
        self.assertTrue(p.metrics.post_repair_pass)
        p.review.assert_awaited_once()

    async def test_incomplete_package_and_invalid_key_values(self):
        for changes in ({"register": False}, {"flow": "TBD"}, {"mode": "Fast"}):
            with self.subTest(changes=changes):
                p = project()
                p.session.read_file.return_value = package(**changes)
                self.assertIsNone(await p.finish("Invalid"))
                self.assertEqual(p.metrics.brief_package_status, "hold")
                self.assertEqual(p.metrics.verifier_passes, 0)
                p.review.assert_not_awaited()

    async def test_absolute_path_outside_workdir_is_never_registered(self):
        p = project(BRIEF.replace("deliverables/issue.zip", "/outside/file.zip"))
        self.assertEqual(p.metrics.brief_package_status, "outside_workdir")
        self.assertFalse(p.outputs)
        p.session.read_file.assert_not_awaited()
