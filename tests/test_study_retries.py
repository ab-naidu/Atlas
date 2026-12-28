"""Synthetic PLE records only. No Docker, model or real study folders."""

import json
from pathlib import Path

import pytest

from research import study
from research.study_retries import evidence_root, read_recovered_condition


IDS = [f"case-{i:02}" for i in range(29)]


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def batch(folder, selected, missing=(), score=0.0):
    run = folder / "run"
    run.mkdir(parents=True)
    meta = dict(model="example/model", variant="verified", cap=8, selected=selected, cohort=IDS,
                source_commit="a"*40, kit_commit="b"*40, condition_commit="c"*40,
                submission="fixture", dev_set="d"*64, tasks_repo="example/fixture",
                turn_settings={"PLE_TEXT_ONLY": "1"}, harness_tree="f"*64,
                grading={k: "checks" for k in IDS}, domains={k: "example" for k in IDS})
    save(folder / "study.json", meta)
    rows, exports = [], []
    for k in selected:
        if k in missing:
            row = dict(id=k, score=0.0, reward=None, measured=False, trial="", graded_by="",
                       status="build failed; rerun to build it again", kind="image")
        else:
            agent = run / k / "agent"
            agent.mkdir(parents=True)
            metrics = dict(model="model", variant="verified", max_calls=8, calls=3, usage_calls=3,
                           prompt_tokens=100, completion_tokens=6, checks=2, repairs=1,
                           stop_reason="budget", token_budget=10000)
            (agent / "serve.log").write_text("PLE_METRICS " + json.dumps(metrics), encoding="utf-8")
            row = dict(id=k, score=score, reward=score, measured=True, seconds=5.5, trial=k,
                       tokens={"input": 100, "output": 6}, kind="ok", status="ok", graded_by="")
        rows.append(row)
        exports.append(dict(task=k, trial=row["trial"] or None, measured=row["measured"],
                            reward=row["reward"], ended=row["status"]))
    save(run / "results.json", dict(model=meta["model"], complete=not missing, unmeasured=list(missing),
                                    judge_model="test-judge", tasks_revision="e"*40,
                                    tasks_repo=meta["tasks_repo"], submission="fixture", tasks=rows))
    save(run / "export.json", dict(harness=dict(name="fixture", model_api=meta["model"], tree="f"*64,
                                                dirty=False, commit=meta["condition_commit"]),
                                   dev_set=meta["dev_set"], rows=exports))
    return folder


def edit(folder, name, keys, value):
    path = folder / name
    obj = study.load(path)
    target = obj
    for key in keys[:-1]:
        target = target[key]
    target[keys[-1]] = value
    save(path, obj)


def adjust_metric(folder, key, value):
    path = folder / "run" / IDS[-1] / "agent/serve.log"
    metrics = json.loads(path.read_text().split("PLE_METRICS ")[1])
    metrics[key] = value
    path.write_text("PLE_METRICS " + json.dumps(metrics), encoding="utf-8")


@pytest.fixture
def pair(tmp_path):
    return (batch(tmp_path / "full", IDS, IDS[-1:]),
            batch(tmp_path / "retry", IDS[-1:], score=.5))


def test_multiple_retries_are_read_only_and_preserve_zero_and_origins(tmp_path):
    folder = batch(tmp_path / "full", IDS, IDS[-2:])
    r1 = batch(tmp_path / "fixes" / "first", IDS[-2:], IDS[-1:], .25)
    r2 = batch(tmp_path / "fixes" / "second", IDS[-1:], score=.5)
    adjust_metric(r2, "usage_calls", 2)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    condition = read_recovered_condition(folder, [r1, r2])
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    root = evidence_root(folder, [r1, r2])
    assert root == tmp_path.resolve()
    assert condition["name"] == "full"
    rows = condition["tasks"]
    assert list(rows) == IDS
    assert [v["score"] for v in rows.values()] == [0.0] * 27 + [.25, .5]
    assert rows[IDS[-1]]["tokens"] is None
    assert rows[IDS[0]]["tokens"] == 106
    for k, row in rows.items():
        origin = r1 if k == IDS[-2] else r2 if k == IDS[-1] else folder
        assert not Path(row["trial"]).is_absolute()
        assert root / row["trial"] == origin.resolve() / "run" / k
    assert len({r["trial"] for r in rows.values()}) == 29


def test_complete_matches_standard_reader_except_for_trial_root(tmp_path):
    full = batch(tmp_path / "full", IDS)
    expected = study.read_condition(full, False)
    for r in expected["tasks"].values():
        r["trial"] = "full/run/" + r["trial"]
    assert read_recovered_condition(full) == expected
    with pytest.raises(ValueError, match="remaining unmeasured"):
        read_recovered_condition(full, [batch(tmp_path / "again", IDS, score=1)])


def test_requires_full_start_exact_retries_and_complete_finish(tmp_path):
    full = batch(tmp_path / "full", IDS, IDS[-2:])
    with pytest.raises(ValueError, match="unmeasured tasks remain"):
        read_recovered_condition(full)
    with pytest.raises(ValueError, match="used only once"):
        read_recovered_condition(full, [full])
    subset = batch(tmp_path / "one", IDS[-1:], score=1)
    with pytest.raises(ValueError, match="remaining unmeasured"):
        read_recovered_condition(subset)
    with pytest.raises(ValueError, match="remaining unmeasured"):
        read_recovered_condition(full, [subset])
    with pytest.raises(ValueError, match="remaining unmeasured"):
        read_recovered_condition(full, [batch(tmp_path / "replace-zero", IDS[-3:], score=1)])
    with pytest.raises(ValueError, match="unmeasured tasks remain"):
        read_recovered_condition(full, [batch(tmp_path / "short", IDS[-2:], IDS[-1:])])


@pytest.mark.parametrize("where,keys,value", [
    ("study.json", ["source_commit"], "d"*40),
    ("study.json", ["kit_commit"], "d"*40),
    ("study.json", ["condition_commit"], "d"*40),
    ("study.json", ["harness_tree"], "b"*64),
    ("study.json", ["turn_settings"], {}),
    ("study.json", ["cap"], 12),
    ("study.json", ["cap"], 8.0),
    ("study.json", ["variant"], "baseline"),
    ("study.json", ["selected"], [IDS[-1], IDS[-1]]),
    ("run/results.json", ["judge_model"], "other"),
    ("run/results.json", ["tasks_revision"], "f"*40),
    ("run/results.json", ["tasks_dir"], "/unverified"),
    ("run/results.json", ["artifacts"], True),
    ("run/results.json", ["model"], "other"),
    ("run/results.json", ["tasks", 0, "id"], IDS[0]),
    ("run/results.json", ["tasks", 0, "kind"], "harness"),
    ("run/results.json", ["tasks", 0, "seconds"], -3),
    ("run/results.json", ["tasks", 0, "tokens", "input"], 123),
    ("run/export.json", ["harness", "dirty"], True),
    ("run/export.json", ["harness", "commit"], "a"*40),
    ("run/export.json", ["rows", 0, "reward"], 1.0),
])
def test_rejects_retry_mismatch(pair, where, keys, value):
    full, retry = pair
    edit(retry, where, keys, value)
    with pytest.raises(ValueError):
        read_recovered_condition(full, [retry])


@pytest.mark.parametrize("where,keys,value", [
    ("study.json", ["cohort"], IDS[:-1]),
    ("run/results.json", ["unmeasured"], []),
    ("run/results.json", ["complete"], True),
    ("run/results.json", ["tasks", 0, "kind"], "harness"),
    ("run/results.json", ["tasks", -1, "kind"], "grader failed"),
    ("run/results.json", ["tasks", -1, "kind"], "unrecognized"),
    ("run/results.json", ["tasks", -1, "score"], False),
    ("run/results.json", ["tasks", -1, "score"], .5),
    ("run/export.json", ["rows", -1, "measured"], True),
    ("run/export.json", ["rows", -1, "reward"], 0),
    ("run/export.json", ["rows", 0, "reward"], 1),
    ("run/export.json", ["rows", -1, "ended"], "ok"),
    ("run/export.json", ["harness", "dirty"], True),
])
def test_rejects_inconsistent_initial_evidence(pair, where, keys, value):
    full, retry = pair
    edit(full, where, keys, value)
    with pytest.raises(ValueError):
        read_recovered_condition(full, [retry])


@pytest.mark.parametrize("metric,value", [
    ("token_budget", 12345), ("max_calls", 9), ("stop_reason", "error"), ("last_http_error", 402)
])
def test_rejects_inconsistent_runtime_and_endpoint_errors(pair, metric, value):
    full, retry = pair
    adjust_metric(retry, metric, value)
    with pytest.raises(ValueError):
        read_recovered_condition(full, [retry])


@pytest.mark.parametrize("value", [IDS[0], "C:/test", "../trial", r"..\trial", "/trial"])
def test_rejects_duplicate_and_unsafe_trial_paths(pair, value):
    full, retry = pair
    for file, kind in (("run/results.json", "tasks"), ("run/export.json", "rows")):
        edit(full, file, [kind, 1, "trial"], value)
    with pytest.raises(ValueError, match="trial path"):
        read_recovered_condition(full, [retry])


def test_keeps_valid_in_run_grader_replay_distinct_from_new_attempt(pair):
    full, retry = pair
    edit(retry, "run/results.json", ["tasks", 0, "graded_by"], "regrade/trial")
    edit(retry, "run/results.json", ["tasks", 0, "status"], study.REGRADED)
    edit(retry, "run/export.json", ["rows", 0, "ended"], study.REGRADED)
    with pytest.raises(ValueError, match="trial path"):
        read_recovered_condition(full, [retry])
    (retry / "run/regrade/trial").mkdir(parents=True)
    row = read_recovered_condition(full, [retry])["tasks"][IDS[-1]]
    assert row["graded_by"] == "retry/run/regrade/trial"
    assert row["trial"] == "retry/run/" + IDS[-1]


def test_cannot_replace_a_measured_task_using_a_retry_grader_replay(pair):
    full, retry = pair
    edit(retry, "run/results.json", ["tasks", 0, "id"], IDS[0])
    edit(retry, "run/results.json", ["tasks", 0, "graded_by"], "regrade/trial")
    edit(retry, "run/results.json", ["tasks", 0, "status"], study.REGRADED)
    edit(retry, "run/export.json", ["rows", 0, "task"], IDS[0])
    edit(retry, "run/export.json", ["rows", 0, "ended"], study.REGRADED)
    (retry / "run/regrade/trial").mkdir(parents=True)
    with pytest.raises(ValueError, match="pending task IDs"):
        read_recovered_condition(full, [retry])


def test_unfinished_retry_with_no_new_measurements_does_not_hide_provenance(pair, tmp_path):
    full, retry = pair
    middle = batch(tmp_path / "failed-again", IDS[-1:], IDS[-1:])
    assert len(read_recovered_condition(full, [middle, retry])["tasks"]) == 29
    edit(middle, "run/export.json", ["harness", "tree"], "c" * 64)
    with pytest.raises(ValueError, match="tree"):
        read_recovered_condition(full, [middle, retry])


def test_report_conditions_preserves_measurements_including_zero(tmp_path):
    from argparse import Namespace

    original = batch(tmp_path / "one", IDS, [IDS[-1]])
    retry = batch(tmp_path / "two", [IDS[-1]], score=0.6)
    args = Namespace(conditions=[original], pilot=False, retry=[("one", str(retry))])
    rows = study.report_conditions(args)[0]["tasks"]
    assert sum(r["score"] == 0 for r in rows.values()) == 28
    assert rows[IDS[-1]]["score"] == 0.6
    args.pilot = True
    with pytest.raises(ValueError, match="named full condition"):
        study.report_conditions(args)
    args.pilot = False
    args.retry = [("typo", str(retry))]
    with pytest.raises(ValueError, match="named full condition"):
        study.report_conditions(args)
