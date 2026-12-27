import json
from pathlib import Path
import shutil

import pytest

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
