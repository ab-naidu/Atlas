"""Compare a saved two-column table to the contract locked from the original brief."""

from contextlib import closing
import csv
from decimal import Decimal
import math
from pathlib import Path
import re

from engineering_tools import _integer, _workbook_budget, validate_deliverable
from reconciliation import _pint_unit, units


class _Mismatch(ValueError):
    def __init__(self, reason, **details):
        super().__init__(reason)
        self.details = details


def _unit(text):
    factor = r"[a-zA-Z_]+(?:\s*(?:\*\*|\^)\s*[1-6])?"
    if (not isinstance(text, str) or len(text) > 90
            or not re.fullmatch(rf"{factor}(?:\s*[*/]\s*{factor}){{0,3}}", text)):
        raise ValueError("Expected a simple unit of measure")
    return _pint_unit(text)


def _name(value, limit=128):
    return isinstance(value, str) and 0 < len(value) <= limit and value.strip() == value and value.isprintable()


def _contract(spec):
    validate_deliverable({"path": spec["path"]})
    suffix = Path(spec["path"]).suffix.lower()
    sheet = spec.get("sheet")
    if not ((suffix == ".csv" and sheet is None) or (suffix == ".xlsx" and _name(sheet, 31))):
        raise ValueError("Use CSV without a sheet or XLSX with one explicitly named worksheet")
    columns = spec.get("columns")
    if (not isinstance(columns, list) or len(columns) != 2 or not all(_name(c) for c in columns)
            or columns[0].casefold() == columns[1].casefold()):
        raise ValueError("The contract needs two distinct headers")
    rows = spec.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64 or type(spec.get("ordered")) is not bool:
        raise ValueError("Specify 1 to 64 locked rows and a Boolean ordered flag")
    target = _unit(spec["unit"])
    totals, seen, rates = {}, set(), {}
    for row in rows:
        label, value, source = row["label"], row["value"], row["source"]
        if not _name(label, 64) or label.casefold() in seen:
            raise ValueError("Each locked label must be nonempty and unique")
        seen.add(label.casefold())
        if not isinstance(source, str) or not source.strip() or len(source) > 2048:
            raise ValueError(f"{label} requires a bounded source excerpt")
        count = _integer(row["count"], "count", 1, 1_000_000)
        if type(value) not in (int, float) or not 0 < value < 1e12:
            raise ValueError(f"{label} requires a positive quantity per item")
        unit = row["unit"]
        if unit not in rates:
            original = _unit(unit)
            # Scale factors are valid for additive quantities only.
            if units().Quantity(0, original).to(target).magnitude != 0:
                raise ValueError("The locked units require a nonzero conversion offset")
            rates[unit] = Decimal(str(units().Quantity(1, original).to(target).magnitude))
        total = count * Decimal(str(value)) * rates[unit]
        if not 0 < float(total) < math.inf:
            raise ValueError("Total exceeds numeric range")
        if spec.get("whole_totals"):
            nearest = total.to_integral_value()
            if abs(nearest - total) > abs(total) * Decimal("1e-14"):
                raise ValueError(f"{label} has a fractional total. Clarify the required rounding rule.")
            total = nearest
        totals[label] = total
    return suffix, totals


def _preview(value):
    if type(value) in (int, float) and math.isfinite(value):
        return value
    return str(value)[:128] if value is not None else None


def _numeric(value, csv_file):
    if csv_file:
        if len(value) > 80 or not re.fullmatch(
                r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?", value):
            return None
    elif type(value) not in (int, float):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() and math.isfinite(float(number)) else None


def _verify(rows, spec, totals, *, csv_file):
    header = list(next(rows, ()))
    if header != spec["columns"]:
        raise _Mismatch("Restore the exact two headers in row 1", row=1, expected=spec["columns"],
                        observed=[_preview(v) for v in header[:3]])
    labels, seen = list(totals), set()
    for n, row in enumerate(rows, 2):
        if len(row) != 2:
            raise _Mismatch(f"Row {n} must have exactly two fields", row=n, expected=2, observed=len(row))
        label, value = row
        if not _name(label, 64) or label not in totals or label in seen:
            raise _Mismatch(f"Row {n} has a duplicate or unexpected identifier", row=n,
                            observed=_preview(label), expected=[k for k in labels if k not in seen][:4])
        if spec["ordered"] and label != labels[n - 2]:
            raise _Mismatch(f"Restore the required order at row {n}", row=n,
                            expected=labels[n - 2], observed=label)
        seen.add(label)
        target = totals[label]
        saved = _numeric(value, csv_file)
        if spec.get("whole_totals") and saved is not None and saved != saved.to_integral_value():
            raise _Mismatch(f"Row {n} requires a whole number", row=n, label=label,
                            expected=float(target), observed=_preview(value))
        # Allow only unit conversion and spreadsheet floating-point serialization noise.
        if saved is None or abs(saved - target) > abs(target) * Decimal("1e-14"):
            raise _Mismatch(f"Row {n} ({label}) needs the numeric count × quantity in {spec['unit']}",
                            row=n, label=label, expected=float(target), observed=_preview(value), unit=spec["unit"])
    if len(seen) != len(totals):
        label = next(k for k in labels if k not in seen)
        raise _Mismatch(f"Missing required identifier {label}", label=label,
                        expected=float(totals[label]), observed=None, unit=spec["unit"])
    return {"status": "pass", "rows": len(seen), "unit": spec["unit"]}


def _xlsx_rows(sheet, totals):
    # Read formulas directly so stale saved numbers cannot masquerade as literal totals.
    sheet.reset_dimensions()
    for n, row in enumerate(sheet.iter_rows(), 1):
        for cell in row:
            if cell.data_type in {"e", "f"}:
                expected = totals.get(row[0].value) if cell.column == 2 else None
                raise _Mismatch(f"{sheet.title}!{cell.coordinate} needs a literal value. Remove the formula or error.",
                                row=n, observed="formula" if cell.data_type == "f" else "error",
                                expected=float(expected) if expected is not None else None)
        yield tuple(cell.value for cell in row)


def check_brief_table(path: Path, spec: dict):
    """Require an exact complete CSV or named sheet. The caller owns the immutable intake spec."""
    try:
        suffix, totals = _contract(spec)
        path = Path(path)
        if path.suffix.lower() != suffix or path.is_symlink() or not path.is_file():
            raise ValueError("Expected a regular file matching the locked format")
        if suffix == ".csv":
            if path.stat().st_size > 256 * 1024:
                raise ValueError("CSV exceeds the 256 KiB inspection limit")
            with path.open(encoding="utf-8-sig", newline="") as stream:
                return _verify(csv.reader(stream, strict=True), spec, totals, csv_file=True)
        from openpyxl import load_workbook

        if path.stat().st_size > 16 * 1024**2:
            raise ValueError("Workbook exceeds the 16 MiB inspection limit")
        _workbook_budget(path)
        with path.open("rb") as stream, closing(load_workbook(
                stream, read_only=True, data_only=False, keep_links=False)) as book:
            if spec["sheet"] not in book.sheetnames:
                raise _Mismatch(f"Missing required worksheet {spec['sheet']}")
            with closing(_xlsx_rows(book[spec["sheet"]], totals)) as rows:
                return _verify(rows, spec, totals, csv_file=False)
    except _Mismatch as exc:
        return {"status": "mismatch", "reason": str(exc)[:400], **exc.details}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
