"""Contracts for saved key/value worksheets and complete scenario tables."""

import io
from xml.etree import ElementTree as ET
import zipfile

import openpyxl
import pytest

from engineering_tools import EngineeringTools, check_deliverables, check_sheet_samples, validate_deliverable


KEYS = {"name": "Inputs", "required_keys": ["Volume", "Mode"]}
TYPED = {**KEYS, "numeric_keys": ["Volume"], "token_choices": {"Mode": ["Normal", "Alternate"]}}
TABLE = {"name": "Inputs", "columns": ["Mode", "Volume"], "numeric_columns": ["Volume"],
         "min_data_rows": 1, "all_data_rows": True}


def spec(sheet):
    return {"path": "report.xlsx", "sheets": [sheet]}


def save(tmp_path, rows, *, stale=False, cached=None):
    book = openpyxl.Workbook()
    book.active.title = "Inputs"
    for row in rows:
        book.active.append(row)
    path = tmp_path / "report.xlsx"
    if not stale and cached is None:
        book.save(path)
        return path
    stream = io.BytesIO()
    book.save(stream)
    with zipfile.ZipFile(stream) as original, zipfile.ZipFile(path, "w") as target:
        for info in original.infolist():
            data = original.read(info)
            if info.filename == "xl/worksheets/sheet1.xml":
                xml = ET.fromstring(data)
                if stale:
                    xml.find("{*}dimension").set("ref", "A1:B2")
                if cached is not None:
                    xml.find(".//{*}c[@r='B1']/{*}v").text = cached
                data = ET.tostring(xml)
            target.writestr(info, data)
    return path


def test_keys_accept_zero_text_token_and_extra_keys_in_nested_workbook(tmp_path):
    path = save(tmp_path, [["Mode", "circulate"], ["Ignore", True], ["Volume", 0], ["Ignore", None]], stale=True)
    bundle = tmp_path / "issue.zip"
    with zipfile.ZipFile(bundle, "w") as z:
        z.write(path, path.name)
    contract = {**spec(KEYS), "path": bundle.name, "member": path.name}
    assert "2 required key/value pairs" in check_deliverables(bundle, [contract])[-1]


def test_single_token_pair_is_not_misclassified_as_a_header(tmp_path):
    path = save(tmp_path, [["Mode", "circulate"]])
    contract = spec({"name": "Inputs", "required_keys": ["Mode"]})
    record = EngineeringTools(tmp_path, tmp_path).run("verify", {"required": [path.name]})["files"][0]
    assert record["worksheet_samples"]["Inputs"]["possible_header_only"]
    check_sheet_samples(record, [contract])
    assert check_deliverables(path, [contract])


@pytest.mark.parametrize("bad", [None, "", "  ", "#DIV/0!", True, False, "=2+3", "NaN", "-Inf"])
def test_value_missing_or_not_a_saved_quantity_or_token(tmp_path, bad):
    path = save(tmp_path, [["Volume", bad], ["Mode", "quiet"]])
    with pytest.raises(ValueError, match="B1.*Volume"):
        check_deliverables(path, [spec(KEYS)])


def test_saved_formula_cache_and_nonfinite_numeric_cache(tmp_path):
    rows = [["Volume", "=2+3"], ["Mode", "quiet"]]
    assert check_deliverables(save(tmp_path, rows, cached="5"), [spec(KEYS)])
    with pytest.raises(ValueError, match="B1.*Volume"):
        check_deliverables(save(tmp_path, rows, cached="1e999"), [spec(KEYS)])


def test_missing_duplicate_after_first_match_and_overflow(tmp_path):
    rows = [["Volume", 3], ["Mode", "quiet"]]
    with pytest.raises(ValueError, match="missing required keys.*Mode"):
        check_deliverables(save(tmp_path, rows[:1]), [spec(KEYS)])
    with pytest.raises(ValueError, match="A3.*duplicate.*Mode"):
        check_deliverables(save(tmp_path, rows + [[" Mode ", "other"]], stale=True), [spec(KEYS)])
    with pytest.raises(ValueError, match="10,050"):
        check_deliverables(save(tmp_path, rows + [[]] * 10048 + [["Extra", 1]], stale=True), [spec(KEYS)])


@pytest.mark.parametrize("keys", [None, [], "Volume", [""], [" x "], [5], ["x", "x"], ["x" * 257]])
def test_validate_key_contract(keys):
    with pytest.raises(ValueError, match="required_keys"):
        validate_deliverable(spec({"name": "Inputs", "required_keys": keys}))


@pytest.mark.parametrize("bad", [
    {"numeric_keys": "Volume"}, {"numeric_keys": ["Volume", "Volume"]}, {"numeric_keys": ["Missing"]},
    {"token_choices": {"Volume": ["yes"]}}, {"token_choices": {"Absent": ["yes"]}},
    {"token_choices": {"Mode": []}}, {"token_choices": {"Mode": ["a", "a"]}},
    {"token_choices": {"Mode": [" "]}}, {"token_choices": {"Mode": [1]}},
    {"token_choices": {"Mode": "single"}}, {"token_choices": []},
])
def test_typed_key_schema(bad):
    with pytest.raises(ValueError):
        validate_deliverable(spec({**TYPED, **bad}))
    with pytest.raises(ValueError, match="required_keys"):
        validate_deliverable(spec({"name": "Inputs", **bad}))


@pytest.mark.parametrize("volume,mode,reason", [
    ("0", "Normal", "finite number"), (0, "normal", "exact text"), (1, "Normal ", "exact text"),
    (0, 1, "exact text"), ("placeholder", "Normal", "finite number"),
])
def test_typed_key_values_are_exact_and_opt_in(tmp_path, volume, mode, reason):
    path = save(tmp_path, [["Volume", volume], ["Mode", mode]])
    assert check_deliverables(path, [spec(KEYS)])
    with pytest.raises(ValueError, match=reason):
        check_deliverables(path, [spec(TYPED)])
    assert check_deliverables(save(tmp_path, [["Volume", 0], ["Mode", "Alternate"]]), [spec(TYPED)])


@pytest.mark.parametrize("field,value", [
    ("columns", ["Name"]), ("numeric_columns", []), ("min_data_rows", 0), ("all_data_rows", False),
])
def test_no_mixed_roles_even_with_empty_table_fields(field, value):
    with pytest.raises(ValueError, match="required_keys"):
        validate_deliverable(spec({**KEYS, field: value}))
    with pytest.raises(ValueError, match="required_keys"):
        validate_deliverable({"path": "report.xlsx", "sheets": [KEYS, TABLE]})


@pytest.mark.parametrize("bad", [["next", "2"], ["next", None], [None, 1], ["next", True],
                                 ["next", "=2+2"], ["=1", "=2"]])
def test_strict_row_rejects_trailing_incomplete_rows_despite_understated_dimensions(tmp_path, bad):
    path = save(tmp_path, [["Mode", "Volume"], ["first", 0], [], bad], stale=True)
    with pytest.raises(ValueError, match="row 4"):
        check_deliverables(path, [spec(TABLE)])
    assert check_deliverables(path, [spec({k: v for k, v in TABLE.items() if k != "all_data_rows"})])


def test_strict_mode_skips_blank_rows_and_enforces_count(tmp_path):
    rows = [["Mode", "Volume"], ["first", 0], [], ["last", 2]]
    path = save(tmp_path, rows, stale=True)
    assert "all 2 populated data rows" in check_deliverables(path, [spec(TABLE)])[-1]
    with pytest.raises(ValueError, match="found 2 complete"):
        check_deliverables(path, [spec({**TABLE, "min_data_rows": 3})])
    with pytest.raises(ValueError, match="10,050"):
        check_deliverables(save(tmp_path, rows + [[]] * 10046 + [["more", 3]]), [spec(TABLE)])


def test_strict_mode_only_applies_to_named_worksheet_columns():
    for invalid in (spec({"name": "Inputs", "all_data_rows": True}), spec({**TABLE, "all_data_rows": 1}),
                    {"path": "a.csv", "columns": ["A"], "all_data_rows": True}):
        with pytest.raises(ValueError):
            validate_deliverable(invalid)
