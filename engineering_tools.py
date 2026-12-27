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
from contextlib import closing, contextmanager
from decimal import Decimal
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


def _workbook_budget(path):
    """Limit inflated data before openpyxl eagerly loads strings, styles and workbook metadata.

    Worksheet rows stream, but inspection and reconciliation can hold both the
    formula and cached-value readers at once. This also applies to nested books.
    """
    with _package(path) as archive:
        files = _members(archive)
        if sum(item.file_size for item in files.values()) > 48 * 1024**2:
            raise ValueError("Expanded workbook exceeds 48 MiB inspection limit")
        metadata = 0
        for name, item in files.items():
            name = name.casefold()
            if name == "xl/styles.xml" and item.file_size > 2 * 1024**2:
                raise ValueError("Workbook styles exceed 2 MiB inspection limit")
            if name.endswith((".xml", ".rels")) and not re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", name):
                metadata += item.file_size
        if metadata > 8 * 1024**2:
            raise ValueError("Workbook metadata and shared strings exceed 8 MiB inspection limit")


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

    _workbook_budget(path)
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

    _workbook_budget(path)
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
                "possible_header_only": populated_rows == 1 and header_candidate is not None,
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


def check_sheet_samples(record, contracts):
    """Hold fully observed blank and label-only sheets unless their role is documented."""
    samples = dict(record.get("workbook_samples", {}))
    if "worksheet_samples" in record:
        samples[None] = record["worksheet_samples"]
    for member, sheets in samples.items():
        for name, sample in sheets.items():
            if not sample["covers_reported_dimensions"]:
                continue
            label = f"{member or record['path']}/{name}"
            if not sample["populated_rows"]:
                raise ValueError(f"{label}: blank sheet. Populate or remove the unused sheet.")
            if not sample["possible_header_only"]:
                continue
            declarations = [sheet for spec in contracts if spec.get("member") == member
                            for sheet in spec.get("sheets", []) if sheet["name"] == name]
            if any(set(sheet) == {"name"} or "required_keys" in sheet for sheet in declarations):
                # Other declared contracts are always checked independently.
                continue
            raise ValueError(f"{label}: possible header-only sheet. Add complete data rows or "
                             "declare a genuine title sheet by name alone.")


def _table_spec(spec):
    columns = spec.get("columns", [])
    if not isinstance(columns, list) or len(columns) > 128 or any(
            not isinstance(c, str) or not c.strip() or len(c) > 256 for c in columns):
        raise ValueError("Expected at most 128 nonempty column names")
    if len(set(columns)) != len(columns):
        raise ValueError("Required column names must be distinct")
    numeric = spec.get("numeric_columns", [])
    if (not isinstance(numeric, list) or len(numeric) > len(columns)
            or any(not isinstance(c, str) or c not in columns for c in numeric)
            or len(set(numeric)) != len(numeric)):
        raise ValueError("numeric_columns must be a unique subset of columns")
    _integer(spec.get("min_data_rows", 1), "min_data_rows", 0, 10000)
    if type(spec.get("all_data_rows", False)) is not bool or (spec.get("all_data_rows") and not columns):
        raise ValueError("all_data_rows must be a Boolean and requires named columns when enabled")


def _key_spec(sheet):
    keys = sheet["required_keys"]
    if set(sheet) - {"name", "required_keys", "numeric_keys", "token_choices"}:
        raise ValueError("Do not mix required_keys with table columns or row requirements")
    if (not isinstance(keys, list) or not 1 <= len(keys) <= 128
            or any(not isinstance(k, str) or not k.strip() or k.strip() != k or len(k) > 256 for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("Specify 1 to 128 distinct, nonempty required_keys")
    numeric = sheet.get("numeric_keys", [])
    if (not isinstance(numeric, list) or len(numeric) > len(keys)
            or any(k not in keys for k in numeric) or len(set(numeric)) != len(numeric)):
        raise ValueError("numeric_keys must be a unique subset of required_keys")
    choices = sheet.get("token_choices", {})
    if not isinstance(choices, dict) or not set(choices).issubset(set(keys) - set(numeric)):
        raise ValueError("token_choices must reference required_keys outside numeric_keys")
    for options in choices.values():
        if (not isinstance(options, list) or not 1 <= len(options) <= 128
                or any(not isinstance(v, str) or not v.strip() or len(v) > 256 for v in options)
                or len(set(options)) != len(options)):
            raise ValueError("Each token_choices list requires distinct, nonempty strings")


def validate_deliverable(spec):
    """Validate the model's contract before replacing any registered checks."""
    table_keys = {"columns", "numeric_columns", "min_data_rows"}
    if not isinstance(spec, dict) or set(spec) - {"path", "member", "sheets"} - table_keys:
        raise ValueError("Use path, optional member and tabular requirements")
    path = spec.get("path")
    if not isinstance(path, str) or not path.strip() or len(path) > 1000 or "\x00" in path:
        raise ValueError("Each deliverable needs an exact path")
    target = Path(path)
    if "member" in spec:
        if target.suffix.lower() != ".zip":
            raise ValueError("A member requires a ZIP path")
        target = Path(_relative(spec["member"]))
    if table_keys.intersection(spec):
        if target.suffix.lower() != ".csv":
            raise ValueError("For XLSX use columns, numeric_columns and min_data_rows inside sheets")
        _table_spec(spec)
    if "sheets" in spec:
        sheets = spec["sheets"]
        if target.suffix.lower() not in {".xlsx", ".xlsm"} or not isinstance(sheets, list) or not 1 <= len(sheets) <= 48:
            raise ValueError("Specify 1 to 48 required workbook sheets")
        roles = {}
        for sheet in sheets:
            if not isinstance(sheet, dict):
                raise ValueError("Specify a sheet name and either required_keys or table requirements")
            if not isinstance(sheet.get("name"), str) or not sheet["name"].strip():
                raise ValueError("Each required sheet needs a name")
            keyed = "required_keys" in sheet
            if len(sheet) > 1 and roles.setdefault(sheet["name"], keyed) != keyed:
                raise ValueError("Do not mix required_keys and table requirements on one sheet")
            if keyed:
                _key_spec(sheet)
            else:
                if set(sheet) - {"name", "all_data_rows"} - table_keys:
                    raise ValueError("Use table requirements or declare required_keys for keyed values")
                _table_spec(sheet)


def _finite_cell(value, numeric_text):
    if numeric_text and isinstance(value, str):
        token = value.strip()
        if len(token) > 128 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", token):
            return False
        value = float(token)
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _check_table(rows, spec, label, *, numeric_text=True):
    """Locate a required heading row, then count complete data rows, within fixed limits."""
    _table_spec(spec)
    columns = spec.get("columns", [])
    minimum = spec.get("min_data_rows", 1)
    strict = spec.get("all_data_rows", False)
    rows = islice(rows, 10051 if strict else 10050)
    positions = []
    numeric = []
    header_row = 0
    if columns:
        for header_row, row in enumerate(islice(rows, 50), 1):
            names = [str(v).strip() for v in row if v is not None]
            if all(c in names for c in columns):
                if any(names.count(c) != 1 for c in columns):
                    raise ValueError(f"{label}: ambiguous duplicate headings")
                positions = [i for i, cell in enumerate(row) if cell is not None and str(cell).strip() in columns]
                numeric = [i for i in positions if str(row[i]).strip() in spec.get("numeric_columns", [])]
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
    for n, row in enumerate(rows, header_row + 1):
        if not strict and count >= minimum:
            break
        if strict:
            if n > 10050 or len(row) > 128:
                raise ValueError(f"{label}: exceeds 10,050 worksheet rows or 128 columns")
            if not any(v is not None and str(v).strip() for v in row):
                continue
        if positions:
            complete = all(i < len(row) and row[i] is not None and str(row[i]).strip() for i in positions)
            complete = complete and all(_finite_cell(row[i], numeric_text) for i in numeric)
        else:
            complete = any(v is not None and str(v).strip() for v in row)
        if complete:
            count += 1
        elif strict:
            raise ValueError(f"{label}: incomplete or nonnumeric required data at row {n}")
    if count < minimum:
        raise ValueError(f"{label}: found {count} complete data rows in inspected range, need {minimum}")
    if strict:
        return f"{label}: confirmed all {count} populated data rows"
    return f"{label}: confirmed at least {minimum} populated rows"


def _check_keys(sheet, spec, label):
    """Inspect stored A/B pairs. Formula caches may be stale, so reconcile critical values separately."""
    required = spec["required_keys"]
    numeric, choices = set(spec.get("numeric_keys", [])), spec.get("token_choices", {})
    keys, seen = set(required), set()
    sheet.reset_dimensions()
    for n, (key_cell, value_cell) in enumerate(sheet.iter_rows(max_col=2), 1):
        if n > 10050:
            raise ValueError(f"{label}: exceeds 10,050 worksheet rows")
        if key_cell.data_type != "s" or not isinstance(key_cell.value, str):
            continue
        key = key_cell.value.strip()
        if key not in keys:
            continue
        if key in seen:
            raise ValueError(f"{label}!A{n}: duplicate required key {key}")
        seen.add(key)
        value = value_cell.value
        token = (value_cell.data_type == "s" and isinstance(value, str) and value.strip()
                 and not re.fullmatch(r"[+-]?(?:nan|inf(?:inity)?)", value.strip(), re.I))
        number = value_cell.data_type == "n" and _finite_cell(value, False)
        if key in numeric and not number:
            raise ValueError(f"{label}!B{n}: {key} needs a saved finite number")
        if key in choices and (not token or value not in choices[key]):
            raise ValueError(f"{label}!B{n}: {key} requires one of the exact text tokens {choices[key][:5]}")
        if not token and not number:
            raise ValueError(f"{label}!B{n}: {key} needs a saved finite number or nonempty text token")
    missing = [k for k in required if k not in seen]
    if missing:
        raise ValueError(f"{label}: missing required keys {missing[:5]}")
    return f"{label}: confirmed {len(seen)} required key/value pairs"


def _strict_rows(path, sheet, label):
    """A row of uncached formulas or Excel errors must never be mistaken for an empty gap."""
    from openpyxl import load_workbook

    with path.open("rb") as stream, closing(load_workbook(
            stream, read_only=True, data_only=False, keep_links=False)) as book:
        raw = book[sheet.title]
        raw.reset_dimensions()
        sheet.reset_dimensions()
        for n, (original, saved) in enumerate(zip(raw.iter_rows(), sheet.iter_rows(), strict=True), 1):
            if n > 10050 or len(original) > 128:
                raise ValueError(f"{label}: exceeds 10,050 worksheet rows or 128 columns")
            values = [None if c.data_type == "e" else c.value for c in saved]
            if (any(c.value is not None and str(c.value).strip() for c in original)
                    and not any(v is not None and str(v).strip() for v in values)):
                raise ValueError(f"{label}: row {n} contains no usable saved values")
            yield values


def check_deliverables(path, specs):
    from openpyxl import load_workbook

    checks = []
    for spec in specs:
        validate_deliverable(spec)
        label = spec.get("member", spec["path"])
        with open_project_file(path, spec.get("member")) as source:
            if not source.stat().st_size:
                raise ValueError(f"{label}: empty deliverable")
            checks.append(f"{label}: present")
            if "sheets" in spec:
                _workbook_budget(source)
                with source.open("rb") as stream, closing(
                        load_workbook(stream, read_only=True, data_only=True, keep_links=False)) as book:
                    for sheet in spec["sheets"]:
                        name = sheet["name"]
                        if name not in book.sheetnames:
                            raise ValueError(f"{label}: missing sheet {name}")
                        if "required_keys" in sheet:
                            checks.append(_check_keys(book[name], sheet, f"{label}/{name}"))
                            continue
                        if sheet.get("all_data_rows"):
                            with closing(_strict_rows(source, book[name], f"{label}/{name}")) as rows:
                                checks.append(_check_table(rows, sheet, f"{label}/{name}", numeric_text=False))
                            continue
                        rows = ([None if c.data_type == "e" else c.value for c in row]
                                for row in book[name].iter_rows(max_col=128))
                        checks.append(_check_table(rows, sheet, f"{label}/{name}", numeric_text=False))
            elif "columns" in spec or "numeric_columns" in spec or "min_data_rows" in spec:
                with source.open(encoding="utf-8-sig", newline="") as stream:
                    checks.append(_check_table(csv.reader(stream), spec, label))
    return checks


_CURRENT = {"mA": Decimal("0.001"), "A": 1, "kA": 1000}
_POWER = {"W": 1, "kW": 1000, "MW": 1000000, "VA": 1, "kVA": 1000, "MVA": 1000000}
_FEEDER_FIELDS = {"panel", "feeder", "current", "ampacity", "drop", "load", "panel_total"}


class _TableMismatch(ValueError):
    """An observed table contradicts an explicit project requirement."""


def validate_discipline(spec):
    """Validate only documented, source-specific checks. No built-in electrical code limits."""
    base = {"path", "member", "id", "tool", "source", "kind", "header_row", "columns", "units"}
    if not isinstance(spec, dict) or spec.get("kind") not in ("feeder_schedule", "load_table"):
        raise ValueError("Expected feeder_schedule or load_table")
    validate_deliverable({k: spec[k] for k in ("path", "member") if k in spec})
    ext = Path(spec.get("member", spec["path"])).suffix.lower()
    if ext in {".xlsx", ".xlsm"}:
        base.add("sheet")
        if not isinstance(spec.get("sheet"), str) or not spec["sheet"].strip():
            raise ValueError("Specify the exact schedule sheet")
    elif ext == ".pdf":
        base.update({"page", "table"})
        _integer(spec.get("page"), "page", 1, 100000)
        _integer(spec.get("table"), "table", 1, 100)
    elif ext != ".csv":
        raise ValueError("Use CSV, XLSX, XLSM or a PDF with a text table")
    _integer(spec.get("header_row", 1), "header_row", 1, 50)
    cols, units = spec.get("columns"), spec.get("units")
    if not isinstance(units, dict) or not units or len(units) > 128 or any(
            not isinstance(u, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_ /*^.-]{0,47}", u)
            for u in units.values()):
        raise ValueError("Specify a short unit name for each measured quantity")
    if spec["kind"] == "feeder_schedule":
        base.update({"max_drop_pct", "balance_atol"})
        if not isinstance(cols, dict) or set(cols) != _FEEDER_FIELDS:
            raise ValueError("Map panel, feeder, current, ampacity, drop, load and panel_total to named columns")
        _table_spec({"columns": list(cols.values())})
        if (set(units) != _FEEDER_FIELDS - {"panel", "feeder"} or units["drop"] not in ("percent", "fraction")
                or any(units[k] not in _CURRENT for k in ("current", "ampacity"))
                or any(units[k] not in _POWER for k in ("load", "panel_total"))
                or units["load"].endswith("W") != units["panel_total"].endswith("W")):
            raise ValueError("Use mA/A/kA, percent/fraction, and matching W or VA families for additive loads")
        for field in ("max_drop_pct", "balance_atol"):
            v = spec.get(field)
            if type(v) not in (float, int) or not math.isfinite(v) or v < 0:
                raise ValueError(f"Supply an explicit nonnegative {field}")
        if spec["max_drop_pct"] > 100:
            raise ValueError("max_drop_pct must be at most 100")
    else:
        from reconciliation import units as unit_registry

        base.add("rows")
        _integer(spec.get("rows"), "rows", 1, 10000)
        _table_spec({"columns": cols})
        if not set(units).issubset(cols):
            raise ValueError("Each load unit must identify a named column")
        registry = unit_registry()
        dims = [registry.Unit(u).dimensionality for u in ("N", "N/m", "Pa", "N*m")]
        for name, unit in units.items():
            try:
                parsed = registry.Unit(unit)
                suffix = re.search(r"\[([^\[\]]{1,48})\]$", name)
                if parsed.dimensionality not in dims or (suffix and registry.Unit(suffix[1]) != parsed):
                    raise ValueError
            except Exception as exc:
                raise ValueError("Use matching force, line load, pressure or moment units") from exc
    if set(spec) - base:
        raise ValueError("Unknown schedule fields or incompatible table locator")


@contextmanager
def _schedule_rows(path, spec):
    """Stream the selected table. Never infer a passing result from a truncated prefix."""
    ext = path.suffix.lower()
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("Schedule exceeds 16 MiB inspection limit")
    if ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield csv.reader(stream, strict=True)
    elif ext == ".pdf":
        with _pdf().open(path) as doc:
            page = doc[spec["page"] - 1]
            tables = page.find_tables().tables
            if spec["table"] > len(tables):
                raise ValueError("Requested PDF table was not detected. Review the page or crop.")
            table = tables[spec["table"] - 1]
            if (table.row_count > 10050 or table.col_count > 128 or
                    table.row_count * table.col_count > 20000):
                raise ValueError("PDF table exceeds schedule limits (20,000 cells maximum)")
            yield iter(table.extract())
    elif ext in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        _workbook_budget(path)
        # Explicitly own the stream. Early mismatches can leave an openpyxl
        # row generator alive until after the extracted file must be removed.
        with path.open("rb") as stream:
            book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
            try:
                sheet = book[spec["sheet"]]
                sheet.reset_dimensions()
                yield ([c.value if c.data_type != "e" else None for c in row] for row in sheet.iter_rows())
            finally:
                book.close()
    else:
        raise ValueError("Unsupported schedule file")


def _schedule_number(value, row, field):
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?(?:\d{1,16}(?:\.\d{0,12})?|\.\d{1,12})(?:[eE][+-]?\d{1,2})?", text):
        raise ValueError(f"Row {row}, {field}: missing or ambiguous numeric value. Check formula caches and units.")
    return Decimal(text)


def _verify_schedule(rows, spec):
    start = spec.get("header_row", 1)
    headings = next(islice(rows, start - 1, start), ())
    header = [str(v).strip() if v is not None else "" for v in headings]
    cols, units = spec["columns"], spec["units"]
    loads = spec["kind"] == "load_table"
    if (not header or len(header) > 128 or (loads and header != cols) or
            (not loads and any(header.count(h) != 1 for h in cols.values()))):
        raise _TableMismatch("Missing, ambiguous or incorrect schedule headings")
    offsets = {h: header.index(h) for h in header}
    totals, sums, seen = {}, Counter(), set()
    count = 0
    max_drop, min_margin = Decimal(0), None
    for n, row in enumerate(rows, start + 1):
        if n > start + 10000 or len(row) > 128:
            raise ValueError("Schedule exceeds 10,000 rows or 128 columns")
        if not any(v is not None and str(v).strip() for v in row):
            continue
        count += 1
        if len(row) != len(header):
            raise _TableMismatch(f"Row {n}: expected {len(header)} columns, observed {len(row)}")
        if loads:
            if any(v is None or not str(v).strip() for v in row):
                raise _TableMismatch(f"Row {n}: incomplete load table")
            for name in units:
                _schedule_number(row[offsets[name]], n, name)
            continue
        data = {k: row[offsets[name]] for k, name in cols.items()}
        panel, feeder = (str(data[k]).strip() if data[k] is not None else "" for k in ("panel", "feeder"))
        if not panel or not feeder or max(len(panel), len(feeder)) > 128 or (panel, feeder) in seen:
            raise _TableMismatch(f"Row {n}: duplicate or invalid panel/feeder identifier")
        seen.add((panel, feeder))
        values = {k: _schedule_number(data[k], n, k) for k in units}
        if min(values.values()) < 0 or values["ampacity"] == 0:
            raise _TableMismatch(f"Row {n}: require positive ampacity and nonnegative magnitudes")
        margin = values["ampacity"] * _CURRENT[units["ampacity"]] - values["current"] * _CURRENT[units["current"]]
        drop = values["drop"] * (100 if units["drop"] == "fraction" else 1)
        if margin < 0:
            raise _TableMismatch(f"Row {n}: current exceeds declared ampacity by {-margin} A")
        if drop > Decimal(str(spec["max_drop_pct"])):
            raise _TableMismatch(f"Row {n}: voltage drop {drop}% exceeds {spec['max_drop_pct']}%")
        min_margin = margin if min_margin is None else min(margin, min_margin)
        max_drop = max(drop, max_drop)
        if totals.setdefault(panel, values["panel_total"]) != values["panel_total"]:
            raise _TableMismatch(f"Row {n}: inconsistent panel_total")
        sums[panel] += values["load"] * _POWER[units["load"]] / _POWER[units["panel_total"]]
    if not count:
        raise _TableMismatch("No schedule data rows")
    if loads:
        if count != spec["rows"]:
            raise _TableMismatch(f"Expected {spec['rows']} load rows, observed {count}")
        return {"rows": count, "columns": len(header), "numeric_columns": len(units)}
    for panel, total in totals.items():
        if abs(total - sums[panel]) > Decimal(str(spec["balance_atol"])):
            raise _TableMismatch(f"Panel {panel}: load sum {sums[panel]} differs from {total} {units['panel_total']}")
    return {"rows": count, "panels": len(totals), "min_margin_A": float(min_margin), "max_drop_pct": float(max_drop)}


def check_discipline(path, spec):
    """Check declared project constraints on a saved schedule. This cannot certify code compliance."""
    try:
        validate_discipline(spec)
        with open_project_file(Path(path), spec.get("member")) as selected, _schedule_rows(selected, spec) as rows:
            return {"status": "pass", **_verify_schedule(rows, spec)}
    except _TableMismatch as exc:
        return {"status": "mismatch", "reason": str(exc)[:400]}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}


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
