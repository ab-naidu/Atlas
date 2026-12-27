import base64
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

from engineering_tools import EngineeringTools, check_deliverables


class EngineeringToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.inputs = Path(self.temp.name) / "input"
        self.outputs = Path(self.temp.name) / "output"
        self.inputs.mkdir()
        self.outputs.mkdir()
        self.tools = EngineeringTools(self.inputs, self.outputs)

    def test_inventory_text_paths_and_pagination(self):
        folder = self.inputs / "schedule"
        folder.mkdir()
        (folder / "notes.txt").write_text("set A\nFLow 8\nflow 9\n", encoding="utf8")
        name = "schedule/notes.txt"
        self.assertEqual(self.tools.run("inventory", {})["files"][0]["path"], name)
        read = self.tools.run("read_text", {"path": name, "query": "flow", "limit": 1})
        self.assertEqual(read["lines"], [{"at": "L2", "text": "FLow 8"}])
        self.assertEqual(read["next_start"], 3)
        for unsafe in ("../input/schedule/notes.txt", "/other", "C:\\notes", "D:notes", "\\\\server\\name"):
            self.assertFalse(self.tools.run("read_text", {"path": unsafe})["ok"])
        self.assertFalse(self.tools.run("read_text", {"path": name, "source": "output"})["ok"])

    def test_verify_checks_requested_files_and_reports_failures(self):
        (self.outputs / "valid.json").write_text('{"result":4}', encoding="utf8")
        (self.outputs / "bad.json").write_text("{", encoding="utf8")
        (self.outputs / "empty.txt").touch()
        report = self.tools.run("verify", {"required": ["valid.json", "missing.pdf", "bad.json", "empty.txt"]})
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], ["missing.pdf"])
        individual = {r["path"]: r["ok"] for r in report["files"]}
        self.assertEqual(individual, {"valid.json": True, "bad.json": False, "empty.txt": False})
        self.assertTrue(self.tools.run("verify", {"required": ["valid.json"]})["ok"])

    def test_dxf_counts_only_entities_and_detects_truncation(self):
        path = self.outputs / "floor.dxf"
        content = "0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nPipe\n0\nENDSEC\n"
        path.write_text(content + "0\nEOF\n", encoding="ascii")
        result = self.tools.run("dxf", {"source": "output", "path": path.name})
        self.assertEqual(result["layers"], {"Pipe": 1})
        self.assertEqual(result["types"], {"LINE": 1})
        path.write_text(content, encoding="ascii")
        self.assertFalse(self.tools.run("verify")["ok"])

    def test_csv_explicit_data_count_excludes_first_populated_row(self):
        path = self.outputs / "loads.csv"
        contract = [{"path": path.name, "min_data_rows": 1}]
        path.write_text("\npeak\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "found 0 complete"):
            check_deliverables(path, contract)
        path.write_text("peak\n0\n", encoding="utf-8")
        self.assertTrue(check_deliverables(path, contract))

    def test_required_table_rejects_error_cells_but_keeps_zero_and_title_sheet(self):
        from openpyxl import Workbook

        path = self.outputs / "loads.xlsx"
        book = Workbook()
        book.active.title = "Cover"
        book.active.append(["Title"])
        table = book.create_sheet("Results")
        table.append(["Load"])
        table.append(["#DIV/0!"])
        contract = [{"path": path.name, "sheets": [{"name": "Cover"},
                    {"name": "Results", "columns": ["Load"], "min_data_rows": 1}]}]
        book.save(path)
        with self.assertRaisesRegex(ValueError, "Results.*found 0 complete"):
            check_deliverables(path, contract)
        table["A2"] = 0
        book.save(path)
        self.assertTrue(check_deliverables(path, contract))

    def test_office_extracts_paragraphs_including_tables(self):
        doc = self.outputs / "memorandum.docx"
        with zipfile.ZipFile(doc, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", '<w:document xmlns:w="urn:doc"><w:p><w:r><w:t>Calculation</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>15 kPa</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:document>')
        values = self.tools.run("read_text", {"source": "output", "path": doc.name})
        self.assertEqual(values["lines"][1], {"at": "word/document.xml#p2", "text": "15 kPa"})
        deck = self.outputs / "slides.pptx"
        with zipfile.ZipFile(deck, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("ppt/presentation.xml", "<presentation/>")
            for number in (12, 2):
                archive.writestr(f"ppt/slides/slide{number}.xml", f"<s><p><t>Sheet {number}</t></p></s>")
        self.assertEqual(self.tools.run("read_text", {"source": "output", "path": deck.name})["lines"][0]["text"], "Sheet 2")
        self.assertTrue(self.tools.run("verify")["ok"])

    def test_zip_members_keep_locators_and_verify_nested_contents(self):
        bundle = self.outputs / "set.zip"
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr("tables/size.json", '{"size":8}')
        args = {"path": bundle.name, "source": "output"}
        self.assertEqual(self.tools.run("archive", args)["members"][0]["path"], "tables/size.json")
        nested = self.tools.run("read_text", {**args, "member": "tables/size.json"})
        self.assertEqual(nested["member"], "tables/size.json")
        self.assertEqual(nested["lines"][0]["text"], '{"size":8}')
        report = self.tools.run("verify")["files"][0]
        self.assertTrue(report["ok"])
        self.assertEqual(report["inspected_members"], ["tables/size.json"])
        with zipfile.ZipFile(bundle, "a") as archive:
            archive.writestr("broken.json", "{")
        self.assertIn("broken.json", self.tools.run("verify")["files"][0]["error"])
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr("../bad.txt", "not allowed")
        self.assertFalse(self.tools.run("archive", args)["ok"])

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"), "requires PyMuPDF")
    def test_rotated_pdf_search_and_crop_use_same_display_coordinates(self):
        import pymupdf

        path = self.inputs / "riser.pdf"
        with pymupdf.open() as doc:
            doc.new_page(width=600, height=400)
            page = doc.new_page(width=600, height=400)
            page.insert_text((30, 58), "RISER C4")
            page.set_rotation(90)
            doc.save(path)
        search = self.tools.run("pdf_search", {"path": path.name, "query": "riser c4"})
        self.assertEqual(search["matches"][0]["page"], 2)
        text = self.tools.run("pdf_text", {"path": path.name, "page": 2})
        box = text["blocks"][0]["box"]
        self.assertGreater(box[0], 0.8)
        result = self.tools.run("pdf_render", {"path": path.name, "page": 2, "box": box})
        self.assertTrue(result["ok"], result)
        data = base64.b64decode(result["image"]["data"])
        pix = pymupdf.Pixmap(data)
        self.assertEqual(result["height"], pix.height)
        self.assertLess(min(pix.samples), 100, "Crop contains the drawing text")
        self.assertFalse(self.tools.run("pdf_render", {"path": path.name, "box": [2, 0, 0, 1]})["ok"])

    @unittest.skipUnless(importlib.util.find_spec("pymupdf"), "requires PyMuPDF")
    def test_raster_crop_uses_normalized_coordinates_and_bounded_resolution(self):
        import pymupdf

        source = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1000, 500), False)
        source.set_rect(source.irect, (255, 10, 10))
        source.set_rect(pymupdf.IRect(500, 0, 1000, 500), (10, 10, 255))
        for ext in ("png", "jpg"):
            name = f"drawing.{ext}"
            (self.inputs / name).write_bytes(source.tobytes(ext))
            result = self.tools.run("image_render", {"path": name, "box": [0.6, 0.1, 0.95, 0.9], "pixels": 256})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["source_pixels"], [1000, 500])
            self.assertLessEqual(max(result["width"], result["height"]), 256)
            pix = pymupdf.Pixmap(base64.b64decode(result["image"]["data"]))
            red, green, blue = pix.pixel(pix.width // 2, pix.height // 2)
            self.assertGreater(blue, max(red, green) + 200)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "requires openpyxl")
    def test_preflight_locates_empty_and_possible_header_only_sheets_inside_delivery(self):
        import openpyxl

        path = self.outputs / "tables.xlsx"
        book = openpyxl.Workbook()
        book.active.title = "Overview"
        book.active["A1"] = "Project quantities"
        book.create_sheet("Materials").append(["Material", "Weight"])
        book.create_sheet("Blank")["B3"] = " "
        readings = book.create_sheet("Readings")
        readings.append(["Line", "Reading"])
        readings.append([1, 0])
        readings.append([2, "=B2+1"])
        book.create_sheet("Outside sample")["A125"] = 17
        book.save(path)
        package = self.outputs / "delivery.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.write(path, "calculations/tables.xlsx")

        results = self.tools.run("verify", {"required": [path.name, package.name]})
        self.assertTrue(results["ok"], results)
        single, packed = results["files"]
        samples = single["worksheet_samples"]
        self.assertEqual(packed["workbook_samples"]["calculations/tables.xlsx"], samples)
        self.assertEqual((samples["Readings"]["populated_rows"], samples["Readings"]["populated_cells"]), (3, 6))
        self.assertEqual(samples["Materials"]["populated_rows"], 1)
        self.assertTrue(samples["Materials"]["covers_reported_dimensions"])
        self.assertEqual(samples["Blank"]["populated_rows"], 0)
        self.assertEqual(samples["Outside sample"]["range"], "A1:A120")
        self.assertFalse(samples["Outside sample"]["covers_reported_dimensions"])
        warnings = "\n".join(packed["warnings"])
        self.assertIn("calculations/tables.xlsx: 'Materials'!A1:B1 may contain only a header", warnings)
        self.assertIn("'Blank'!A1:B3 contains no populated rows in the inspected range", warnings)
        self.assertIn("'Outside sample'!A1:A120", warnings)
        self.assertNotIn("Overview", warnings)

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "requires openpyxl")
    def test_workbook_preserves_formulas_and_warns_about_missing_caches(self):
        import openpyxl

        path = self.outputs / "estimate.xlsx"
        book = openpyxl.Workbook()
        sheet = book.active
        sheet.title = "Costs"
        sheet["B3"], sheet["C3"], sheet["D3"] = 12, "=2*B3", "#REF!"
        sheet["E3"] = 0.05
        sheet["E3"].number_format = "0.0%"
        book.save(path)
        args = {"path": path.name, "source": "output"}
        self.assertEqual(self.tools.run("workbook", args)["sheets"][0]["name"], "Costs")
        cells = self.tools.run("workbook", {**args, "sheet": "Costs", "range": "B3:E3"})["cells"]
        self.assertEqual(cells[0]["value"], 12)
        self.assertEqual(cells[1], {"at": "C3", "formula": "=2*B3", "value": None})
        self.assertTrue(cells[2]["error"])
        self.assertEqual(cells[3], {"at": "E3", "value": 0.05, "number_format": "0.0%"})
        report = self.tools.run("verify")["files"][0]
        self.assertEqual(report["sample_counts"]["uncached_formulas"], 1)
        self.assertTrue(any("D3" in warning for warning in report["warnings"]))
        self.assertFalse(self.tools.run("workbook", {**args, "range": "A1:Z99"})["ok"])

    @unittest.skipUnless(importlib.util.find_spec("ifcopenshell"), "requires IFCOpenShell")
    def test_ifc_geometry_uses_world_coordinates_in_metres_for_mm_project(self):
        import ifcopenshell as ifc
        import ifcopenshell.guid

        model = ifc.file(schema="IFC4")
        def position(x, y, z):
            return model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((x, y, z)))
        origin = position(0., 0., 0.)
        context = model.createIfcGeometricRepresentationContext(None, "Model", 3, 0.00001, origin)
        unit = model.createIfcSIUnit(UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
        model.createIfcProject(GlobalId=ifcopenshell.guid.new(), RepresentationContexts=[context],
                               UnitsInContext=model.createIfcUnitAssignment([unit]))
        profile = model.createIfcRectangleProfileDef(ProfileType="AREA", XDim=1000., YDim=200.)
        solid = model.createIfcExtrudedAreaSolid(profile, origin, model.createIfcDirection((0., 0., 1.)), 3000.)
        rep = model.createIfcShapeRepresentation(context, "Body", "SweptSolid", [solid])
        product = model.createIfcProductDefinitionShape(Representations=[rep])
        guid = ifcopenshell.guid.new()
        model.createIfcWall(GlobalId=guid, Name="West wall",
                            ObjectPlacement=model.createIfcLocalPlacement(None, position(12000., 0., 0.)),
                            Representation=product)
        neighbour = ifcopenshell.guid.new()
        model.createIfcWall(GlobalId=neighbour, Name="East wall",
                            ObjectPlacement=model.createIfcLocalPlacement(None, position(14000., 0., 0.)),
                            Representation=product)
        name = "wall.ifc"
        model.write(str(self.inputs / name))
        index = self.tools.run("ifc", {"path": name, "type": "IfcWall"})
        self.assertEqual(index["items"][0]["guid"], guid)
        self.assertEqual(index["length_to_m"], 0.001)
        detail = self.tools.run("ifc", {"path": name, "guid": guid, "geometry": True,
                                        "against_guid": neighbour})
        self.assertTrue(detail["ok"], detail)
        self.assertAlmostEqual(detail["screen"]["distance_lower_bound_m"], 1.0)
        self.assertFalse(detail["screen"]["candidate_overlap_or_touch"])
        low, high = detail["world_aabb_m"]
        for actual, expected in zip(low + high, [11.5, -0.1, 0, 12.5, 0.1, 3.0]):
            self.assertAlmostEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
