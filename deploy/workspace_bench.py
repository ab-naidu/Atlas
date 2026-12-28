"""Bounded, read-only benchmark summaries for the local workspace.

Historical single-task diagnostics, offline coverage, prepared conditions and
operator exports have different denominators. Never merge or extrapolate them.
Only IDs on the public allowlist leave this adapter. File paths, raw failures,
user labels, judge IDs, prompts and traces stay private.
"""

import csv
from io import StringIO
import math
import os
from pathlib import Path
import re
from statistics import mean

from deploy.history import decode


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = "41836f9"
AUTHORING = "747b74d"
TASK_COUNT = 29
COOLING = "heat-rejection-life-cycle-cost"
CONDITIONS = {"a-base32", "a-verify32", "a-verify16", "a-verify64", "b-base32", "b-verify32"}
MODELS = {"google-cloud/gemini-4-neon", "google-cloud/gpt-oss-120b", "openai-compatible/gpt-oss-120b",
          "openai/gpt-6.1-terra", "openai-compatible/gpt-6.1-terra", "openai-compatible/gpt-6.2-sol"}
STOPS = {"finished", "checkpoint", "budget", "token_budget", "review_budget", "deadline",
         "invalid_turns", "unresolved_brief"}
INVALID = (ValueError, TypeError, AttributeError, KeyError, IndexError, ArithmeticError, RecursionError, csv.Error)


def _require(ok):
    if not ok:
        raise ValueError("Incomplete benchmark evidence")


def _read(path, limit=131072):
    # Resolve only explicit filenames. Avoid opening links, devices or pipes.
    _require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file())
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit)
    return data


def _sha(text, length=40):
    _require(isinstance(text, str) and re.fullmatch(f"[a-f0-9]{{{length}}}", text))
    return text


def _number(value, high=10**12, *, integer=False):
    _require(type(value) in (int, float) and 0 <= value <= high and (not integer or type(value) is int))
    return value


def _head():
    git = ROOT / ".git"
    head = _read(git / "HEAD", 512).decode("ascii").strip()
    if not head.startswith("ref: "):
        return _sha(head)
    ref = head[5:]
    _require(re.fullmatch(r"refs/heads/[a-zA-Z0-9_./-]{1,200}", ref) and ".." not in ref)
    try:
        return _sha(_read(git / ref, 128).decode("ascii").strip())
    except FileNotFoundError:
        for line in _read(git / "packed-refs", 524288).decode().splitlines():
            if line[41:] == ref and line[40:41] == " ":
                return _sha(line[:40])
    return None


def _snapshot(suffix):
    # Check known snapshots newest first. Do not glob private experiment roots.
    try:
        return decode(_read(ROOT / "research" / "evidence" / f"{EVIDENCE}-{suffix}.json"))
    except FileNotFoundError:
        pass
    for prefix in ("target-a13c43d", "target-f770f70"):
        try:
            return decode(_read(ROOT / "local-runs" / f"{prefix}-{suffix}.json"))
        except FileNotFoundError:
            continue
    raise FileNotFoundError


def _matrix():
    result = dict(status="unavailable", source_commit=None, kit_commit=None, prepared=0, validated=0,
                  planned_attempts=None, executed=None, max_calls=None, conditions=[])
    try:
        data = _snapshot("matrix")
        _require(data["status"] == "prepared only" and _number(data["executed"], 0, integer=True) == 0)
        rows = []
        for item in data["conditions"]:
            key = item["condition"]
            _require(key in CONDITIONS and item["model"] in MODELS and item["kit_validate"] in ("pass", "fail"))
            _require(item["variant"] == ("baseline" if "-base" in key else "verified"))
            _require(_number(item["cap"], 256, integer=True) == int(key[-2:]))
            _require(_number(item["tasks"], TASK_COUNT, integer=True) == TASK_COUNT)
            rows.append(dict(condition=key, model=item["model"], variant=item["variant"], cap=item["cap"],
                             tasks=TASK_COUNT, kit_validate=item["kit_validate"], status="prepared",
                             manifest_commit=_sha(item["manifest_commit"])))
        _require(len(rows) == len(CONDITIONS) and {r["condition"] for r in rows} == CONDITIONS)
        _require(data["task_attempts"] == TASK_COUNT * len(rows)
                 and data["maximum_calls_before_grading"] == sum(r["cap"] * TASK_COUNT for r in rows))
        grading = data.get("grading_per_condition")
        if grading is not None:
            counts = {k: _number(grading[k], TASK_COUNT, integer=True)
                      for k in ("checks", "checks-judge", "rubric")}
            _require(sum(counts.values()) == TASK_COUNT)
            result["grading"] = counts
        result.update(status="prepared", source_commit=_sha(data["source_commit"]), kit_commit=_sha(data["kit_commit"]),
                      prepared=len(rows), validated=sum(r["kit_validate"] == "pass" for r in rows),
                      planned_attempts=data["task_attempts"], executed=0,
                      max_calls=data["maximum_calls_before_grading"], conditions=rows)
    except OSError:
        pass
    except INVALID:
        result["status"] = "invalid"
    return result


def _offline():
    try:
        audit = decode(_read(ROOT / "research" / "evidence" / f"{AUTHORING}-audit.json"))
    except FileNotFoundError:
        try:
            audit = _snapshot("audit")
        except FileNotFoundError:
            return _legacy_offline()
    else:
        _require(_sha(audit["declared_revisions"]["code"]).startswith(AUTHORING))
        _require("positive_control" in audit)
    _require(audit["type"] == "offline synthetic ZIP guard audit" and audit["status"] == "complete")
    _require(_number(audit["tasks"], TASK_COUNT, integer=True) == TASK_COUNT)
    for field in ("model_calls", "graded_attempts", "wrong_target_tasks"):
        _number(audit[field], 0, integer=True)
    for field in ("not_detected", "brief_missing", "intake_error"):
        _number(audit["coverage"][field], 0, integer=True)
    count = _number(audit["declared_zip_tasks"], TASK_COUNT, integer=True)
    _require(0 < count == _number(audit["coverage"]["matched"], TASK_COUNT, integer=True))
    paths = {k: _number(audit["zip_paths"][k], 1000, integer=True) for k in (
        "declared", "registered", "matched", "undeclared", "unmatched_declared",
        "all_declared_matched_tasks", "partial_match_tasks", "multiple_declared_tasks")}
    _require(paths["declared"] == paths["matched"] + paths["unmatched_declared"]
             and paths["registered"] == paths["matched"] >= count and not paths["undeclared"]
             and paths["all_declared_matched_tasks"] + paths["partial_match_tasks"] == count
             and paths["partial_match_tasks"] <= paths["multiple_declared_tasks"] <= count
             and paths["partial_match_tasks"] <= paths["unmatched_declared"])
    holds = {}
    for case in ("missing", "empty", "corrupt", "valid_empty_zip"):
        row = audit["probes"][case]
        holds[case] = _number(row["held"], paths["matched"], integer=True)
        _require(holds[case] == paths["matched"])
        for field in ("inconclusive", "not_detected"):
            _number(row[field], 0, integer=True)
    pins = audit["declared_revisions"]
    controls = None
    if "positive_control" in audit:
        controls = {k: _number(audit["positive_control"][k], paths["matched"], integer=True)
                    for k in ("accepted", "held", "inconclusive", "accepted_with_other_holds")}
        _require(controls["accepted"] == paths["matched"] and not controls["held"]
                 and not controls["inconclusive"])
    return dict(tasks=TASK_COUNT, source_commit=_sha(pins["code"]), revision=_sha(pins["dataset"]),
                kit_commit=_sha(pins["kit"]), graded_attempts=0, model_calls=0,
                with_declared_zip=count, zip_paths=paths, holds=holds, positive=controls)


def _legacy_offline():
    data = _snapshot("coverage")
    _require(data["type"] == "offline initialization and destination comparison only")
    _require(_number(data["tasks"], TASK_COUNT, integer=True) == TASK_COUNT)
    _require(_number(data["graded_attempts"], 0, integer=True) == _number(data["model_calls"], 0, integer=True))
    stats = {k: _number(data["stats"][k], TASK_COUNT, integer=True)
             for k in ("with_declared_zip", "exact_match", "wrong_path", "layout_count", "energy_rules")}
    _require(stats["exact_match"] + stats["wrong_path"] <= stats["with_declared_zip"])
    return dict(tasks=TASK_COUNT, source_commit=_sha(data["code"]), revision=_sha(data["dataset"]),
                graded_attempts=0, model_calls=0, **stats)


def _pilot(row, source, condition, metrics, cost, reported=None, cache=None, http=None):
    _require(row["model"] in MODELS and row.get("task", row.get("task_id")) == COOLING)
    measured = row["measured"]
    _require(type(measured) is bool)
    calls = _number(metrics["calls"], 256, integer=True)
    used = _number(metrics["usage_calls"], calls, integer=True)
    status = "ok" if row["status"] == "ok" else "other"
    error = None if status == "ok" else "Unconfirmed run ending"
    if row["status"].startswith("harness:"):
        status, error = "harness_error", "Harness failure"
        if row["status"] == "harness: NonZeroAgentExitCodeError":
            error = "NonZeroAgentExitCodeError"
        if http in (400, 402, 403, 408, 429, 500, 502, 503, 504):
            error += f" (HTTP {int(http)})"
    stop = metrics.get("stop_reason")
    return dict(task=COOLING, source_commit=_sha(source), condition_commit=_sha(condition), model=row["model"],
                status=status, error=error, measured=measured, score=_number(row["score"], 1) if measured else None,
                seconds=_number(row.get("seconds", row.get("duration_seconds"))), calls=calls, usage_calls=used,
                estimated_usd=_number(cost) if cost is not None else None,
                stop=stop if stop in STOPS | {"error", "model_refusal", "endpoint_budget"} else None,
                revision=_sha(reported or cache) if reported or cache else None,
                revision_source="reported" if reported else "cache" if cache else "unknown", diagnostic=True)


def _public_pilot():
    # Published run notes contain the configuration and estimate, which the
    # official results alone do not record. The latter are optional in a clone.
    text = _read(ROOT / "research" / "cooling-pilot.md").decode("utf-8")

    def field(pattern):
        match = re.search(pattern, text)
        _require(match)
        return match[1]

    _require(COOLING in text and "result measured and the run status OK" in text)
    score = float(field(r"earned \*\*([0-9.]+) out of 1\.000\*\*"))
    seconds = int(field(r"Official trial duration \| (\d+) seconds"))
    model = field(r"The pilot used .([\w./-]+). at the default service tier")
    counts = re.search(r"Model requests with reported usage \| (\d+) of (\d+)", text)
    _require(counts)
    source = field(r"base commit \| .([0-9a-f]{40})")
    condition = field(r"pilot commit with spending guard \| .([0-9a-f]{40})")
    revision = field(r"Public dataset revision \| .([0-9a-f]{40})")
    cost = float(field(r"estimated charge is \*\*US\$([0-9.]+)"))
    try:
        official = decode(_read(ROOT / "local-runs" / "cooling-pilot-results.json"))
        task, = official["tasks"]
        _require(official["model"] == model and official["tasks_revision"] == revision
                 and task["id"] == COOLING and task["measured"] is True and task["status"] == "ok"
                 and task["score"] == score and task["seconds"] == seconds)
    except FileNotFoundError:
        pass
    return _pilot(dict(task=COOLING, model=model, measured=True, score=score, seconds=seconds, status="ok"),
                  source, condition, dict(calls=int(counts[2]), usage_calls=int(counts[1])), cost, reported=revision)


def _pilots():
    rows = []
    try:
        rows.append(_public_pilot())
    except (OSError, *INVALID):
        pass
    try:
        source = decode(_read(ROOT / "local-runs" / "phase1-evidence.json"))
        _require(isinstance(source["trials"], list) and len(source["trials"]) <= 2)
        for row in source["trials"]:
            rows.append(_pilot(row, source["source_commit"], row["pilot_commit"], row["harness_summary"],
                               row.get("estimate_usd_standard"), cache=source.get("dataset_cache_directory_revision")))
    except (OSError, *INVALID):
        pass
    for name in ("linked-evidence.json", "energy-evidence.json"):
        try:
            row = decode(_read(ROOT / "local-runs" / name))
            metrics, api = row["trial_metrics"], row["api"]
            http = metrics.get("last_http_error") or (400 if api.get("http_status", {}).get("400") else None)
            rows.append(_pilot(row, row["source_commit"], row["condition_commit"], metrics, api.get("estimated_usd"),
                               row.get("reported_dataset_revision"), row.get("local_data_cache_revision"), http))
        except (OSError, *INVALID):
            pass
    return list({row["condition_commit"]: row for row in rows}.values())


def _rows(path, columns, limit):
    text = _read(path, limit * 4096).decode("utf-8-sig")
    reader = csv.DictReader(StringIO(text, newline=""), strict=True)
    fields = reader.fieldnames or []
    _require(set(columns) <= set(fields) and len(set(fields)) == len(fields) <= 40)
    for number, data in enumerate(reader, 1):
        _require(number <= limit and None not in data and None not in data.values())
        yield {k: data[k] for k in columns}


def _count(value, high):
    _require(re.fullmatch(r"[1-9][0-9]{0,11}", value))
    return _number(int(value), high, integer=True)


def _metric(key, value, cap):
    if not value and key in ("seconds", "tokens"):
        return None
    return _number(float(value), {"score": 1, "calls": cap}.get(key, 10**12))


def _export(folder):
    """Cross-check table means against the paired per-task export before display."""
    metrics = ("score", "seconds", "calls", "tokens")
    controls = ("source_commit", "kit_commit", "dataset_revision", "judge", "dev_set", "token_budget")
    summary = ("condition", "model", "variant", "cap", "n", "condition_commit", "harness_tree", *controls, *metrics)
    tasks = ("condition", "task", "status", "stop", "token_budget", *metrics)
    conditions, results = {}, {}
    common = None
    for row in _rows(folder / "conditions.csv", summary, 24):
        key = row["condition"]
        _require(key.strip() and key not in conditions and row["variant"] in ("baseline", "verified"))
        _require(row["model"].strip() and row["judge"].strip())
        current = tuple(row[k] for k in controls)
        common = common or current
        _require(common == current)
        cap, n = _count(row["cap"], 256), _count(row["n"], TASK_COUNT)
        _sha(row["harness_tree"], 64)
        _sha(row["dev_set"], 64)
        conditions[key] = dict(
            condition=key if key in CONDITIONS else f"condition-{len(conditions) + 1}",
            model=row["model"] if row["model"] in MODELS else "other", variant=row["variant"], cap=cap, n=n,
            source_commit=_sha(row["source_commit"]), condition_commit=_sha(row["condition_commit"]),
            dataset_revision=_sha(row["dataset_revision"]), kit_commit=_sha(row["kit_commit"]),
            token_budget=_count(row["token_budget"], 10**11), status="full" if n == TASK_COUNT else "pilot",
            **{k: _metric(k, row[k], cap) for k in metrics})
        results[key] = {}
    _require(conditions)
    for row in _rows(folder / "tasks.csv", tasks, 24 * TASK_COUNT):
        key, task = row["condition"], row["task"]
        condition = conditions[key]
        _require(task.strip() and task not in results[key] and len(results[key]) < condition["n"])
        _require(row["stop"] in STOPS and row["status"] in ("ok", "ok; graded again from its deliverables"))
        _require(row["token_budget"] == str(condition["token_budget"]) and row["calls"].isdigit())
        results[key][task] = {k: _metric(k, row[k], condition["cap"]) for k in metrics}
    cohort = next(iter(results.values())).keys()
    for key, condition in conditions.items():
        records = results[key]
        _require(records.keys() == cohort and len(records) == condition["n"])
        for metric in metrics:
            values = [r[metric] for r in records.values()]
            if None in values:
                _require(condition[metric] is None)
            else:
                _require(math.isclose(mean(values), condition[metric], rel_tol=1e-10, abs_tol=1e-12))
    return list(conditions.values())


def _calibration():
    """The bundled single-task Gemma pair has its own scope and environment."""
    try:
        data = decode(_read(ROOT / "research" / "evidence" / f"{EVIDENCE}-gemma.json"))
        _require(data["task"] == COOLING and data["grading"] == "checks"
                 and data["model"] == "google/gemma-3-4b" and data["environment"] == "WSL compatibility"
                 and _number(data["cap"], 8, integer=True) == 8)
        _require(_sha(data["source_commit"]).startswith(EVIDENCE))
        rows = []
        for variant in ("baseline", "verified"):
            row = data["runs"][variant]
            _require(row["status"] == "ok" and row["measured"] is True and row["stop"] in STOPS)
            calls = _number(row["calls"], data["cap"], integer=True)
            _require(0 < calls == _number(row["usage_calls"], calls, integer=True))
            errors = _number(row["format_errors"], calls, integer=True)
            _require(row["stop"] != "invalid_turns" or errors >= 3)
            rows.append(dict(variant=variant, condition_commit=_sha(row["condition_commit"]),
                             score=_number(row["score"], 1), calls=calls, stop=row["stop"],
                             seconds=_number(row["seconds"]), format_errors=errors,
                             tokens=sum(_number(row[k], integer=True) for k in ("prompt_tokens", "completion_tokens"))))
        _require(rows[0]["condition_commit"] != rows[1]["condition_commit"])
        return dict(source_commit=data["source_commit"], revision=_sha(data["dataset_revision"]),
                    kit_commit=_sha(data["kit_commit"]), cap=data["cap"], rows=rows)
    except (OSError, *INVALID):
        return None


def _authoring():
    """Subsequent verified cooling runs. Never mix them into the earlier variant pair."""
    try:
        data = decode(_read(ROOT / "research" / "evidence" / "gemma-authoring.json"))
        _require(data["task"] == COOLING and data["grading"] == "checks"
                 and data["model"] == "google/gemma-3-4b" and data["environment"] == "WSL compatibility"
                 and _number(data["cap"], 8, integer=True) == 8)
        _require(data["turn_settings"] == {"PLE_STRUCTURED_TURNS": "1", "PLE_MAX_OUTPUT_TOKENS": "1200",
                                          "PLE_TEXT_ONLY": "1"})
        rows = []
        for key, prefix in (("recovery", "6019c72"), ("modules", AUTHORING), ("guided", "724b03f"),
                            ("grouped", "8b33884")):
            r = data["runs"][key]
            _require(_sha(r["source_commit"]).startswith(prefix) and r["status"] == "ok" and r["stop"] in STOPS)
            calls = _number(r["calls"], 8, integer=True)
            _require(0 < calls == _number(r["usage_calls"], calls, integer=True))
            requests = r["requests"]
            scripts = _number(r["script_turns"], calls, integer=True)
            writes = _number(requests["write_file_requests"], 10000, integer=True)
            preflights = _number(r["preflights"], calls + 2, integer=True)
            rows.append(dict(variant=key, source_commit=r["source_commit"], condition_commit=_sha(r["condition_commit"]),
                             score=_number(r["score"], 1), calls=calls, seconds=_number(r["seconds"]),
                             tokens=sum(_number(r[k], integer=True) for k in ("prompt_tokens", "completion_tokens")),
                             format_errors=_number(r["format_errors"], calls, integer=True), writes=writes,
                             preflights=preflights, passes=_number(r["verifier_passes"], preflights, integer=True)))
            if key != "recovery":
                attempts = _number(r["script_exec_requests"], min(writes, scripts), integer=True)
                rows[-1].update(attempts=attempts, exits=_number(r["script_exit_zero"], attempts, integer=True),
                                changed=_number(r["changed_file_rechecks"], max(0, preflights - 1), integer=True),
                                truncated=_number(r["truncated_replies"], calls, integer=True))
                if key in ("guided", "grouped"):
                    rows[-1].update(syntax=_number(r["script_syntax_errors"], attempts - rows[-1]["exits"], integer=True),
                                    blocked=_number(r["repeated_invalid_scripts"], rows[-1]["format_errors"], integer=True))
        _require(len({r["condition_commit"] for r in rows}) == len(rows))
        return dict(kit_commit=_sha(data["kit_commit"]), revision=_sha(data["dataset_revision"]), rows=rows)
    except (OSError, *INVALID):
        return None


def _reports():
    configured = os.environ.get("ATLAS_STUDY_REPORTS")
    if not configured:
        return {"status": "unconfigured", "conditions": []}
    try:
        folder = Path(configured)
        _require(folder.is_absolute() and not str(folder).startswith(("//", "\\\\")))
        return {"status": "loaded", "conditions": _export(folder)}
    except OSError:
        return {"status": "unavailable", "conditions": []}
    except INVALID:
        return {"status": "invalid", "conditions": []}


def dashboard():
    """Return aggregate evidence only. No browser-supplied files or query parameters."""
    try:
        commit = _head()
    except (OSError, *INVALID):
        commit = None
    try:
        offline = _offline()
    except (OSError, *INVALID):
        offline = None
    pilots = _pilots()
    return dict(commit=commit, task_count=TASK_COUNT, matrix=_matrix(), pilots=pilots, reports=_reports(),
                calibration=_calibration(), authoring=_authoring(),
                coverage=dict(attempted=len(pilots), measured=sum(p["measured"] for p in pilots),
                              distinct_tasks=len({p["task"] for p in pilots}), offline=offline))
