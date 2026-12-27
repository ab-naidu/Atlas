"""Energy references by key and opt-in scenario header discovery."""

from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import openpyxl
import pytest

from scenario_table import check_scenarios, validate_scenarios


HEADER = ["Time", "Drive", "Idle", "Combined"]
REF = {"sheet": "Totals", "key": "Annual kWh", "atol_kwh": 0.1}
SPEC = {
    "kind": "scenario_table", "source": "Test schedule, note 2", "path": "run.xlsx",
    "sheet": "Cases", "header_row": "auto", "numeric_columns": HEADER,
    "min_data_rows": 2, "hours": "Time", "annual_hours": 6, "hours_atol": 0,
    "components_kw": ["Drive", "Idle"], "total_kw": "Combined", "power_atol_kw": 0,
    "annual_energy": REF,
}


def fixture(start=3):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Cases"
    if start > 1:
        sheet.append(["Dispatch report", "Time"])
        sheet.cell(start - 1, 1, "Assumptions")
    sheet.append(HEADER)
    sheet.append([4, 0, 1, 1])
    sheet.append([2, 3, 1, 4])
    summary = book.create_sheet("Totals")
    summary.append(["Power", 4])
    summary.append(["Annual kWh", 12])
    return book


def run(tmp_path, book, spec=SPEC):
    path = tmp_path / "run.xlsx"
    book.save(path)
    return check_scenarios(path, spec)


@pytest.mark.parametrize("start", [1, 3, 50])
def test_auto_header_retains_first_record_and_integrates_by_key(tmp_path, start):
    result = run(tmp_path, fixture(start))
    assert result == {"status": "pass", "hours": 6, "rows": 2, "energy_kwh": 12, "peak_kw": 4}
    assert SPEC["header_row"] == "auto"


def test_no_implicit_discovery_and_cell_reference_is_unchanged(tmp_path):
    default = {k: v for k, v in SPEC.items() if k != "header_row"}
    assert run(tmp_path, fixture(), default)["status"] == "mismatch"
    default["annual_energy"] = {"sheet": "Totals", "cell": "B2", "atol_kwh": 0}
    assert run(tmp_path, fixture(1), default)["status"] == "pass"


def test_ambiguous_duplicate_and_out_of_range_headers(tmp_path):
    book = fixture()
    book.active.append(HEADER)
    assert "ambiguous" in run(tmp_path, book)["reason"]
    book = fixture()
    book.active["E3"] = "Drive"
    assert "duplicate heading" in run(tmp_path, book)["reason"]
    assert "first 50" in run(tmp_path, fixture(51))["reason"]


@pytest.mark.parametrize("value", [None, True, "12", "#DIV/0!", "=3*4", 12.11])
def test_bad_energy_points_to_value_cell(tmp_path, value):
    book = fixture()
    book["Totals"]["B2"] = value
    result = run(tmp_path, book)
    assert result["status"] == "mismatch" and "Totals!B2" in result["reason"]


def test_missing_key_and_bounded_overflow(tmp_path):
    book = fixture()
    book["Totals"]["A2"] = "Other"
    assert "missing annual energy key" in run(tmp_path, book)["reason"]
    book = fixture()
    book["Totals"]["A10051"] = "Additional"
    assert run(tmp_path, book)["status"] == "inconclusive"


def test_duplicate_energy_key_beyond_sheet_dimension_hint_is_still_detected(tmp_path):
    book = fixture()
    book["Totals"].append(["Annual kWh", 12])
    data = BytesIO()
    book.save(data)
    path = tmp_path / "run.xlsx"
    with ZipFile(data) as original, ZipFile(path, "w") as dest:
        for info in original.infolist():
            raw = original.read(info)
            if info.filename == "xl/worksheets/sheet2.xml":
                xml = ET.fromstring(raw)
                xml.find("{*}dimension").set("ref", "A1:B2")
                raw = ET.tostring(xml)
            dest.writestr(info, raw)
    result = check_scenarios(path, SPEC)
    assert result["status"] == "mismatch" and "duplicate annual energy key" in result["reason"]


@pytest.mark.parametrize("ref", [
    {**REF, "cell": "B2"}, {**REF, "key": " "}, {**REF, "key": None}, {**REF, "key": "x" * 257},
    {"sheet": "Totals", "atol_kwh": 2}, {**REF, "atol_kwh": False},
])
def test_lookup_needs_one_exact_locator(ref):
    with pytest.raises(ValueError):
        validate_scenarios({**SPEC, "annual_energy": ref})
