"""Verify a declared scenario table in a saved workbook. Hours, kW and kWh are explicit."""

from contextlib import ExitStack, closing
from decimal import Decimal
from itertools import islice
import math
from pathlib import Path
import re
import sys

from engineering_tools import _integer, _table_spec, _workbook_budget, open_project_file, validate_deliverable


class _Mismatch(ValueError):
    """The saved data contradicts a declared criterion."""


def _finite(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


def _tolerance(spec, key):
    if not _finite(spec.get(key)) or spec[key] < 0:
        raise ValueError(f"Supply an explicit nonnegative {key}")


def validate_scenarios(spec):
    """Require explicit column roles, coverage and absolute error limits from a named source."""
    allowed = {"tool", "id", "source", "kind", "path", "member", "sheet", "header_row",
               "numeric_columns", "min_data_rows", "hours", "annual_hours", "hours_atol",
               "components_kw", "total_kw", "power_atol_kw", "annual_energy"}
    if not isinstance(spec, dict) or spec.get("kind") != "scenario_table" or set(spec) - allowed:
        raise ValueError("Expected a scenario_table with only declared check fields")
    validate_deliverable({k: spec[k] for k in ("path", "member") if k in spec})
    if Path(spec.get("member", spec["path"])).suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Specify an XLSX or XLSM workbook")
    for field in ("source", "sheet"):
        if not isinstance(spec.get(field), str) or not spec[field].strip():
            raise ValueError(f"Supply the scenario {field}")
    if spec.get("header_row") != "auto":
        _integer(spec.get("header_row", 1), "header_row", 1, 50)
    _integer(spec.get("min_data_rows"), "min_data_rows", 1, 10000)
    columns, parts = spec.get("numeric_columns"), spec.get("components_kw")
    _table_spec({"columns": columns})
    if not isinstance(parts, list) or not 1 <= len(parts) <= 126:
        raise ValueError("List the component power columns in components_kw")
    roles = [spec.get("hours"), spec.get("total_kw"), *parts]
    if (any(key not in columns for key in roles) or len(set(roles)) != len(roles)
            or any(c.strip() != c for c in columns)
            or len({c.casefold() for c in columns}) != len(columns)):
        raise ValueError("Hours, components and total must be distinct named numeric_columns")
    _tolerance(spec, "power_atol_kw")
    _tolerance(spec, "hours_atol")
    if not _finite(spec.get("annual_hours")) or spec["annual_hours"] <= spec["hours_atol"]:
        raise ValueError("Supply positive annual_hours greater than hours_atol")
    if "annual_energy" in spec:
        ref = spec["annual_energy"]
        if (not isinstance(ref, dict) or set(ref) not in ({"sheet", "cell", "atol_kwh"},
                                                         {"sheet", "key", "atol_kwh"})
                or not isinstance(ref["sheet"], str) or not ref["sheet"].strip()):
            raise ValueError("annual_energy requires sheet, atol_kwh and exactly one of cell or key")
        if "key" in ref:
            key = ref["key"]
            if not isinstance(key, str) or not 1 <= len(key) <= 256 or key.strip() != key:
                raise ValueError("Supply an exact nonempty annual energy key")
        else:
            from openpyxl.utils import coordinate_to_tuple

            if not isinstance(ref["cell"], str) or not re.fullmatch(r"[A-Z]{1,2}[1-9]\d{0,4}", ref["cell"]):
                raise ValueError("Supply an A1 annual energy cell")
            row, col = coordinate_to_tuple(ref["cell"])
            if row > 10050 or col > 128:
                raise ValueError("Annual energy cell exceeds the inspection bounds")
        _tolerance(ref, "atol_kwh")


def _saved_number(cell, location):
    if cell is None or cell.data_type != "n" or not _finite(cell.value):
        raise _Mismatch(f"{location}: expected a finite number. Check for blank, text, error or uncached formula.")
    return Decimal(str(cell.value))


def _sheet(book, name):
    if name not in book.sheetnames:
        raise _Mismatch(f"Missing worksheet {name}")
    sheet = book[name]
    # Ignore workbook dimension hints that can hide trailing rows.
    sheet.reset_dimensions()
    return sheet


def _find_header(sheet, columns):
    """Inspect a separate bounded stream so data directly below the header is retained."""
    required = set(columns)
    start = None
    with closing(sheet.iter_rows()) as rows:
        for n, row in enumerate(islice(rows, 50), 1):
            if len(row) > 128:
                raise ValueError("Scenario table exceeds 128 columns")
            names = {cell.value.strip() for cell in row if isinstance(cell.value, str)}
            if required <= names:
                if start is not None:
                    raise _Mismatch(f"{sheet.title}: ambiguous headers at rows {start} and {n}")
                start = n
    if start is None:
        raise _Mismatch(f"{sheet.title}: no complete scenario header in the first 50 rows")
    return start


def _annual_value(book, ref):
    sheet = _sheet(book, ref["sheet"])
    if "cell" in ref:
        location = f"{sheet.title}!{ref['cell']}"
        return _saved_number(sheet[ref["cell"]], location), location
    key = ref["key"]
    match = None
    with closing(sheet.iter_rows(max_col=2)) as rows:
        for n, (label, value) in enumerate(rows, 1):
            if n > 10050:
                raise ValueError("Annual energy lookup exceeds 10,050 worksheet rows")
            if label.data_type != "s" or not isinstance(label.value, str) or label.value.strip() != key:
                continue
            if match is not None:
                raise _Mismatch(f"{sheet.title}!A{n}: duplicate annual energy key {key}")
            location = f"{sheet.title}!B{n} ({key})"
            match = _saved_number(value, location), location
    if match is None:
        raise _Mismatch(f"{sheet.title}: missing annual energy key {key} in column A")
    return match


def _measure(rows, spec):
    from openpyxl.utils import get_column_letter

    name, start = spec["sheet"], spec.get("header_row", 1)
    raw_header, _ = next(islice(rows, start - 1, start), ((), ()))
    if len(raw_header) > 128:
        raise ValueError("Scenario table exceeds 128 columns")
    headings, seen = {}, set()
    for i, cell in enumerate(raw_header):
        key = str(cell.value).strip() if cell.value is not None else ""
        if not key:
            continue
        if key.casefold() in seen:
            raise _Mismatch(f"{name}!{get_column_letter(i + 1)}{start}: duplicate heading {key}")
        headings[key] = i
        seen.add(key.casefold())
    for key in spec["numeric_columns"]:
        if key not in headings:
            raise _Mismatch(f"{name} row {start}: missing required column {key}")
    columns = sorted((headings[key], key) for key in spec["numeric_columns"])
    count = 0
    hours = energy = Decimal(0)
    peak = None
    for n, (original, cached) in enumerate(rows, start + 1):
        if n > start + 10000 or len(original) > 128:
            raise ValueError("Scenario table exceeds 10,000 rows or 128 columns")
        # A full row of formulas without saved values is still a data row.
        if not any(cell.value is not None for cell in original):
            continue
        values = {}
        for i, key in columns:
            cell = cached[i] if i < len(cached) else None
            values[key] = _saved_number(cell, f"{name}!{get_column_letter(i+1)}{n} ({key})")
        duration, power = values[spec["hours"]], values[spec["total_kw"]]
        if duration < 0:
            raise _Mismatch(f"{name} row {n}, {spec['hours']}: duration cannot be negative")
        subtotal = sum(values[key] for key in spec["components_kw"])
        if abs(subtotal - power) > Decimal(str(spec["power_atol_kw"])):
            raise _Mismatch(f"{name} row {n}, {spec['total_kw']}: observed {power} kW, components sum to {subtotal} kW")
        hours += duration
        energy += duration * power
        peak = power if peak is None else max(peak, power)
        count += 1
    if count < spec["min_data_rows"]:
        raise _Mismatch(f"{name}: found {count} complete rows, need at least {spec['min_data_rows']}")
    if abs(hours - Decimal(str(spec["annual_hours"]))) > Decimal(str(spec["hours_atol"])):
        raise _Mismatch(f"{name}, {spec['hours']}: sum {hours} h, expected {spec['annual_hours']} h")
    if not all(math.isfinite(float(x)) for x in (hours, energy, peak)):
        raise ValueError("Scenario aggregates exceed numeric range")
    return count, hours, energy, peak


def check_scenarios(path, spec):
    """Check every saved scenario, including rows beyond the required minimum."""
    try:
        from openpyxl import load_workbook

        validate_scenarios(spec)
        with ExitStack() as stack:
            workbook = stack.enter_context(open_project_file(Path(path), spec.get("member")))
            _workbook_budget(workbook)
            streams = []
            for data_only in (False, True):
                stream = stack.enter_context(workbook.open("rb"))
                book = stack.enter_context(closing(load_workbook(stream, read_only=True,
                                                                 data_only=data_only, keep_links=False)))
                sheet = _sheet(book, spec["sheet"])
                if not data_only and spec.get("header_row") == "auto":
                    spec = {**spec, "header_row": _find_header(sheet, spec["numeric_columns"])}
                streams.append(stack.enter_context(closing(sheet.iter_rows())))
            count, hours, energy, peak = _measure(zip(*streams, strict=True), spec)
            if "annual_energy" in spec:
                ref = spec["annual_energy"]
                annual, location = _annual_value(book, ref)
                if abs(annual - energy) > Decimal(str(ref["atol_kwh"])):
                    raise _Mismatch(f"{location}: saved {annual} kWh, integrated {energy} kWh")
            return {"status": "pass", "rows": count, "hours": float(hours),
                    "energy_kwh": float(energy), "peak_kw": float(peak)}
    except _Mismatch as exc:
        return {"status": "mismatch", "reason": str(exc)[:400]}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
