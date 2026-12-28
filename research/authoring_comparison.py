"""Export redacted counts for local Gemma cooling diagnostics.

Use python -m research.authoring_comparison RECOVERY MODULES SYNTAX GROUPED with the four
trusted study folders. Prints aggregate JSON only. Does not run inference.
"""

import argparse
import json
from pathlib import Path

from research import study
from research.trajectory_counts import trajectory_counts


TASK = "heat-rejection-life-cycle-cost"
SETTINGS = {"PLE_STRUCTURED_TURNS": "1", "PLE_MAX_OUTPUT_TOKENS": "1200", "PLE_TEXT_ONLY": "1"}
BASE = ("calls", "usage_calls", "prompt_tokens", "completion_tokens", "checks", "repairs", "preflights",
        "verifier_passes", "script_turns", "format_errors", "structured_calls", "repeated_shell_results")
LATER = ("script_exec_requests", "script_exit_zero", "truncated_replies", "changed_file_rechecks")


def _require(condition):
    if not condition:
        raise ValueError("Inconsistent local authoring comparison")


def _extract(folder, newer, *, syntax=False):
    condition = study.read_condition(folder, pilot=True)
    _require(condition["selected"] == [TASK] and condition["variant"] == "verified"
             and condition["grading"][TASK] == "checks" and condition["cap"] == 8
             and condition["model"] == "openai-compatible/atlas-ple-gemma"
             and condition["judge"] == "atlas-ple-gemma" and condition["turn_settings"] == SETTINGS)
    run = folder / "run"
    official = study.load(run / "results.json")["tasks"][0]
    _require(official["status"] == "ok" and official["id"] == TASK)
    metrics = study.telemetry(run, official, condition)
    row = condition["tasks"][TASK]
    _require(metrics["calls"] == metrics["usage_calls"] > 0 and row["tokens"] is not None)
    counts = trajectory_counts(run / "artifacts" / TASK / "trajectory.json")
    output = {k: condition[k] for k in ("source_commit", "condition_commit")}
    output.update({k: row[k] for k in ("seconds", "score", "status", "stop")})
    extra = ("script_syntax_errors", "repeated_invalid_scripts") if syntax else ()
    for key in BASE + (LATER if newer else ()) + extra:
        _require(type(metrics[key]) is int and metrics[key] >= 0)
        output[key] = metrics[key]
    output["requests"] = counts
    _require(output["verifier_passes"] <= output["preflights"])
    if newer:
        _require(output["script_exit_zero"] <= output["script_exec_requests"]
                 <= min(output["script_turns"], counts["write_file_requests"]))
        _require(output["changed_file_rechecks"] <= max(0, output["preflights"] - 1))
    if syntax:
        _require(output["script_syntax_errors"] + output["script_exit_zero"] <= output["script_exec_requests"])
        _require(output["repeated_invalid_scripts"] <= output["format_errors"])
    pins = (condition["kit_commit"], condition["revision"], condition["dev_set"], row["token_budget"])
    return pins, output


def comparison(recovery, modules, syntax, grouped):
    first, before = _extract(recovery, False)
    second, after = _extract(modules, True)
    third, guided = _extract(syntax, True, syntax=True)
    fourth, physical = _extract(grouped, True, syntax=True)
    runs = dict(recovery=before, modules=after, guided=guided, grouped=physical)
    _require(first == second == third == fourth)
    for field in ("source_commit", "condition_commit"):
        _require(len({r[field] for r in runs.values()}) == len(runs))
    # Model identity and WSL overlay are operator-recorded setup facts for these runs.
    return dict(model="google/gemma-3-4b", task=TASK, grading="checks", environment="WSL compatibility",
                cap=8, kit_commit=first[0], dataset_revision=first[1], turn_settings=SETTINGS,
                runs=runs)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recovery", type=Path)
    parser.add_argument("modules", type=Path)
    parser.add_argument("syntax", type=Path)
    parser.add_argument("grouped", type=Path)
    args = parser.parse_args(argv)
    try:
        data = comparison(args.recovery, args.modules, args.syntax, args.grouped)
        print(json.dumps(data, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        parser.exit(2, "Unable to verify the local Gemma studies. Check their settings and exports.\n")


if __name__ == "__main__":
    main()
