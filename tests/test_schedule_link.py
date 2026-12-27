"""Round-trip synthetic pump schedules and workbook cells through a saved issue ZIP."""

import io
import zipfile

import openpyxl
import pytest

from schedule_link import check_link, validate_link


SPEC = {
    "kind": "schedule_link", "path": "issue.zip", "drawing": "plan/pumps.dxf",
    "workbook": "summary.xlsx", "layer": "Equipment", "sheet": "Duty",
    "total_tag": "Station", "total_key": "Rate", "workbook_key": "Flow (L/s)",
    "equipment_tags": ["P-1", "P-2"], "equipment_key": "Rate", "count_key": "Qty",
    "required_keys": ["Model"],
}
FIELDS = ["Station Qty 2", "Station Rate 3.3", "P-1 Rate 1.1", "P-1 Model A1",
          "P-2 Rate 2.2", "P-2 Model B2"]


def issue(tmp_path, *, fields=FIELDS, saved=3.3, extra=(), layer="Equipment", appendix="", eof=True):
    book = openpyxl.Workbook()
    book.active.title = "Duty"
    book.active.append(["Key", "Value"])
    book.active.append(["Flow (L/s)", saved])
    for row in extra:
        book.active.append(row)
    stream = io.BytesIO()
    book.save(stream)
    drawing = "0\nSECTION\n2\nENTITIES\n"
    for i, field in enumerate(fields):
        kind = "TEXT" if i % 2 == 0 else "MTEXT"
        drawing += f"0\n{kind}\n8\n{layer}\n10\n0\n20\n{i}\n40\n1\n1\n{field}\n"
    drawing += appendix + "0\nENDSEC\n" + ("0\nEOF\n" if eof else "")
    path = tmp_path / "issue.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(SPEC["drawing"], drawing)
        z.writestr(SPEC["workbook"], stream.getvalue())
    return path


def test_agreement_uses_only_saved_values_and_detects_repairs(tmp_path):
    path = issue(tmp_path)
    result = check_link(path, SPEC)
    assert result == {"status": "pass", "drawing_total": 3.3, "workbook_value": 3.3,
                      "equipment_count": 2, "equipment_sum": 3.3, "cell": "B2", "sheet": "Duty"}
    issue(tmp_path, saved=4)
    assert check_link(path, SPEC)["status"] == "mismatch"
    issue(tmp_path, fields=[*FIELDS[:4], "P-2 Rate 2.1", FIELDS[-1]])
    result = check_link(path, SPEC)
    assert result["status"] == "mismatch" and result["equipment_sum"] == 3.2
    assert check_link(path, {**SPEC, "atol": 0.1})["status"] == "pass"
    issue(tmp_path, layer="equipment")
    assert check_link(path, SPEC)["status"] == "pass"


def test_direct_cell_and_relative_tolerance_without_a_breakdown(tmp_path):
    spec = {k: v for k, v in SPEC.items() if k not in
            {"workbook_key", "equipment_tags", "equipment_key", "count_key", "required_keys"}}
    spec["cell"] = "B2"
    path = issue(tmp_path, fields=["Station Rate 10"], saved=10.01)
    assert check_link(path, spec)["status"] == "mismatch"
    assert check_link(path, {**spec, "rtol": 0.001})["status"] == "pass"


@pytest.mark.parametrize("overrides", [
    {"layer": "Other"}, {"fields": FIELDS[1:]}, {"fields": FIELDS[:-1]},
    {"fields": [*FIELDS, "p-2 RATE 2.2"]}, {"fields": [*FIELDS, "P-3 Model A1"]},
    {"fields": ["Station Qty 3", *FIELDS[1:]]}, {"fields": [*FIELDS[:-1], "P-2 Model TBD"]},
    {"fields": [*FIELDS[:1], "Station Rate NaN", *FIELDS[2:]]},
    {"fields": [*FIELDS[:1], "Station Rate 3.3 m3/h", *FIELDS[2:]]},
    {"extra": [["flow (l/s)", 3.3]]}, {"fields": [*FIELDS, "P-2 Incomplete"]},
])
def test_missing_duplicate_or_ambiguous_records_fail(tmp_path, overrides):
    assert check_link(issue(tmp_path, **overrides), SPEC)["status"] == "mismatch"


@pytest.mark.parametrize("overrides", [
    {"saved": "=1.1+2.2"}, {"saved": "3.3"}, {"saved": True}, {"saved": None},
    {"eof": False}, {"appendix": "0\nINSERT\n8\nEquipment\n2\nUnresolved\n"},
    {"appendix": "0\nMTEXT\n8\nEquipment\n1\nStation Other a\\Pb\n"},
])
def test_unverifiable_schedule_or_value_is_never_counted_as_agreement(tmp_path, overrides):
    assert check_link(issue(tmp_path, **overrides), SPEC)["status"] == "inconclusive"


@pytest.mark.parametrize("overrides", [
    {"drawing": "../other.dxf"}, {"path": "not-a-zip.xlsx"}, {"workbook": "sheet.csv"},
    {"cell": "B2"}, {"count_key": "RATE"}, {"equipment_tags": []},
    {"equipment_tags": ["P-2", "p-2"]}, {"equipment_tags": ["Station"]},
    {"required_keys": ["Field 1"]}, {"atol": -1}, {"rtol": True}, {"rtol": float("nan")},
    {"minimum": 1},
])
def test_invalid_contract_fails_before_reading_files(overrides):
    with pytest.raises(ValueError):
        validate_link({**SPEC, **overrides})
