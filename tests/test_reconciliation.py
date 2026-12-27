"""Regression tests against saved project files and the task-side large-file check."""

import asyncio
import hashlib
import io
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from openpyxl import Workbook

from reconciliation import reconcile
from task_tools import TaskTools
from taskbridge import TaskError


def save_cached_workbook(book, path, caches):
    """Embed known saved display values in a real workbook, as Excel would on save."""
    payload = io.BytesIO()
    book.save(payload)
    book.close()
    with zipfile.ZipFile(payload) as source, zipfile.ZipFile(path, "w") as output:
        for entry in source.infolist():
            raw = source.read(entry)
            if entry.filename in caches:
                xml = ET.fromstring(raw)
                for address, value in caches[entry.filename].items():
                    xml.find(f".//{{*}}c[@r='{address}']/{{*}}v").text = str(value)
                raw = ET.tostring(xml)
            output.writestr(entry, raw)


class SavedProject:
    """Serve actual fixture bytes behind task-container path names."""

    def __init__(self, paths):
        self.paths = paths
        self.reads = []
        self.commands = []

    async def read_file(self, remote):
        self.reads.append(remote)
        local = self.paths[remote]
        if local.stat().st_size > 10_000_000:
            raise TaskError(f"{remote} is over the 10 MB a read can return")
        return local.read_bytes()

    async def exec(self, command, timeout_sec=120):
        args = shlex.split(command)
        self.commands.append(args)
        local = self.paths[args[-1]]
        if args[:3] == ["stat", "-Lc", "%y"]:
            result = str(local.stat().st_mtime_ns)
            if "sha256sum" in args:
                result += "\n" + hashlib.sha256(local.read_bytes()).hexdigest() + "  -"
            return {"output": result, "exit_code": 0}
        if args[:-1] == ["stat", "-Lc", "%s", "--"]:
            return {"output": str(local.stat().st_size), "exit_code": 0}
        if args[:2] == ["python3", "-c"] and len(args) == 4:
            # Execute exactly the production checker against the mapped fixture.
            run = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", args[2], str(local)],
                                          capture_output=True, text=True, timeout=20)
            return {"output": run.stdout + run.stderr, "exit_code": run.returncode}
        raise AssertionError(f"Unexpected task command: {args[0]}")


class ReconciliationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def linked_power(self, intermediate_cache=3, formula="='Pump''s input'!$A$1 * 2", target_cache=3000):
        book = Workbook()
        book.active.title = "Pump's input"
        book.active.append([1.5, "kilowatt"])
        book.create_sheet("Total").append([formula, "kW"])
        book.create_sheet("Issued").append(["=total!A1 * 1000", "W"])
        path = self.folder / "power.xlsx"
        save_cached_workbook(book, path, {"xl/worksheets/sheet2.xml": {"A1": intermediate_cache},
                                          "xl/worksheets/sheet3.xml": {"A1": target_cache}})
        spec = {
            "inputs": {"power": {"path": "book", "sheet": "Pump's input", "cell": "A1",
                                 "unit": "kW", "unit_cell": "B1"}},
            "target": {"path": "book", "sheet": "Issued", "cell": "A1", "unit": "W", "unit_cell": "B1"},
            "formula": "power * 2",
        }
        return spec, {"book": path}

    def test_quoted_sheet_links_recalculated_and_unit_labels_checked(self):
        spec, files = self.linked_power()
        result = reconcile(spec, files)
        self.assertEqual(result["status"], "pass", result)
        self.assertEqual(result["observed"], 3000)
        spec["inputs"]["power"]["unit"] = "W"
        result = reconcile(spec, files)
        self.assertEqual(result["status"], "inconclusive", result)
        self.assertIn("unit cell", result["reason"])

    def test_declared_units_checked_across_sheets_without_labels(self):
        spec, files = self.linked_power()
        source = spec["inputs"]["power"]
        source.pop("unit_cell")
        source["unit"] = "kPa"
        result = reconcile(spec, files)
        self.assertEqual(result["status"], "inconclusive", result)
        self.assertIn("convert", result["reason"].lower())

    def test_detect_stale_source_link_even_when_issued_total_looks_correct(self):
        for options, address in [({"intermediate_cache": 9}, "Total!A1"), ({"target_cache": 30}, "Issued!A1")]:
            with self.subTest(address=address):
                result = reconcile(*self.linked_power(**options))
                self.assertEqual(result["status"], "inconclusive", result)
                self.assertIn("stale cached value at " + address, result["reason"])

    def test_reject_unverified_formulas_even_with_plausible_display_values(self):
        for expression in ("=SUM(1,2)", "='[other.xlsx]Pump'!A1", "=Issued!A1/1000",
                           "=Z1+3", "=3**1", "=A1:B2", "=IF(TRUE,3,0)"):
            with self.subTest(expression=expression):
                result = reconcile(*self.linked_power(formula=expression))
                self.assertEqual(result["status"], "inconclusive", result)

    async def test_required_workbook_rows_inside_zip_are_rechecked_after_repair(self):
        path = self.folder / "issue.zip"
        tools = TaskTools(SavedProject({"issue.zip": path}))
        contract = {"path": "issue.zip", "member": "Costs.xlsx",
                    "sheets": [{"name": "Capital", "columns": ["Item", "USD"], "min_data_rows": 1}]}
        self.assertEqual(tools.set_manifest([contract]), ["issue.zip"])
        with self.assertRaises(ValueError):
            tools.set_manifest([{"path": "other.zip", "member": "../bad.xlsx"}])
        for member, row, expected in [("Wrong.xlsx", [], False), ("Costs.xlsx", [], False),
                                      ("Costs.xlsx", ["Pump", None], False), ("Costs.xlsx", ["Pump", 0], True)]:
            book = Workbook()
            book.active.title = "Capital"
            book.active.append(["Item", "USD"])
            book.active.append(row)
            payload = io.BytesIO()
            book.save(payload)
            book.close()
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(member, payload.getvalue())
            report = await tools.reopen("issue.zip")
            self.assertEqual(report["ok"], expected, report)

    def test_independent_cell_arithmetic_preserves_missing_cache_warning(self):
        path = self.folder / "invoice.xlsx"
        book = Workbook()
        book.active.append([12, 3, "=$A$1*B1"])
        book.save(path)
        book.close()
        spec = {"target": {"path": "bill", "sheet": "Sheet", "cell": "C1", "unit": "m"},
                "inputs": {"length": {"source": "survey", "value": 36, "unit": "m"}}, "formula": "length"}
        result = reconcile(spec, {"bill": path})
        self.assertEqual(result["status"], "inconclusive")
        self.assertIn("Arithmetic gives 36", result["reason"])

    async def test_reconcile_reopens_the_saved_zip_and_reads_each_selected_member(self):
        remote = "/project/issued.zip"
        path = self.folder / "issued.zip"
        project = SavedProject({remote: path})
        tools = TaskTools(project)
        spec = {
            "formula": "force / area",
            "inputs": {
                "force": {"path": remote, "member": "inputs/load case.csv", "row": 2,
                          "column": "kN", "unit": "kN"},
                "area": {"path": remote, "member": "inputs/dimensions.json",
                         "keys": ["footings", 1, "base_area_cm2"], "unit": "cm**2"},
            },
            "target": {"path": remote, "member": "issue/footings.xlsx",
                       "sheet": "Loads", "cell": "C7", "unit": "kPa"},
            "rtol": 0, "atol": 1e-7,
        }
        for stored_value, verdict in ((150, "pass"), (15, "mismatch")):
            book = Workbook()
            book.active.title = "Loads"
            book.active["C7"] = stored_value
            payload = io.BytesIO()
            book.save(payload)
            book.close()
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("inputs/load case.csv", "name,kN\nA,100\nB,300\n")
                archive.writestr("inputs/dimensions.json", json.dumps({
                    "footings": [{"base_area_cm2": 12}, {"base_area_cm2": 20_000}]
                }))
                archive.writestr("issue/footings.xlsx", payload.getvalue())
            result = await tools.compare(spec)
            self.assertEqual(result["status"], verdict, result)
            self.assertEqual(result["observed"], stored_value)
            self.assertAlmostEqual(result["expected"], 150)
            self.assertEqual(result["target"], spec["target"])
        self.assertEqual(project.reads, [remote, remote])

    def test_equal_magnitudes_from_incompatible_dimensions_do_not_pass(self):
        path = self.folder / "pressure.json"
        path.write_text('{"pressure":150}', encoding="utf8")
        spec = {
            "target": {"path": "output", "keys": ["pressure"], "unit": "kPa"},
            "inputs": {
                "force": {"value": 300, "unit": "kN", "source": "Load schedule row B"},
                "width": {"value": 2, "unit": "m", "source": "Plan A1 grid C"},
            },
            "formula": "force / width",
        }
        result = reconcile(spec, {"output": path})
        self.assertEqual(result["status"], "inconclusive", result)
        self.assertIn("convert", result["reason"].lower())

    def test_uncached_excel_formula_in_saved_zip_cannot_be_treated_as_a_result(self):
        path = self.folder / "calculation.zip"
        book = Workbook()
        book.active["A1"] = "=100*1.5"
        payload = io.BytesIO()
        book.save(payload)
        book.close()
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("issue/checked.xlsx", payload.getvalue())
        spec = {
            "target": {"path": "issued", "member": "issue/checked.xlsx", "sheet": "Sheet",
                       "cell": "A1", "unit": "kPa"},
            "inputs": {"load": {"value": 150, "unit": "kPa", "source": "Pressure schedule row 2"}},
            "formula": "load",
        }
        result = reconcile(spec, {"issued": path})
        self.assertEqual(result["status"], "inconclusive", result)
        self.assertIn("cached", result["reason"].lower())

    async def test_oversize_file_checked_in_place_and_truncated_ifc_fails(self):
        remote = "/project/Issue A's floor model.ifc"
        path = self.folder / "issued.ifc"
        project = SavedProject({remote: path})
        tools = TaskTools(project)
        with path.open("wb") as stream:
            stream.write(b"ISO-10303-21;\n")
            stream.seek(64_000_001)
            stream.write(b"END-ISO-10303-21;\n")
        result = await tools.reopen(remote)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["bytes"], path.stat().st_size)
        self.assertEqual(result["path"], remote)
        self.assertIn("partial", " ".join(result["warnings"]).lower())
        with path.open("r+b") as stream:
            stream.truncate(64_000_001)
        incomplete = await tools.reopen(remote)
        self.assertFalse(incomplete["ok"], incomplete)
        self.assertEqual(project.reads, [remote, remote])
        self.assertEqual([cmd[0] for cmd in project.commands], ["stat", "python3"] * 2)


if __name__ == "__main__":
    unittest.main()
