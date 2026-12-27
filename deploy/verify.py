"""Run approved table and quantity checks on an immutable, single-project snapshot."""

import json
from hashlib import sha256
from pathlib import Path
import sys

from engineering_tools import _path, check_deliverables, validate_deliverable
from reconciliation import reconcile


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
    targets = set()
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
            targets.add((spec["path"], spec.get("member"), sheet.get("name")))
    for index, check in enumerate(calculations, 1):
        if evidence is not None:
            evidence["stage"] = f"Calculation {index}"
        target = check["target"]
        bind(target)
        if (target["path"], target.get("member"), target.get("sheet")) not in targets:
            raise ValueError("Calculation must target a declared table")
        for ref in check["inputs"].values():
            bind(ref)
        result = reconcile(check, files)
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
        if not plan.is_file() or plan.stat().st_size > 65536:
            raise ValueError("Invalid check plan")
        result = verify(root, json.loads(plan.read_text(encoding="utf-8")))
    except Exception as exc:
        # Keep project contents, paths and values out of process logs.
        result = {"status": "hold", "error_type": type(exc).__name__, "human_review_required": True}
    print(json.dumps(result))
    return 0 if result["status"] == "checked" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
