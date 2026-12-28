"""Offline synthetic evidence for the workspace benchmark endpoint."""

import csv
import json
from pathlib import Path
import shutil

import pytest

from deploy import workspace_bench as bench


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "ROOT", tmp_path)
    monkeypatch.delenv("ATLAS_STUDY_REPORTS", raising=False)
    (tmp_path / "local-runs").mkdir()
    return tmp_path


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_no_private_files_required_and_official_notes_are_usable(root):
    initial = bench.dashboard()
    assert initial["commit"] is None and initial["task_count"] == 29
    assert initial["pilots"] == [] and initial["coverage"]["offline"] is None
    assert initial["matrix"]["status"] == "unavailable" and initial["matrix"]["executed"] is None
    assert initial["reports"] == {"status": "unconfigured", "conditions": []}
    (root / "research").mkdir()
    note = Path(__file__).resolve().parents[1] / "research" / "cooling-pilot.md"
    shutil.copyfile(note, root / "research" / note.name)
    row, = bench.dashboard()["pilots"]
    assert row["diagnostic"] and row["measured"] and row["score"] == 0
    assert (row["seconds"], row["calls"], row["estimated_usd"]) == (206, 12, .28364)
    assert row["revision_source"] == "reported"


def test_current_revision_accepts_detached_loose_and_packed_refs(root):
    git = root / ".git"
    (git / "refs/heads").mkdir(parents=True)
    (git / "HEAD").write_text("a" * 40)
    assert bench.dashboard()["commit"] == "a" * 40
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "packed-refs").write_text("b" * 40 + " refs/heads/main\n")
    assert bench.dashboard()["commit"] == "b" * 40
    (git / "refs/heads/main").write_text("c" * 40)
    assert bench.dashboard()["commit"] == "c" * 40
    (git / "HEAD").write_text("ref: refs/heads/../../private")
    assert bench.dashboard()["commit"] is None


def test_offline_coverage_and_preparation_never_count_as_attempts(root):
    local = root / "local-runs"
    conditions = [
        dict(condition=k, model="google-cloud/gemini-4-neon" if k.startswith("a-") else "google-cloud/gpt-oss-120b",
             variant="verified" if "verify" in k else "baseline", cap=int(k[-2:]), tasks=29,
             manifest_commit=str(i) * 40, kit_validate="pass")
        for i, k in enumerate(sorted(bench.CONDITIONS))]
    data = dict(status="prepared only", task_attempts=174, executed=0, conditions=conditions,
                source_commit="a" * 40, kit_commit="b" * 40, maximum_calls_before_grading=6032)
    matrix = local / "target-a13c43d-matrix.json"
    write(matrix, data)
    write(local / "target-a13c43d-coverage.json", {
        "type": "offline initialization and destination comparison only", "code": "a" * 40,
        "dataset": "b" * 40, "tasks": 29, "graded_attempts": 0, "model_calls": 0,
        "stats": {"with_declared_zip": 12, "exact_match": 12, "wrong_path": 0,
                  "layout_count": 1, "energy_rules": 3, "private": "secret"}})
    view = bench.dashboard()
    assert view["matrix"]["status"] == "prepared"
    assert view["matrix"]["prepared"] == view["matrix"]["validated"] == 6
    assert view["matrix"]["planned_attempts"] == 174 and view["matrix"]["executed"] == 0
    assert all("score" not in row for row in view["matrix"]["conditions"])
    assert view["coverage"]["offline"]["exact_match"] == 12
    assert view["coverage"]["attempted"] == view["coverage"]["measured"] == 0
    assert "secret" not in json.dumps(view)
    write(matrix, {**data, "executed": 1})
    assert bench.dashboard()["matrix"]["status"] == "invalid"


def test_errors_and_unmeasured_attempts_preserve_score_semantics_and_redaction(root):
    local = root / "local-runs"
    common = dict(model="openai-compatible/gpt-6.1-terra", task=bench.COOLING,
                  source_commit="a" * 40, local_data_cache_revision="f" * 40, duration_seconds=573,
                  measured=True, score=.328571, status="harness: NonZeroAgentExitCodeError",
                  api=dict(estimated_usd=2.55, prompt="secret"), protocol_actions={"secret": "secret"},
                  trial_metrics=dict(calls=41, usage_calls=40, last_http_error=402, stop_reason="error"))
    write(local / "energy-evidence.json", dict(common, condition_commit="b" * 40))
    write(local / "linked-evidence.json", dict(common, measured=False, score=0, condition_commit="c" * 40,
                                               status="harness: private secret"))
    write(local / "phase1-evidence.json", {"source_commit": "d" * 40, "trials": [
        dict(task_id=bench.COOLING, pilot_commit="e" * 40, model="openai/gpt-6.1-terra",
             status="ok", measured=True, score=0, seconds=466, estimate_usd_standard=.96,
             harness_summary=dict(calls=48, usage_calls=48, stop_reason="budget"))]})
    view = bench.dashboard()
    assert view["coverage"] == dict(attempted=3, measured=2, distinct_tasks=1, offline=None)
    clean, unmeasured, crash = view["pilots"]
    assert clean["score"] == 0 and clean["status"] == "ok"
    assert unmeasured["score"] is None and unmeasured["status"] == "harness_error"
    assert crash["measured"] and crash["diagnostic"] and crash["score"] == .328571
    assert crash["error"] == "NonZeroAgentExitCodeError (HTTP 402)"
    assert crash["revision_source"] == "cache"
    assert "secret" not in json.dumps(view)


def csv_file(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def report(folder, n):
    condition = dict(condition="private-name", model="private/model", cap=32, variant="verified", n=n,
                     source_commit="1" * 40, condition_commit="2" * 40, kit_commit="3" * 40,
                     harness_tree="4" * 64, dev_set="5" * 64, dataset_revision="6" * 40, judge="private",
                     token_budget=1000000, score=.75, calls=2, seconds=10, tokens="")
    tasks = [dict(condition="private-name", task=f"private-{i}", trial="private/path", status="ok",
                  stop="budget", token_budget=1000000, score=.75, calls=2, seconds=10, tokens="")
             for i in range(n)]
    csv_file(folder / "conditions.csv", [condition])
    csv_file(folder / "tasks.csv", tasks)
    return condition, tasks


@pytest.mark.parametrize("n,expected", [(1, "pilot"), (29, "full")])
def test_operator_reports_are_distinct_from_historical_coverage(root, monkeypatch, n, expected):
    monkeypatch.setenv("ATLAS_STUDY_REPORTS", str(root))
    assert bench.dashboard()["reports"]["status"] == "unavailable"
    report(root, n)
    view = bench.dashboard()
    assert view["reports"]["status"] == "loaded"
    row, = view["reports"]["conditions"]
    assert row["n"] == n and row["status"] == expected and row["tokens"] is None
    assert view["coverage"]["attempted"] == 0 and row["score"] == .75
    assert "private" not in json.dumps(view) and str(root) not in str(view)


@pytest.mark.parametrize("change", [
    {"status": "harness: crash"}, {"stop": "endpoint_budget"}, {"score": .1},
    {"score": "nan"}, {"calls": 33}, {"task": "private-1"}, {"token_budget": 2000000},
])
def test_bad_task_rows_block_the_entire_report(root, monkeypatch, change):
    monkeypatch.setenv("ATLAS_STUDY_REPORTS", str(root))
    _, tasks = report(root, 2)
    tasks[0].update(change)
    csv_file(root / "tasks.csv", tasks)
    assert bench.dashboard()["reports"] == {"status": "invalid", "conditions": []}


def test_malformed_oversized_and_missing_data_fail_independently(root, monkeypatch):
    monkeypatch.setenv("ATLAS_STUDY_REPORTS", str(root))
    (root / "conditions.csv").write_bytes(b"x" * 100000)
    local = root / "local-runs"
    (local / "target-a13c43d-matrix.json").write_bytes(b"{" * 140000)
    (local / "energy-evidence.json").write_bytes(b"{invalid")
    (local / "linked-evidence.json").write_text('{"score":0,"score":1}')
    result = bench.dashboard()
    assert result["reports"]["status"] == result["matrix"]["status"] == "invalid"
    assert result["pilots"] == []
