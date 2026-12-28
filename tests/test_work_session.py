"""Test drafting memory and execution boundaries with a scripted model."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from harness import Project
from model_client import Metrics
from work_session import WorkSession, python_block

FENCE = chr(96) * 3


def project():
    files = SimpleNamespace(workdir="/project", instruction="Design a pumping station. " * 95,
                            mcp_servers=[], write_file=AsyncMock(side_effect=lambda path, text, **kw: len(text.encode())),
                            read_file=AsyncMock(), exec=AsyncMock())
    return Project(files, SimpleNamespace(max_calls=12, remaining=lambda: 300),
                   Metrics("fixture", "verified"))


@pytest.mark.parametrize("write_ok", [True, False])
def test_full_script_and_result_replay(write_ok):
    p = project()
    script = "# select equipment\n" + "x=42\n" * 350 + "print(x)"
    code = FENCE + "python\n" + script + "\n" + FENCE
    intake = json.dumps({"requirements": ["Calculate"], "outputs": ["/issue.zip"],
                         "actions": [{"tool": "exec", "command": "pwd"}]})
    p.session.exec.side_effect = [{"output": "/project", "exit_code": 0},
                                  {"output": "42", "exit_code": 0}]
    if not write_ok:
        p.session.write_file.side_effect = ValueError("write denied")
    p.session.read_file.side_effect = ValueError("not saved")
    replies = iter([intake, code, json.dumps({"actions": [{"tool": "finish", "summary": "Done"}]})])
    chats = []

    async def ask(messages):
        chats.append(messages)
        p.metrics.calls += 1
        if len(chats) == 3:
            p.model.max_calls = 3
        return next(replies)

    p.model.ask = ask
    asyncio.run(p.run())
    turns = chats[2]
    assert [m["role"] for m in turns] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert turns[-2]["content"] == code
    p.session.write_file.assert_awaited_once_with(p.script_prefix + "_1.py", script + "\n")
    if write_ok:
        assert "42" in turns[-1]["content"]
        assert p.session.exec.await_args.args[0] == "python3 " + p.script_prefix + "_1.py"
    else:
        assert "Skipped execution" in turns[-1]["content"]
        assert p.session.exec.await_count == 1
    assert p.metrics.script_turns == 1 and not p.metrics.verifier_passes
    assert "not saved" in str(p.last_findings)


def test_python_is_an_explicit_worker_format_only():
    p = project()
    block = FENCE + "python\nprint(1)\n" + FENCE
    with pytest.raises(ValueError):
        p.worker_turn(block)
    assert python_block("example\n" + block) is None
    with pytest.raises(ValueError):
        python_block(block + "\n" + block)
    with pytest.raises(ValueError):
        python_block(FENCE + "python\n" + "A" * 65537 + "\n" + FENCE)
    p.role = "general"
    assert p.worker_turn(block)["actions"][0]["tool"] == "write"


def test_append_does_not_replace_previous_script():
    p = project()
    spec = {"tool":"write","path":"/tmp/a.py","text":"next()","append":True}
    asyncio.run(p.tools.run(spec))
    p.session.write_file.assert_awaited_once_with("/tmp/a.py", "next()", append=True)
    with pytest.raises(ValueError):
        asyncio.run(p.tools.run({**spec, "append":"false"}))


def test_bounded_compaction_preserves_new_measurements_and_errors():
    p = project()
    work = WorkSession(p.metrics, limit=2048)
    for _ in range(20):
        work.remember("é" * 400, ["result" * 500])
    assert work.size <= 2048 and p.metrics.archived_turns_dropped > 0
    assert len(list(work.dialogue())) % 2 == 0
    work = WorkSession(p.metrics)
    lines = [f"Calculation frame {i} final delivery quantity and exact units\n" for i in range(40)]
    work.remember("first", ["Exec 1: " + json.dumps(
        {"output": "".join(lines), "exit_code": 0, "keep_output": False})])
    lines[20] = "Calculation frame 20 REVISED FLOW 103 gpm\n"
    changed = {"output": "".join(lines), "exit_code": 0, "keep_output": False}
    for keep, status in [(True, 0), (False, 1)]:
        data = {**changed, "exit_code": status, "keep_output": keep}
        work.remember("retry", ["Exec 1: " + json.dumps(data)])
        assert json.dumps(data) in list(work.dialogue())[-1]["content"]
    lines[20] = "Calculation frame 20 REVISED FLOW 104 gpm\n"
    work.remember("update", ["Exec 1: " + json.dumps({**changed, "output": "".join(lines)})])
    last = list(work.dialogue())[-1]["content"]
    assert "104 gpm" in last and "omitted" in last
    assert p.metrics.repeated_output_chars > 0


def station_package(*, missing=False, wrong=False):
    from io import BytesIO
    from zipfile import ZipFile
    import openpyxl

    book = openpyxl.Workbook()
    book.active.title = "Duty"
    book.active.append(["Flow", 150 if wrong else 120])
    book.active.append(["Energy", 14 * 8000 + 8 * 760])
    bins = book.create_sheet("Dispatch")
    bins.append(["Duration", "Flow", "Pump", "Aux", "Total"])
    bins.append([8000, 120, 12, 2, 14])
    bins.append([760, 60, 6, 2, None if missing else 8])
    payload = BytesIO()
    book.save(payload)
    body = "0\nSECTION\n2\nENTITIES\n"
    for i, row in enumerate(["System Qty 2", "System Flow 120", "P1 Model S", "P1 Flow 60",
                             "P2 Model S", "P2 Flow 60"]):
        body += f"0\nTEXT\n8\nPumps\n10\n0\n20\n{i}\n40\n1\n1\n{row}\n"
    output = BytesIO()
    with ZipFile(output, "w") as z:
        z.writestr("schedule.dxf",body+"0\nENDSEC\n0\nEOF\n")
        z.writestr("calculations.xlsx",payload.getvalue())
    return output.getvalue()


def test_two_gates_on_one_issued_package_block_then_allow_fresh_review():
    p = project()
    p.outputs = ["/issue.zip"]
    p.review = AsyncMock(return_value=[])
    shared = {"tool":"verify_design","source":"Station requirements A","path":"/issue.zip"}
    link = {**shared,"kind":"schedule_link","id":"flow","drawing":"schedule.dxf",
            "workbook":"calculations.xlsx","layer":"Pumps","total_tag":"System",
            "total_key":"Flow","sheet":"Duty","workbook_key":"Flow","count_key":"Qty",
            "equipment_tags":["P1","P2"],"equipment_key":"Flow","required_keys":["Model"]}
    bins = {**shared,"kind":"scenario_table","id":"load","member":"calculations.xlsx",
            "sheet":"Dispatch","numeric_columns":["Duration","Flow","Pump","Aux","Total"],
            "min_data_rows":2,"hours":"Duration","annual_hours":8760,"hours_atol":0,
            "components_kw":["Pump","Aux"],"total_kw":"Total","power_atol_kw":0,
            "annual_energy":{"sheet":"Duty","cell":"B2","atol_kwh":0}}
    p.session.exec.return_value = {"exit_code":127}
    p.session.read_file.return_value = station_package(missing=True, wrong=True)
    for spec in (link, bins):
        report = asyncio.run(p.tools.run(spec))
        assert report["status"] == "mismatch", report
    assert asyncio.run(p.finish("First pass")) is None
    p.review.assert_not_awaited()
    p.session.read_file.return_value = station_package()
    assert asyncio.run(p.finish("Corrected")) == "Corrected"
    assert p.metrics.first_pass is False and p.metrics.post_repair_pass is True
    p.review.assert_awaited_once()
    assert p.review.await_args.args[1][-1]["energy_kwh"] == 118080
