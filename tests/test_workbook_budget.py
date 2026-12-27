"""Verify resource limits before full spreadsheet or PDF table extraction."""

from unittest.mock import MagicMock
import zipfile

import openpyxl
import pytest

import engineering_tools as tools
import reconciliation


MIB = 1024**2


def package(path, parts):
    # Stream padding to avoid allocating a large workbook in the test itself.
    chunk = b" " * (64 * 1024)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for name, size in parts.items():
            with archive.open(name, "w") as output:
                blocks, extra = divmod(size, len(chunk))
                for _ in range(blocks):
                    output.write(chunk)
                output.write(chunk[:extra])


def test_every_excel_reader_rejects_oversized_shared_strings_before_loading(tmp_path, monkeypatch):
    path = tmp_path / "loads.xlsx"
    package(path, {"xl/sharedStrings.xml": 8 * MIB + 1})
    bundle = tmp_path / "issue.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        archive.write(path, path.name)

    def forbidden(*args, **kwargs):
        pytest.fail("Unbounded workbook reached openpyxl")

    monkeypatch.setattr(openpyxl, "load_workbook", forbidden)
    monkeypatch.setattr(reconciliation, "load_workbook", forbidden)
    with pytest.raises(ValueError, match="8 MiB"):
        tools._workbook(path, {})
    with pytest.raises(ValueError, match="8 MiB"):
        tools._verify_workbook(path)
    with pytest.raises(ValueError, match="8 MiB"):
        tools._verify_file(bundle)
    location = {"path": bundle.name, "member": path.name}
    with pytest.raises(ValueError, match="8 MiB"):
        tools.check_deliverables(bundle, [{**location, "sheets": [{"name": "Loads"}]}])
    table = {**location, "kind": "load_table", "sheet": "Loads", "rows": 10,
             "columns": ["Weight"], "units": {"Weight": "kN"}}
    result = tools.check_discipline(bundle, table)
    assert result["status"] == "inconclusive" and "8 MiB" in result["reason"]
    target = {**location, "sheet": "Loads", "cell": "A2", "unit": "kN"}
    result = reconciliation.reconcile({"target": target}, {bundle.name: bundle})
    assert result["status"] == "inconclusive" and "8 MiB" in result["reason"]


@pytest.mark.parametrize(("parts", "error"), [
    ({"xl/worksheets/sheet1.xml": 48 * MIB + 1}, "48 MiB"),
    ({"xl/styles.xml": 2 * MIB + 1}, "2 MiB"),
    ({"xl/sharedStrings.xml": 7 * MIB, "xl/workbook.xml": MIB + 1}, "8 MiB"),
    ({"xl/sharedStrings.xml": 6 * MIB, "xl/styles.xml": 2 * MIB, "xl/worksheets/sheet1.xml": MIB}, None),
])
def test_workbook_budget_counts_expanded_parts_separately(tmp_path, parts, error):
    path = tmp_path / "table.xlsx"
    package(path, parts)
    if error:
        with pytest.raises(ValueError, match=error):
            tools._workbook_budget(path)
    else:
        tools._workbook_budget(path)


def test_pdf_total_cell_limit_applies_before_table_extraction(tmp_path, monkeypatch):
    path = tmp_path / "loads.pdf"
    path.touch()
    fitz = MagicMock()
    table = MagicMock(row_count=5001, col_count=4)
    fitz.open.return_value.__enter__.return_value[0].find_tables.return_value.tables = [table]
    monkeypatch.setattr(tools, "_pdf", lambda: fitz)
    with pytest.raises(ValueError, match="20,000 cells"):
        with tools._schedule_rows(path, {"page": 1, "table": 1}):
            pytest.fail("Oversized table reached the consumer")
    table.extract.assert_not_called()
    table.row_count = 5000
    table.extract.return_value = [["A", "B", "C", "D"]]
    with tools._schedule_rows(path, {"page": 1, "table": 1}) as rows:
        assert next(rows) == ["A", "B", "C", "D"]
