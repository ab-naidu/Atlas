"""Offline onboarding with the same saved-file evidence as a normal review."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from deploy import __main__ as cli


def test_demo_creates_two_real_reports_at_default_location(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("ATLAS_ADVISOR_ENABLED", "1")
    with patch("deploy.advisor.advise") as advise, patch("socket.socket.connect") as connect:
        assert cli.main(["demo"]) == 0
        advise.assert_not_called()
        connect.assert_not_called()
    stdout = capsys.readouterr().out
    run, = (tmp_path / "Atlas-Caliper-demo").glob("run-*")
    plan_hash = sha256((run / "policy" / "checks.json").read_bytes()).hexdigest()
    for name, status, outcome, value, heading in (
        ("good", "checked", "pass", 1000, "Checks complete"),
        ("bad", "hold", "mismatch", 10, "Review on hold"),
    ):
        html = run / name / "report.html"
        data = run / name / "report.json"
        assert str(html) in stdout and str(data) in stdout
        page = html.read_text(encoding="utf-8")
        assert heading in page and "Human review required" in page
        report = json.loads(data.read_text(encoding="utf-8"))
        assert report["status"] == status and report["calculations"] == [outcome]
        assert report["advisor"] == "off" and report["human_review_required"]
        assert report["plan_sha256"] == plan_hash
        assert set(report["files"]) == {"survey.csv", "issued.csv"}
        for filename, fingerprint in report["files"].items():
            saved = run / "projects" / name / filename
            assert sha256(saved.read_bytes()).hexdigest() == fingerprint
        result, = report["results"]
        assert result["expected"] == 1000 and result["observed"] == value
        assert result["residual"] == value - 1000
    assert "Demo passed" in stdout and "Difference -990 cm" in stdout


def test_module_repeated_runs_keep_earlier_evidence_and_existing_data(tmp_path):
    parent = tmp_path / "reports with spaces"
    parent.mkdir()
    existing = parent / "issued.csv"
    existing.write_text("private existing data", encoding="utf-8")
    command = [sys.executable, "-B", "-m", "deploy", "demo", "--out", str(parent)]
    for attempt in (1, 2):
        run = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], timeout=45,
                             capture_output=True, check=True, text=True)
        assert "private existing data" not in run.stdout + run.stderr
        paths = list(parent.glob("run-*"))
        assert len(paths) == attempt
        if attempt == 1:
            first = paths[0] / "good" / "report.json"
            first.write_text("prior evidence", encoding="utf-8")
    assert first.read_text(encoding="utf-8") == "prior evidence"
    assert existing.read_text(encoding="utf-8") == "private existing data"


def test_setup_failure_never_overwrites_a_file(tmp_path):
    path = tmp_path / "existing"
    path.write_text("original", encoding="utf-8")
    with pytest.raises(SystemExit) as failure:
        cli.main(["demo", "--out", str(path)])
    assert failure.value.code == 2 and path.read_text(encoding="utf-8") == "original"


def test_unexpected_hold_is_not_a_successful_demo(tmp_path, capsys):
    # A verifier fault on the bad sample must not count as detecting the bad number.
    with patch.object(cli, "verify", side_effect=[{"status": "checked", "calculations": ["pass"]},
                                                 ValueError("fixture error")]):
        assert cli.main(["demo", "--out", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "Unexpected demo result" in captured.err and "Demo passed" not in captured.out
    run, = tmp_path.glob("run-*")
    assert (run / "bad" / "report.html").is_file()


@pytest.mark.parametrize("flag", ["--advise", "--project", "--plan"])
def test_demo_has_no_external_input_or_provider_flags(flag):
    with pytest.raises(SystemExit) as failure:
        cli.main(["demo", flag])
    assert failure.value.code == 2
