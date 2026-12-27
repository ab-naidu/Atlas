"""Synthetic annual dispatch and energy checks."""

import io
from xml.etree import ElementTree as ET
import zipfile

import openpyxl
import pytest

from scenario_table import check_scenarios, validate_scenarios


SPEC = {
    "kind": "scenario_table", "tool": "verify_design", "id": "annual",
    "source": "Operations memorandum, section B", "path": "run.xlsx", "sheet": "Dispatch",
    "header_row": 2, "numeric_columns": ["Duration", "Output", "Drive", "Supply", "Idle"],
    "min_data_rows": 2, "hours": "Duration", "annual_hours": 12, "hours_atol": 0.25,
    "components_kw": ["Drive", "Idle"], "total_kw": "Supply", "power_atol_kw": 0.01,
    "annual_energy": {"sheet": "Summary", "cell": "B2", "atol_kwh": 0.1},
}


def workbook():
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Dispatch"
    sheet.append(["Measured scenarios"])
    sheet.append(["Mode", "Duration", "Drive", "Idle", "Supply", "Output"])
    sheet.append(["Low", 7, 0, 1.5, 1.5, 0])
    sheet.append(["High", 5, 4.5, 1.5, 6, 8])
    book.create_sheet("Summary")["B2"] = 40.5
    return book


def save(book, path):
    book.save(path)
    book.close()
    return path


def test_packaged_table_and_optional_annual_reference(tmp_path):
    path = save(workbook(), tmp_path / "run.xlsx")
    zip_path = tmp_path / "reports.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.write(path, "reports/run.xlsx")
    spec = {**SPEC, "path": zip_path.name, "member": "reports/run.xlsx"}
    expected = {"status": "pass", "rows": 2, "hours": 12, "energy_kwh": 40.5, "peak_kw": 6}
    assert check_scenarios(zip_path, spec) == expected
    del spec["annual_energy"]
    assert check_scenarios(zip_path, spec) == expected
    assert check_scenarios(zip_path, {**spec, "member": "../run.xlsx"})["status"] == "inconclusive"


@pytest.mark.parametrize("address,value,reason", [
    ("E2", "Input", "missing required column Supply"),
    ("G2", "Drive", "duplicate heading"),
    ("F2", "drive ", "duplicate heading"),
    ("C3", "0", "Dispatch!C3 (Drive)"),
    ("D4", True, "Dispatch!D4 (Idle)"),
    ("E4", "=C4+D4", "Dispatch!E4 (Supply)"),
    ("F4", "#DIV/0!", "Dispatch!F4 (Output)"),
    ("F4", None, "Dispatch!F4 (Output)"),
    ("B4", -1, "duration cannot be negative"),
    ("E3", 1.52, "row 3, Supply"),
    ("B4", 5.26, "sum 12.26 h"),
    ("B5", 0, "Dispatch!C5 (Drive)"),
    ("A10003", "out of scope", "exceeds 10,000"),
    ("DY3", 999, "128 columns"),
])
def test_first_error_and_tail_limits(tmp_path, address, value, reason):
    book = workbook()
    book.active[address] = value
    result = check_scenarios(save(book, tmp_path / "run.xlsx"), SPEC)
    assert result["status"] != "pass" and reason in result["reason"], result


def test_header_only_and_missing_formula_cache_on_entire_trailing_row(tmp_path):
    path = tmp_path / "run.xlsx"
    book = workbook()
    book.active.delete_rows(3, 2)
    result = check_scenarios(save(book, path), SPEC)
    assert result["status"] == "mismatch" and "found 0 complete rows" in result["reason"]
    book = workbook()
    book.active.append([None] + ["=1"] * 5)
    result = check_scenarios(save(book, path), SPEC)
    assert result["status"] == "mismatch" and "Dispatch!B5" in result["reason"]


def test_cached_formula_accepted_and_hidden_bad_row_detected(tmp_path):
    book = workbook()
    book.active["E4"] = "=C4+D4"
    path = tmp_path / "run.xlsx"
    for extra in (False, True):
        if extra:
            book.active.append(["Incomplete", 0, 1, 2, 3, None])
        raw = io.BytesIO()
        book.save(raw)
        with zipfile.ZipFile(raw) as source, zipfile.ZipFile(path, "w") as dest:
            for info in source.infolist():
                value = source.read(info)
                if info.filename == "xl/worksheets/sheet1.xml":
                    xml = ET.fromstring(value)
                    xml.find(".//{*}c[@r='E4']/{*}v").text = "6"
                    xml.find("{*}dimension").set("ref", "A1:F4")
                    value = ET.tostring(xml)
                dest.writestr(info, value)
        result = check_scenarios(path, SPEC)
        if extra:
            assert result["status"] == "mismatch" and "Dispatch!F5" in result["reason"]
        else:
            assert result["status"] == "pass", result


def test_annual_energy_and_inclusive_tolerances(tmp_path):
    book = workbook()
    book.active["B4"] = 5.25
    book.active["C3"] = 0.01
    book["Summary"]["B2"] = 42.1
    path = tmp_path / "run.xlsx"
    assert check_scenarios(save(book, path), SPEC)["status"] == "pass"
    for value in (42.11, "=SUM(42)", "42.0", "#N/A"):
        book["Summary"]["B2"] = value
        result = check_scenarios(save(book, path), SPEC)
        assert result["status"] == "mismatch" and "Summary!B2" in result["reason"]


@pytest.mark.parametrize("field,value", [
    ("kind", "other"), ("source", ""), ("header_row", True), ("min_data_rows", 0),
    ("numeric_columns", ["a", "a"]), ("components_kw", ["Drive", "Drive"]),
    ("components_kw", ["Supply"]), ("total_kw", "missing"), ("hours", "Idle"),
    ("annual_hours", 0), ("annual_hours", float("inf")), ("hours_atol", 12),
    ("power_atol_kw", float("nan")), ("power_atol_kw", None), ("extra", "unknown"),
    ("annual_energy", {"sheet": "Report", "cell": "B0", "atol_kwh": 2}),
    ("annual_energy", {"sheet": "Report", "cell": "B2", "atol_kwh": -2}),
    ("annual_energy", {"sheet": "Report", "cell": "X99999", "atol_kwh": 0}),
])
def test_only_explicit_valid_criteria(field, value):
    with pytest.raises(ValueError):
        validate_scenarios({**SPEC, field: value})
