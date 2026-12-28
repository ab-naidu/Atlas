"""Exercise package recovery without executing a model, shell or generated Python."""

import asyncio
from io import BytesIO
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest

from harness import Project
from model_client import IncompleteReply, Metrics


@pytest.mark.parametrize("truncated", [False, True])
def test_package_worker_recovers_and_only_reviews_the_saved_zip(truncated):
    source, target = "/work/survey.csv", "/work/issue.zip"
    files = {source: b"metres,count\n2.5,4\n"}
    intake = dict(requirements=["Calculate the total length"], outputs=[target], next_role="spreadsheet",
                  actions=[dict(tool="inspect", operation="read_text", path=source)])
    missing = dict(lines=["import pandas"], next_role="spreadsheet", summary="Check package")
    fallback = dict(lines=["import csv, zipfile", "with open('survey.csv') as f:",
                           "    row = next(csv.DictReader(f))",
                           "total = float(row['metres']) * int(row['count'])",
                           "with zipfile.ZipFile('issue.zip', 'w') as z:",
                           "    z.writestr('total.txt', str(total))"],
                    next_role="general", summary="Saved total length")
    metrics = Metrics("fixture", "verified")
    prompts = []

    async def ask(messages, *, response_format):
        metrics.calls += 1
        if metrics.calls == 1:
            return json.dumps(intake)
        assert response_format["json_schema"]["name"] == "atlas_package_step"
        limit = response_format["json_schema"]["schema"]["properties"]["lines"]["maxItems"]
        assert limit == (8 if truncated and len(prompts) == 2 else 24)
        prompts.append(str(messages))
        if len(prompts) == 1:
            return json.dumps(missing)
        if truncated and len(prompts) == 2:
            metrics.truncated_replies += 1
            raise IncompleteReply("The reply was incomplete. Split the next action into smaller steps.")
        return json.dumps(fallback)

    async def execute(command, timeout):
        if command.startswith("stat "):
            return {"exit_code": 0, "output": "timestamp"}
        if command == "python3 " + project.script_prefix + "_1.py":
            return {"exit_code": 1, "output": "ModuleNotFoundError: No module named 'pandas'\n"}
        assert command == "python3 " + project.script_prefix + "_2.py"
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("total.txt", "10.0")
        files[target] = data.getvalue()
        return {"exit_code": 0, "output": ""}

    session = SimpleNamespace(workdir="/work", mcp_servers=[], exec=execute,
                              instruction="Work in /work. Write the final deliverable to /work/issue.zip.",
                              read_file=AsyncMock(side_effect=files.__getitem__),
                              write_file=AsyncMock(side_effect=lambda path, text: len(text.encode())))
    model = SimpleNamespace(max_calls=8, remaining=lambda: 300, structured_turns=True, ask=ask)
    project = Project(session, model, metrics)
    project.review = AsyncMock(return_value=[])
    asyncio.run(project.run())

    assert "csv.DictReader" not in prompts[0] and "8 physical lines" not in prompts[1]
    assert "ModuleNotFoundError" in prompts[1] and "csv.DictReader" in prompts[1]
    assert metrics.script_import_errors == 1 and metrics.truncated_replies == int(truncated)
    if truncated:
        assert "8 physical lines" in prompts[2]
    assert session.write_file.await_count == metrics.script_exec_requests == 2
    assert metrics.script_import_errors == 1
    assert session.write_file.await_args.args[1] == "\n".join(fallback["lines"]) + "\n"
    assert metrics.script_exit_zero == metrics.preflights == metrics.verifier_passes == 1
    assert metrics.stop_reason == "finished"
    project.review.assert_awaited_once()
    assert project.review.await_args.args[1][0]["path"] == target
