"""Check explicit bounds against finite saved workbook values, including packaged XLSX.

gal and kgal denote US liquid gallons and thousands of US liquid gallons. A
yearly allocation is never converted to a peak daily rate or a bare volume.
Margins use the bound's units and are negative only for violated limits.
"""

from contextlib import closing
from fractions import Fraction
from functools import lru_cache
import math
from pathlib import Path
import re

from engineering_tools import _workbook_budget, open_project_file, validate_deliverable
from scenario_table import _Mismatch, _finite, _saved_number, _sheet


@lru_cache(maxsize=1)
def _registry():
    from pint import UnitRegistry

    # Exact rational factors avoid introducing a tolerance at an inclusive boundary.
    return UnitRegistry(non_int_type=Fraction)


def _unit(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 64 or not text.isprintable():
        raise ValueError("Specify a short resource unit")
    token = re.sub(r"\s+per\s+", "/", text.strip())
    token = {"gpd": "gal/day", "gpm": "gal/min", "US gpd": "gal/day",
             "US gpm": "gal/min"}.get(token, token)
    amount, _, period = token.partition("/")
    amount = amount.strip().replace("³", "^3").replace("²", "^2").replace("**", "^")
    gallon = re.fullmatch(r"(?:US[ _-]?)?(k|kilo)?gal(?:lon)?s?", amount, re.I)
    if gallon:
        amount = "kilogallon" if gallon[1] else "gallon"
    elif not re.fullmatch(r"[a-zA-Z]{1,32}(?:\^?[23])?", amount):
        raise ValueError("Use a single resource unit with an optional time denominator")
    amount = re.sub(r"([a-zA-Z])([23])$", r"\1^\2", amount)
    periods = {"s": "second", "sec": "second", "second": "second", "min": "minute",
               "minute": "minute", "h": "hour", "hr": "hour", "hour": "hour",
               "day": "day", "d": "day", "yr": "year", "year": "year"}
    if "/" in token:
        period = periods.get(period.strip())
        if not period:
            raise ValueError("Specify one rate period such as day or year")
        amount += "/" + period
    return amount, period == "year"


def _factor(unit, bound_unit):
    start, annual = _unit(unit)
    end, annual_bound = _unit(bound_unit)
    if annual != annual_bound:
        raise ValueError("Annual rates require explicit annual units on both sides")
    registry = _registry()
    try:
        ratio = registry.Quantity(Fraction(1), start).to(end).magnitude
        zero = registry.Quantity(Fraction(0), start).to(end).magnitude
        if zero == 0 and isinstance(ratio, (Fraction, int)) and ratio > 0:
            return Fraction(ratio)
    except Exception:
        pass
    raise ValueError(f"Incompatible or unsupported resource units: {unit} and {bound_unit}")


def _text(value, length):
    return isinstance(value, str) and 0 < len(value) <= length and value.strip() == value and value.isprintable()


def _address(cell):
    from openpyxl.utils import coordinate_to_tuple

    if isinstance(cell, str) and re.fullmatch(r"[A-Z]{1,2}[1-9][0-9]{0,4}", cell):
        row, col = coordinate_to_tuple(cell)
        if row <= 10050 and col <= 128:
            return row, col
    raise ValueError("Specify one A1 cell within 10,050 rows and 128 columns")


def _validated(action):
    fields = {"tool", "id", "kind", "path", "member", "source", "limits"}
    if (not isinstance(action, dict) or set(action) - fields or action.get("kind") != "resource_limits"
            or action.get("tool") != "verify_design" or not _text(action.get("source"), 2048)
            or ("id" in action and not _text(action["id"], 100))):
        raise ValueError("Supply a sourced resource_limits design check")
    validate_deliverable({k: action[k] for k in ("path", "member") if k in action})
    if Path(action.get("member", action["path"])).suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Specify an XLSX or XLSM workbook")
    limits = action.get("limits")
    if not isinstance(limits, list) or not 1 <= len(limits) <= 12:
        raise ValueError("Specify 1 to 12 limits")
    required = {"sheet", "unit", "op", "bound", "bound_unit", "source"}
    factors = []
    for i, item in enumerate(limits, 1):
        if (not isinstance(item, dict) or set(item) not in (required | {"key"}, required | {"cell"})
                or not _text(item["sheet"], 31) or not _text(item["source"], 2048)
                or item["op"] not in ("<=", ">=") or not _finite(item["bound"])):
            raise ValueError(f"Limit {i} needs one location, source, units, <= or >= and a finite bound")
        if "cell" in item:
            _address(item["cell"])
        elif not _text(item["key"], 256):
            raise ValueError(f"Limit {i} needs an exact column A key")
        factors.append(_factor(item["unit"], item["bound_unit"]))
    return factors


def validate_limits(action):
    """Reject invalid units, ranges and missing references before accessing any files."""
    _validated(action)


def bind_limits(ranking, saved):
    """Bind every ranked constraint to a workbook location, preserving each cited bound."""
    if (not isinstance(saved, dict) or set(saved) - {"id", "path", "member", "fields"}
            or not _text(saved.get("id"), 100) or not isinstance(saved.get("fields"), dict)):
        raise ValueError("Supply saved id, path, optional member and fields")
    fields = saved["fields"]
    if set(fields) != {rule["name"] for rule in ranking["constraints"]}:
        raise ValueError("Map every constrained metric exactly once to its saved field")
    limits = []
    for rule in ranking["constraints"]:
        field = fields[rule["name"]]
        if not isinstance(field, dict) or set(field) - {"sheet", "unit", "bound_unit", "cell", "key"}:
            raise ValueError("Use sheet, cell or key, unit and optional bound_unit for each field")
        limits.append({"bound_unit": field.get("unit"), **field, "op": rule["op"],
                       "bound": rule["bound"], "source": rule["source"]})
    action = {k: v for k, v in saved.items() if k != "fields"}
    action.update(tool="verify_design", kind="resource_limits", source=ranking["source"], limits=limits)
    validate_limits(action)
    return action


def _read(book, name, items):
    """Read each sheet once and continue past matches to detect duplicate keys."""
    sheet = _sheet(book, name)
    keys = {item["key"] for item in items if "key" in item}
    cells = {_address(item["cell"]): item["cell"] for item in items if "cell" in item}
    width = max([2] + [col for _, col in cells])
    selected = {}
    with closing(sheet.iter_rows(max_col=width)) as rows:
        for n, row in enumerate(rows, 1):
            if n > 10050:
                raise ValueError(f"{name} exceeds 10,050 worksheet rows")
            label = row[0]
            if label.data_type == "s" and isinstance(label.value, str) and label.value.strip() in keys:
                key = label.value.strip()
                if ("key", key) in selected:
                    selected["key", key] = f"{name}!A{n}: duplicate key {key}"
                else:
                    selected["key", key] = row[1]
            for (r, col), cell in cells.items():
                if r == n:
                    selected["cell", cell] = row[col - 1]
    return selected


def _number(value):
    n = float(value)
    if not math.isfinite(n) or (n == 0 and value != 0):
        raise ValueError("Converted quantity exceeds numeric range")
    return n


def _compare(item, factor, saved):
    role = "key" if "key" in item else "cell"
    label = f"{item['sheet']}!{item[role]}"
    location = (role, item[role])
    if location not in saved:
        raise _Mismatch(f"{label}: missing {role}")
    cell = saved[location]
    if isinstance(cell, str):
        raise _Mismatch(cell)
    value = _saved_number(cell, label)
    normalized = Fraction(value) * factor
    difference = Fraction(str(item["bound"])) - normalized
    margin = difference if item["op"] == "<=" else -difference
    result = {"value": _number(value), "normalized_value": _number(normalized),
              "margin": _number(margin), "status": "pass"}
    if margin < 0:
        gap = "excess" if item["op"] == "<=" else "shortfall"
        reason = (f"{label}: measured {float(normalized):.12g} {item['bound_unit']}, "
                  f"required {item['op']} {item['bound']} {item['bound_unit']}, "
                  f"{gap} {float(-margin):.12g} {item['bound_unit']}")
        result.update(status="mismatch", reason=reason[:400])
    return result


def check_limits(path: Path, action: dict) -> dict:
    """Compare independently, retaining all outcomes and the first actionable issue."""
    try:
        from openpyxl import load_workbook

        factors = _validated(action)
        limits = action["limits"]
        results = [dict(item) for item in limits]
        with open_project_file(Path(path), action.get("member")) as workbook:
            _workbook_budget(workbook)
            with workbook.open("rb") as stream, closing(load_workbook(
                    stream, read_only=True, data_only=True, keep_links=False)) as book:
                for name in dict.fromkeys(item["sheet"] for item in limits):
                    indices = [i for i, item in enumerate(limits) if item["sheet"] == name]
                    try:
                        saved = _read(book, name, [limits[i] for i in indices])
                    except _Mismatch as exc:
                        for i in indices:
                            results[i].update(status="mismatch", reason=str(exc)[:400])
                        continue
                    for i in indices:
                        try:
                            results[i].update(_compare(limits[i], factors[i], saved))
                        except _Mismatch as exc:
                            results[i].update(status="mismatch", reason=str(exc)[:400])
        issue = next((r for r in results if r["status"] != "pass"), None)
        if issue:
            return {"status": "mismatch", "reason": issue["reason"], "limits": results}
        return {"status": "pass", "limits": results}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
