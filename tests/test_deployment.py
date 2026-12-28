import json
from pathlib import Path
import shutil
from zipfile import ZipFile

import pytest
from openpyxl import Workbook

from deploy.verify import main, verify

EXAMPLE = Path(__file__).resolve().parents[1] / "deploy" / "example"


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(EXAMPLE / "project", root)
    return root, json.loads((EXAMPLE / "policy/checks.json").read_text())


def test_example_requires_engineering_review_even_when_checked(project):
    result = verify(*project)
    assert result == {"status": "checked", "human_review_required": True,
                      "tables": 1, "calculations": ["pass"]}


def test_mismatch_and_unavailable_evidence_hold_release(project):
    root, plan = project
    (root / "issued.csv").write_text("total_cm\n10\n")
    assert verify(*project)["status"] == "hold"
    plan["calculations"][0]["target"]["column"] = "missing"
    assert verify(*project)["calculations"] == ["inconclusive"]


def test_distinct_csv_locations_allowed_but_target_cannot_verify_itself(project):
    root, plan = project
    (root / "issued.csv").write_text("total_cm,length_m\n1000,2.5\n1000,2.5\n")
    calc = plan["calculations"][0]
    calc["inputs"]["length"]["path"] = "./issued.csv"
    assert verify(*project)["status"] == "checked"
    calc["formula"] = "prior"
    calc["inputs"] = {"prior": {**calc["target"], "row": 2}}
    assert verify(*project)["status"] == "checked"
    calc["inputs"]["prior"].update(row=1, path="./issued.csv", unit="m")
    with pytest.raises(ValueError, match="target itself"):
        verify(*project)


def test_present_but_undeclared_csv_target_rejected(project):
    root, plan = project
    (root / "issued.csv").write_text("total_cm,estimate_cm\n0,1000\n")
    plan["calculations"][0]["target"]["column"] = "estimate_cm"
    with pytest.raises(ValueError, match="declared first-row table"):
        verify(*project)


def test_target_cannot_use_a_different_header_from_the_declared_table(project):
    root, plan = project
    plan["tables"][0]["columns"].append("item")
    (root / "issued.csv").write_text("total_cm\n1000\nitem,total_cm\npipe,0\n")
    with pytest.raises(ValueError, match="declared first-row table"):
        verify(*project)


def test_last_permitted_csv_row_can_be_checked(project):
    root, plan = project
    (root / "issued.csv").write_text("total_cm\n" + "0\n" * 9999 + "1000\n")
    plan["calculations"][0]["target"]["row"] = 10000
    assert verify(*project)["status"] == "checked"


@pytest.mark.parametrize("row", [False, True, 0, -1, 1.0, 1.5, "1", 10001, None])
@pytest.mark.parametrize("target", [False, True])
def test_csv_rows_are_bounded_positive_integers(project, row, target):
    _, plan = project
    calc = plan["calculations"][0]
    ref = calc["target"] if target else calc["inputs"]["count"]
    ref["row"] = row
    with pytest.raises(ValueError, match="CSV data row"):
        verify(*project)


@pytest.mark.parametrize("archived", [False, True])
@pytest.mark.parametrize("duplicate", ["length_m", " length_m "])
def test_csv_rejects_duplicate_first_row_headings(project, archived, duplicate):
    root, plan = project
    contents = f"length_m,{duplicate},count\n2.5,2.5,4\n"
    if archived:
        with ZipFile(root / "source.zip", "w") as package:
            package.writestr("raw/survey.csv", contents)
        for ref in plan["calculations"][0]["inputs"].values():
            ref.update(path="source.zip", member="raw/survey.csv")
    else:
        (root / "survey.csv").write_text(contents)
    with pytest.raises(ValueError, match="Ambiguous first-row"):
        verify(*project)


def test_archive_references_respect_member_and_first_record(project):
    root, plan = project
    table = plan["tables"][0]
    table.update(path="issue.zip", member="reports/issued.csv")
    calc = plan["calculations"][0]
    calc["target"].update(path=table["path"], member=table["member"])
    calc["inputs"] = {"prior": {**calc["target"], "member": "reports/prior.csv"}}
    calc["formula"] = "prior"
    for preamble in ("", "Title\n"):
        with ZipFile(root / "issue.zip", "w") as package:
            package.writestr(table["member"], "total_cm\n1000\n")
            package.writestr("reports/prior.csv", preamble + "total_cm\n1000\n")
        assert verify(*project)["status"] == ("hold" if preamble else "checked")
    calc["inputs"]["prior"]["member"] = "reports\\issued.csv"
    with pytest.raises(ValueError, match="target itself"):
        verify(*project)


def test_excel_target_identity_uses_canonical_address(project):
    root, plan = project
    book = Workbook()
    book.active.title = "Loads"
    book.active.append(["expected", "saved"])
    book.active.append([10, 10])
    book.save(root / "loads.xlsx")
    book.close()
    plan["tables"] = [{"path": "loads.xlsx", "sheets": [
        {"name": "Loads", "columns": ["expected", "saved"]}]}]
    target = {"path": "loads.xlsx", "sheet": "Loads", "cell": "B2", "unit": "kW"}
    ref = {**target, "cell": "A2"}
    plan["calculations"] = [{"target": target, "inputs": {"expected": ref}, "formula": "expected"}]
    assert verify(*project)["status"] == "checked"
    ref.update(cell="$b$2", path="./loads.xlsx")
    with pytest.raises(ValueError, match="target itself"):
        verify(*project)


def test_present_worth_uses_five_file_inputs(project):
    root, plan = project
    inputs = {}
    for name, value in {"first_year": 3, "last_year": 5, "nominal_growth": 5,
                        "inflation": 2, "real_discount": 4}.items():
        (root / f"{name}.csv").write_text(f"value\n{value}\n")
        inputs[name] = {"path": f"{name}.csv", "column": "value", "row": 1,
                        "unit": "dimensionless" if name.endswith("_year") else "percent"}
    total = sum((1.05 / (1.02 * 1.04)) ** t for t in range(3, 6))
    (root / "issued.csv").write_text(f"factor\n{total}\n")
    plan["tables"][0]["columns"] = ["factor"]
    plan["calculations"] = [{"method": "uniform_series_factor", "inputs": inputs, "rtol": 1e-10,
                            "target": {"path": "issued.csv", "column": "factor", "row": 1,
                                       "unit": "dimensionless"}}]
    assert verify(*project)["status"] == "checked"


@pytest.mark.parametrize("name", ["../survey.csv", "/etc/passwd", "C:/project", "absent.csv"])
def test_input_path_containment(project, name):
    root, plan = project
    plan["calculations"][0]["inputs"]["length"]["path"] = name
    with pytest.raises(ValueError):
        verify(root, plan)


def test_invalid_plan_fails_closed_without_data_in_logs(project, tmp_path, capsys):
    root, plan = project
    policy = tmp_path / "checks.json"
    plan["tables"][0]["columns"] = ["sensitive heading"]
    policy.write_text(json.dumps(plan))
    assert main([root, policy]) == 1
    message = capsys.readouterr().out
    assert "sensitive" not in message
    assert json.loads(message)["status"] == "hold"
    with pytest.raises(ValueError):
        verify(root, {"tables": [], "calculations": []})
