"""Exercise the offline comparison with invented measurements, without private task material."""
import json
from pathlib import Path

import pytest

from research import authoring_comparison as audit


@pytest.fixture
def experiment(monkeypatch):
    task = audit.TASK
    rows = {}
    for n in range(4):
        rows[str(n)] = dict(selected=[task], variant="verified", grading={task: "checks"}, cap=8,
                            model="openai-compatible/atlas-ple-gemma", judge="atlas-ple-gemma",
                            turn_settings=dict(audit.SETTINGS), source_commit=str(n)*40,
                            condition_commit=str(n+3)*40, revision="a"*40, kit_commit="b"*40, dev_set="c"*64,
                            tasks={task: dict(seconds=45, score=0., status="ok", stop="budget",
                                              tokens=2400, token_budget=1500000, private="private marker")})
    metrics = dict.fromkeys(audit.BASE + audit.LATER + ("script_syntax_errors", "repeated_invalid_scripts"), 0)
    metrics.update(calls=8, usage_calls=8, preflights=2, script_turns=3, script_exec_requests=3,
                   script_exit_zero=1, script_syntax_errors=2, private="private marker")
    monkeypatch.setattr(audit.study, "read_condition", lambda folder, pilot: rows[folder.name])
    monkeypatch.setattr(audit.study, "load", lambda path: {"tasks": [{"status": "ok", "id": task}]})
    monkeypatch.setattr(audit.study, "telemetry", lambda *args: metrics)
    monkeypatch.setattr(audit, "trajectory_counts", lambda path: {"write_file_requests": 3})
    return rows, metrics


def test_extract_records_only_known_counters_and_no_paths(experiment):
    result = audit.comparison(*map(Path, "0123"))
    assert "private marker" not in json.dumps(result)
    before, middle, guided, latest = result["runs"].values()
    assert guided["source_commit"] != latest["source_commit"]
    assert "script_exec_requests" not in before and "script_syntax_errors" not in middle
    assert latest["script_syntax_errors"] == 2 and middle["script_exit_zero"] == 1


@pytest.mark.parametrize("key", ["revision", "kit_commit", "dev_set", "source_commit", "cap", "judge"])
def test_rejects_changed_conditions_or_repeated_source(experiment, key):
    rows, _ = experiment
    rows["2"][key] = rows["0"][key] if key == "source_commit" else "changed"
    with pytest.raises(ValueError):
        audit.comparison(*map(Path, "0123"))


@pytest.mark.parametrize("key", ["script_exit_zero", "changed_file_rechecks", "script_syntax_errors",
                                 "repeated_invalid_scripts", "usage_calls"])
def test_invalid_counts_stop_the_export(experiment, key, capsys):
    _, metrics = experiment
    metrics[key] = 12
    with pytest.raises(SystemExit) as exc:
        audit.main(["0", "1", "2", "3"])
    assert exc.value.code == 2 and not capsys.readouterr().out
