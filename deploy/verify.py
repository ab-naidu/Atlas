"""Run approved table and quantity checks on an immutable, single-project snapshot."""

import csv
import json
from hashlib import sha256
from pathlib import Path
import sys

from engineering_tools import _path, _relative, check_deliverables, open_project_file, validate_deliverable
from reconciliation import _address, reconcile
from deploy.history import decode


def _locator(path, ref, headers, *, declared=None):
    """Identify the saved value independently of spelling, units and other plan metadata."""
    member = _relative(ref["member"]) if "member" in ref else None
    suffix = Path(member or path).suffix.lower()
    if suffix == ".csv":
        row, column = ref.get("row"), ref.get("column")
        if type(row) is not int or not 1 <= row <= 10000:
            raise ValueError("CSV data row must be an integer from 1 to 10000")
        if not isinstance(column, str) or not column.strip():
            raise ValueError("CSV reference needs a column")
        key = path, member
        if key not in headers:
            # DictReader uses the first record and silently takes the last duplicate.
            with open_project_file(path, member) as source, source.open(encoding="utf-8-sig", newline="") as stream:
                fields = next(csv.reader(stream, strict=True), [])
            if len({name.strip() for name in fields}) != len(fields):
                raise ValueError("Ambiguous first-row CSV headings")
            headers[key] = set(fields)
        if column not in headers[key]:
            return None  # Missing evidence remains an inconclusive calculation.
        if declared is not None and (column not in declared or not declared <= headers[key]):
            raise ValueError("CSV calculation must target the declared first-row table")
        return member, suffix, row, column
    if suffix in {".xlsx", ".xlsm"}:
        return member, suffix, ref["sheet"].casefold(), _address(ref["cell"])
    # JSON can only be an input. Table contracts require CSV or Excel targets.
    return member, suffix


def verify(root, plan, *, evidence=None):
    """The plan comes from an authorized engineer. Never derive policy from the input files."""
    if not isinstance(plan, dict) or set(plan) != {"tables", "calculations"}:
        raise ValueError("Expected tables and calculations")
    tables, calculations = plan["tables"], plan["calculations"]
    if not isinstance(tables, list) or not 1 <= len(tables) <= 24:
        raise ValueError("Require 1 to 24 table checks")
    if not isinstance(calculations, list) or not 1 <= len(calculations) <= 12:
        raise ValueError("Require 1 to 12 numerical checks")
    root = Path(root).resolve(strict=True)
    files = {}

    def bind(ref):
        name = ref["path"]
        target = _path(root, name)
        if name not in files:
            if not target.is_file() or not 0 < target.stat().st_size <= 16 * 1024**2:
                raise ValueError("Expected a bounded, regular project file")
            files[name] = target
            if len(files) > 48:
                raise ValueError("Too many input files")
            if evidence is not None:
                evidence["files"][name] = sha256(target.read_bytes()).hexdigest()
        if "member" in ref and target.suffix.lower() != ".zip":
            raise ValueError("Members require a ZIP")
        return target

    outcomes = []
    targets = {}
    headers = {}
    for index, spec in enumerate(tables, 1):
        if evidence is not None:
            evidence["stage"] = f"Table contract {index}"
        validate_deliverable(spec)
        file = bind(spec)
        sheets = spec.get("sheets", [spec])
        if any(not s.get("columns") or s.get("min_data_rows", 1) < 1 for s in sheets):
            raise ValueError("Require named headings and data rows")
        check_deliverables(file, [spec])
        for sheet in sheets:
            key = spec["path"], spec.get("member"), sheet.get("name")
            targets.setdefault(key, set()).update(sheet["columns"])
    for index, check in enumerate(calculations, 1):
        if evidence is not None:
            evidence["stage"] = f"Calculation {index}"
        target = check["target"]
        saved = bind(target)
        key = target["path"], target.get("member"), target.get("sheet")
        if key not in targets:
            raise ValueError("Calculation must target a declared table")
        if not isinstance(check["inputs"], dict) or not 1 <= len(check["inputs"]) <= 12:
            raise ValueError("Require 1 to 12 named inputs")
        destination = _locator(saved, target, headers, declared=targets[key])
        available = destination is not None
        for ref in check["inputs"].values():
            source = bind(ref)
            location = _locator(source, ref, headers)
            if location is None:
                available = False
            elif location == destination and saved.samefile(source):
                raise ValueError("Calculation input cannot be the target itself")
        result = reconcile(check, files) if available else {"status": "inconclusive"}
        outcomes.append(result["status"])
        if evidence is not None:
            evidence["results"].append({key: result[key] for key in
                ("status", "expected", "observed", "units", "residual", "tolerance") if key in result})
    return {"status": "checked" if all(s == "pass" for s in outcomes) else "hold",
            "tables": len(targets), "calculations": outcomes, "human_review_required": True}


def main(argv):
    try:
        root, plan_path = argv
        plan = Path(plan_path)
        if (plan.is_symlink() or not plan.is_file() or plan.stat().st_size > 65536
                or plan.resolve().is_relative_to(Path(root).resolve())):
            raise ValueError("Invalid check plan")
        result = verify(root, decode(plan.read_bytes()))
    except Exception as exc:
        # Keep project contents, paths and values out of process logs.
        result = {"status": "hold", "error_type": type(exc).__name__, "human_review_required": True}
    print(json.dumps(result))
    return 0 if result["status"] == "checked" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
