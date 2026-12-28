"""Read bounded uploads in a disposable child process. No evaluation or external lookups."""

from collections import Counter
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
import zipfile


_MIB = 1024 * 1024
_MAX = 8 * _MIB
_FORMATS = {".csv", ".xlsx", ".pdf", ".dxf", ".ifc"}


class _Invalid(ValueError):
    """Only these fixed, user-facing parser errors may leave the process."""


def _result(kind, summary, *, excerpts=None, tables=None, warnings=None):
    return {"kind": kind, "summary": summary, "excerpts": excerpts or [],
            "tables": tables or [], "warnings": warnings or []}


def _count(n, label):
    return f"{n} {label}" + ("" if n == 1 else "s")


def _tables(sheets):
    tables, warnings, total, chars = [], [], 0, 0
    for name, rows in sheets:
        columns, records, blanks = None, [], 0
        for number, row in enumerate(rows, 1):
            if len(row) > 64 or any(len(value) > 512 for value in row):
                raise _Invalid("Use up to 64 columns and 512 characters per cell.")
            chars += sum(map(len, row))
            if chars > 256_000:
                raise _Invalid("Table text exceeds 256,000 characters. Split the file.")
            if not any(value.strip() for value in row):
                raise _Invalid(f"Blank row {number}. Remove blank rows before checking the table.")
            if columns is None:
                columns = [value.strip() for value in row]
                if (not all(columns) or any(len(v) > 100 for v in columns)
                        or len({v.casefold() for v in columns}) != len(columns)):
                    raise _Invalid("Use distinct, nonempty first-row headings up to 100 characters long.")
                continue
            if len(row) != len(columns):
                raise _Invalid(f"Row {number} has a different width from the heading row.")
            total += 1
            if total > 500:
                raise _Invalid("Use at most 500 data rows across all sheets.")
            blanks += sum(not value.strip() for value in row)
            records.append(row)
        if not records:
            raise _Invalid("Each sheet needs a heading row and at least one data row.")
        if blanks:
            warnings.append(f"{name} has {_count(blanks, 'blank cell')}. Check missing values.")
        tables.append({"sheet": name, "columns": columns, "rows": records})
    if not tables:
        raise _Invalid("No readable worksheet was found.")
    return _result("table", f"{_count(len(tables), 'table')} · {_count(total, 'data row')}",
                   tables=tables, warnings=warnings)


def _csv(data):
    try:
        text = data.decode("utf-8-sig")
        if "\x00" in text:
            raise _Invalid("CSV contains binary data. Save a UTF-8 CSV.")
        rows = csv.reader(io.StringIO(text, newline=""), strict=True)
        return _tables([("CSV", rows)])
    except (UnicodeError, csv.Error):
        raise _Invalid("Use a valid UTF-8, comma-separated CSV with consistent quoting.") from None


class _SafeXML(ET.TreeBuilder):
    """Refuse DTDs before expansion, including in non-UTF-8 XML."""

    def __init__(self):
        super().__init__()
        self.depth = self.nodes = 0

    def doctype(self, *args):
        raise _Invalid("Workbook XML must not contain document types or entity declarations.")

    def start(self, tag, attrs):
        self.depth += 1
        self.nodes += 1
        if self.depth > 64 or self.nodes > 150_000:
            raise _Invalid("Workbook XML is too complex. Export a smaller workbook.")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def _xml(book, part):
    return ET.fromstring(book.read(part), parser=ET.XMLParser(target=_SafeXML()))


def _text(node):
    if node is None:
        return ""
    return "".join(v.text or "" for v in node.findall("{*}t") + node.findall("{*}r/{*}t"))


def _cell(cell, strings, warnings):
    kind = cell.get("t", "n")
    raw = cell.findtext("{*}v", "")
    if cell.find("{*}f") is not None:
        if not raw.strip():
            raise _Invalid("Uncached formula. Recalculate and save the workbook before uploading.")
        warnings.add("Saved formula results may be stale. Recalculate the workbook before relying on them.")
    if kind == "s":
        if not re.fullmatch(r"[0-9]{1,8}", raw) or int(raw) >= len(strings):
            raise _Invalid("Invalid shared string reference in the workbook.")
        return strings[int(raw)]
    if kind == "inlineStr":
        return _text(cell.find("{*}is"))
    if kind == "b" and raw in {"0", "1"}:
        return "TRUE" if raw == "1" else "FALSE"
    if kind == "n" and raw:
        if (len(raw) > 512 or not re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", raw)
                or not math.isfinite(float(raw))):
            raise _Invalid("Expected a finite saved number in the workbook.")
    elif kind not in {"n", "str", "d"}:
        raise _Invalid("A cell contains an Excel error or unsupported value. Correct it and resave.")
    return raw


def _rows(sheet, strings, warnings):
    width = 0
    for n, row in enumerate(sheet.findall("{*}sheetData/{*}row"), 1):
        if row.get("r", str(n)) != str(n):
            raise _Invalid(f"Missing, duplicate or out-of-order worksheet row at row {n}.")
        if row.get("hidden") in ("1", "true"):
            warnings.add("Hidden rows are included. Check them before relying on this table.")
        values = []
        for cell in row.findall("{*}c"):
            col = len(values) + 1
            if "r" in cell.attrib:
                match = re.fullmatch(r"([A-Z]{1,3})([1-9][0-9]{0,6})", cell.get("r"))
                if not match or int(match[2]) != n:
                    raise _Invalid("Invalid worksheet cell address.")
                col = 0
                for letter in match[1]:
                    col = col * 26 + ord(letter) - 64
            if not len(values) < col <= 64:
                raise _Invalid("Use ordered, unique cells within 64 worksheet columns.")
            values.extend([""] * (col - len(values) - 1))
            values.append(_cell(cell, strings, warnings))
        if n == 1:
            width = len(values)
        if values:
            values.extend([""] * (width - len(values)))
        yield values


def _xlsx(data):
    warnings = set()
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        seen = set()
        expanded = 0
        for entry in book.infolist():
            name = entry.filename
            expanded += entry.file_size
            if (len(seen) >= 512 or expanded > 24 * _MIB or entry.file_size > _MAX
                    or entry.file_size > max(256 * 1024, 250 * entry.compress_size)):
                raise _Invalid("Workbook exceeds the compressed or expanded size limits.")
            if (name.casefold() in seen or name.startswith("/") or "\\" in name or ":" in name
                    or ".." in name.split("/") or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16)
                    or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise _Invalid("Unsafe, duplicate or unsupported workbook archive entry.")
            seen.add(name.casefold())
        sheets = _xml(book, "xl/workbook.xml").findall("{*}sheets/{*}sheet")
        if not 1 <= len(sheets) <= 8:
            raise _Invalid("Use a workbook with 1 to 8 worksheets.")
        rels = {}
        for rel in _xml(book, "xl/_rels/workbook.xml.rels"):
            if rel.get("Id") in rels:
                raise _Invalid("Ambiguous worksheet relationships.")
            if rel.get("TargetMode") == "External":
                raise _Invalid("External workbook links are unsupported.")
            rels[rel.get("Id")] = rel.get("Target", "")
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = [_text(i) for i in _xml(book, "xl/sharedStrings.xml").findall("{*}si")]
        parts, titles = {}, set()
        for sheet in sheets:
            name = sheet.get("name", "")
            rid, = [v for k, v in sheet.attrib.items() if k.endswith("}id")]
            part = rels[rid]
            part = part[1:] if part.startswith("/") else "xl/" + part
            if (not name.strip() or len(name) > 31 or name.casefold() in titles or part in parts
                    or not re.fullmatch(r"xl/worksheets/[a-zA-Z0-9_.-]+\.xml", part)):
                raise _Invalid("Use distinct named worksheets with local table data.")
            if sheet.get("state", "visible") != "visible":
                warnings.add("Hidden sheets are included. Check the sheet selection.")
            titles.add(name.casefold())
            parts[part] = name
        result = _tables((name, _rows(_xml(book, part), strings, warnings))
                         for part, name in parts.items())
        result["warnings"].extend(sorted(warnings))
        return result


def _pdf(data):
    try:
        import pymupdf
    except (ImportError, OSError):
        raise _Invalid("PDF reading needs PyMuPDF. Install the project requirements in this Python environment.")
    if not data.startswith(b"%PDF-"):
        raise _Invalid("Expected a PDF file.")
    excerpts, warnings = [], []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not doc.page_count:
            raise _Invalid("Use an unlocked PDF with at least one page.")
        count = doc.page_count
        if doc.is_repaired:
            warnings.append("The PDF needed repair. Verify these excerpts against the original.")
        if count > 8:
            warnings.append("Only the first 8 pages were inspected.")
        for number in range(min(count, 8)):
            text = " ".join(doc[number].get_text().split())
            if text:
                excerpts.append(f"Page {number + 1} · {text[:1200]}")
                if len(text) > 1200:
                    warnings.append(f"Page {number + 1} is shortened to 1,200 characters.")
            else:
                warnings.append(f"Page {number + 1} has no selectable text. Scans may need OCR.")
    return _result("document", f"PDF · {_count(count, 'page')}", excerpts=excerpts, warnings=warnings)


def _dxf(data):
    if b"\x00" in data:
        raise _Invalid("Use a text DXF. Binary drawings are unsupported.")
    try:
        lines = iter(io.StringIO(data.decode("utf-8-sig"), newline=None))
    except UnicodeError:
        raise _Invalid("Export a UTF-8 text DXF before uploading.") from None
    section = entity = layer = ""
    layers, kinds = Counter(), Counter()
    excerpts = []
    ended = pending = False
    for line in lines:
        code, value = line.strip(), next(lines, None)
        if value is None or not re.fullmatch(r"[0-9]{1,4}", code) or len(value) > 8192:
            raise _Invalid("Malformed or incomplete text DXF group.")
        value = value.strip()
        if pending:
            if code != "2" or not value:
                raise _Invalid("Missing DXF section name.")
            section, pending = value.upper(), False
        elif code == "0":
            entity, layer = value.upper(), ""
            if entity == "EOF":
                ended = not section and not any(rest.strip() for rest in lines)
                break
            if entity == "SECTION" and not section:
                pending = True
            elif entity == "ENDSEC" and section:
                section = ""
            elif entity in ("SECTION", "ENDSEC") or not section:
                raise _Invalid("Invalid DXF section boundaries.")
            elif section == "ENTITIES":
                kinds[entity] += 1
        elif section == "ENTITIES" and code == "8":
            layer = value
            layers[value] += 1
        elif section == "ENTITIES" and code in ("1", "3") and value and len(excerpts) < 12:
            excerpts.append(f"{layer[:64]} · {entity[:32]} · {value[:480]}")
        if len(layers) + len(kinds) > 4096:
            raise _Invalid("Too many layers or entity types for a DXF preview.")
    if not ended or not kinds:
        raise _Invalid("Expected a complete text DXF with entities and an EOF marker.")
    preview = [f"{kind[:48]} · {n}" for kind, n in kinds.most_common(6)]
    preview.extend(f"Layer {name[:100]} · {_count(n, 'record')}" for name, n in layers.most_common(8))
    total = sum(kinds.values())
    summary = f"DXF · {total} {'entity' if total == 1 else 'entities'} · {_count(len(layers), 'named layer')}"
    return _result("drawing", summary, excerpts=preview + excerpts,
                   warnings=["Preview of layer counts and text only. Geometry was not checked."])


def _ifc(data):
    try:
        import ifcopenshell
    except (ImportError, OSError):
        raise _Invalid("IFC reading needs IfcOpenShell. Install the project requirements in this Python environment.")
    text = data.decode("utf-8-sig").strip()
    if not text.startswith("ISO-10303-21;") or not text.endswith("END-ISO-10303-21;"):
        raise _Invalid("Use a complete IFC STEP file.")
    model = ifcopenshell.file.from_string(text)
    kinds, examples = Counter(), []
    for item in model:
        if item.is_a("IfcProduct"):
            kinds[item.is_a()] += 1
        if len(examples) < 12 and item.is_a("IfcRoot"):
            examples.append(f"{item.is_a()} · {str(item.Name or item.GlobalId or 'Unnamed')[:256]}")
    inventory = [f"{kind} · {count}" for kind, count in kinds.most_common(8)]
    warnings = ["IFC product inventory and sample names only. Geometry was not checked."]
    if ifcopenshell.get_log().strip():
        warnings.append("The IFC reader reported issues. The inventory may be incomplete.")
    return _result("drawing", f"{model.schema} · {_count(sum(kinds.values()), 'product')}",
                   excerpts=inventory + examples, warnings=warnings)


def _worker(suffix):
    # Preserve a dedicated response pipe before importing native document readers.
    output = os.dup(sys.stdout.fileno())
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    if sys.platform.startswith("linux"):
        import resource
        for key, size in ((resource.RLIMIT_AS, 1536 * _MIB), (resource.RLIMIT_CPU, 12),
                          (resource.RLIMIT_CORE, 0)):
            hard = resource.getrlimit(key)[1]
            resource.setrlimit(key, (size if hard == resource.RLIM_INFINITY else min(size, hard), hard))
    try:
        reader = {".csv": _csv, ".xlsx": _xlsx, ".pdf": _pdf, ".ifc": _ifc, ".dxf": _dxf}[suffix]
        result = reader(sys.stdin.buffer.read(_MAX + 1))
        response = {"data": result}
    except _Invalid as error:
        response = {"error": str(error)}
    except Exception:
        response = {"error": f"Cannot read this {suffix[1:].upper()} file. Check its format and contents."}
    with os.fdopen(output, "wb") as channel:
        channel.write(json.dumps(response, allow_nan=False, ensure_ascii=False).encode("utf-8"))


def inspect_file(path: Path) -> dict:
    """Inspect one local, regular file without exposing its path or the parent environment."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in _FORMATS:
        raise ValueError("Choose a CSV, XLSX, PDF, text DXF or IFC file.")
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Select one regular file.")
        with path.open("rb") as source:
            data = source.read(_MAX + 1)
        if not 0 < len(data) <= _MAX:
            raise ValueError("Use a nonempty file of at most 8 MiB.")
        with TemporaryDirectory(prefix="atlas-reader-") as work:
            env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
            env.update(TMP=work, TEMP=work, TMPDIR=work, HOME=work, OPENBLAS_NUM_THREADS="1",
                       MKL_NUM_THREADS="1", OMP_NUM_THREADS="1")
            proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8",
                                   str(Path(__file__).resolve()), suffix], cwd=work, env=env,
                                  input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
        if proc.returncode or len(proc.stdout) > 2 * _MIB:
            raise ValueError("The file reader exceeded its limits. Try a smaller file.")
        payload = json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError("Document inspection timed out. Try a smaller file.") from None
    except (OSError, json.JSONDecodeError, UnicodeError):
        raise ValueError("The local document reader could not finish. Check the file and installation.") from None
    if "error" in payload:
        raise ValueError(payload["error"])
    return payload["data"]


if __name__ == "__main__":
    _worker(sys.argv[1])
