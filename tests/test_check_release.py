"""Synthetic reports only. No access to Kaggle, private runs or model endpoints."""

import csv
from hashlib import sha256
from types import SimpleNamespace

from PIL import Image
import pytest

from research import check_release as gate


SHA = "1" * 40
DRAFT = f"""Development SHA {SHA} [Atlas](https://github.com/ab-naidu/Atlas)

The dev judge was Test Judge XL.

| Model | Condition | Tasks scored | Call limit | Score |
| --- | --- | --- | --- | --- |
| Example A | Verified | 29 | 8 | 0.250 |
| Example B | Verified | 29 | 8 | 0.500 |
"""


def write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def study(tmp_path, monkeypatch):
    draft = tmp_path / "draft.md"
    draft.write_text(DRAFT, encoding="utf-8")
    for i, name in enumerate(("cover", "architecture", "score-vs-cost", "failure-breakdown")):
        Image.new("RGB", (6, 6), color=(i, 0, 0)).save(tmp_path / (name + ".png"))
    tasks = [f"synthetic-{t:02d}" for t in range(29)]
    monkeypatch.setattr(gate, "COHORT", sha256("\n".join(tasks).encode()).hexdigest())
    conditions, rows = [], []
    for i, (key, model, cap, score) in enumerate([
        ("a8", "test/example-a", 8, .25), ("b8", "test/example-b", 8, .50), ("a12", "test/example-a", 12, .75)
    ]):
        metrics = dict(token_budget=1000, calls=cap, tokens="", seconds=4, score=score)
        conditions.append(dict(condition=key, model=model, cap=cap, variant="verified", n=29,
                               source_commit=SHA, condition_commit=str(i + 2) * 40, dev_set=gate.DEV_SET,
                               harness_tree=str(i + 2) * 64, judge="test/test-judge-xl",
                               dataset_revision="6" * 40, kit_commit="7" * 40, **metrics))
        rows.extend(dict(condition=key, task=t, trial=f"jobs/{t}", stop="budget", status="ok", **metrics)
                    for t in tasks)
    steps = [dict(model="test/example-a", variant="verified", low_cap=8, high_cap=12, cost_axis="calls",
                  tasks=29, from_score=.25, to_score=.75, mean_delta=.50, from_calls=8, to_calls=12,
                  from_seconds=4, to_seconds=4, from_tokens="", to_tokens="")]
    losses = [dict(condition="a8", task=t, score=.25, primary_cause="", evidence="") for t in tasks]
    losses[0].update(primary_cause="Unit mismatch", evidence="Synthetic sheet A1")
    files = {"conditions": conditions, "tasks": rows, "scaling": steps, "failure-review": losses}

    def run(text=DRAFT):
        draft.write_text(text, encoding="utf-8")
        for name, items in files.items():
            write(tmp_path / (name + ".csv"), items)
        return gate.check(draft, SHA, tmp_path, figures=tmp_path)[1]

    return SimpleNamespace(run=run, folder=tmp_path, draft=draft, conditions=conditions, rows=rows,
                           steps=steps, losses=losses)


def test_valid_evidence_needs_no_six_condition_plan(study):
    assert study.run() == []


def test_default_head_and_missing_report(study, monkeypatch, capsys):
    monkeypatch.setattr(gate.subprocess, "check_output", lambda *a, **k: SHA + "\n")
    assert gate.main(["--writeup", str(study.draft)]) == 1
    output = capsys.readouterr().out
    assert "--study" in output and "40-character" not in output
    assert "score-vs-cost.png" in output and "failure-breakdown.png" in output
    assert "test-judge" not in output and str(study.folder) not in output


def test_cli_rejects_partial_pilots_and_sanitizes_errors(study, capsys):
    for c in study.conditions:
        c["n"] = 1
    study.rows[:] = study.rows[::29]
    study.rows[0]["trial"] = "private/path"
    study.run()
    assert gate.main(["--writeup", str(study.draft), "--study", str(study.folder), "--sha", SHA]) == 1
    output = capsys.readouterr().out
    assert "29-task" in output and "private" not in output and str(study.folder) not in output


@pytest.mark.parametrize("field,value", [
    ("source_commit", "not-a-sha"), ("judge", ""), ("judge", "other"), ("model", "different/example-a"),
    ("dev_set", "a" * 64), ("score", .8), ("n", 28),
])
def test_inconsistent_summary_fails_closed(study, field, value):
    study.conditions[1][field] = value
    assert study.run()


@pytest.mark.parametrize("field,value", [
    ("status", "harness_error"), ("score", "nan"), ("trial", ""), ("trial", "jobs/synthetic-01"),
    ("task", "other"), ("stop", "endpoint_budget"), ("calls", 40),
])
def test_unusable_trials_rejected(study, field, value):
    study.rows[0][field] = value
    assert study.run()


def test_exact_public_task_set_required_even_with_29_matching_rows(study):
    for row in study.rows[::29]:
        row["task"] = "substitute"
    study.losses[0]["task"] = "substitute"
    assert study.run()


def test_unrelated_revision_fails_and_artifact_only_revision_allowed(study, monkeypatch):
    for c in study.conditions:
        c["source_commit"] = "a" * 40
    changes = [b"unexpected change"]

    def diff(command, **kwargs):
        assert command[:4] == ["git", "--no-replace-objects", "diff", "--raw"]
        assert command[-3:] == ["--", ".", ":(exclude)artifacts/"]
        assert kwargs["env"]["GIT_NO_LAZY_FETCH"] == "1"
        return changes[0]

    monkeypatch.setattr(gate.subprocess, "check_output", diff)
    assert any("local-to-sponsored" in detail for detail in study.run())
    changes[0] = b""
    assert study.run() == []


BASE = b'name: test\ninstall: install\nserve: run\nenv:\n  PLE_MAX_CALLS: "8"\n'
LOCAL = BASE + b"model_api: openai-compatible/example-a\nmodel_base_url: https://llm.example.org/v1\n"
TARGET = BASE + b"model_api: google-cloud/gemini-4-neon\n"
DIFF = b":100644 100644 " + b"1" * 40 + b" " + b"2" * 40 + b" M\0submission.yaml\0"


def switch(monkeypatch, *, old=LOCAL, new=TARGET, diff=DIFF, model="openai-compatible/example-a"):
    def git(*args):
        if args[0] == "diff":
            return diff
        assert args[0] == "cat-file"
        data = {"1" * 40: old, "2" * 40: new}[args[2]]
        return str(len(data)).encode() if args[1] == "-s" else data

    monkeypatch.setattr(gate, "_git", git)
    return gate._related(SHA, {"row": dict(condition_commit="2" * 40, source_commit="3" * 40, model=model)})


def test_permit_only_the_local_to_sponsored_switch(monkeypatch):
    assert switch(monkeypatch)
    assert switch(monkeypatch, model="openai/example-a", old=BASE + b"model_api: openai/example-a\n")
    assert switch(monkeypatch, new=TARGET.replace(b"gemini-4-neon", b"gemini-helium"))
    assert switch(monkeypatch, new=TARGET.replace(b'"8"', b"'8'"))


@pytest.mark.parametrize("change", [
    dict(diff=DIFF + DIFF.replace(b"submission.yaml", b"serve.py")),
    dict(diff=DIFF.replace(b"100644 100644", b"100644 100755")),
    dict(diff=DIFF.replace(b"submission.yaml", b"folder/submission.yaml")),
    dict(model="openai-compatible/other"),
    dict(model="google-cloud/gpt-oss-120b", old=BASE + b"model_api: google-cloud/gpt-oss-120b\n"),
    dict(new=TARGET.replace(b"gemini-4-neon", b"unknown")),
    dict(new=TARGET.replace(b"google-cloud", b"openai")),
    dict(new=TARGET.replace(b'"8"', b'"16"')),
    dict(new=TARGET.replace(b'"8"', b'8')),
    dict(new=TARGET.replace(b"run", b"other")),
    dict(new=TARGET.replace(b"install: install", b"install: other")),
    dict(new=TARGET + b"serve: run\n"),
    dict(new=TARGET + b"model_base_url: https://other.invalid/v1\n"),
    dict(new=TARGET + b"env: {X: changed}\n"),
    dict(new=b"invalid: [yaml"),
])
def test_disallow_other_harness_changes(monkeypatch, change):
    assert not switch(monkeypatch, **change)


@pytest.mark.parametrize("field,value", [
    ("tasks", 1), ("low_cap", 12), ("from_calls", 3), ("to_score", .2),
    ("mean_delta", 0), ("cost_axis", "tokens"), ("model", "wrong"),
])
def test_scaling_must_match_measured_cost_and_scores(study, field, value):
    study.steps[0][field] = value
    assert gate.SCALING_TODO in study.run()


@pytest.mark.parametrize("field,value", [
    ("condition", "a12"), ("task", "synthetic-01"), ("score", 1), ("evidence", ""), ("primary_cause", ""),
])
def test_failure_review_must_cover_cohort_and_include_evidence(study, field, value):
    study.losses[0][field] = value
    assert gate.FAILURE_TODO in study.run()


def test_draft_must_identify_release_judge_and_two_measured_model_scores(study):
    assert study.run(DRAFT.replace(SHA, "b" * 40) + "\n" + SHA)
    assert study.run(DRAFT.replace("https://github.com/ab-naidu/Atlas", "https://github.com/ab-naidu/Atlas-other"))
    assert gate.MODEL_TODO in study.run(DRAFT.replace("0.250", "Pending"))
    assert gate.MODEL_TODO in study.run(DRAFT.replace("0.500", "0.600"))
    assert gate.MODEL_TODO in study.run(DRAFT.replace("29", "1"))
    assert gate.JUDGE_TODO in study.run(DRAFT.replace("Test Judge XL", "another model"))
    boundary = DRAFT + " word" * (1999 - len(DRAFT.split()))
    assert not study.run(boundary)
    assert study.run(boundary + " word")


def test_distinct_pngs_required(study):
    chart = study.folder / "score-vs-cost.png"
    chart.write_bytes((study.folder / "architecture.png").read_bytes())
    assert any("score-vs-cost.png" in issue for issue in study.run())
    chart.write_bytes(b"missing image")
    assert study.run()
    chart.unlink()
    assert study.run()
