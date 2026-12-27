"""Check the same isolated file readers used by verified preflight."""

import asyncio
import json
import os
import sys
from unittest.mock import AsyncMock, Mock, patch
import zipfile

import httpx
import openpyxl
import pytest

from model_client import Metrics, Model
from parser_worker import parse
from task_tools import TaskTools


@pytest.mark.parametrize("packaged", [False, True])
def test_label_only_output_is_held_until_verified_or_declared_title(tmp_path, packaged):
    path = tmp_path / "issue.xlsx"
    book = openpyxl.Workbook()
    book.active.title = "Headings"
    book.active.append(["Row name", "Label"])
    book.save(path)
    spec = {"path": str(path)}
    if packaged:
        archive = tmp_path / "issue.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.write(path, path.name)
        spec = {"path": str(archive), "member": path.name}
        path = archive

    class Files:
        async def read_file(self, name):
            assert name == str(path)
            return path.read_bytes()

    tools = TaskTools(Files())
    held = asyncio.run(tools.reopen(str(path)))
    assert not held["ok"] and "header-only" in held["error"]
    tools.set_manifest([{**spec, "sheets": [{"name": "Headings", "columns": ["Label"]}]}])
    assert not asyncio.run(tools.reopen(str(path)))["ok"]
    tools.set_manifest([{**spec, "sheets": [{"name": "Headings"}]}])
    assert asyncio.run(tools.reopen(str(path)))["ok"]


def test_capped_reader_rejects_invalid_job_and_does_not_affect_next_read(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("x,y\n1,2\n")
    with pytest.raises(ValueError, match="Unknown parser job"):
        asyncio.run(parse("invalid", path, {}))
    result = asyncio.run(parse("inspect", path, ["read_text", {"path": path.name}]))
    assert result["ok"] and len(result["lines"]) == 2


def test_linux_reader_timeout_terminates_and_reaps_child_even_on_slow_document(tmp_path):
    worker = AsyncMock()
    worker.kill = Mock()
    worker.returncode = None
    worker.communicate.side_effect = asyncio.TimeoutError
    with patch.object(sys, "platform", "linux"), patch.dict(os.environ, MODEL_API_KEY="keep-private"), \
            patch("asyncio.create_subprocess_exec", return_value=worker) as create:
        with pytest.raises(ValueError, match="timed out"):
            asyncio.run(parse("geometry", tmp_path / "a.ifc", {}))
        worker.kill.assert_called_once()
        worker.wait.assert_awaited_once()
        assert "MODEL_API_KEY" not in create.call_args.kwargs["env"]


def test_oss_uses_text_and_compatible_output_limit_on_first_call():
    client = AsyncMock()
    client.post.return_value = httpx.Response(200, json={
        "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]})
    brief = {"role": "user", "content": [{"type": "text", "text": "Check"},
                                         {"type": "image_url", "image_url": {"url": "fixture"}}]}
    with patch.dict(os.environ, {"MODEL_BASE_URL": "https://fixture.invalid/v1", "MODEL_API_KEY": "test"}):
        session = AsyncMock()
        session.time_left = lambda: 50
        model = Model(session, Metrics("gpt-oss-120b", "verified"), 4, client)
        assert asyncio.run(model.ask([brief])) == "ok"
    request = client.post.call_args.kwargs["json"]
    assert "max_tokens" in request and "max_completion_tokens" not in request
    assert "image_url" not in json.dumps(request)
    assert "Check" in request["messages"][0]["content"]
    client.post.assert_awaited_once()
