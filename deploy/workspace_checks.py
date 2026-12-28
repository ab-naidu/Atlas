"""Read-only checks for quantity schedules and explicit project-wide limits.

Data row numbers include the header. Row zero denotes a computed schedule sum.
The evidence is the parsed table, never a formula or an instruction in a file.
"""

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from reconciliation import units


# Exact factors to the family's reporting unit. Only these fixed unit names
# reach Pint, which independently converts a proposed result back to the source.
_FAMILIES = {
    "length": {"m": "1", "mm": ".001", "cm": ".01", "km": "1000", "ft": ".3048", "inch": ".0254"},
    "mass": {"kg": "1", "mg": ".000001", "g": ".001", "lb": ".45359237"},
    "power": {"kW": "1", "mW": ".000001", "W": ".001", "MW": "1000"},
    "area": {"m2": "1", "cm2": ".0001", "mm2": ".000001", "ft2": ".09290304"},
    "volume": {"L": "1", "mL": ".001", "m3": "1000", "cm3": ".001"},
    "energy": {"kWh": "1", "Wh": ".001", "MWh": "1000"},
}
_UNITS = {unit: (family, Fraction(scale)) for family, measures in _FAMILIES.items()
          for unit, scale in measures.items()}
_ALIASES = {"in": "inch", "inches": "inch", "feet": "ft", "foot": "ft", "kw": "kW", "w": "W",
            "l": "L", "ml": "mL", "kwh": "kWh", "wh": "Wh"}
for _name, _symbol in {"meter": "m", "metre": "m", "centimeter": "cm", "centimetre": "cm",
                       "millimeter": "mm", "millimetre": "mm", "kilogram": "kg", "gram": "g",
                       "liter": "L", "litre": "L", "watt": "W", "kilowatt": "kW"}.items():
    _ALIASES[_name] = _ALIASES[_name + "s"] = _symbol

_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
_QUANTITY = "(?:" + "|".join(_FAMILIES) + ")"
_LIMIT = re.compile(
    rf"(?:the )?(?:(?P<prefix>maximum|minimum|max|min) )?(?:total|overall) (?:pipe )?"
    rf"(?P<family>{_QUANTITY}) *(?:(?:must |shall |should |may )?(?P<op>not exceed|cannot exceed|"
    rf"be no more than|be no less than|not fall below|(?:be )?(?:at most|at least|<=|>=|≤|≥)|is|:))? *"
    rf"(?P<number>{_NUMBER}) *(?P<unit>[A-Za-z0-9²³^]{{1,24}})", re.I | re.ASCII)
_REQUEST = re.compile(
    r"(?:please )?(?:(?:check|verify|review|validate|audit|recalculate)(?: the| this)?"
    r"(?: (?P<subject>pipe|length|mass|power|energy|volume|area|equipment|load|material|quantity))?"
    r"(?: schedule| table| totals?| units?| unit conversions?| calculations?)?(?: for unit errors)?"
    r"|(?:propose|suggest|apply) corrections(?: and verify them)?)", re.I | re.ASCII)
_RELATIVE = Fraction(1, 1_000_000_000)


def _unit(raw):
    token = raw.replace("²", "2").replace("³", "3").replace("^2", "2").replace("^3", "3")
    token = _ALIASES.get(token.lower() if len(token) > 3 else token, token)
    if token not in _UNITS:
        raise ValueError("Unsupported or ambiguous unit")
    return token


def _requirements(brief, report, schedules):
    """Only full, standalone sentences can establish an inclusive limit."""
    limits = []
    if not isinstance(brief, str) or len(brief) > 16000:
        report["issues"].append("Provide a brief of at most 16,000 characters to check limits.")
        return []
    for sentence in re.split(r"[;\n]|\.(?=\s|$)", brief):
        sentence = " ".join(sentence.split())
        if not sentence:
            continue
        request = _REQUEST.fullmatch(sentence)
        if request:
            subject = (request["subject"] or "").lower()
            if subject in _FAMILIES and subject not in schedules:
                report["issues"].append(f"No complete {subject} schedule found for the requested review.")
            continue
        match = _LIMIT.fullmatch(sentence) if len(sentence) <= 180 else None
        if match:
            prefix = (match["prefix"] or "").lower()
            op = (match["op"] or "").lower()
            # A numeric target alone does not specify an upper or lower bound.
            if (prefix and op in ("", "is", ":")) or (not prefix and op not in ("", "is", ":")):
                family = match["family"].lower()
                try:
                    unit = _unit(match["unit"])
                except ValueError:
                    unit = None
                if unit and _UNITS[unit][0] == family:
                    lower = prefix.startswith("min") or op.removeprefix("be ") in (
                        "at least", "no less than", "not fall below", ">=", "≥")
                    if len(limits) == 16:
                        report["issues"].append("More than 16 limits. Split the brief before comparing totals.")
                        return []
                    limits.append((family, ">=" if lower else "<=", Fraction(match["number"]), unit))
                    continue
        report["issues"].append(f"Review manually. Unchecked instruction: {sentence[:160]}")
    return limits


@dataclass
class _Table:
    file: str
    sheet: str
    columns: list
    rows: list
    roles: dict
    family: str

    @property
    def location(self):
        return f"{self.file} / {self.sheet}"


def _schema(name, table):
    columns, rows, sheet = table["columns"], table["rows"], table["sheet"]
    if (not isinstance(columns, list) or not 1 <= len(columns) <= 64
            or any(not isinstance(c, str) or not c.strip() or len(c) > 100 for c in columns)
            or len(set(c.strip().casefold() for c in columns)) != len(columns)):
        raise ValueError("Expected distinct, nonempty headings")
    if not rows or any(not isinstance(row, list) or len(row) != len(columns) for row in rows):
        raise ValueError("Missing rows or inconsistent table width")
    roles, families = {}, set()
    for index, raw in enumerate(columns):
        heading = re.sub(r"\s+", "_", raw.strip())
        heading = re.sub(r"_?(?:\(([^()]*)\)|\[([^\[\]]*)\])$", lambda m: "_" + (m[1] or m[2] or ""), heading)
        key, unit = heading.lower(), None
        if key in {"id", "section", "item", "name", "label", "tag"}:
            role = "id"
        elif key in {"count", "qty", "quantity"}:
            role = "count"
        elif key in {"notes", "description", "comment", "source"}:
            continue
        else:
            prefix, _, suffix = heading.rpartition("_")
            prefix = prefix.lower()
            role = "total" if prefix == "total" or prefix.startswith("total_") else "each"
            unit = _unit(suffix)
            family = _UNITS[unit][0]
            allowed = {"total", "total_" + family} if role == "total" else {family, "unit_" + family}
            if prefix not in allowed:
                raise ValueError("Expected a quantity heading with a compatible unit")
            families.add(family)
        if role in roles:
            raise ValueError(f"More than one {role} column")
        roles[role] = index, unit
    if len(families) != 1 or set(roles) - {"id"} not in (
            {"each", "count", "total"}, {"each", "count"}, {"total"}):
        raise ValueError("Use compatible headings such as length_m, count and total_cm")
    return _Table(name, sheet, columns, rows, roles, families.pop())


def _tables(documents, report):
    if not isinstance(documents, list) or not 1 <= len(documents) <= 6:
        raise ValueError("Supply one to six documents")
    result, names, total_rows = [], set(), 0
    for document in documents:
        if not isinstance(document, dict):
            raise ValueError("Invalid document")
        name, tables = document.get("name"), document.get("tables")
        if (not isinstance(name, str) or not name.strip() or len(name) > 200 or name.casefold() in names
                or not isinstance(tables, list) or len(tables) > 8):
            raise ValueError("Require unique filenames and at most eight tables per document")
        names.add(name.casefold())
        if not tables:
            report["issues"].append(f"{name}: no structured table to verify. Review the document manually.")
        if document.get("warnings"):
            report["issues"].append(f"{name}: resolve the import warnings before relying on the results.")
        sheets = set()
        for table in tables:
            if not isinstance(table, dict) or not isinstance(table.get("rows"), list):
                raise ValueError("Invalid table")
            sheet = table.get("sheet")
            if not isinstance(sheet, str) or len(sheet) > 100 or sheet.casefold() in sheets:
                raise ValueError("Require distinct worksheet names")
            sheets.add(sheet.casefold())
            total_rows += len(table["rows"])
            if total_rows > 500:
                raise ValueError("Split the schedule into at most 500 input rows per review")
            try:
                result.append(_schema(name, table))
            except (ValueError, KeyError) as exc:
                report["issues"].append(f"{name} / {sheet}: unchecked table. {exc}")
    return result


def _pairs(tables, issues):
    for family in _FAMILIES:
        group = [t for t in tables if t.family == family]
        sources = [t for t in group if "total" not in t.roles]
        targets = [t for t in group if "each" not in t.roles]
        for table in group:
            if "total" in table.roles and "each" in table.roles:
                yield table, table
        if sources or targets:
            if len(sources) == len(targets) == 1:
                yield sources[0], targets[0]
            else:
                issues.append(f"Cannot uniquely pair the {family} inputs with an issued total.")


def _labels(table):
    if "id" not in table.roles:
        return None
    index = table.roles["id"][0]
    labels = {}
    for position, row in enumerate(table.rows):
        label = row[index]
        if (not isinstance(label, str) or not 1 <= len(label) <= 96 or not label.isprintable()
                or label.strip() != label or label.casefold() in labels):
            raise ValueError("Supply distinct nonempty row identifiers")
        labels[label.casefold()] = (position, label)
    return labels


def _join(source, target):
    left, right = _labels(source), _labels(target)
    if source is target or (len(source.rows) == len(target.rows) == 1 and not left and not right):
        return [(i, i) for i in range(len(source.rows))]
    if not left or not right or {v[1] for v in left.values()} != {v[1] for v in right.values()}:
        raise ValueError("Separate tables require matching row IDs or one unlabeled row each")
    return [(left[key][0], right[key][0]) for key in right]


def _number(raw):
    if (not isinstance(raw, str) or len(raw) > 32 or not re.fullmatch(
            r"[+-]?(?:[0-9]{1,18}(?:\.[0-9]{1,20})?|\.[0-9]{1,20})(?:[eE][+-]?[0-9]{1,2})?", raw.strip())):
        raise ValueError("Expected a finite decimal value without formulas or grouping marks")
    number = Fraction(raw.strip())
    if number and not Fraction(1, 10**24) <= abs(number) <= 10**30:
        raise ValueError("Quantity is outside the supported numeric range")
    return number


def _pint_unit(symbol):
    return re.sub(r"([23])$", r"**\1", symbol)


def _verified(source, target, i, j, proposed):
    """Apply to a detached row and independently recover the per-item quantity."""
    a, source_unit = source.roles["each"]
    b, target_unit = target.roles["total"]
    candidate = target.rows[j].copy()
    candidate[b] = str(proposed)
    inputs = candidate if source is target else source.rows[i]
    count = float(inputs[source.roles["count"][0]])
    try:
        saved = float(_number(candidate[b]))
        recovered = units().convert(saved, _pint_unit(target_unit), _pint_unit(source_unit)) / count
    except (ArithmeticError, ValueError):
        return False
    return math.isclose(recovered, float(inputs[a]), rel_tol=float(_RELATIVE), abs_tol=0)


def _schedule(source, target, report):
    each_index, unit = source.roles["each"]
    count_index = source.roles["count"][0]
    total_index, output = target.roles["total"]
    total, valid = Fraction(), True
    for i, j in _join(source, target):
        data, issued = source.rows[i], target.rows[j]
        label = issued[target.roles["id"][0]] if "id" in target.roles else f"Row {j + 2}"
        try:
            each, count = _number(data[each_index]), _number(data[count_index])
            observed = _number(issued[total_index])
            if each < 0 or count.denominator != 1 or not 1 <= count <= 1_000_000:
                raise ValueError("Require a nonnegative quantity and a count of 1 to 1,000,000 whole items")
        except ValueError as exc:
            report["issues"].append(f"{target.location}, row {j + 2}: {exc}")
            valid = False
            continue
        base = each * count * _UNITS[unit][1]
        total += base
        expected = base / _UNITS[output][1]
        delta, tolerance = observed - expected, expected * _RELATIVE
        passed = abs(delta) <= tolerance
        detail = (f"{source.location}, row {i + 2}: {data[each_index]} {unit} × {int(count)} "
                  f"= {float(expected):.12g} {output}.")
        location = dict(file=target.file, sheet=target.sheet, row=j + 2, unit=output)
        report["checks"].append(dict(**location, label=label, observed=float(observed),
                                     expected=float(expected), residual=float(delta), tolerance=float(tolerance),
                                     status="pass" if passed else "mismatch", explanation=detail))
        if not passed:
            proposed = float(expected)
            verified = _verified(source, target, i, j, proposed)
            report["repairs"].append(dict(**location, column=target.columns[total_index],
                                          before=float(observed), after=proposed, verified=verified))
            if not verified:
                report["issues"].append(f"{target.location}, row {j + 2}: proposed total needs review.")
    if valid:
        report["totals"].append(f"{target.location} · Total {source.family} from inputs: "
                                f"{float(total):.12g} {next(iter(_FAMILIES[source.family]))}")
        return total


def evaluate(brief: str, documents: list[dict]) -> dict:
    """At most 516 checks, 500 proposals, 32 issues, 17 requirements and 48 sums."""
    report = {"checks": [], "issues": [], "requirements": [], "repairs": [], "totals": []}
    try:
        tables = _tables(documents, report)
    except ValueError as exc:
        report["issues"].append(str(exc))
        tables = []
    schedules = {}
    for source, target in _pairs(tables, report["issues"]):
        try:
            value = _schedule(source, target, report)
            if value is not None:
                schedules.setdefault(source.family, []).append((target, value))
        except ValueError as exc:
            report["issues"].append(f"{target.location}: {exc}")
    if report["checks"]:
        report["requirements"].append("Check each saved total against quantity × count in the stated units.")
    elif not report["issues"]:
        report["issues"].append("No supported quantity schedule was found.")
    limits = _requirements(brief, report, schedules)
    complete = not report["issues"]
    for family, op, bound, unit in limits:
        label = f"Total {family} {op} {float(bound):.12g} {unit}"
        report["requirements"].append(label)
        matches = schedules.get(family, [])
        if not complete or len(matches) != 1:
            report["issues"].append(f"{label} needs one complete, unambiguous {family} schedule.")
            continue
        target, total = matches[0]
        observed = total / _UNITS[unit][1]
        passed = observed <= bound if op == "<=" else observed >= bound
        report["checks"].append(dict(file=target.file, sheet=target.sheet, row=0, label=label, unit=unit,
                                     observed=float(observed), expected=float(bound), residual=float(observed - bound),
                                     tolerance=0, status="pass" if passed else "mismatch",
                                     explanation="Compared the sum of all recomputed rows to the brief limit. "
                                                 "Changing saved totals cannot change this design quantity."))
    if len(report["issues"]) > 32:
        report["issues"][31:] = [f"{len(report['issues']) - 31} further issues. Review a smaller input set."]
    return report
