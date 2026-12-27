"""Compare one issued DXF schedule quantity with its workbook and optional equipment sum.

This check accepts one TAG KEY VALUE per plain TEXT or MTEXT entity in model
space. All compared quantities must already be in the same project unit.
"""

from contextlib import closing
from decimal import Decimal
import math
from pathlib import Path
import re

from engineering_tools import _members, _open_member, _package, _relative, _workbook_budget
from geometry_checks import _dxf_records, _single


class _Mismatch(ValueError):
    """The saved schedule or workbook contradicts its declared contract."""


def _name(value, label, *, token=False):
    if (not isinstance(value, str) or not value.strip() or value != value.strip()
            or len(value) > 1000 or "\0" in value or (token and len(value.split()) != 1)):
        raise ValueError(f"Invalid {label}")
    return value.casefold()


def validate_link(spec):
    """Require explicit paths, a schedule locator, and one unambiguous workbook locator."""
    allowed = {"kind", "path", "tool", "id", "source", "drawing", "workbook", "layer",
               "total_tag", "total_key", "sheet", "workbook_key", "cell", "equipment_tags",
               "equipment_key", "count_key", "required_keys", "atol", "rtol"}
    if not isinstance(spec, dict) or spec.get("kind") != "schedule_link" or set(spec) - allowed:
        raise ValueError("Unknown schedule_link criterion")
    for field, ext in (("path", ".zip"), ("drawing", ".dxf"), ("workbook", ".xlsx")):
        _name(spec.get(field), field)
        path = spec[field] if field == "path" else _relative(spec[field])
        if Path(path).suffix.lower() != ext:
            raise ValueError(f"{field} must name a {ext} file")
    for key in ("layer", "sheet", "total_tag", "total_key"):
        _name(spec.get(key), key, token=key.startswith("total_"))
    if ("cell" in spec) == ("workbook_key" in spec):
        raise ValueError("Choose either workbook_key (column A) or cell (A1 address)")
    if "cell" in spec:
        from reconciliation import _address
        _name(spec["cell"], "cell")
        _address(spec["cell"])
    else:
        _name(spec["workbook_key"], "workbook_key")
    if "equipment_tags" in spec:
        _name(spec.get("equipment_key"), "equipment_key", token=True)
        for key, limit in (("equipment_tags", 512), ("required_keys", 64)):
            if key not in spec:
                continue
            items = spec[key]
            if not isinstance(items, list) or not 1 <= len(items) <= limit:
                raise ValueError(f"Supply 1 to {limit} {key}")
            names = {_name(v, key, token=True) for v in items}
            if len(names) != len(items) or (key == "equipment_tags" and spec["total_tag"].casefold() in names):
                raise ValueError(f"Use distinct {key} and a separate total tag")
        if "count_key" in spec:
            if _name(spec["count_key"], "count_key", token=True) == spec["total_key"].casefold():
                raise ValueError("Choose different count and total fields")
    elif {"equipment_key", "required_keys", "count_key"} & set(spec):
        raise ValueError("Specify equipment_tags for an equipment comparison")
    for key in ("atol", "rtol"):
        v = spec.get(key, 0)
        if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or (key == "rtol" and v >= 1):
            raise ValueError("Use nonnegative finite tolerances and rtol below one")


def _records(path, layer):
    section = None
    seen_entities = False
    records = {}
    for entity, pairs in _dxf_records(path):
        if entity == "SECTION":
            if section is not None or not pairs or pairs[0][0] != 2:
                raise ValueError("Malformed DXF section")
            section = pairs[0][1].upper()
            if section == "ENTITIES":
                if seen_entities:
                    raise ValueError("Duplicate DXF ENTITIES section")
                seen_entities = True
        elif entity == "ENDSEC":
            if not section:
                raise ValueError("Unexpected section terminator")
            section = None
        elif section == "ENTITIES":
            if entity in {"INSERT", "MINSERT"}:
                raise ValueError("Resolve DXF block inserts before checking schedules")
            if entity not in {"TEXT", "MTEXT"} or _single(pairs, 8, "0").casefold() != layer.casefold():
                continue
            if int(_single(pairs, 67, 0)) or _single(pairs, 410, "model").casefold() != "model":
                raise ValueError("Use one schedule in model space")
            text = _single(pairs, 1)
            if entity == "MTEXT":
                text = "".join(v for k, v in pairs if k == 3) + text
            if len(text) > 4096 or any(c in text for c in ("\\", "{", "}", "%<")):
                raise ValueError("Require plain single-line DXF text")
            fields = text.split(maxsplit=2)
            if len(fields) != 3:
                raise _Mismatch(f"Expected TAG KEY VALUE on layer {layer}")
            tag, key, value = fields
            locator = (tag.casefold(), key.casefold())
            if locator in records:
                raise _Mismatch(f"Duplicate schedule record {tag} {key}")
            if len(records) >= 10000:
                raise ValueError("Schedule exceeds 10,000 fields")
            records[locator] = value
    if section is not None or not seen_entities:
        raise ValueError("Missing or incomplete DXF ENTITIES section")
    if not records:
        raise _Mismatch(f"No schedule records on layer {layer}")
    return records


def _field(records, tag, key):
    value = records.get((tag.casefold(), key.casefold()))
    if not value or value.casefold() in {"-", "?", "tbd", "none", "null", "n/a", "unknown"}:
        raise _Mismatch(f"Missing schedule record {tag} {key}")
    return value


def _number(records, tag, key):
    value = _field(records, tag, key)
    if len(value) > 48 or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d{1,2})?", value):
        raise _Mismatch(f"Expected a number in common units for {tag} {key}")
    return Decimal(value)


def _value_cell(path, spec):
    """Look through the entire key column to reject duplicate rows, including stale dimensions."""
    if "cell" in spec:
        return spec["cell"]
    from openpyxl import load_workbook

    _workbook_budget(path)
    address = None
    key = spec["workbook_key"].casefold()
    with path.open("rb") as source, closing(load_workbook(source, read_only=True, keep_links=False)) as book:
        sheet = book[spec["sheet"]]
        sheet.reset_dimensions()
        for i, (cell,) in enumerate(sheet.iter_rows(max_col=1), 1):
            if i > 10000:
                raise ValueError("Key/value worksheet exceeds 10,000 rows")
            if cell.data_type in {"f", "e"}:
                raise ValueError("Keys in column A must be literal values")
            if isinstance(cell.value, str) and cell.value.strip().casefold() == key:
                if address is not None:
                    raise _Mismatch(f"Duplicate workbook key {key}")
                address = f"B{i}"
    if address is None:
        raise _Mismatch(f"Missing workbook key {key}")
    return address


def check_link(path, spec):
    """Read a single on-disk ZIP snapshot. Unsupported or ambiguous evidence never passes."""
    from reconciliation import _excel_value

    try:
        validate_link(spec)
        with _package(Path(path)) as archive:
            members = _members(archive)
            if len({k.casefold() for k in members}) != len(members):
                raise ValueError("Ambiguous archive member names")
            drawing, workbook = (members[_relative(spec[k])] for k in ("drawing", "workbook"))
            if max(drawing.file_size, workbook.file_size) > 16 * 1024**2:
                raise ValueError("Each schedule member must fit the 16 MiB inspection limit")
            with _open_member(archive, drawing) as source:
                records = _records(source, spec["layer"])
            tag = spec["total_tag"]
            total = _number(records, tag, spec["total_key"])
            with _open_member(archive, workbook) as source:
                ref = {"sheet": spec["sheet"], "cell": _value_cell(source, spec)}
                saved = Decimal(str(_excel_value(source, ref)))
        tolerance = Decimal(str(spec.get("atol", 0))) + abs(total) * Decimal(str(spec.get("rtol", 0)))
        values = {"drawing_total": float(total), "workbook_value": float(saved), **ref}
        if abs(saved - total) > tolerance:
            return {"status": "mismatch", "reason": "Workbook differs from drawing total", **values}
        if "equipment_tags" in spec:
            tags = spec["equipment_tags"]
            if {t for t, _ in records} != {t.casefold() for t in [tag, *tags]}:
                raise _Mismatch("Schedule tag set differs from declared equipment and total tags")
            if "count_key" in spec and _number(records, tag, spec["count_key"]) != len(tags):
                raise _Mismatch("Declared count differs from the number of equipment tags")
            for equipment in tags:
                for key in spec.get("required_keys", []):
                    _field(records, equipment, key)
            summed = sum(_number(records, t, spec["equipment_key"]) for t in tags)
            values.update(equipment_count=len(tags), equipment_sum=float(summed))
            if abs(summed - total) > tolerance:
                return {"status": "mismatch", "reason": "Equipment sum differs from drawing total", **values}
        return {"status": "pass", **values}
    except _Mismatch as exc:
        return {"status": "mismatch", "reason": str(exc)[:350]}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:350] or type(exc).__name__}
