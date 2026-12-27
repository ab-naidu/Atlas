"""Local, read-only inspection of engineering evidence and generated deliverables."""

from __future__ import annotations

import base64
import csv
import json
import math
import re
import shutil
import stat
import tempfile
import zipfile
from collections import Counter
from contextlib import contextmanager
from itertools import islice
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree


def _integer(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} through {high}")
    return value


def _relative(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("An exact relative file path is required")
    name = name.replace("\\", "/")
    if name.startswith("/") or ":" in name or ".." in name.split("/") or PureWindowsPath(name).drive:
        raise ValueError("Path must be inside the selected directory")
    return name


def _path(root, name):
    name = _relative(name)
    current = root
    for part in Path(name).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Symbolic links are unsupported")
    resolved = current.resolve()
    resolved.relative_to(root)
    return resolved


def _files(root):
    if not root.is_dir():
        return []
    return sorted(
        p.relative_to(root).as_posix() for p in root.rglob("*")
        if p.is_file() and not p.is_symlink() and root in p.resolve().parents
    )


def _package(path):
    archive = zipfile.ZipFile(path)
    records = archive.infolist()
    if len(records) > 15000 or sum(r.file_size for r in records) > 384 * 1024**2:
        archive.close()
        raise ValueError("Archive exceeds inspection limit (15000 entries, 384 MiB expanded)")
    return archive


def _members(archive):
    members = {}
    for item in archive.infolist():
        key = _relative(item.filename)
        if key in members:
            raise ValueError(f"Duplicate archive member: {key}")
        if stat.S_ISLNK(item.external_attr >> 16):
            raise ValueError(f"Archive contains a symbolic link: {key}")
        if not item.is_dir():
            members[key] = item
    return members


def _archive_index(path, args):
    with _package(path) as archive:
        members = _members(archive)
        offset = _integer(args.get("offset", 0), "offset", 0, 15_000)
        limit = _integer(args.get("limit", 150), "limit", 1, 500)
        query = str(args.get("query", "")).casefold()
        keys = sorted(key for key in members if query in key.casefold())
        return {"count": len(keys), "members": [{"path": k, "bytes": members[k].file_size}
                for k in keys[offset:offset + limit]],
                "next_offset": offset + limit if len(keys) > offset + limit else None}


@contextmanager
def _open_member(archive, item):
    if item.file_size > 128 * 1024**2:
        raise ValueError("Individual member exceeds 128 MiB inspection limit")
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / ("member" + Path(item.filename).suffix.lower())
        with archive.open(item) as src, target.open("wb") as dest:
            shutil.copyfileobj(src, dest, length=256 * 1024)
        yield target


@contextmanager
def open_project_file(path, member=None):
    if member is None:
        yield path
        return
    with _package(path) as archive:
        with _open_member(archive, _members(archive)[_relative(member)]) as extracted:
            yield extracted


def _xml(archive, part):
    if archive.getinfo(part).file_size > 32 * 1024**2:
        raise ValueError(f"XML part exceeds inspection limit: {part}")
    with archive.open(part) as stream:
        return ElementTree.parse(stream).getroot()


def _local_nodes(element, tag):
    return element.iterfind(".//{*}" + tag)


def _office_lines(path):
    with _package(path) as archive:
        if path.suffix.lower() == ".docx":
            if "word/document.xml" not in archive.namelist():
                raise ValueError("Missing DOCX body")
            parts = ["word/document.xml"]
        else:
            parts = [p for p in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", p)]
            parts.sort(key=lambda p: int(re.search(r"(\d+)\.xml$", p).group(1)))
            if not parts:
                raise ValueError("Missing PPTX slides")
        for part in parts:
            root = _xml(archive, part)
            for i, paragraph in enumerate(_local_nodes(root, "p"), 1):
                value = "".join(t.text or "" for t in _local_nodes(paragraph, "t"))
                if value.strip():
                    yield f"{part}#p{i}", value


def _text_lines(path):
    if path.suffix.lower() in {".docx", ".pptx"}:
        yield from _office_lines(path)
        return
    with path.open("rb") as stream:
        header = stream.read(2048)
    encoding = "utf-16" if header.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    if encoding != "utf-16" and b"\x00" in header:
        raise ValueError("This is a binary file. Select its format-specific inspection tool.")
    with path.open(encoding=encoding, errors="replace") as stream:
        for i, line in enumerate(stream, 1):
            yield f"L{i}", line.rstrip("\r\n")


def _pdf():
    import pymupdf

    return pymupdf


def _text(path, args):
    start = _integer(args.get("start", 1), "start", 1, 10_000_000)
    limit = _integer(args.get("limit", 80), "limit", 1, 200)
    query = str(args.get("query", "")).casefold()
    result = []
    size = 0
    resume = None
    for i, (locator, line) in enumerate(_text_lines(path), 1):
        if i < start or query not in line.casefold():
            continue
        if len(result) == limit or size >= 18_000:
            resume = i
            break
        line = line[:3000]
        result.append({"at": locator, "text": line})
        size += len(line)
    return {"lines": result, "next_start": resume}


def _norm_box(rect, bounds):
    return [round((value - offset) / scale, 5) for value, offset, scale in zip(
        rect, [bounds.x0, bounds.y0] * 2, [bounds.width, bounds.height] * 2
    )]


def _pdf_text(path, args):
    fitz = _pdf()
    with fitz.open(path) as doc:
        page_no = _integer(args.get("page", 1), "page", 1, len(doc))
        page = doc[page_no - 1]
        raw = page.get_text("blocks", sort=True)
        query = str(args.get("query", "")).casefold()
        skip = _integer(args.get("offset", 0), "offset", 0, 1_000_000)
        blocks = []
        more = None
        budget = 0
        for i, block in enumerate(raw):
            if i < skip or block[6] != 0 or query not in block[4].casefold():
                continue
            if len(blocks) >= 100 or budget >= 16_000:
                more = i
                break
            value = block[4][:5000]
            rect = fitz.Rect(block[:4]) * page.rotation_matrix
            blocks.append({"block": i, "box": _norm_box(rect, page.rect), "text": value})
            budget += len(value)
        return {"pages": len(doc), "page": page_no, "size_pt": [page.rect.width, page.rect.height],
                "blocks": blocks, "next_offset": more}


def _pdf_search(path, args):
    fitz = _pdf()
    phrase = args.get("query")
    if not isinstance(phrase, str) or not phrase.strip() or len(phrase) > 256:
        raise ValueError("Specify a short search phrase")
    with fitz.open(path) as doc:
        start = _integer(args.get("page", 1), "page", 1, len(doc))
        count = _integer(args.get("pages", 75), "pages", 1, 150)
        end = min(len(doc), start - 1 + count)
        matches = []
        last = start
        for number in range(start, end + 1):
            last = number
            page = doc[number - 1]
            hits = page.search_for(phrase)
            if hits:
                matches.append({"page": number, "hits": len(hits),
                                "boxes": [_norm_box(r * page.rotation_matrix, page.rect) for r in hits[:10]]})
                if len(matches) == 25:
                    break
        return {"pages": len(doc), "matches": matches, "next_page": last + 1 if last < len(doc) else None}


def _render(path, args, *, raster=False):
    fitz = _pdf()
    box = args.get("box", [0, 0, 1, 1])
    if (not isinstance(box, (list, tuple)) or len(box) != 4
        or not all(type(v) in (int, float) and math.isfinite(v) for v in box)
        or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)):
        raise ValueError("box must be [left,top,right,bottom] fractions of the displayed page")
    pixels = _integer(args.get("pixels", 1400), "pixels", 256, 1800)
    with fitz.open(path) as doc:
        if raster and doc.is_pdf:
            raise ValueError("Use pdf_render for PDF pages")
        if not raster and not doc.is_pdf:
            raise ValueError("Use image_render for raster drawings")
        pn = _integer(args.get("page", 1), "page", 1, len(doc))
        page = doc[pn - 1]
        original = {}
        if raster:
            image_info = page.get_image_info()
            if len(image_info) != 1:
                raise ValueError("Expected one raster image in this frame")
            width, height = image_info[0]["width"], image_info[0]["height"]
            if width * height > 100_000_000:
                raise ValueError("Source image exceeds 100 megapixels; provide a smaller tile")
            original = {"source_pixels": [width, height]}
        rect = page.rect
        clip = fitz.Rect(rect.x0 + rect.width * box[0], rect.y0 + rect.height * box[1],
                         rect.x0 + rect.width * box[2], rect.y0 + rect.height * box[3])
        if clip.is_empty or (not raster and min(clip.width, clip.height) < 0.5):
            raise ValueError("Crop is too small to render")
        # The renderer rounds the two crop edges outwards to whole pixels.
        scale = min(12, (pixels - 1) / max(clip.width, clip.height))
        if raster:
            scale = min(scale, max(width, height) / max(rect.width, rect.height))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
        payload = pix.tobytes("png")
        mime = "image/png"
        if len(payload) > 1_000_000:
            payload, mime = pix.tobytes("jpg", jpg_quality=82), "image/jpeg"
        return {"page": pn, "pages": len(doc), "box": box, **original, "width": pix.width, "height": pix.height,
                "image": {"mime_type": mime, "data": base64.b64encode(payload).decode("ascii")}}


def _render_image(path, args):
    return _render(path, args, raster=True)


def _cell_value(value):
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "text"):  # openpyxl's array formula object
        return str(value.text)[:2048]
    return str(value)[:2048]


def _workbook(path, args):
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries, get_column_letter

    with _package(path):
        pass
    formula_book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        sheets = [{"name": sh.title, "rows": sh.max_row, "cols": sh.max_column}
                  for sh in formula_book.worksheets]
        if "sheet" not in args and "range" not in args:
            return {"sheets": sheets}
        sheet = args.get("sheet", sheets[0]["name"] if sheets else "")
        area = args.get("range", "A1:H15")
        if not isinstance(area, str) or not re.fullmatch(r"[A-Za-z]{1,3}[1-9]\d{0,6}(:[A-Za-z]{1,3}[1-9]\d{0,6})?", area):
            raise ValueError("Specify a bounded A1 range, such as B3:F20")
        c1, r1, c2, r2 = range_boundaries(area.upper())
        if c2 > 16384 or r2 > 1048576 or r2 < r1 or c2 < c1 or (c2 - c1 + 1) * (r2 - r1 + 1) > 400:
            raise ValueError("Select at most 400 cells inside one Excel worksheet")
        values_book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            bounds = dict(min_row=r1, max_row=r2, min_col=c1, max_col=c2)
            rows = formula_book[sheet].iter_rows(**bounds)
            values = values_book[sheet].iter_rows(**bounds, values_only=True)
            cells = []
            for ri, (row, cached) in enumerate(zip(rows, values), r1):
                for ci, (cell, value) in enumerate(zip(row, cached), c1):
                    if cell.value is None:
                        continue
                    entry = {"at": f"{get_column_letter(ci)}{ri}", "value": _cell_value(value)}
                    if cell.number_format and cell.number_format != "General":
                        entry["number_format"] = cell.number_format
                    if cell.data_type == "f":
                        entry["formula"] = _cell_value(cell.value)
                    if cell.data_type == "e":
                        entry["error"] = True
                    cells.append(entry)
            return {"sheet": sheet, "range": area, "cells": cells}
        finally:
            values_book.close()
    finally:
        formula_book.close()


def _verify_workbook(path):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    with _package(path):
        pass
    book = load_workbook(path, read_only=True, keep_links=False)
    cache = None
    try:
        cache = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        if not book.worksheets:
            raise ValueError("Workbook contains no worksheets")
        counts = Counter()
        errors = []
        missing = []
        warnings = []
        worksheet_samples = {}
        for sheet in book.worksheets[:24]:
            bounds = {"max_row": min(sheet.max_row or 120, 120), "max_col": min(sheet.max_column or 40, 40)}
            scanned = f"A1:{get_column_letter(bounds['max_col'])}{bounds['max_row']}"
            populated_rows = 0
            populated_cells = 0
            header_candidate = None
            for row, cached in zip(sheet.iter_rows(**bounds), cache[sheet.title].iter_rows(**bounds)):
                row_cells = []
                for cell, evaluated in zip(row, cached):
                    if cell.value is None or (isinstance(cell.value, str) and not cell.value.strip()):
                        continue
                    row_cells.append(cell)
                    counts["populated_cells"] += 1
                    where = f"'{sheet.title}'!{cell.coordinate}"
                    if cell.data_type == "e" or evaluated.data_type == "e":
                        counts["errors"] += 1
                        if len(errors) < 6:
                            errors.append(where)
                    if cell.data_type == "f":
                        counts["formulas"] += 1
                        if evaluated.value is None:
                            counts["uncached_formulas"] += 1
                            if len(missing) < 6:
                                missing.append(where)
                if row_cells:
                    populated_rows += 1
                    populated_cells += len(row_cells)
                    if populated_rows == 1 and len(row_cells) >= 2 and all(c.data_type == "s" for c in row_cells):
                        header_candidate = row_cells[0].row
            worksheet_samples[sheet.title] = {
                "range": scanned, "populated_rows": populated_rows, "populated_cells": populated_cells,
                "covers_reported_dimensions": sheet.max_row == bounds["max_row"] and sheet.max_column == bounds["max_col"],
            }
            location = f"'{sheet.title}'!{scanned}"
            if not populated_rows:
                warnings.append(f"{location} contains no populated rows in the inspected range.")
            elif populated_rows == 1 and header_candidate is not None:
                warnings.append(f"{location} may contain only a header. Row {header_candidate} contains text labels "
                                "and is the only populated row in the inspected range. Check the required data rows.")
        if errors:
            warnings.append(f"Excel error cells ({counts['errors']} sampled), including {', '.join(errors)}")
        if missing:
            warnings.append(f"Formulas without saved values ({counts['uncached_formulas']} sampled), including {', '.join(missing)}")
        if not counts["populated_cells"]:
            warnings.append("No populated cells in the sampled ranges")
        return {"checks": ["nonempty", "Workbook opens and contains worksheets"],
                "sheets": book.sheetnames, "sample_scope": "A1:AN120 of the first 24 worksheets",
                "worksheet_samples": worksheet_samples, "sample_counts": dict(counts), "warnings": warnings}
    finally:
        if cache is not None:
            cache.close()
        book.close()


def _table_spec(spec):
    columns = spec.get("columns", [])
    if not isinstance(columns, list) or len(columns) > 128 or any(
            not isinstance(c, str) or not c.strip() or len(c) > 256 for c in columns):
        raise ValueError("Expected at most 128 nonempty column names")
    if len(set(columns)) != len(columns):
        raise ValueError("Required column names must be distinct")
    _integer(spec.get("min_data_rows", 1), "min_data_rows", 0, 10000)


def validate_deliverable(spec):
    """Validate the model's contract before replacing any registered checks."""
    if not isinstance(spec, dict) or set(spec) - {"path", "member", "sheets", "columns", "min_data_rows"}:
        raise ValueError("Use path, optional member and tabular requirements")
    path = spec.get("path")
    if not isinstance(path, str) or not path.strip() or len(path) > 1000 or "\x00" in path:
        raise ValueError("Each deliverable needs an exact path")
    target = Path(path)
    if "member" in spec:
        if target.suffix.lower() != ".zip":
            raise ValueError("A member requires a ZIP path")
        target = Path(_relative(spec["member"]))
    if "columns" in spec or "min_data_rows" in spec:
        if target.suffix.lower() != ".csv":
            raise ValueError("For XLSX use columns and min_data_rows inside sheets")
        _table_spec(spec)
    if "sheets" in spec:
        sheets = spec["sheets"]
        if target.suffix.lower() not in {".xlsx", ".xlsm"} or not isinstance(sheets, list) or not 1 <= len(sheets) <= 48:
            raise ValueError("Specify 1 to 48 required workbook sheets")
        for sheet in sheets:
            if not isinstance(sheet, dict) or set(sheet) - {"name", "columns", "min_data_rows"}:
                raise ValueError("Use sheet name, columns and min_data_rows")
            if not isinstance(sheet.get("name"), str) or not sheet["name"].strip():
                raise ValueError("Each required sheet needs a name")
            _table_spec(sheet)


def _check_table(rows, spec, label):
    """Locate a required heading row, then count complete data rows, within fixed limits."""
    columns = spec.get("columns", [])
    minimum = spec.get("min_data_rows", 1)
    rows = islice(rows, 10050)
    positions = []
    if columns:
        for row in islice(rows, 50):
            names = [str(v).strip() for v in row if v is not None]
            if all(c in names for c in columns):
                if any(names.count(c) != 1 for c in columns):
                    raise ValueError(f"{label}: ambiguous duplicate headings")
                positions = [i for i, cell in enumerate(row) if cell is not None and str(cell).strip() in columns]
                break
        else:
            raise ValueError(f"{label}: missing required columns in first 50 rows: {columns}")
    elif "min_data_rows" in spec:
        # An explicit row count describes a table. Without column names assume
        # the first populated row is its header. A title-only sheet omits both.
        for row in rows:
            if any(v is not None and str(v).strip() for v in row):
                break
        else:
            raise ValueError(f"{label}: missing table header")
    count = 0
    for row in rows:
        if count >= minimum:
            break
        if positions:
            complete = all(i < len(row) and row[i] is not None and str(row[i]).strip() for i in positions)
        else:
            complete = any(v is not None and str(v).strip() for v in row)
        if complete:
            count += 1
    if count < minimum:
        raise ValueError(f"{label}: found {count} complete data rows in inspected range, need {minimum}")
    return f"{label}: confirmed at least {minimum} populated rows"


def check_deliverables(path, specs):
    from openpyxl import load_workbook

    checks = []
    for spec in specs:
        label = spec.get("member", spec["path"])
        with open_project_file(path, spec.get("member")) as source:
            if not source.stat().st_size:
                raise ValueError(f"{label}: empty deliverable")
            checks.append(f"{label}: present")
            if "sheets" in spec:
                with _package(source):
                    pass
                book = load_workbook(source, read_only=True, data_only=True, keep_links=False)
                try:
                    for sheet in spec["sheets"]:
                        name = sheet["name"]
                        if name not in book.sheetnames:
                            raise ValueError(f"{label}: missing sheet {name}")
                        rows = ([None if c.data_type == "e" else c.value for c in row]
                                for row in book[name].iter_rows(max_col=128))
                        checks.append(_check_table(rows, sheet, f"{label}/{name}"))
                finally:
                    book.close()
            elif "columns" in spec or "min_data_rows" in spec:
                with source.open(encoding="utf-8-sig", newline="") as stream:
                    checks.append(_check_table(csv.reader(stream), spec, label))
    return checks


def _dxf(path, args):
    """Read the entity inventory of a text DXF, preserving layer labels."""
    types, layers = Counter(), Counter()
    section = entity = None
    end = False
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            if not line.strip().isdecimal():
                raise ValueError("Expected ASCII DXF group codes. Use task tools for binary DXF.")
            code = int(line)
            value = next(stream, None)
            if value is None:
                raise ValueError("Truncated DXF pair")
            value = value.strip()
            if code == 0:
                entity = value.upper()
                if entity == "EOF":
                    end = True
                    break
                if entity in {"SECTION", "ENDSEC"}:
                    section = None
                elif section == "ENTITIES":
                    types[entity] += 1
            elif entity == "SECTION" and code == 2:
                section = value.upper()
            elif section == "ENTITIES" and code == 8:
                layers[value] += 1
            if len(layers) + len(types) > 10000:
                raise ValueError("DXF inventory exceeds 10,000 distinct layers and entity types")
    if not end:
        raise ValueError("Missing DXF EOF marker")
    return {"entity_count": sum(types.values()), "types": dict(types.most_common(100)),
            "layers": dict(layers.most_common(100)), "layer_count": len(layers)}


def _ifc(path, args):
    import ifcopenshell
    from ifcopenshell.util import element, unit

    model = ifcopenshell.open(str(path))
    guid = args.get("guid")
    if guid or "id" in args:
        item = model.by_guid(guid) if guid else model.by_id(_integer(args["id"], "id", 1, 2**31-1))
        details = {"id": item.id(), "type": item.is_a(), "guid": getattr(item, "GlobalId", None),
                   "name": getattr(item, "Name", None), "schema": model.schema}
        if item.is_a("IfcObject"):
            details["properties"] = {}
            sets = element.get_psets(item)
            for key, props in islice(sets.items(), 30):
                details["properties"][key] = {str(k): _cell_value(v) for k, v in islice(props.items(), 50)}
        if args.get("geometry", False):
            import ifcopenshell.geom as geom
            from ifcopenshell.util.shape import get_vertices

            if not item.is_a("IfcProduct") or not item.Representation:
                raise ValueError("This element has no product geometry")
            settings = geom.settings()
            settings.set("use-world-coords", True)

            def bounds(product):
                shape = geom.create_shape(settings, product)
                vertices = get_vertices(shape.geometry)
                if not len(vertices):
                    raise ValueError("No triangulated vertices on this element")
                return [vertices.min(axis=0).tolist(), vertices.max(axis=0).tolist()]

            low, high = details["world_aabb_m"] = bounds(item)
            if args.get("against_guid"):
                other = model.by_guid(args["against_guid"])
                if other.id() == item.id():
                    raise ValueError("Select two distinct elements")
                start, end = bounds(other)
                gaps = [max(a - d, c - b, 0) for a, b, c, d in zip(low, high, start, end)]
                details["screen"] = {"against_guid": args["against_guid"], "distance_lower_bound_m": math.hypot(*gaps),
                                     "candidate_overlap_or_touch": not any(gaps)}
        return details
    type_name = args.get("type", "IfcElement")
    if not isinstance(type_name, str) or not re.fullmatch("Ifc[A-Za-z0-9]+", type_name):
        raise ValueError("type must be an IFC class name")
    items = model.by_type(type_name)
    query = str(args.get("query", "")).casefold()
    matches = [obj for obj in items if query in (getattr(obj, "Name", "") or "").casefold()]
    limit = _integer(args.get("limit", 30), "limit", 1, 100)
    offset = _integer(args.get("offset", 0), "offset", 0, 10_000_000)
    rows = [{"id": obj.id(), "type": obj.is_a(), "guid": getattr(obj, "GlobalId", None),
             "name": getattr(obj, "Name", None)} for obj in matches[offset:offset + limit]]
    return {"schema": model.schema, "length_to_m": unit.calculate_unit_scale(model),
            "count": len(matches), "classes": dict(Counter(obj.is_a() for obj in matches)),
            "items": rows, "next_offset": offset + limit if len(matches) > offset + limit else None}


def _verify_file(path):
    checks = []
    warnings = []
    if not path.stat().st_size:
        raise ValueError("Empty file")
    checks.append("nonempty")
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with _pdf().open(path) as doc:
            if not doc.is_pdf or not len(doc) or doc.needs_pass:
                raise ValueError("PDF has no accessible pages")
            page = doc[0]
            if not page.get_text().strip():
                warnings.append("First page has no extractable text. Inspect visually.")
            checks.append(f"{len(doc)} accessible PDF pages")
    elif suffix in {".xlsx", ".xlsm"}:
        return _verify_workbook(path)
    elif suffix in {".docx", ".pptx"}:
        with _package(path) as archive:
            _xml(archive, "[Content_Types].xml")
            body = "word/document.xml" if suffix == ".docx" else "ppt/presentation.xml"
            _xml(archive, body)
            if suffix == ".pptx" and not any(re.fullmatch(r"ppt/slides/slide\d+\.xml", p) for p in archive.namelist()):
                raise ValueError("Presentation contains no slides")
        if not next(_office_lines(path), None):
            warnings.append("No editable text. Inspect embedded graphics.")
        checks.append("Office document structure opens")
    elif suffix == ".dxf":
        with path.open("rb") as stream:
            binary = stream.read(18).startswith(b"AutoCAD Binary DXF")
        if binary:
            warnings.append("Binary DXF needs task-side inspection")
        else:
            data = _dxf(path, {})
            checks.append(f"ASCII DXF has {data['entity_count']} entities on {data['layer_count']} explicit layers")
            if not data["entity_count"]:
                warnings.append("No entities in DXF ENTITIES section")
    elif suffix == ".ifc":
        data = _ifc(path, {"limit": 1})
        checks.append(f"{data['schema']} parses, {data['count']} IfcElement instances")
        if not data["count"]:
            warnings.append("No physical elements found")
    elif suffix == ".json":
        with path.open(encoding="utf-8-sig") as stream:
            json.load(stream)
        checks.append("JSON parses")
    elif suffix == ".zip":
        with _package(path) as archive:
            members = _members(archive)
            if not members:
                raise ValueError("ZIP contains no files")
            corrupt = archive.testzip()
            if corrupt:
                raise ValueError(f"Unreadable ZIP member: {corrupt}")
            checks.append(f"ZIP integrity verified for {len(members)} files")
            formats = {".pdf", ".xlsx", ".xlsm", ".docx", ".pptx", ".ifc", ".json", ".dxf"}
            candidates = [item for key, item in sorted(members.items()) if Path(key).suffix.lower() in formats]
            inspected = []
            workbook_samples = {}
            for item in candidates[:10]:
                if item.file_size > 128 * 1024**2:
                    warnings.append(f"{item.filename}: too large for nested format inspection")
                    continue
                with _open_member(archive, item) as member:
                    try:
                        detail = _verify_file(member)
                    except Exception as exc:
                        raise ValueError(f"{item.filename}: {exc}") from exc
                inspected.append(item.filename)
                warnings.extend(f"{item.filename}: {w}" for w in detail["warnings"])
                if "worksheet_samples" in detail:
                    workbook_samples[item.filename] = detail["worksheet_samples"]
            if len(candidates) > 10:
                warnings.append(f"Inspected 10 of {len(candidates)} recognized document members")
            return {"checks": checks, "warnings": warnings, "member_count": len(members),
                    "inspected_members": inspected, "workbook_samples": workbook_samples}
    else:
        warnings.append("Only file presence and size checked")
    return {"checks": checks, "warnings": warnings}


class EngineeringTools:
    def __init__(self, inputs, outputs):
        self.roots = {"input": Path(inputs).resolve(), "output": Path(outputs).resolve()}

    @staticmethod
    def catalog():
        return {
            "inventory": "List files in source ('input' by default or 'output'). Optional offset, limit.",
            "archive": "path to ZIP, optional query, limit, offset. List exact member paths. On any file reader use path=ZIP and member=inner path to inspect that member.",
            "read_text": "path, optional start (1-based), limit, query. Plain text, CSV, DOCX, PPTX. Returns line/paragraph locators.",
            "pdf_text": "path, page (1-based), optional query, offset. Blocks with normalized [left,top,right,bottom] boxes on the displayed page.",
            "pdf_search": "path, query (one literal phrase), optional page (1-based start), pages (default 75). Finds page numbers and crop boxes across a drawing/specification.",
            "pdf_render": "path, page (1-based), optional box [left,top,right,bottom] in 0..1 displayed-page coordinates, pixels (256..1800). Returns cropped image.",
            "image_render": "path to raster drawing (PNG, JPEG, BMP, TIFF), optional normalized box [left,top,right,bottom], pixels (256..1800) and page (1-based frame). Returns original pixel size and bounded crop.",
            "workbook": "path for sheets. Add sheet and range, e.g. A4:G18, for values, formulas and cell addresses. Null formula value means no cached result.",
            "dxf": "path to ASCII DXF. Count entities by type and layer, returning up to 100 of each.",
            "ifc": "path, optional type, query, limit, offset. guid or numeric id and geometry=true give world AABB in metres. Optional against_guid screens bounding boxes only. Confirm clashes with exact geometry.",
            "verify": "Reopen generated outputs. Optional required list of exact relative paths. Returns per-file checks, missing paths, warnings.",
        }

    def run(self, action, args=None):
        args = {} if args is None else args
        if not isinstance(args, dict):
            return {"ok": False, "error": "Expected an object of tool arguments"}
        try:
            if action == "verify":
                return self._verify(args)
            source = args.get("source", "input")
            if source not in self.roots:
                raise ValueError("source must be input or output")
            root = self.roots[source]
            if action == "inventory":
                files = _files(root)
                start = _integer(args.get("offset", 0), "offset", 0, 1_000_000)
                limit = _integer(args.get("limit", 150), "limit", 1, 500)
                entries = [{"path": p, "bytes": _path(root, p).stat().st_size} for p in files[start:start + limit]]
                return {"ok": True, "count": len(files), "files": entries,
                        "next_offset": start + limit if len(files) > start + limit else None}
            handlers = {"read_text": _text, "pdf_text": _pdf_text, "pdf_search": _pdf_search,
                        "pdf_render": _render, "image_render": _render_image, "archive": _archive_index,
                        "workbook": _workbook, "ifc": _ifc, "dxf": _dxf}
            if action not in handlers:
                raise ValueError(f"Unknown action: {action}")
            path = _path(root, args.get("path"))
            if not path.is_file():
                raise ValueError("File missing in selected directory")
            locator = {"ok": True, "source": source, "path": path.relative_to(root).as_posix()}
            if args.get("member") is not None:
                locator["member"] = _relative(args["member"])
            with open_project_file(path, locator.get("member")) as selected:
                return {**locator, **handlers[action](selected, args)}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:500]}"}

    def _verify(self, args):
        root = self.roots["output"]
        names = args.get("required")
        if names is None:
            names = _files(root)
        if not isinstance(names, list) or len(names) > 1000:
            raise ValueError("required must be a list of up to 1000 output paths")
        results, missing = [], []
        for name in dict.fromkeys(names):
            path = _path(root, name)
            if not path.is_file():
                missing.append(name)
                continue
            try:
                result = {"ok": True, **_verify_file(path)}
            except Exception as exc:
                result = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:500]}",
                          "checks": [], "warnings": []}
            results.append({"path": name, "bytes": path.stat().st_size, **result})
        return {"ok": bool(results) and not missing and all(r["ok"] for r in results),
                "files": results, "missing": missing}
