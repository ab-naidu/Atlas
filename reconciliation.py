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
from pint import UnitRegistry
from engineering_tools import open_project_file


@lru_cache(maxsize=1)
def units():
    return UnitRegistry()


def read_number(ref, files):
    with open_project_file(files[ref["path"]], ref.get("member")) as path:
        suffix = path.suffix.lower()
        if suffix in {".xlsx", ".xlsm"}:
            with closing(load_workbook(path, read_only=True, data_only=True)) as book:
                return book[ref["sheet"]][ref["cell"]].value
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
    unit = ref["unit"]
    if not math.isfinite(number) or not isinstance(unit, str) or len(unit) > 90:
        raise ValueError("Expected a finite number and a short Pint unit string.")
    if not re.fullmatch(r"[A-Za-z0-9_/*(). ^%+-]+", unit):
        raise ValueError("Use ASCII unit names, such as kN/m**2 or dimensionless.")
    return units().Quantity(number, units().parse_units(unit))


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
        prediction = formula(spec["formula"], values)
        expected = units().Quantity(prediction).to(actual.units).magnitude
        if not math.isfinite(expected):
            raise ValueError("The formula must produce a finite result.")
        absolute = float(spec.get("atol", 0))
        relative = float(spec.get("rtol", 0.001))
        if not all(math.isfinite(v) and v >= 0 for v in (absolute, relative)):
            raise ValueError("Tolerances must be finite and non-negative.")
        residual = actual.magnitude - expected
        limit = absolute + relative * abs(expected)
        return {"status": "pass" if abs(residual) <= limit else "mismatch",
                "target": target, "expected": expected, "observed": actual.magnitude,
                "residual": residual, "tolerance": limit, "units": str(actual.units)}
    except Exception as exc:
        return {"status": "inconclusive", "reason": str(exc)[:400] or type(exc).__name__}
