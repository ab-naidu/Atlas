"""Synthetic component-energy reconciliation. No external data or inference."""
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from energy_balance import check_balance, derive_balance, validate_balance


PARTS = ["Lift_kWh", "Lighting_kWh", "Control_kWh"]
TOTAL = "AnnualPlantEnergy_kWh"
KEYS = [*PARTS, TOTAL, "Output_kW"]
SHEET = {"name": "Usage", "required_keys": KEYS + ["Mode"], "numeric_keys": KEYS}
SPEC = {"path": "tower.xlsx", "sheets": [SHEET, {"name": "Log", "columns": ["Period", "kWh"]}]}
TEXT = ("Report:\nUse a separate log; the three component energies\n"
        "summing to the plant energy within **2 %**; retain readings.")
ACTION = {"tool": "verify_design", "kind": "energy_balance", "source": "L2-L3",
          "path": SPEC["path"], "sheet": "Usage", "components": PARTS, "total": TOTAL, "rtol": .02}


def test_derive_wrapped_rule_and_other_units():
    assert derive_balance(TEXT, SPEC) == ACTION
    assert derive_balance(TEXT + "\n" + TEXT, SPEC) == ACTION
    spec = {**SPEC, "member": "data/tower.xlsx", "path": "summary.zip"}
    assert derive_balance(TEXT, spec) == {**ACTION, "path": spec["path"], "member": spec["member"]}
    names = ["TotalEnergy_kWh", "Aux (kWh)", "Drive [kWh]"]
    spec = {**SPEC, "sheets": [{**SHEET, "required_keys": names, "numeric_keys": names}]}
    action = derive_balance("2 component energies must sum to total energy within 0.5 percent.", spec)
    assert action["total"] == names[0] and action["components"] == names[1:] and action["rtol"] == .005


@pytest.mark.parametrize("text", [
    "", None, TEXT.replace("three", "two"), TEXT.replace("three", "at least three"),
    TEXT.replace("the three", "do not require the three"), TEXT.replace("within", "outside"),
    TEXT.replace("2 %", "2"), TEXT.replace("2 %", "2% or 7%"), TEXT.replace("2 %", "2% of component sum"),
    TEXT.replace("2 %", "2%, or 3%"), TEXT.replace("three", "2 or 3"), TEXT.replace("three", "2.3"),
    TEXT.replace("2 %", "120%"), TEXT + "\n" + TEXT.replace("2 %", "3 %"),
    TEXT.replace("summing", "not summing"), TEXT.replace("component energies", "total loads"),
])
def test_ambiguous_or_missing_rule(text):
    assert derive_balance(text, SPEC) is None


@pytest.mark.parametrize("sheets", [
    [SHEET, {**SHEET, "name": "Usage2"}], [{**SHEET, "numeric_keys": PARTS}],
    [{**SHEET, "required_keys": KEYS + ["Other_kWh"]}],
    [{"name": "Usage", "required_keys": KEYS}],
    [{"name": "Usage", "required_keys": PARTS + ["Supply_kWh"], "numeric_keys": PARTS + ["Supply_kWh"]}],
    [{"name": "Usage", "required_keys": PARTS[:2] + [TOTAL, "Total_kWh"],
      "numeric_keys": PARTS[:2] + [TOTAL, "Total_kWh"]}],
])
def test_ambiguous_sheet(sheets):
    assert derive_balance(TEXT, {**SPEC, "sheets": sheets}) is None


def save(tmp_path, numbers, extra=None):
    book = Workbook()
    sheet = book.active
    sheet.title = "Usage"
    sheet.append(["Mode", "idle"])
    for key, value in zip(PARTS + [TOTAL], numbers):
        sheet.append([key, value])
    if extra:
        sheet.append(extra)
    path = tmp_path / SPEC["path"]
    book.save(path)
    book.close()
    return path


@pytest.mark.parametrize("numbers,status", [
    ([20, 30, 52, 100], "pass"), ([20, 30, 48, 100], "pass"), ([20, 30, 47.999, 100], "mismatch"),
    ([.1, .2, -.3, 0], "pass"), ([1, 0, 0, 0], "mismatch"), ([-98, 0, 0, -100], "pass"),
    ([1e100, 1, -1e100, 0], "mismatch"), ([10, 20, 70], "mismatch"),
])
def test_saved_total_and_boundaries(tmp_path, numbers, status):
    result = check_balance(save(tmp_path, numbers), ACTION)
    assert result["status"] == status, result
    if len(numbers) == 4:
        assert result["allowed_kwh"] == abs(numbers[-1]) * .02


@pytest.mark.parametrize("value", ["10", None, True, "=5+5", "#DIV/0!"])
def test_saved_numeric_required(tmp_path, value):
    result = check_balance(save(tmp_path, [value, 20, 70, 100]), ACTION)
    assert result["status"] == "mismatch" and "B2" in result["reason"]


def test_packaged_duplicate_and_bounds(tmp_path):
    path = save(tmp_path, [20, 30, 50, 100])
    package = tmp_path / "report.zip"
    with ZipFile(package, "w") as archive:
        archive.write(path, "reports/tower.xlsx")
    action = {**ACTION, "path": "report.zip", "member": "reports/tower.xlsx"}
    assert check_balance(package, action)["status"] == "pass"
    assert check_balance(package, {**action, "member": "../tower.xlsx"})["status"] == "inconclusive"
    duplicate = save(tmp_path, [20, 30, 50, 100], [" " + TOTAL, 100])
    assert "duplicate" in check_balance(duplicate, ACTION)["reason"]
    assert check_balance(path, {**ACTION, "sheet": "Absent"})["status"] == "mismatch"
    book = Workbook()
    book.active.title = "Usage"
    book.active["B10051"] = 1
    book.save(path)
    book.close()
    assert "10,050" in check_balance(path, ACTION)["reason"]


@pytest.mark.parametrize("change", [
    {"rtol": float("nan")}, {"rtol": float("inf")}, {"rtol": -1}, {"rtol": True}, {"rtol": None},
    {"components": []}, {"components": [TOTAL]}, {"components": ["Power_kW"]}, {"path": "a.csv"},
    {"sheet": ""}, {"source": ""}, {"other": 2}, {"components": ["Drive_kWh", "drive_kWh"]},
])
def test_bad_actions(change):
    with pytest.raises(ValueError):
        validate_balance({**ACTION, **change})
