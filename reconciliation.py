"""Compare a value in a saved deliverable with a dimensioned, source-based calculation."""

import ast
import csv
import json
import math
import operator
import re
from contextlib import closing
from functools import lru_cache

from openpyxl import load_workbook
from openpyxl.formula.tokenizer import Tokenizer
from openpyxl.utils.cell import column_index_from_string
from pint import UnitRegistry
from engineering_tools import _workbook_budget, open_project_file


@lru_cache(maxsize=1)
def units():
    return UnitRegistry()


def _pint_unit(unit):
    if (not isinstance(unit, str) or not unit.strip() or len(unit) > 90 or
            not re.fullmatch(r"[A-Za-z0-9_/*(). ^%+-]+", unit)):
        raise ValueError("Use a short ASCII unit, such as kN/m**2 or dimensionless.")
    return units().parse_units(unit)


def _address(cell):
    match = re.fullmatch(r"\$?([a-zA-Z]{1,3})\$?([1-9][0-9]{0,6})", cell)
    if not match or column_index_from_string(match[1]) > 16384 or int(match[2]) > 1048576:
        raise ValueError("Expected a single in-bounds Excel A1 cell reference.")
    return match[1].upper() + match[2]


def _excel_arithmetic(expression, sheet_name, resolve):
    """Reduce only local Excel cell references to arithmetic over verified values."""
    if not isinstance(expression, str) or not expression.startswith("=") or len(expression) > 350:
        raise ValueError("Unsupported Excel formula or length.")
    terms, inputs = [], {}
    for token in Tokenizer(expression).items:
        value = token.value
        if token.type == "WHITE-SPACE":
            continue
        if token.type == "OPERAND" and token.subtype == "RANGE":
            # Ignore no part of a reference. Ranges, external books, names and
            # 3-D references cannot be validated by this scalar evaluator.
            link = re.fullmatch(r"(?:(?:'((?:[^'\[\]:]|'')+)'|([^\s'!\[\]:]+))!)?([^!]+)", value)
            if not link:
                raise ValueError("Unsupported sheet or external workbook reference.")
            name = link[1].replace("''", "'") if link[1] else link[2] or sheet_name
            key = f"v{len(inputs)}"
            inputs[key] = resolve(name, _address(link[3]))
            terms.append(key)
        elif (token.type == "OPERAND" and token.subtype == "NUMBER" and
              re.fullmatch(r"(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value)):
            terms.append(value)
        elif ((token.type == "PAREN" and value in {"(", ")"}) or
              (token.type in {"OPERATOR-PREFIX", "OPERATOR-INFIX"} and value in {"+", "-", "*", "/"})):
            terms.append(value)
        else:
            raise ValueError("Unsupported Excel formula. Check arithmetic and direct workbook links only.")
    return formula(" ".join(terms), inputs)


def _excel_value(path, ref):
    """Recalculate a bounded dependency graph and check every intermediate cache."""
    _workbook_budget(path)
    with (closing(load_workbook(path, read_only=True, data_only=True, keep_links=False)) as book,
          closing(load_workbook(path, read_only=True, keep_links=False)) as raw):
        names = {name.casefold(): name for name in raw.sheetnames}
        if len(names) != len(raw.sheetnames):
            raise ValueError("Ambiguous Excel worksheet names.")
        if "unit_cell" in ref:
            label = raw[ref["sheet"]][_address(ref["unit_cell"])]
            if label.data_type != "s" or _pint_unit(label.value) != _pint_unit(ref["unit"]):
                raise ValueError("Declared unit disagrees with the saved unit cell.")
        pending, verified = set(), {}

        def resolve(name, cell):
            sheet = names[name.casefold()]
            key = (sheet, cell)
            if key in pending:
                raise ValueError(f"Circular Excel link at {sheet}!{cell}.")
            if key in verified:
                return verified[key]
            if len(pending) >= 8 or len(verified) + len(pending) >= 24:
                raise ValueError("Excel check exceeds 8 levels or 24 distinct cells.")
            pending.add(key)
            source = raw[sheet][cell]
            value = source.value
            if source.data_type == "f":
                calculated = _excel_arithmetic(value, sheet, resolve)
                value = book[sheet][cell].value
                if (type(value) not in (int, float) or not math.isfinite(calculated) or
                        not math.isclose(value, calculated, rel_tol=1e-9, abs_tol=1e-10)):
                    raise ValueError(f"Missing or stale cached value at {sheet}!{cell}. "
                                     f"Arithmetic gives {calculated}. Recalculate the saved workbook.")
                verified[key] = calculated
            else:
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError(f"Expected a finite numeric value at {sheet}!{cell}.")
                verified[key] = float(value)
            pending.remove(key)
            return verified[key]

        address = _address(ref["cell"])
        resolve(ref["sheet"], address)
        # Report the saved number even if recalculation differed by rounding.
        return book[ref["sheet"]][address].value


def read_number(ref, files):
    with open_project_file(files[ref["path"]], ref.get("member")) as path:
        suffix = path.suffix.lower()
        if suffix in {".xlsx", ".xlsm"}:
            return _excel_value(path, ref)
        if "unit_cell" in ref:
            raise ValueError("unit_cell requires a workbook reference.")
        if suffix == ".csv":
            row_number = int(ref["row"])
            if row_number < 1:
                raise ValueError("CSV row is one-based, after the header.")
            with path.open(encoding="utf-8-sig", newline="") as stream:
                row = next((row for n, row in enumerate(csv.DictReader(stream), 1)
                            if n == row_number), None)
                if row is None:
                    raise ValueError("CSV row missing.")
                return row[ref["column"]]
        if suffix == ".json":
            value = json.loads(path.read_text(encoding="utf-8-sig"))
            for key in ref["keys"]:
                value = value[key]
            return value
        raise ValueError("Numeric file references support XLSX, CSV and JSON.")


def numeric_value(ref, files):
    if "path" in ref:
        value = read_number(ref, files)
    elif ref.get("source"):
        value = ref["value"]
    else:
        raise ValueError("A literal needs a source locator or explicit assumption.")
    if value is None or isinstance(value, bool):
        raise ValueError("Missing numeric value. A spreadsheet formula may lack a cached result.")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Expected a finite number.")
    return units().Quantity(number, _pint_unit(ref["unit"]))


def formula(expression, quantities):
    """Evaluate arithmetic on quantities. Exponents must be small integer literals."""
    if len(expression) > 350:
        raise ValueError("Formula is too long.")
    root = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(root)) > 70:
        raise ValueError("Formula is too complex.")
    operations = {ast.Add: operator.add, ast.Sub: operator.sub,
                  ast.Mult: operator.mul, ast.Div: operator.truediv}

    def evaluate(node):
        if isinstance(node, ast.Name):
            return quantities[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (float, int):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Pow):
                power = ast.literal_eval(node.right)
                if type(power) != int or abs(power) > 6:
                    raise ValueError("Use integer powers from -6 through 6.")
                return evaluate(node.left) ** power
            if type(node.op) in operations:
                return operations[type(node.op)](evaluate(node.left), evaluate(node.right))
        raise ValueError("Use variable names, literals, parentheses, +, -, *, / and **.")

    return evaluate(root.body)


def _series_prediction(spec, values):
    """Accept only explicit, dimensionless rates and base-date year indexes."""
    from present_worth import uniform_series_factor

    if spec["method"] != "uniform_series_factor" or "formula" in spec:
        raise ValueError("Choose one supported calculation method or an arithmetic formula.")
    years = {"first_year", "last_year"}
    rates = {"nominal_growth", "inflation", "real_discount"}
    if set(values) != years | rates or spec["target"]["unit"] != "dimensionless":
        raise ValueError("Supply all five series inputs and a dimensionless factor target.")
    args = {}
    for name, ref in spec["inputs"].items():
        if "path" not in ref and (not isinstance(ref.get("source"), str) or not ref["source"].strip()):
            raise ValueError("Cite the basis for each series input.")
        allowed = {"dimensionless"} if name in years else {"dimensionless", "percent", "%"}
        if ref["unit"] not in allowed:
            raise ValueError("Year indexes are dimensionless. Use fractions or explicit percent for rates.")
        args[name] = values[name].to("dimensionless").magnitude
    return units().Quantity(uniform_series_factor(**args), "dimensionless")


def reconcile(spec, files):
    """Tolerance is absolute in the target unit plus a fraction of the prediction."""
    try:
        target = spec["target"]
        if "path" not in target:
            raise ValueError("The target must reference a saved deliverable.")
        actual = numeric_value(target, files)
        bindings = spec["inputs"]
        if not bindings or len(bindings) > 12:
            raise ValueError("Supply 1 to 12 named inputs.")
        values = {key: numeric_value(ref, files) for key, ref in bindings.items()}
        prediction = (_series_prediction(spec, values) if "method" in spec
                      else formula(spec["formula"], values))
        expected = units().Quantity(prediction).to(actual.units).magnitude
        if not math.isfinite(expected):
            raise ValueError("The formula must produce a finite result.")
        absolute = float(spec.get("atol", 0))
        relative = float(spec.get("rtol", 0.001))
        if not all(math.isfinite(v) and v >= 0 for v in (absolute, relative)):
            raise ValueError("Tolerances must be finite and non-negative.")
        residual = actual.magnitude - expected
        limit = absolute + relative * abs(expected)
        if not math.isfinite(limit) or not math.isfinite(residual):
            raise ValueError("The calculated tolerance and residual must be finite.")
        return {"status": "pass" if abs(residual) <= limit else "mismatch",
                "target": target, "expected": expected, "observed": actual.magnitude,
                "residual": residual, "tolerance": limit, "units": str(actual.units)}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
