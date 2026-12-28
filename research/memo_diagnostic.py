"""Extract public counts for the separate Gemma memo diagnostic, without copying documents."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

from research import study

TASK = "fire-test-validation-memo"


def require(test):
    if not test:
        raise ValueError("Inconsistent memo diagnostic evidence")


def one_file(directory):
    matches = list(directory.rglob("*.docx"))
    require(len(matches) == 1)
    path = matches[0]
    require(not path.is_symlink() and path.resolve().is_relative_to(directory.resolve())
            and 0 < path.stat().st_size <= 8 * 1024 * 1024)
    return path.read_bytes()


def inspect_memo(files, verifier):
    """Test ZIP structure and content equality without opening a Word application."""
    raw = one_file(files)
    require(all(one_file(verifier / location) == raw for location in ("submission", "candidate")))
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        text = ""
    printable = bool(text.strip()) and all(c.isprintable() or c.isspace() for c in text)
    return {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "matches_both_verifier_copies": True,
        "zip_container": zipfile.is_zipfile(io.BytesIO(raw)),
        "printable_utf8": printable,
        "lines": len(text.splitlines()) if printable else None,
    }


def audit(folder):
    condition = study.read_condition(folder, pilot=True)
    require(condition["selected"] == [TASK] and condition["grading"][TASK] == "rubric"
            and condition["cap"] == 8 and condition["variant"] == "verified"
            and condition["model"] == "openai-compatible/atlas-ple-gemma"
            and condition["judge"] == "atlas-ple-gemma")
    run = folder / "run"
    record = study.load(run / "results.json")["tasks"][0]
    require(record["status"] == "ok" and record["id"] == TASK)
    metrics = study.telemetry(run, record, condition)
    require(metrics["calls"] == metrics["usage_calls"] > 0)
    trial = run / record["trial"]
    verifier = trial / "verifier"
    grade = study.load(verifier / "grade.json")
    # The verifier's internal ID differs from the public task slug in results.json.
    internal_id = study.load(verifier / "task.json")["task_id"]
    require(internal_id and grade["task_id"] == internal_id and grade["judge_model"] == condition["judge"]
            and round(grade["passed_score"], 6) == record["score"])
    counts = {k: metrics[k] for k in (
        "calls", "prompt_tokens", "completion_tokens", "preflights", "verifier_passes",
        "repairs", "changed_file_rechecks", "format_errors", "truncated_replies")}
    require(all(type(n) is int and n >= 0 for n in counts.values()))
    require(counts["verifier_passes"] <= counts["preflights"])
    role_calls = metrics["role_calls"]
    require(set(role_calls) <= {"intake", "drawing", "spreadsheet", "app", "general", "reviewer"}
            and all(type(n) is int and n >= 0 for n in role_calls.values())
            and sum(role_calls.values()) == counts["calls"])
    final = (trial / "deliverables/final_message.md").read_text(encoding="utf-8")
    return {
        "scope": "Separate single-task local diagnostic, excluded from the 29-task comparison",
        "task": TASK,
        **{k: condition[k] for k in ("source_commit", "condition_commit", "kit_commit", "revision",
                                     "model", "variant", "cap", "judge")},
        "score": record["score"], "seconds": record["seconds"], "stop": metrics["stop_reason"],
        "role_calls": role_calls, "counts": counts,
        "zip_error_mentions_in_final_message": final.casefold().count("file is not a zip file"),
        "memo": inspect_memo(run / "artifacts" / TASK / "files", verifier),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("condition", type=Path)
    print(json.dumps(audit(parser.parse_args().condition), indent=2))
