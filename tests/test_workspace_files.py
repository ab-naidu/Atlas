"""Synthetic file previews across the real subprocess boundary."""

from io import BytesIO
import os
import subprocess
import sys
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
import pytest

from deploy import workspace_files
from deploy.workspace_files import inspect_file


SAMPLE = "section,length_m,count,total_cm\nP-01,2.5,4,1000\nP-02,1.8,3,54\n"


def test_csv_strings_and_empty_cells(tmp_path):
    path = tmp_path / "schedule.CSV"
    path.write_text(SAMPLE, encoding="utf-8-sig")
    result = inspect_file(path)
    assert set(result) == {"kind", "summary", "tables", "warnings", "excerpts"}
    assert result["kind"] == "table" and not result["warnings"]
    assert result["tables"] == [{
        "sheet": "CSV", "columns": ["section", "length_m", "count", "total_cm"],
        "rows": [["P-01", "2.5", "4", "1000"], ["P-02", "1.8", "3", "54"]],
    }]
    path.write_text('ID,name,value\n"001","abc, def",\n002,other,2.5000\n')
    result = inspect_file(path)
    assert result["tables"][0]["rows"] == [["001", "abc, def", ""], ["002", "other", "2.5000"]]
    assert "blank" in result["warnings"][0]


@pytest.mark.parametrize("text", ["x,X\n1,2", "x,\n1,2", "x,y\n1", "x\n\n1", "x\n",
                                  'x\n"missing', "x\n" + "w" * 513, "x\n" + "1\n" * 501,
                                  ",".join(str(i) for i in range(65)) + "\n1", "x\n\x00"])
def test_reject_incomplete_or_oversize_csv(tmp_path, text):
    path = tmp_path / "bad.csv"
    path.write_text(text)
    with pytest.raises(ValueError):
        inspect_file(path)


def workbook(tmp_path, *, count=1):
    wb = Workbook()
    for i in range(count):
        sheet = wb.active if not i else wb.create_sheet()
        sheet.title = f"Plan {i + 1}"
        sheet.append(["ID", "length", "count"])
        sheet.append(["001", 2.5, 4])
    return wb


def save(tmp_path, wb, transform=None):
    path = tmp_path / "plan.xlsx"
    source = BytesIO()
    wb.save(source)
    wb.close()
    with ZipFile(source) as before, ZipFile(path, "w") as after:
        for name in before.namelist():
            data = before.read(name)
            if transform and name == "xl/worksheets/sheet1.xml":
                data = transform(data)
            after.writestr(name, data)
    return path


def test_sheet_bounds_and_partial_cells(tmp_path):
    wb = workbook(tmp_path, count=2)
    wb.active.append(["002", None, 5])
    wb.active.append(["003", 8])
    wb.worksheets[1].sheet_state = "hidden"
    result = inspect_file(save(tmp_path, wb, lambda b: b.replace(b"A1:C4", b"A1:B2")))
    assert [s["sheet"] for s in result["tables"]] == ["Plan 1", "Plan 2"]
    assert result["tables"][0]["rows"] == [["001", "2.5", "4"], ["002", "", "5"], ["003", "8", ""]]
    assert "2 blank" in result["warnings"][0] and "Hidden" in result["warnings"][1]


def test_shared_and_inline_strings_keep_text_and_warn_on_blank(tmp_path):
    wb = workbook(tmp_path)
    wb.active.append(["002", "", 0])

    def shared(data):
        xml = ET.fromstring(data)
        cell = xml.find(".//{*}c[@r='A2']")
        cell.clear()
        cell.attrib.update(t="s", r="A2")
        ET.SubElement(cell, "v").text = "0"
        return ET.tostring(xml)

    path = save(tmp_path, wb, shared)
    with ZipFile(path, "a") as archive:
        archive.writestr("xl/sharedStrings.xml", "<sst><si><r><t>A</t></r><r><t>01</t></r></si></sst>")
    result = inspect_file(path)
    assert result["tables"][0]["rows"] == [["A01", "2.5", "4"], ["002", "", "0"]]
    assert "1 blank cell" in result["warnings"][0]


def test_cached_and_uncached_formulas(tmp_path):
    wb = workbook(tmp_path)
    wb.active["C2"] = "=2+2"
    with pytest.raises(ValueError, match="Uncached formula"):
        inspect_file(save(tmp_path, wb))

    def cached(data):
        xml = ET.fromstring(data)
        xml.find(".//{*}c[@r='C2']/{*}v").text = "4"
        return ET.tostring(xml)

    result = inspect_file(save(tmp_path, wb, cached))
    assert result["tables"][0]["rows"][0][2] == "4"
    assert "formula" in result["warnings"][0]


def test_skipped_rows_and_aggregate_bounds(tmp_path):
    wb = workbook(tmp_path)
    wb.active["A4"] = "004"
    with pytest.raises(ValueError, match="row"):
        inspect_file(save(tmp_path, wb))
    with pytest.raises(ValueError, match="8 worksheets"):
        inspect_file(save(tmp_path, workbook(tmp_path, count=9)))
    wb = workbook(tmp_path, count=2)
    for sheet in wb.worksheets:
        for i in range(250):
            sheet.append([i, i + 2, i + 4])
    with pytest.raises(ValueError, match="500"):
        inspect_file(save(tmp_path, wb))


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_disallowed_doctype_before_expansion(tmp_path, encoding):
    def malicious(data):
        return ('<!DOCTYPE worksheet [<!ENTITY test "test">]>' + data.decode()).encode(encoding)

    with pytest.raises(ValueError, match="entity declarations"):
        inspect_file(save(tmp_path, workbook(tmp_path), malicious))


def test_zip_boundaries(tmp_path):
    path = tmp_path / "plan.xlsx"
    for name, content in [("../outside", b"test"), ("xl/styles.xml", b"A" * 500_000)]:
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr(name, content)
        with pytest.raises(ValueError, match="Unsafe|expanded"):
            inspect_file(path)
    assert not (tmp_path / "outside").exists()


def test_pdf_preview_and_scan_warning(tmp_path):
    pdf = pytest.importorskip("pymupdf")
    path = tmp_path / "summary.pdf"
    with pdf.open() as doc:
        doc.new_page().insert_text((25, 50), "Demonstration survey")
        doc.new_page()
        doc.save(path)
    result = inspect_file(path)
    assert result["kind"] == "document" and "survey" in result["excerpts"][0]
    assert "OCR" in result["warnings"][0]


def test_text_drawing_and_incomplete_pairs(tmp_path):
    path = tmp_path / "drawing.dxf"
    path.write_text("0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\nLEVEL\n1\nWEST\n0\nENDSEC\n0\nEOF\n")
    result = inspect_file(path)
    assert result["kind"] == "drawing" and "WEST" in " ".join(result["excerpts"])
    assert "LEVEL" in " ".join(result["excerpts"])
    path.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n")
    with pytest.raises(ValueError, match="DXF"):
        inspect_file(path)


def test_ifc_names_and_inventory(tmp_path):
    ifc = pytest.importorskip("ifcopenshell")
    model = ifc.file(schema="IFC4")
    model.createIfcWall(GlobalId=ifc.guid.new(), Name="Example wall")
    path = tmp_path / "site.ifc"
    model.write(str(path))
    result = inspect_file(path)
    assert result["kind"] == "drawing" and "IFC4" in result["summary"]
    assert "Example wall" in " ".join(result["excerpts"])


@pytest.mark.parametrize("reader,package", [(workspace_files._pdf, "pymupdf"),
                                            (workspace_files._ifc, "ifcopenshell")])
def test_missing_optional_library_has_installation_guidance(reader, package, monkeypatch):
    monkeypatch.setitem(sys.modules, package, None)
    with pytest.raises(ValueError, match="Install the project requirements") as failure:
        reader(b"unused")
    assert package in str(failure.value).lower()


def test_private_worker_arguments_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("EXAMPLE_SECRET", "not passed")
    path = tmp_path / "confidential.csv"
    path.write_text(SAMPLE)
    with patch("deploy.workspace_files.subprocess.run", side_effect=subprocess.TimeoutExpired("reader", 20)) as run:
        with pytest.raises(ValueError, match="timed out"):
            inspect_file(path)
    args, options = run.call_args
    assert "-I" in args[0] and path.name not in str(args)
    assert options["stderr"] == subprocess.DEVNULL and options["timeout"] <= 30
    assert "EXAMPLE_SECRET" not in options["env"]
    assert not os.path.exists(options["cwd"])


def test_size_and_format_rejected_before_parser(tmp_path):
    path = tmp_path / "oversize.csv"
    with path.open("wb") as stream:
        stream.truncate(8 * 1024**2 + 1)
    with patch("deploy.workspace_files.subprocess.run") as run:
        for candidate in (path, tmp_path / "file.exe", tmp_path / "unknown.pdf"):
            with pytest.raises(ValueError):
                inspect_file(candidate)
        run.assert_not_called()
