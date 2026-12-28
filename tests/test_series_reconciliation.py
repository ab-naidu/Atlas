"""Reconcile an independently derived, deferred payment factor with saved data."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from openpyxl import Workbook

from reconciliation import reconcile
from task_tools import TaskTools


def issued(value):
    package, data = BytesIO(), BytesIO()
    book = Workbook()
    book.active.title = "Finance"
    book.active.append(["Factor", value])
    book.save(data)
    book.close()
    with ZipFile(package, "w") as z:
        z.writestr("cost.xlsx", data.getvalue())
    return package.getvalue()


def rule():
    def ref(value, unit="dimensionless"):
        return {"source": "Synthetic plan section 3", "value": value, "unit": unit}

    return {"tool": "reconcile", "id": "service", "method": "uniform_series_factor", "rtol": 1e-8,
            "target": {"path": "/work/a.zip", "member": "cost.xlsx", "sheet": "Finance",
                       "cell": "B1", "unit": "dimensionless"},
            "inputs": {"first_year": ref(3), "last_year": ref(5), "nominal_growth": ref(5, "percent"),
                       "inflation": ref(2, "%"), "real_discount": ref(.04)}}


class DeferredCosts(IsolatedAsyncioTestCase):
    async def test_shifted_escalation_rejected_then_repaired(self):
        session = SimpleNamespace(read_file=AsyncMock())
        tools = TaskTools(session, verified=True)
        action = rule()
        factor = sum((1.05 / 1.02) ** t / 1.04 ** t for t in range(3, 6))
        shifted = factor / (1.05 / 1.02) ** 2
        session.read_file.return_value = issued(shifted)
        result = await tools.run(action)
        self.assertEqual(result["status"], "mismatch")
        self.assertAlmostEqual(result["expected"], factor, places=10)
        self.assertAlmostEqual(result["residual"], shifted - factor, places=10)
        with self.assertRaisesRegex(ValueError, "Existing check ID"):
            await tools.run({**action, "rtol": 1})
        session.read_file.return_value = issued(factor)
        self.assertEqual((await tools.run(action))["status"], "pass")

    def test_inconsistent_sources_and_methods_never_pass(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "a.zip")
            path.write_bytes(issued(3))
            files = {"/work/a.zip": path}
            for mutate in (
                    lambda s: s.update(formula="3"),
                    lambda s: s.update(method="unrecognized"),
                    lambda s: s["inputs"].pop("inflation"),
                    lambda s: s["inputs"]["inflation"].update(unit="degree"),
                    lambda s: s["inputs"]["real_discount"].update(source="  "),
                    lambda s: s["inputs"]["first_year"].update(unit="percent"),
                    lambda s: s["inputs"]["last_year"].update(value=0),
                    lambda s: s["target"].update(unit="percent"),
                    lambda s: s.update(rtol=1.7e308)):
                action = rule()
                mutate(action)
                self.assertEqual(reconcile(action, files)["status"], "inconclusive")
