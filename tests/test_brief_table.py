"""Locked count × quantity contracts for short CSV and XLSX outputs."""

from copy import deepcopy
import io
import json
import zipfile
from xml.etree import ElementTree as ET

import openpyxl
import pytest

from brief_table import check_brief_table


SPEC = {
    "path": "/work/bill.csv", "sheet": None, "columns": ["Part", "Length (m)"],
    "unit": "m", "ordered": True, "rows": [
        {"label": "Part A", "count": 3, "value": 20, "unit": "cm", "source": "Part A: three at 20 cm"},
        {"label": "B-2", "count": 4, "value": 1.25, "unit": "ft", "source": "B-2: four at 1.25 ft"},
    ],
}
XLSX = {**SPEC, "path": "/work/bill.xlsx", "sheet": "Bill"}
DATA = "Part,Length (m)\nPart A,0.60\nB-2,1.524\n"


def csv_result(tmp_path, text=DATA, spec=SPEC):
    path = tmp_path / "hashed.csv"
    path.write_text(text, encoding="utf-8-sig")
    result = check_brief_table(path, spec)
    json.dumps(result, allow_nan=False)
    return result


def book_fixture():
    book = openpyxl.Workbook()
    book.active.title = "Unrelated"
    sheet = book.create_sheet("Bill")
    sheet.append(SPEC["columns"])
    sheet.append(["Part A", 0.6])
    sheet.append(["B-2", 1.524])
    return book


def test_uses_count_and_converts_each_source_unit(tmp_path):
    assert csv_result(tmp_path) == {"status": "pass", "rows": 2, "unit": "m"}
    result = csv_result(tmp_path, DATA.replace("0.60", "0.20"))
    assert result["status"] == "mismatch" and result["row"] == 2
    assert (result["label"], result["expected"], result["observed"]) == ("Part A", 0.6, "0.20")
    assert csv_result(tmp_path, DATA.replace("0.60", "0.6000000000000001"))["status"] == "pass"
    assert csv_result(tmp_path, DATA.replace("0.60", "0.6000000001"))["status"] == "mismatch"


def test_flows_and_no_large_absolute_tolerance(tmp_path):
    spec = deepcopy(SPEC)
    spec.update(unit="L/s", columns=["ID", "Total"])
    spec["rows"][0].update(count=2, value=3.6, unit="m^3/h", source="Part A: two at 3.6 m^3/h")
    spec["rows"][1].update(count=1, value=1e-9, unit="L/min", source="B-2: one at 0.000000001 L/min")
    assert csv_result(tmp_path, "ID,Total\nPart A,2\nB-2,1.666666666666667e-11", spec)["status"] == "pass"
    assert csv_result(tmp_path, "ID,Total\nPart A,2\nB-2,0", spec)["status"] == "mismatch"


def test_order_flag_does_not_relax_uniqueness_or_labels(tmp_path):
    reversed_data = "Part,Length (m)\nB-2,1.524\nPart A,0.6\n"
    assert csv_result(tmp_path, reversed_data)["status"] == "mismatch"
    unordered = {**SPEC, "ordered": False}
    assert csv_result(tmp_path, reversed_data, unordered)["status"] == "pass"
    for text in [reversed_data.replace("Part A", "part A"), DATA.replace("B-2", "Part A")]:
        assert csv_result(tmp_path, text, unordered)["status"] == "mismatch"


@pytest.mark.parametrize("text", [
    "", "Part,Length (m)\n", DATA.replace("Part,", "part,"), DATA.replace("Length (m)", "Length (cm)"),
    DATA.replace("B-2,1.524", "B-2"), DATA.replace("0.60", "0.60,"), DATA + "\n", DATA + "Added,2",
    DATA.replace("B-2,1.524\n", ""), DATA.replace("B-2", "B-2 "), DATA.replace("0.60", "True"),
    DATA.replace("0.60", "=3*0.2"), DATA.replace("0.60", "0.60 m"), DATA.replace("0.60", "NaN"),
    DATA.replace("0.60", "1e350"), DATA.replace("0.60", "6" * 500), DATA.replace("0.60", "6e-500"),
])
def test_csv_no_partial_credit_from_structure_or_non_numeric_values(tmp_path, text):
    assert csv_result(tmp_path, text)["status"] == "mismatch"


@pytest.mark.parametrize("edit", [
    {"ordered": 1}, {"sheet": "Unexpected"}, {"columns": ["Bill", "bill"]}, {"rows": []},
    {"unit": "kg"}, {"unit": "m**999999"}, {"unit": "m**(2**999)"},
])
def test_bad_contract_is_inconclusive(tmp_path, edit):
    assert csv_result(tmp_path, spec={**SPEC, **edit})["status"] == "inconclusive"


@pytest.mark.parametrize("edit", [
    {"count": 0}, {"count": True}, {"count": 1000001}, {"value": -1}, {"value": float("inf")},
    {"value": "20"}, {"label": "b-2"}, {"source": ""}, {"unit": "misspelledUnit"},
])
def test_bad_locked_source_is_inconclusive(tmp_path, edit):
    spec = deepcopy(SPEC)
    spec["rows"][0].update(edit)
    assert csv_result(tmp_path, spec=spec)["status"] == "inconclusive"


def test_selects_the_named_sheet_and_never_falls_back_to_active(tmp_path):
    path = tmp_path / "hashed.xlsx"
    book_fixture().save(path)
    assert check_brief_table(path, XLSX)["status"] == "pass"
    assert check_brief_table(path, {**XLSX, "sheet": "bill"})["status"] == "mismatch"
    assert check_brief_table(path, {**XLSX, "sheet": None})["status"] == "inconclusive"


@pytest.mark.parametrize(("coord", "value"), [
    ("A1", "Part ID"), ("A2", "B-2"), ("B2", True), ("B2", "0.60"), ("B2", None), ("B2", "#N/A"),
    ("B2", "=3*0.2"), ("C2", 1), ("D3", "new"), ("A4", "Extra"), ("B86", 0),
])
def test_unexpected_xlsx_content_holds_the_issue(tmp_path, coord, value):
    path = tmp_path / "bill.xlsx"
    book = book_fixture()
    book["Bill"][coord] = value
    book.save(path)
    result = check_brief_table(path, XLSX)
    assert result["status"] == "mismatch", result


@pytest.mark.parametrize("unexpected", ["formula", "outside_dimensions"])
def test_rejects_stale_formula_or_content_beyond_reported_dimension(tmp_path, unexpected):
    path = tmp_path / "bill.xlsx"
    book = book_fixture()
    if unexpected == "formula":
        book["Bill"]["B2"] = "=5+1"
    else:
        book["Bill"]["A9"] = "Extra"
    buffer = io.BytesIO()
    book.save(buffer)
    with zipfile.ZipFile(buffer) as source, zipfile.ZipFile(path, "w") as archive:
        for info in source.infolist():
            raw = source.read(info)
            if info.filename == "xl/worksheets/sheet2.xml":
                xml = ET.fromstring(raw)
                xml.find("{*}dimension").set("ref", "A1:B3")
                if unexpected == "formula":
                    xml.find(".//{*}c[@r='B2']/{*}v").text = "0.60"
                raw = ET.tostring(xml)
            archive.writestr(info, raw)
    result = check_brief_table(path, XLSX)
    assert result["status"] == "mismatch", result
    if unexpected == "formula":
        assert result["expected"] == 0.6 and result["observed"] == "formula"


def test_corrupt_and_oversized_sources_do_not_pass(tmp_path):
    assert csv_result(tmp_path, DATA + "x" * 300000)["status"] == "inconclusive"
    assert csv_result(tmp_path, DATA.replace("0.60", '"0.60'))["status"] == "inconclusive"
    path = tmp_path / "bill.xlsx"
    path.write_bytes(b"invalid")
    assert check_brief_table(path, XLSX)["status"] == "inconclusive"
