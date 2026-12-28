"""A simulated task bridge exercises model responses without running generated code."""
import asyncio
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from harness import Project, package_step
from model_client import IncompleteReply, Metrics, Model


TARGET = "/work/issue.zip"
INIT = {"requirements": ["Compute the total from survey.csv"], "outputs": [TARGET],
        "next_role": "spreadsheet",
        "actions": [{"tool": "inspect", "operation": "read_text", "path": "/work/survey.csv"}]}
STEP = {"lines": ["import csv", "print('module')"], "next_role": "general", "summary": "Check package"}


def run_module(*, script=STEP, write=True, exit_code=0, timed_out=False, short=False, syntax=False):
    def archive(path):
        if path == "/work/survey.csv":
            return b"metres,count\n2.5,4\n"
        assert path == TARGET
        data = BytesIO()
        with ZipFile(data, "w") as z:
            z.writestr("total.json", '{"metres":10}')
        return data.getvalue()

    def report_write(path, text):
        return 3 if short else len(text.encode())

    session = SimpleNamespace(instruction="Work in /work. Write the final deliverable to /work/issue.zip.",
                              workdir="/work", mcp_servers=[], read_file=AsyncMock(side_effect=archive),
                              write_file=AsyncMock(side_effect=report_write), exec=AsyncMock(
                                  return_value={"output": "ok", "exit_code": exit_code, "timed_out": timed_out}))
    if not write:
        session.write_file.side_effect = ValueError("short write")
    requests = []
    model = SimpleNamespace(max_calls=8, remaining=lambda: 300, structured_turns=True)
    project = Project(session, model, Metrics("fixture", "verified"))
    if syntax:
        session.exec.return_value = {"exit_code": 1, "output":
            '  File "' + project.script_prefix + '_1.py", line 2\nSyntaxError: invalid syntax\n'}
    replies = iter([INIT, script] if script["summary"] else [INIT, script, STEP])

    async def ask(messages, response_format=None):
        requests.append((messages, response_format["json_schema"]["name"]))
        project.metrics.calls += 1
        if len(requests) == 2:
            # Terminate after this transaction to observe whether finish was forwarded.
            model.max_calls = 2 if not write or short or exit_code or timed_out else 8
        return json.dumps(next(replies))

    model.ask = ask
    project.review = AsyncMock(return_value=[])
    asyncio.run(project.run())
    return project, requests


def test_constrained_intake_module_preflight_and_fresh_review():
    project, requests = run_module()
    assert [name for _, name in requests] == ["atlas_intake", "atlas_package_step"]
    messages = requests[1][0]
    assert "2.5,4" in str(messages)
    assert "include finish" not in str(messages)
    assert "real Python statements" in messages[-1]["content"]
    path = project.script_prefix + "_1.py"
    project.session.write_file.assert_awaited_once_with(path, "import csv\nprint('module')\n")
    assert [c.args[0] for c in project.session.exec.await_args_list if c.args[0].startswith("python3 ")] == [
        "python3 " + path]
    project.review.assert_awaited_once()
    assert project.review.await_args.args[1][0]["path"] == TARGET
    assert project.role == "general"
    m = project.metrics
    assert (m.script_turns, m.script_exec_requests, m.script_exit_zero) == (1, 1, 1)
    assert m.verifier_passes == 1 and m.stop_reason == "finished"


def test_identical_syntax_error_cannot_consume_more_writes():
    p, _ = run_module(exit_code=1, syntax=True)
    assert p.metrics.script_syntax_errors == 1
    with pytest.raises(ValueError, match="already failed"):
        p.script_turn("\n".join(STEP["lines"]) + "\n")
    assert p.metrics.repeated_invalid_scripts == 1
    assert p.metrics.script_turns == p.session.write_file.await_count == 1
    p.script_turn("print(10)\n")
    assert p.metrics.script_turns == 2


def test_runtime_errors_can_be_retried_after_inputs_change():
    p, _ = run_module(exit_code=1)
    p.script_turn("\n".join(STEP["lines"]) + "\n")
    assert p.metrics.script_syntax_errors == p.metrics.repeated_invalid_scripts == 0


def test_intermediate_step_can_continue_with_new_module_before_review():
    p, calls = run_module(script=dict(STEP, summary=""))
    assert len(calls) == 3
    assert p.metrics.script_exit_zero == 2 and p.metrics.preflights == 1
    assert [call.args[0] for call in p.session.write_file.await_args_list] == [
        p.script_prefix + "_1.py", p.script_prefix + "_2.py"]
    p.review.assert_awaited_once()


@pytest.mark.parametrize("options,counts", [
    ({"write": False}, (0, 0)), ({"exit_code": 1}, (1, 0)), ({"timed_out": True}, (1, 0)),
    ({"short": True}, (0, 0)),
])
def test_no_automatic_review_after_failure(options, counts):
    p, _ = run_module(**options)
    assert (p.metrics.script_exec_requests, p.metrics.script_exit_zero) == counts
    assert p.metrics.verifier_passes == 0
    p.review.assert_not_awaited()
    if not counts[0]:
        assert not any(c.args[0].startswith("python3 ") for c in p.session.exec.await_args_list)


@pytest.mark.parametrize("change", [
    {"lines": []}, {"lines": ["   "]}, {"lines": ["a"] * 25}, {"lines": ["a" * 501]},
    {"lines": ["print(1)\rprint(2)"]}, {"lines": ["\x00"]}, {"lines": [4]},
    {"lines": ["a\n" * 24 + "b"]}, {"lines": ["short\n" + "x" * 501]},
    {"lines": ["```python"]}, {"next_role": "reviewer"}, {"summary": None},
    {"summary": "x" * 601}, {"path": "/work/altered.py"}, {"actions": []},
])
def test_invalid_steps_are_never_forwarded(change):
    with pytest.raises(ValueError):
        package_step(json.dumps({**STEP, **change}))


def test_module_preserves_grouped_source_and_string_escapes():
    parts = ["if True:", r"    print('a\nb')", "    print(2)"]
    groups = [parts[0], "\n".join(parts[1:])]
    grouped = package_step(json.dumps(dict(STEP, lines=groups)))
    assert grouped == package_step(json.dumps(dict(STEP, lines=parts)))
    assert grouped[0] == "\n".join(parts) + "\n"
    boundary = "\n".join(["x" * 500] * 24)
    assert package_step(json.dumps(dict(STEP, lines=[boundary])))[0] == boundary + "\n"


def test_short_retry_enforces_its_own_line_limit_even_when_grouped():
    eight = "\n".join(["print(1)"] * 8)
    assert package_step(json.dumps(dict(STEP, lines=[eight])), 8)[0] == eight + "\n"
    with pytest.raises(ValueError, match="8 physical lines"):
        package_step(json.dumps(dict(STEP, lines=[eight, "print(2)"])), 8)


def test_rechecks_count_changed_bytes_only():
    p, _ = run_module()
    p.previous_preflight = {}
    checks = [{"path": TARGET, "ok": False, "version": {"sha256": digest}} for digest in ("a", "a", "b")]
    p.preflight = AsyncMock(side_effect=[[r] for r in checks])
    for count in (0, 0, 1):
        asyncio.run(p.inspect_for_completion())
        assert p.metrics.changed_file_rechecks == count


def test_length_stop_recorded_without_executing_partial_output(monkeypatch):
    monkeypatch.setenv("MODEL_BASE_URL", "https://fixture.invalid/v1")
    metrics = Metrics("fixture", "verified")
    body = {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]}
    session = SimpleNamespace(time_left=lambda: 20, usage=AsyncMock())
    client = SimpleNamespace(post=AsyncMock(return_value=httpx.Response(200, json=body)))
    with pytest.raises(IncompleteReply):
        asyncio.run(Model(session, metrics, 3, client).ask([]))
    assert metrics.truncated_replies == 1
