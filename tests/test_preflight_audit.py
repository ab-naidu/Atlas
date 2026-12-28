"""Exercise the audit using only generated manifests, briefs and responses."""

import json
from io import BytesIO
from pathlib import Path
import stat
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
import yaml

from research import preflight_audit as audit


REV = "1" * 40
BRIEF = "You are working in \x60/fiction\x60. Write the final deliverable to \x60/fiction/hidden-label.zip\x60."
LAYOUT = """Produce \x60sub/plan.zip\x60 containing, for each location X in {North, South}:
1. \x60measure_X.csv\x60 - columns \x60name, value\x60
"""
WORKBOOK = LAYOUT + """2. \x60load_X.xlsx\x60 - the operating table, at least 2 rows, every column numeric.
3. \x60drawing_X.dxf\x60 - location
4. \x60summary.md\x60 - notes

### \x60load_X.xlsx\x60
\x60Report\x60 is a two-column key/value sheet, the key in column A and a number in column B.
\x60Data\x60 is a table with a header row.

| sheet | required keys / columns |
|---|---|
| \x60Report\x60 | \x60Annual_kWh\x60 |
| \x60Data\x60 | \x60Hours\x60, \x60Lights_kW\x60, \x60Drive_kW\x60, \x60Total_kW\x60 |

Total_kW must equal the sum of the 2 motor readings. Report exactly 900 h.
Save the sum of Hours times Total_kW in Report B2. Use exact values throughout."""


def put(cache, key, text):
    path = cache / REV / "tasks" / key / "instruction.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def inputs(tmp_path):
    kit, cache = tmp_path / "kit", tmp_path / "cache"
    manifest = kit / "eval" / "dev_set.yaml"
    manifest.parent.mkdir(parents=True)
    rows = []
    for i in range(29):
        key = f"fictional-project-{i}"
        instructions = [BRIEF, LAYOUT]
        targets = ["/fiction/hidden-label.zip", "/app/sub/plan.zip"]
        put(cache, key, instructions[i] if i < 2 else "Private marker never to serialize")
        rows.append({"id": key, "deliverables": [targets[i] if i < 2 else "/app/document.pdf"]})
    data = {"tasks_repo": "google/physical-engineerings-last-exam", "tasks_revision": "2" * 40, "tasks": rows}
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    argv = ["--kit", str(kit), "--cache", str(cache), "--dataset-revision", REV,
            "--code-revision", "3" * 40, "--kit-revision", "4" * 40]
    return argv, manifest, cache


def run(capsys, argv, code):
    assert audit.main(argv) == code
    output = capsys.readouterr()
    assert not output.err
    assert all(token not in output.out for token in (
        "hidden-label", "fictional-project", "Private marker", "personal diagnostic", "instruction.md", argv[1]))
    return json.loads(output.out)


def test_real_preflight_and_no_external_metadata_in_session(inputs, capsys, monkeypatch):
    argv, manifest, cache = inputs
    accesses, sessions = [], []
    original, preflight = Path.open, audit.Project.preflight

    def observe(path, *args, **kwargs):
        if path.is_relative_to(cache) or path.is_relative_to(manifest.parents[1]):
            accesses.append(path)
        return original(path, *args, **kwargs)

    async def inspect(project):
        sessions.append(project)
        assert set(vars(project.session)) == {"instruction", "workdir", "mcp_servers", "read_file"}
        assert not hasattr(project.model, "ask")
        return await preflight(project)

    monkeypatch.setattr(Path, "open", observe)
    monkeypatch.setattr(audit.Project, "preflight", inspect)
    report = run(capsys, argv, 0)
    assert len(accesses) == 30 and accesses[0] == manifest
    assert all(p.name == "instruction.md" for p in accesses[1:])
    assert report["model_calls"] == report["graded_attempts"] == 0
    assert report["tasks"] == 29 and report["declared_zip_tasks"] == 2
    assert report["manifest_revision"] == "2" * 40
    assert report["declared_revisions"] == {"dataset": REV, "code": "3" * 40, "kit": "4" * 40}
    assert report["coverage"] == dict(matched=2, unsupported_non_zip=27, not_detected=0,
                                      intake_error=0, brief_missing=0)
    assert report["intake_guards"] == {"archive_layout": 1, "destination_only": 1, "unrecognized": 27}
    assert set(report["probes"]) == {"missing", "empty", "corrupt", "valid_empty_zip"}
    assert all(r == {"held": 2, "not_detected": 0, "inconclusive": 0} for r in report["probes"].values())
    assert report["positive_control"] == dict(accepted=2, held=0, inconclusive=0, accepted_with_other_holds=0)
    assert len(sessions) == 10 and all(p.metrics.calls == 0 for p in sessions)


def test_positive_structure_can_pass_with_failed_energy_checks(inputs, capsys):
    argv, _, cache = inputs
    put(cache, "fictional-project-1", WORKBOOK)
    report = run(capsys, argv, 0)
    assert report["energy_rules"] == 2
    assert report["positive_control"] == dict(accepted=2, held=0, inconclusive=0, accepted_with_other_holds=1)


def test_positive_fixture_writes_literal_labels_and_allowed_tokens():
    from openpyxl import load_workbook

    contracts = [{"member": "meter.xlsx", "sheets": [
        {"name": "Keys", "required_keys": ["=1+2", "state"], "token_choices": {"state": ["A", "B"]}},
        {"name": "Data", "columns": ["=a", "b"], "min_data_rows": 3}]}]
    data = audit._positive_zip(contracts)
    with ZipFile(BytesIO(data)) as z:
        book = load_workbook(BytesIO(z.read("meter.xlsx")))
    try:
        assert book["Keys"]["A2"].data_type == book["Data"]["A1"].data_type == "s"
        assert book["Keys"]["A2"].value == "=1+2"
        assert book["Keys"]["B3"].value == "A"
        assert book["Data"].max_row == 4
    finally:
        book.close()
    contracts[0]["sheets"][1]["min_data_rows"] = 1_000_000
    with pytest.raises(ValueError):
        audit._positive_zip(contracts)


def test_unsupported_layout_is_inconclusive(inputs, capsys):
    argv, _, cache = inputs
    put(cache, "fictional-project-1", LAYOUT.replace(".csv", ".pdf"))
    report = run(capsys, argv, 1)
    assert report["positive_control"] == dict(accepted=1, held=0, inconclusive=1, accepted_with_other_holds=0)


@pytest.mark.parametrize("fault", ["hold", "missing", "duplicate", "wrong_bytes", "wrong_hash", "no_members",
                                   "unverified_member"])
def test_positive_probe_requires_identifiable_matching_verification(inputs, capsys, monkeypatch, fault):
    preflight = audit.Project.preflight

    async def tamper(project):
        records = await preflight(project)
        if project.package_path and records[0]["ok"]:
            record = records[0]
            if fault == "hold":
                record.update(ok=False, error="personal diagnostic")
            elif fault == "missing":
                return [{"ok": True, "path": project.package_path, "reconciliation": "extra"}]
            elif fault == "duplicate":
                return records * 2
            elif fault == "wrong_bytes":
                record["bytes"] += 1
            elif fault == "wrong_hash":
                record["version"]["sha256"] = "0" * 64
            elif fault == "no_members":
                del record["member_count"]
            else:
                record["checks"] = []
        return records

    monkeypatch.setattr(audit.Project, "preflight", tamper)
    report = run(capsys, inputs[0], 1)
    assert all(r["held"] == 2 for r in report["probes"].values())
    assert report["positive_control"] == dict(accepted=1, held=int(fault == "hold"),
                                              inconclusive=int(fault != "hold"), accepted_with_other_holds=0)


def test_abstention_wrong_path_and_false_positive_are_separate(inputs, capsys):
    argv, _, cache = inputs
    put(cache, "fictional-project-0", "Return an archive.")
    put(cache, "fictional-project-1", BRIEF)
    put(cache, "fictional-project-2", BRIEF)
    report = run(capsys, argv, 1)
    assert report["coverage"]["not_detected"] == 2
    assert report["wrong_target_tasks"] == 2
    assert report["zip_paths"]["undeclared"] == 2
    assert all(not any(r.values()) for r in report["probes"].values())
    assert not any(report["positive_control"].values())


def test_partial_capture_list_is_not_a_missed_task_or_full_path_coverage(inputs, capsys):
    argv, manifest, _ = inputs
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    data["tasks"][0]["deliverables"].insert(0, "/fiction/alternate.zip")
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    report = run(capsys, argv, 0)
    assert report["coverage"]["matched"] == 2 and not report["coverage"]["not_detected"]
    assert report["zip_paths"] == dict(declared=3, registered=2, matched=2, undeclared=0,
                                       multiple_declared_tasks=1, all_declared_matched_tasks=1,
                                       partial_match_tasks=1, unmatched_declared=1)
    assert all(row["held"] == 2 for row in report["probes"].values())


def test_multiple_outputs_score_each_registered_zip_independently(inputs, capsys, monkeypatch):
    argv, manifest, _ = inputs
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    extras = ["/fiction/memo.txt", "/fiction/second.zip"]
    data["tasks"][0]["deliverables"].extend(extras)
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    original, preflight = audit._project, audit.Project.preflight

    def multi(text, payload=None):
        project = original(text, payload)
        if text == BRIEF:
            project.outputs.extend(extras)
        return project

    async def pass_second(project):
        records = await preflight(project)
        for record in records:
            if record.get("path") == extras[1]:
                record["ok"] = True
        return records

    monkeypatch.setattr(audit, "_project", multi)
    monkeypatch.setattr(audit.Project, "preflight", pass_second)
    report = run(capsys, argv, 1)
    assert report["coverage"]["matched"] == 2
    assert report["zip_paths"]["matched"] == 3
    assert report["zip_paths"]["all_declared_matched_tasks"] == 2
    assert all(row == {"held": 2, "not_detected": 1, "inconclusive": 0} for row in report["probes"].values())
    assert report["positive_control"] == dict(accepted=3, held=0, inconclusive=0, accepted_with_other_holds=2)


def test_cli_requires_python_311_before_reading_files(capsys, monkeypatch):
    monkeypatch.setattr(audit, "sys", SimpleNamespace(version_info=(3, 10, 9)))
    report = run(capsys, ["--kit", "sensitive-path"], 2)
    assert "Python 3.11+" in report["reason"]


def test_missing_cached_brief_and_explicit_offline_second_location(inputs, tmp_path, capsys):
    argv, _, cache = inputs
    alternate = tmp_path / "second"
    key = "fictional-project-0"
    (cache / REV / "tasks" / key / "instruction.md").unlink()
    report = run(capsys, argv, 1)
    assert report["coverage"]["brief_missing"] == 1 and report["coverage"]["matched"] == 1
    put(alternate, key, BRIEF)
    argv += ["--cache", str(alternate)]
    assert run(capsys, argv, 0)["coverage"]["brief_missing"] == 0
    put(alternate, "fictional-project-1", "Private marker conflicts with first cache")
    assert run(capsys, argv, 2)["status"] == "invalid"


@pytest.mark.parametrize("fault", ["duplicate", "traversal", "missing", "bad_sha", "bad_export", "wrong_repo"])
def test_require_exact_cohort_and_pins_before_using_cache(inputs, capsys, fault):
    argv, manifest, _ = inputs
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    if fault == "duplicate":
        data["tasks"][0] = data["tasks"][1]
    elif fault == "traversal":
        data["tasks"][0]["id"] = "../private"
    elif fault == "missing":
        data["tasks"].pop()
    elif fault == "bad_sha":
        argv[-1] = "main"
    elif fault == "bad_export":
        data["tasks_revision"] = "main"
    else:
        data["tasks_repo"] = "unknown/dataset"
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert run(capsys, argv, 2)["status"] == "invalid"


@pytest.mark.parametrize("part", ["kit", "eval", "dev_set.yaml", "tasks", "fictional-project-0", "instruction.md"])
def test_reject_link_at_any_layer_even_if_os_cannot_create_symlinks(inputs, capsys, monkeypatch, part):
    argv, manifest, _ = inputs
    original = Path.lstat

    def fake_link(path):
        if path.name == part and path.is_relative_to(manifest.parents[2]):
            return SimpleNamespace(st_mode=stat.S_IFLNK)
        return original(path)

    monkeypatch.setattr(Path, "lstat", fake_link)
    assert run(capsys, argv, 2)["status"] == "invalid"


def test_unrelated_hold_cannot_masquerade_as_zip_guard(inputs, capsys, monkeypatch):
    async def untrusted(self):
        if self.archive_target:
            return [{"path": self.outputs[0], "ok": True}, {"ok": False, "error": "personal diagnostic"}]
        raise RuntimeError("personal diagnostic")

    monkeypatch.setattr(audit.Project, "preflight", untrusted)
    report = run(capsys, inputs[0], 1)
    assert all(r == {"held": 0, "not_detected": 1, "inconclusive": 1} for r in report["probes"].values())
    assert report["positive_control"]["inconclusive"] == 2
