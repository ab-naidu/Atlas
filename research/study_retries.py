"""Read one full live PLE condition followed by missing-task retries, without edits.

Every folder must contain its own study.json and the kit's untouched run/.
Reuse the original entry for each retry. Only study.json's selected IDs change.
Never import the computed view as a kit run or use it to generate artifacts.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path, PureWindowsPath

if __package__:
    from . import study
else:  # python research/study.py
    import study


_UNMEASURED = {
    "image", "no trial", "not run", "harbor failed", "task error",
    "evaluator", "not started", "no reward", "checks failed", "grader failed",
}


def evidence_root(folder, retries=()):
    """Resolve returned trial and graded_by paths relative to this directory."""
    return Path(os.path.commonpath([Path(p).resolve().parent for p in (folder, *retries)]))


def _ids(values, label):
    if (not isinstance(values, list)
            or any(not isinstance(v, str) or not v.strip() for v in values)
            or len(values) != len(set(values))):
        raise ValueError(f"invalid or duplicate {label} IDs")
    return set(values)


def _path(run, value, root, seen):
    """Reject paths pointing outside a run, including Windows paths on Linux."""
    if (not isinstance(value, str) or not value.strip() or "\\" in value
            or PureWindowsPath(value).anchor or ".." in Path(value).parts):
        raise ValueError("missing or unsafe trial path")
    path = (run / value).resolve()
    if run not in path.parents or not path.is_dir() or path in seen:
        raise ValueError("missing, unsafe or reused trial path")
    seen.add(path)
    return path.relative_to(root).as_posix()


def _check_missing(row, saved):
    # The kit displays a zero in its summary even when there was no measurement.
    # In that case the export's normalized reward is null, never a measured zero.
    if (row.get("measured") is not False or type(row.get("score")) not in (float, int)
            or row["score"] != 0 or row.get("reward") is not None or row.get("kind") not in _UNMEASURED
            or not row.get("status") or row.get("artifact") or row.get("claimed") is not None
            or saved.get("measured") is not False or saved.get("reward") is not None
            or saved.get("trial") != (row.get("trial") or None)
            or saved.get("ended") != row["status"]):
        raise ValueError(f"{row['id']}: unmeasured result and export disagree")
    if row["kind"] == "grader failed":
        raise ValueError(f"{row['id']}: use the kit's --regrade before retrying missing tasks")


def _measured_row(run, row, meta, root, seen):
    """Use the same outcome and usage checks as study.read_condition."""
    trial = _path(run, row.get("trial"), root, seen)
    study.check_ending(row)
    grade = row.get("graded_by", "")
    if grade:
        grade = _path(run, grade, root, seen)
    log = run / row["trial"] / "agent/serve.log"
    if log.resolve() != log:
        raise ValueError(f"{row['id']}: linked trial log")
    seconds = row.get("seconds")
    if seconds is not None and (type(seconds) not in (int, float)
                                or not math.isfinite(seconds) or seconds < 0):
        raise ValueError(f"{row['id']}: invalid runtime")
    metrics = study.telemetry(run, row, meta)
    calls = metrics["calls"]
    full_usage = calls > 0 and calls == metrics["usage_calls"] and row.get("tokens")
    return {
        "domain": meta.get("domains", {}).get(row["id"], ""),
        "grading": meta.get("grading", {}).get(row["id"], ""),
        "score": row["score"], "seconds": seconds,
        "tokens": metrics["prompt_tokens"] + metrics["completion_tokens"] if full_usage else None,
        "token_budget": metrics["token_budget"], "calls": calls,
        "checks": metrics["checks"], "repairs": metrics["repairs"],
        "stop": metrics["stop_reason"], "status": row["status"],
        "trial": trial, "graded_by": grade,
    }


def _read_batch(folder, meta, pending, expected, root, seen):
    run = folder / "run"
    for path in (run, run / "results.json", run / "export.json"):
        if path.resolve() != path:
            raise ValueError(f"{folder}: linked run or evidence file")
    official = study.load(run / "results.json")
    controls = (official.get("tasks_revision"), official.get("judge_model"))
    if (official.get("tasks_dir") is not None or not all(isinstance(v, str) and v.strip() for v in controls)
            or expected is not None and controls != expected):
        raise ValueError(f"{folder}: missing or different dataset revision or judge model")
    if official.get("model") != meta["model"] or official.get("artifacts"):
        raise ValueError(f"{folder}: expected a live run of the prepared model")
    rows = official["tasks"]
    if _ids([row["id"] for row in rows], "result") != pending:
        raise ValueError(f"{folder}: expected exactly the pending task IDs")
    scores = study.measured_scores(official)
    missing = pending - scores.keys()
    complete = not missing
    if (_ids(official.get("unmeasured"), "unmeasured") != missing
            or official.get("complete") is not complete):
        raise ValueError(f"{folder}: inconsistent completion or unmeasured flags")

    # validate_export verifies provenance and the entire export ID set against
    # meta.selected. It expects scores only for the rows passed in official.
    measured = [row for row in rows if row.get("measured") is True]
    study.validate_export(folder, meta, {**official, "tasks": measured})
    if missing:
        exports = {r["task"]: r for r in study.load(run / "export.json")["rows"]}
        for row in rows:
            if row["id"] in missing:
                _check_missing(row, exports[row["id"]])
    records = {row["id"]: _measured_row(run, row, meta, root, seen) for row in measured}
    return controls, records, missing


def read_recovered_condition(folder, retries=()):
    """Return a study condition for all 29 tasks, keeping the first measurement.

    Supply original and retry condition folders in execution order. The result
    has study.read_condition's shape, with paths relative to evidence_root().
    A judge failure needs --regrade in the original run, not a new agent trial.
    This function never changes a kit record or computes a result for a gap.
    """
    folders = [Path(p).resolve() for p in (folder, *retries)]
    if len(folders) != len(set(folders)):
        raise ValueError("each run folder may be used only once")
    root = evidence_root(folders[0], folders[1:])
    manifests = [p / "study.json" for p in folders]
    if any(p.resolve() != p for p in manifests):
        raise ValueError("linked study metadata")
    first = study.load(manifests[0])
    pending = _ids(first["cohort"], "cohort")
    if (len(pending) != 29 or first.get("variant") not in ("baseline", "verified")
            or any(not isinstance(first.get(k), str) or not first[k].strip()
                   for k in ("model", "submission", "tasks_repo"))
            or type(first.get("cap")) is not int or not 1 <= first["cap"] <= 256):
        raise ValueError("expected a valid full 29-task study configuration")
    controls, tasks, seen = None, {}, set()
    config = json.dumps(first, sort_keys=True, allow_nan=False)
    for path, manifest in zip(folders, manifests):
        meta = first if path == folders[0] else study.load(manifest)
        if not pending or _ids(meta["selected"], "selected") != pending:
            raise ValueError(f"{path}: select exactly the remaining unmeasured IDs")
        # JSON distinguishes true from 1, and integer limits from floats.
        original_selection = {**meta, "selected": first["selected"]}
        if json.dumps(original_selection, sort_keys=True, allow_nan=False) != config:
            raise ValueError(f"{path}: study controls differ from the original condition")
        controls, records, pending = _read_batch(path, meta, pending, controls, root, seen)
        tasks.update(records)
    if pending:
        raise ValueError(f"unmeasured tasks remain: {', '.join(sorted(pending))}")
    if len({r["token_budget"] for r in tasks.values()}) != 1:
        raise ValueError("inconsistent runtime token budgets across runs")
    revision, judge = controls
    return {**first, "name": folders[0].name, "tasks": tasks, "judge": judge, "revision": revision}
