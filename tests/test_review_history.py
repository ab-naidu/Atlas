"""Review history must compare like-for-like project evidence without printing it."""

import json
from pathlib import Path
import shutil

import pytest

from deploy import __main__ as cli, verify
from deploy.history import SCHEMA, compare


PROJECT = "Plant_17-West"


@pytest.fixture
def sample(tmp_path):
    root = tmp_path / "sample"
    shutil.copytree(Path(cli.__file__).parent / "example", root)
    return root / "project", root / "policy" / "checks.json"


@pytest.fixture
def before(sample, tmp_path):
    out = tmp_path / "first"
    cli.create_report(*sample, out, project_id=PROJECT)
    return out / "report.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def diff(first, second):
    return cli.main(["compare", "--before", str(first), "--after", str(second)])


def test_cli_review_repair_cycle_discloses_only_aggregate_changes(sample, tmp_path, capsys):
    project, plan = sample
    reports = []
    for revision, saved, status, code in [("first", 1000, "checked", 0),
                                          ("wrong", 10, "hold", 1),
                                          ("fixed", 1000, "checked", 0)]:
        (project / "issued.csv").write_text(f"total_cm\n{saved}\n", encoding="utf-8")
        out = tmp_path / revision
        assert cli.main(["review", "--project", str(project), "--plan", str(plan), "--out", str(out),
                         "--project-id", PROJECT, "--local-demo"]) == code
        assert json.loads(capsys.readouterr().out) == {
            "status": status, "human_review_required": True, "advisor": "off"}
        report = out / "report.json"
        assert read(report)["project_id"] == PROJECT
        assert read(report)["schema"] == SCHEMA
        reports.append(report)
    original = [path.read_bytes() for path in reports]
    for first, second, code, old, new in [(0, 1, 1, "pass", "mismatch"), (1, 2, 0, "mismatch", "pass")]:
        assert diff(reports[first], reports[second]) == code
        output = capsys.readouterr()
        assert not output.err
        assert json.loads(output.out) == {
            "before": "checked" if old == "pass" else "hold",
            "after": "checked" if new == "pass" else "hold",
            "changed_files": 1,
            "changed_checks": [{"number": 1, "before": old, "after": new}],
            "human_review_required": True,
        }
    restored = compare(reports[0], reports[2])
    assert restored["changed_files"] == 0 and restored["changed_checks"] == []
    assert [path.read_bytes() for path in reports] == original


def test_changed_file_without_changed_verdict(sample, before, tmp_path):
    project, plan = sample
    (project / "survey.csv").write_text("length_m,count\n5,2\n", encoding="utf-8")
    out = tmp_path / "later"
    cli.create_report(project, plan, out, project_id=PROJECT)
    result = compare(before, out / "report.json")
    assert result["changed_files"] == 1 and result["changed_checks"] == []


def test_inconclusive_measurement_is_a_comparable_hold(sample, before, tmp_path):
    project, plan = sample
    (project / "survey.csv").write_text("length_m,count\n,2\n", encoding="utf-8")
    out = tmp_path / "no-reading"
    cli.create_report(project, plan, out, project_id=PROJECT)
    result = compare(before, out / "report.json")
    assert result["after"] == "hold"
    assert result["changed_checks"] == [{"number": 1, "before": "pass", "after": "inconclusive"}]


@pytest.mark.parametrize("tag", ["", "_project", "bad id", "../escape", "Å", "a" * 65])
def test_cli_invalid_project_id_creates_no_directory(sample, tmp_path, tag):
    project, plan = sample
    output = tmp_path / "unused"
    with pytest.raises(SystemExit) as error:
        cli.main(["review", "--project", str(project), "--plan", str(plan),
                  "--out", str(output), "--project-id", tag])
    assert error.value.code == 2
    assert not output.exists()


def test_anonymous_reports_are_valid_for_review_only(sample, tmp_path):
    paths = []
    for revision in ("first", "second"):
        out = tmp_path / revision
        report = cli.create_report(*sample, out)
        assert report["status"] == "checked" and report["project_id"] is None
        paths.append(out / "report.json")
    with pytest.raises(ValueError):
        compare(*paths)


@pytest.mark.parametrize("change", ["project", "plan", "files", "count", "tables"])
def test_scope_mismatch_refused_without_leaking_metadata(sample, before, tmp_path, capsys, change):
    project, plan = sample
    out = tmp_path / "project-private"
    if change == "plan":
        plan.write_bytes(plan.read_bytes() + b"\n")
    data = cli.create_report(project, plan, out, project_id=PROJECT.lower() if change == "project" else PROJECT)
    if change == "files":
        data["files"]["other-private.csv"] = data["files"].pop("survey.csv")
    if change == "count":
        data["calculations"] *= 2
        data["results"] *= 2
    if change == "tables":
        data["tables"] += 1
    after = out / "report.json"
    after.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as error:
        diff(before, after)
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out and "same project" in captured.err
    for private in (PROJECT, "project-private", "other-private.csv", data["plan_sha256"]):
        assert private not in captured.err


@pytest.mark.parametrize("changes", [
    {"schema": "atlas-caliper.review.unknown"}, {"error_type": "ValueError"},
    {"utc": "not a date"}, {"tables": 0}, {"tables": True},
    {"status": "hold"}, {"human_review_required": 1}, {"advisor": "unavailable"},
    {"advisor": "unknown"}, {"files": {"issued.csv": "invalid"}}, {"files": {}},
    {"plan_sha256": "a" * 63}, {"results": []}, {"calculations": ["mismatch"]},
    {"calculations": ["approved"], "results": [{"status": "approved"}]},
])
def test_inconsistent_or_incomplete_reports_are_rejected(before, tmp_path, changes):
    after = tmp_path / "tampered.json"
    after.write_text(json.dumps({**read(before), **changes}), encoding="utf-8")
    with pytest.raises(ValueError):
        compare(before, after)


@pytest.mark.parametrize("field", ["utc", "tables"])
def test_missing_report_metadata_rejected(before, tmp_path, field):
    data = read(before)
    del data[field]
    other = tmp_path / "incomplete.json"
    other.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        compare(before, other)


def test_impossible_table_count_is_rejected_even_when_the_counts_match(before, tmp_path):
    other = tmp_path / "same-count.json"
    report = json.dumps({**read(before), "tables": 24 * 48 + 1})
    for path in (before, other):
        path.write_text(report, encoding="utf-8")
    with pytest.raises(ValueError):
        compare(before, other)


@pytest.mark.parametrize("change", [
    {"observed": 10}, {"expected": 1001}, {"residual": 1}, {"tolerance": -1},
    {"observed": 10, "residual": -990}, {"observed": "overflow"},
    {"expected": True}, {"missing": True}, {"status": "mismatch"},
])
def test_arithmetic_cannot_contradict_recorded_outcome(before, tmp_path, change):
    data = read(before)
    if "missing" in change:
        data["results"] = [{"status": "pass"}]
    else:
        data["results"][0].update(change)
    if change.get("status") == "mismatch":
        data.update(status="hold", calculations=["mismatch"])
    other = tmp_path / "inconsistent.json"
    other.write_text(json.dumps(data).replace('"overflow"', '1e999'), encoding="utf-8")
    with pytest.raises(ValueError):
        compare(before, other)


@pytest.mark.parametrize("kind", ["malformed", "array", "deep", "oversize", "duplicate", "nan"])
def test_bad_report_data_is_a_controlled_cli_error(before, tmp_path, kind):
    report = before.read_bytes()
    payload = {
        "malformed": report[:-5], "array": b"[]", "deep": b"[" * 5000 + b"]" * 5000,
        "oversize": report.ljust(1048577), "duplicate": b'{"status":"hold",' + report[1:],
        "nan": b'{"extra":NaN,' + report[1:],
    }[kind]
    other = tmp_path / "invalid.json"
    other.write_bytes(payload)
    with pytest.raises(SystemExit) as error:
        diff(other, before)
    assert error.value.code == 2


@pytest.mark.parametrize("inside", ["plan", "output"])
def test_project_snapshot_cannot_contain_plan_or_output(sample, tmp_path, inside):
    project, plan = sample
    output = tmp_path / "report"
    if inside == "plan":
        plan = Path(shutil.copyfile(plan, project / "checks.json"))
    else:
        output = project / "nested" / "report"
    with pytest.raises(ValueError):
        cli.create_report(project, plan, output, project_id=PROJECT)
    assert not output.exists()


@pytest.mark.parametrize("kind", ["duplicate", "nested duplicate", "oversize"])
def test_plan_rejected_before_evaluation_and_not_comparable(sample, before, tmp_path, kind):
    project, plan = sample
    raw = json.dumps(read(plan)).encode()
    invalid = {
        "duplicate": b'{"tables":[],' + raw[1:],
        "nested duplicate": raw.replace(b'"row": 1', b'"row": 2, "row": 1', 1),
        "oversize": raw.ljust(65537),
    }[kind]
    plan.write_bytes(invalid)
    out = tmp_path / "rejected"
    report = cli.create_report(project, plan, out, project_id=PROJECT)
    assert report["status"] == "hold" and report["stage"] == "Check plan"
    assert report["files"] == {} and report["results"] == []
    with pytest.raises(ValueError):
        compare(before, out / "report.json")


def test_verify_entrypoint_refuses_nested_duplicate_plan_keys(sample, capsys):
    project, plan = sample
    duplicate = json.dumps(read(plan)).replace('"row": 1', '"row": 2, "row": 1', 1)
    plan.write_text(duplicate, encoding="utf-8")
    assert verify.main([project, plan]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "hold"
