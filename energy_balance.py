"""Derive and verify an explicit same-unit component energy sum from saved A/B pairs."""

from contextlib import closing
from decimal import Decimal, localcontext
import math
from pathlib import Path
import re

from engineering_tools import _workbook_budget, open_project_file, validate_deliverable
from scenario_table import _Mismatch, _finite, _saved_number, _sheet


_COUNTS = dict(zip("one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13)))
_SUBJECT = re.compile(r"\bcomponent\s+energies\b", re.I)
_RULE = re.compile(
    r"\b(?P<count>[1-9][0-9]{0,2}|" + "|".join(_COUNTS) + r")\s+component\s+energies\s+"
    r"(?:(?:must|shall|should)\s+)?sum(?:ming)?\s+to\s+(?:the\s+)?"
    r"(?:total\s+plant|plant|total|overall)\s+energy\s+within\s+"
    r"(?P<percent>[0-9]{1,3}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})\s*(?:%|percent\b)", re.I)
_UNSAFE = re.compile(
    r"\b(?:not|never|no|omit|ignore|except|unless|if|optional|example|hypothetical|instead|"
    r"excluding|excluded|without|waived|waive|at\s+(?:least|most)|up\s+to|approximately)\b|n['’]t\b", re.I)
_AMBIGUOUS_COUNT = re.compile(
    r"(?:\b(?:[0-9]+|" + "|".join(_COUNTS) + r")\s*(?:[-–/]|or|to)|[-+~.<>])\s*$", re.I)
_AMBIGUOUS_TAIL = re.compile(
    r"^\s*,?\s*(?:\b(?:or|except|of|relative|based|plus|minus|but|to)\b|[-+–/%]|\d)"
    r"|^[^,]*?(?:%|\bpercent\b)", re.I)
_UNIT = re.compile(r"(?:[ _-]kWh|\(kWh\)|\[kWh\])$", re.I)
_TOTAL = re.compile(r"(?:annual|yearly)?(?:plant|totalplant|planttotal|total|overall)(?:energy)?", re.I)


def _requirement(text):
    # Keep original line numbers, including in wrapped Markdown. A second mention
    # must repeat the same complete rule, never silently override a percentage.
    plain = re.sub(r"[*\x60]", "", text)
    rule = None
    for clause in re.finditer(r"(?:[^.;!?]|\.(?=\d))+", plain):
        s = clause[0]
        if not _SUBJECT.search(s):
            continue
        match = _RULE.search(s)
        if (not match or _UNSAFE.search(s) or len(_SUBJECT.findall(s)) != 1
                or _AMBIGUOUS_COUNT.search(s[:match.start()])
                or _AMBIGUOUS_TAIL.search(s[match.end():])):
            return None
        count = match["count"].lower()
        n = int(count) if count.isdigit() else _COUNTS[count]
        tolerance = float(Decimal(match["percent"]) / 100)
        if rule and rule[:2] != (n, tolerance):
            return None
        if not rule:
            line = plain.count("\n", 0, clause.start() + match.start()) + 1
            end = line + match[0].count("\n")
            rule = (n, tolerance, f"L{line}" if end == line else f"L{line}-L{end}")
    return rule


def derive_balance(text: str, spec: dict) -> dict | None:
    """Require one unambiguous numeric kWh group in one declared workbook."""
    if not isinstance(text, str) or len(text) > 250_000 or not isinstance(spec, dict):
        return None
    try:
        validate_deliverable(spec)
        rule = _requirement(text)
        if not rule:
            return None
        n, rtol, source = rule
        candidates = []
        for sheet in spec.get("sheets", []):
            keys = [k for k in sheet.get("required_keys", []) if _UNIT.search(k)]
            if len(keys) != n + 1 or not set(keys).issubset(sheet.get("numeric_keys", [])):
                continue
            names = {k: re.sub(r"[ _-]", "", _UNIT.sub("", k)) for k in keys}
            totals = [k for k in keys if _TOTAL.fullmatch(names[k])]
            if len(totals) != 1 or any("total" in v.lower() for k, v in names.items() if k not in totals):
                continue
            candidates.append((sheet["name"], totals[0], [k for k in keys if k not in totals]))
        if len(candidates) != 1:
            return None
        name, total, components = candidates[0]
        action = {k: spec[k] for k in ("path", "member") if k in spec}
        action.update(tool="verify_design", kind="energy_balance", sheet=name, source=source,
                      components=components, total=total, rtol=rtol)
        validate_balance(action)
        return action
    except (TypeError, ValueError, KeyError):
        return None


def validate_balance(action):
    allowed = {"tool", "kind", "id", "path", "member", "sheet", "source", "components", "total", "rtol"}
    if (not isinstance(action, dict) or action.get("kind") != "energy_balance" or set(action) - allowed
            or action.get("tool", "verify_design") != "verify_design"):
        raise ValueError("Expected an energy_balance design check")
    if not isinstance(action.get("source"), str) or not action["source"].strip():
        raise ValueError("Specify the source of the energy balance")
    if not _finite(action.get("rtol")) or not 0 <= action["rtol"] <= 1:
        raise ValueError("Specify a finite relative tolerance as a fraction from 0 to 1")
    if not isinstance(action.get("components"), list) or not 1 <= len(action["components"]) <= 127:
        raise ValueError("List the component energy keys")
    keys = [*action["components"], action.get("total")]
    target = {k: action[k] for k in ("path", "member") if k in action}
    validate_deliverable({**target, "sheets": [{"name": action.get("sheet"), "required_keys": keys}]})
    if len({k.casefold() for k in keys}) != len(keys) or not all(_UNIT.search(k) for k in keys):
        raise ValueError("Use distinct key names with explicit kWh units")


def _values(sheet, keys):
    values = {}
    with closing(sheet.iter_rows(max_col=2)) as rows:
        for i, (label, cell) in enumerate(rows, 1):
            if i > 10050:
                raise ValueError("Energy lookup exceeds 10,050 worksheet rows")
            if label.data_type != "s" or not isinstance(label.value, str):
                continue
            key = label.value.strip()
            if key not in keys:
                continue
            if key in values:
                raise _Mismatch(f"{sheet.title}!A{i}: duplicate energy key {key}")
            values[key] = _saved_number(cell, f"{sheet.title}!B{i} ({key})")
    missing = keys - values.keys()
    if missing:
        raise _Mismatch(f"{sheet.title}: missing energy key {sorted(missing)[0]}")
    return values


def check_balance(path: Path, spec: dict) -> dict:
    """Read only saved numeric cell values. Zero totals allow zero absolute error."""
    try:
        from openpyxl import load_workbook

        validate_balance(spec)
        keys = {*spec["components"], spec["total"]}
        with open_project_file(Path(path), spec.get("member")) as workbook:
            _workbook_budget(workbook)
            with workbook.open("rb") as stream, closing(load_workbook(
                    stream, read_only=True, data_only=True, keep_links=False)) as book:
                values = _values(_sheet(book, spec["sheet"]), keys)
        # Preserve small differences even if large components cancel.
        with localcontext() as ctx:
            ctx.prec = 700
            total = values[spec["total"]]
            subtotal = sum(values[k] for k in spec["components"])
            error = abs(subtotal - total)
            allowed = Decimal(str(spec["rtol"])) * abs(total)
            if not all(math.isfinite(float(x)) for x in (subtotal, error, allowed)):
                raise ValueError("Energy aggregate exceeds numeric range")
            result = {"status": "pass", "sum_kwh": float(subtotal), "total_kwh": float(total),
                      "error_kwh": float(error), "allowed_kwh": float(allowed)}
            if error > allowed:
                result.update(status="mismatch", reason=(
                    f"{spec['sheet']}: components sum to {subtotal} kWh, {spec['total']} is {total} kWh, "
                    f"allowed difference {allowed} kWh")[:400])
            return result
    except _Mismatch as exc:
        return {"status": "mismatch", "reason": str(exc)[:400]}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
