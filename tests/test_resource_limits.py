"""Synthetic workbook checks for per-resource allocations and lower bounds."""

from io import BytesIO
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import Workbook
import pytest

from resource_limits import check_limits, validate_limits


UPPER = {"sheet": "Ledger", "key": "Withdrawal", "unit": "kgal", "op": "<=",
         "bound": 2000, "bound_unit": "gal", "source": "Allocation, line 3"}
LOWER = {"sheet": "Ledger", "cell": "C4", "unit": "gal/day", "op": ">=",
         "bound": 0.1, "bound_unit": "kgal/day", "source": "Delivery, line 4"}
ACTION = {"id": "resources", "tool": "verify_design", "kind": "resource_limits",
          "path": "records.xlsx", "source": "Approved resource plan", "limits": [UPPER, LOWER]}


def book(annual=2, daily=100):
    wb = Workbook()
    ws = wb.active
    ws.title = "Ledger"
    ws.append(["Resource", "Allocated"])
    ws.append(["Withdrawal", annual])
    ws["C4"] = daily
    return wb


def save(folder, wb):
    path = folder / ACTION["path"]
    wb.save(path)
    wb.close()
    return path


def test_zip_and_inclusive_thresholds(tmp_path):
    path = save(tmp_path, book())
    package = tmp_path / "reports.zip"
    with ZipFile(package, "w") as archive:
        archive.write(path, "logs/records.xlsx")
    action = {**ACTION, "path": "reports.zip", "member": "logs/records.xlsx"}
    validate_limits(action)
    result = check_limits(package, action)
    assert result["status"] == "pass", result
    assert [(row["normalized_value"], row["margin"]) for row in result["limits"]] == [(2000, 0), (.1, 0)]
    assert check_limits(package, {**action, "member": "missing.xlsx"})["status"] == "inconclusive"
    assert check_limits(package, {**action, "member": "../records.xlsx"})["status"] == "inconclusive"
    json.dumps(result, allow_nan=False)


def test_signed_margins_and_failure_details(tmp_path):
    path = save(tmp_path, book(2.25, 99))
    result = check_limits(path, ACTION)
    assert result["status"] == "mismatch" and "Withdrawal" in result["reason"]
    assert [r["margin"] for r in result["limits"]] == [-250, -.001]
    assert "excess" in result["reason"]
    assert "C4" in result["limits"][1]["reason"] and "shortfall" in result["limits"][1]["reason"]
    path = save(tmp_path, book(1.75, 110))
    result = check_limits(path, ACTION)
    assert result["status"] == "pass"
    assert [r["margin"] for r in result["limits"]] == [250, .01]


@pytest.mark.parametrize("unit,bound_unit,qty,bound", [
    ("US kgal", "gal", 1, 1000), ("gallon", "L", 1, 3.785411784),
    ("US gal/day", "liters/day", 1, 3.785411784), ("m³/day", "L/day", 1, 1000),
    ("m^3", "kgal", 3.785411784, 1), ("m3", "L", .001, 1),
    ("gal/yr", "kgal/year", 1, .001), ("US gallons per year", "L/year", 2, 7.570823568),
    ("kg", "g", 2, 2000), ("kWh", "MWh", 1000, 1), ("kW", "W", 0, 0),
])
def test_unit_conversion_without_hidden_tolerance(tmp_path, unit, bound_unit, qty, bound):
    limit = {**UPPER, "unit": unit, "bound_unit": bound_unit, "bound": bound}
    result = check_limits(save(tmp_path, book(qty)), {**ACTION, "limits": [limit, {**limit, "op": ">="}]})
    assert result["status"] == "pass", result
    assert all(r["normalized_value"] == bound and r["margin"] == 0 for r in result["limits"])


@pytest.mark.parametrize("invalid", [None, True, "2", "NaN", "=1+1", "#DIV/0!"])
def test_non_numeric_or_missing_cache(tmp_path, invalid):
    result = check_limits(save(tmp_path, book(invalid)), ACTION)
    assert result["status"] == "mismatch" and "finite number" in result["reason"]
    assert result["limits"][1]["status"] == "pass"


def test_missing_sheet_key_and_cell(tmp_path):
    path = save(tmp_path, book())
    action = {**ACTION, "limits": [{**UPPER, "sheet": "Absent"}, {**UPPER, "key": "Unknown"},
                                   {**LOWER, "cell": "DX10050"}, LOWER]}
    result = check_limits(path, action)
    assert [row["status"] for row in result["limits"]] == ["mismatch"] * 3 + ["pass"]


def test_bad_dimension_cannot_hide_duplicate_and_cached_formula(tmp_path):
    wb = book(daily="=50+50")
    wb.active.append(["Withdrawal ", 2])
    raw = BytesIO()
    wb.save(raw)
    wb.close()
    path = tmp_path / "records.xlsx"
    with ZipFile(raw) as src, ZipFile(path, "w") as dest:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                xml = ET.fromstring(data)
                xml.find("{*}dimension").set("ref", "A1:B2")
                xml.find(".//{*}c[@r='C4']/{*}v").text = "100"
                data = ET.tostring(xml)
            dest.writestr(info, data)
    result = check_limits(path, ACTION)
    assert "duplicate" in result["reason"]
    assert result["limits"][1]["status"] == "pass"


@pytest.mark.parametrize("change", [
    {"op": "<"}, {"op": "=="}, {"bound": True}, {"bound": "10"}, {"bound": float("nan")},
    {"bound": float("inf")}, {"source": " "}, {"sheet": ""}, {"key": ""}, {"cell": "A1"},
    {"unit": "kgal/year"}, {"bound_unit": "gal/year"}, {"unit": "gal/day", "bound_unit": "L/year"},
    {"unit": "kgal", "bound_unit": "gal/day"}, {"unit": "kg", "bound_unit": "L"},
    {"unit": "US imperial gal"}, {"unit": "gal/"}, {"unit": "gal/day/year"},
    {"unit": "unknown"}, {"unit": "kg^999"}, {"unit": None}, {"unit": "1000*gal"},
    {"other": 4},
])
def test_invalid_limits(change):
    with pytest.raises(ValueError):
        validate_limits({**ACTION, "limits": [{**UPPER, **change}]})


@pytest.mark.parametrize("cell", ["A0", "DY1", "A10051", "C4:C7", "A1+B2", "$B$5", "Other!A1", ""])
def test_only_single_bounded_addresses(cell):
    with pytest.raises(ValueError):
        validate_limits({**ACTION, "limits": [{**LOWER, "cell": cell}]})


@pytest.mark.parametrize("change", [
    {"kind": "other"}, {"tool": "inspect"}, {"source": ""}, {"path": "report.csv"},
    {"limits": []}, {"limits": [UPPER] * 13}, {"limits": [None]}, {"limits": {}}, {"member": "x.xlsx"},
])
def test_invalid_action(change):
    with pytest.raises(ValueError):
        validate_limits({**ACTION, **change})


def test_unreadable_or_out_of_budget(tmp_path):
    path = tmp_path / "records.xlsx"
    path.write_bytes(b"invalid")
    assert check_limits(path, ACTION)["status"] == "inconclusive"
    wb = book()
    wb.active["A10051"] = "Withdrawal"
    result = check_limits(save(tmp_path, wb), ACTION)
    assert result["status"] == "inconclusive" and "10,050" in result["reason"]
