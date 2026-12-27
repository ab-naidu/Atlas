"""Synthetic project criteria for the electrical and structural schedule checks."""

import asyncio
import zipfile

import openpyxl
import pymupdf
import pytest

from engineering_tools import check_deliverables, check_discipline, validate_deliverable, validate_discipline
from parser_worker import parse


SCENARIOS = {"columns": ["Scenario", "Flow", "Cost"], "numeric_columns": ["Cost", "Flow"],
             "min_data_rows": 40}


@pytest.mark.parametrize("numeric", ["Flow", ["Other"], ["Flow", "Flow"], [None]])
def test_numeric_contract_requires_subset_of_named_headers(numeric):
    spec = {**SCENARIOS, "numeric_columns": numeric}
    with pytest.raises(ValueError, match="numeric_columns"):
        validate_deliverable({"path": "out.csv", **spec})
    with pytest.raises(ValueError, match="numeric_columns"):
        validate_deliverable({"path": "out.xlsx", "sheets": [{"name": "Cases", **spec}]})


def test_csv_requires_forty_complete_numeric_cases_including_zero(tmp_path):
    path = tmp_path / "comparison.csv"
    spec = {"path": path.name, **SCENARIOS}
    validate_deliverable(spec)
    path.write_text("Cost,Scenario,Flow\n" + "".join(f"{n}e2,C{n},{n}\n" for n in range(39))
                    + "".join(f"{bad},incomplete,1\n" for bad in ["N/A", "NaN", "inf", "-1e309", "TRUE", ""]))
    with pytest.raises(ValueError, match="found 39 complete"):
        check_deliverables(path, [spec])
    with path.open("a") as out:
        out.write("3900,C39,39.0\n")
    assert check_deliverables(path, [spec])


def test_packaged_workbook_requires_forty_complete_numeric_cases(tmp_path):
    path = tmp_path / "scenarios.xlsx"
    bundle = tmp_path / "issue.zip"
    spec = {"path": bundle.name, "member": path.name, "sheets": [{"name": "Cases", **SCENARIOS}]}
    validate_deliverable(spec)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Cases"
    sheet.append(["Case study"])
    sheet.append(["Scenario", "Cost", "Flow"])
    for n in range(39):
        sheet.append([f"C{n}", n * 100, n])
    for bad in [True, False, "0", "#N/A", None, "=2+3"]:
        sheet.append(["incomplete", bad, 2])

    def write_package():
        book.save(path)
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.write(path, path.name)

    write_package()
    with pytest.raises(ValueError, match="found 39 complete"):
        check_deliverables(bundle, [spec])
    sheet.append(["C39", 3900, 39])
    write_package()
    assert check_deliverables(bundle, [spec])


FEEDER = {
    "kind": "feeder_schedule", "path": "panels.csv",
    "columns": {"panel": "Panel", "feeder": "Line", "current": "Current", "ampacity": "Limit",
                "drop": "Drop", "load": "Load", "panel_total": "Panel total"},
    "units": {"current": "mA", "ampacity": "A", "drop": "fraction", "load": "W", "panel_total": "kW"},
    "max_drop_pct": 2.5, "balance_atol": 0.01,
}
CSV = ("Panel,Line,Current,Limit,Drop,Load,Panel total\n"
       "A,1,2000,2,0.025,500,1.5\n"
       "A,2,1000,2,0.022,1000,1.5\n"
       "B,1,2500,4,0.015,990,1\n")
LOAD = {"kind": "load_table", "path": "struct.xlsx", "sheet": "Beams", "columns": ["Beam", "V [kN]"],
        "rows": 2, "units": {"V [kN]": "kN"}}


def test_feeder_balance_converts_and_respects_inclusive_boundaries(tmp_path):
    path = tmp_path / "panels.csv"
    path.write_text(CSV)
    assert check_discipline(path, FEEDER) == {"status": "pass", "rows": 3, "panels": 2, "min_margin_A": 0,
                                             "max_drop_pct": 2.5}


@pytest.mark.parametrize(("old", "new", "reason"), [
    ("2000", "2001", "ampacity"),
    ("0.025", "0.0251", "voltage drop"),
    ("990", "989", "load sum"),
    ("A,2", "A,1", "duplicate"),
    ("500,1.5", "500,1.49", "inconsistent"),
    ("990", "-990", "nonnegative"),
    ("Line", "Panel", "headings"),
])
def test_each_feeder_failure_holds_schedule(tmp_path, old, new, reason):
    path = tmp_path / "panels.csv"
    path.write_text(CSV.replace(old, new))
    result = check_discipline(path, FEEDER)
    assert result["status"] == "mismatch" and reason in result["reason"]


def test_does_not_invent_electrical_limits_or_power_factors(tmp_path):
    path = tmp_path / "panels.csv"
    path.write_text(CSV)
    for field in ("balance_atol", "max_drop_pct", "units"):
        with pytest.raises(ValueError):
            validate_discipline({k: v for k, v in FEEDER.items() if k != field})
    for unit in ("m", "kVA"):
        invalid = {**FEEDER, "units": {**FEEDER["units"], "load": unit}}
        assert check_discipline(path, invalid)["status"] == "inconclusive"
    path.write_text(CSV.replace("0.025", "NaN"))
    assert check_discipline(path, FEEDER)["status"] == "inconclusive"
    path.write_text(CSV.splitlines()[0])
    assert check_discipline(path, FEEDER)["status"] == "mismatch"


def test_structural_sheet_in_zip_checks_exact_headers_dimensions_and_numeric_values(tmp_path):
    path = tmp_path / "struct.xlsx"
    book = openpyxl.Workbook()
    book.active.title = "Beams"
    book.active.append(["Beam", "V [kN]"])
    book.active.append(["A", -1.25])
    book.active.append(["B", 0])
    book.save(path)
    bundle = tmp_path / "issue.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.write(path, "checks/struct.xlsx")
    spec = {**LOAD, "path": "issue.zip", "member": "checks/struct.xlsx"}
    assert check_discipline(bundle, spec) == {"status": "pass", "columns": 2, "rows": 2, "numeric_columns": 1}
    assert check_discipline(bundle, {**spec, "rows": 3})["status"] == "mismatch"
    assert check_discipline(bundle, {**spec, "columns": ["V [kN]", "Beam"]})["status"] == "mismatch"
    for unit in ("N", "s", "unknown"):
        assert check_discipline(bundle, {**spec, "units": {"V [kN]": unit}})["status"] == "inconclusive"
    book.active["B3"] = "=2+3"
    book.save(path)
    assert check_discipline(path, LOAD)["status"] != "pass"


def test_structural_pdf_extracts_the_selected_table(tmp_path):
    path = tmp_path / "loads.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=300, height=200)
        for y in (30, 60, 90, 120):
            page.draw_line((20, y), (260, y))
        for x in (20, 140, 260):
            page.draw_line((x, 30), (x, 120))
        for y, beam, load in [(50, "Beam", "V [kN]"), (80, "W1", "0"), (110, "W2", "3.75")]:
            page.insert_text((35, y), beam)
            page.insert_text((150, y), load)
        pdf.save(path)
    spec = {**LOAD, "path": "loads.pdf", "page": 1, "table": 1}
    del spec["sheet"]
    # Native library diagnostics must leave the Linux worker protocol intact.
    assert asyncio.run(parse("schedule", path, spec))["status"] == "pass"
    result = check_discipline(path, spec)
    assert result["status"] == "pass", result
    assert check_discipline(path, {**spec, "table": 2})["status"] == "inconclusive"
