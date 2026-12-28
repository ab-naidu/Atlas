import json

import pytest

from research import trajectory_counts as audit


def call(name, **args):
    return {"function_name": name, "arguments": args}


def store(tmp_path, data):
    path = tmp_path / "private-marker.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_counts_requests_even_when_observations_report_failure(tmp_path, capsys):
    run = call("exec", command="private-marker")
    path = store(tmp_path, {"steps": [
        {"source": "user", "message": "private-marker"},
        {"tool_calls": [run, call("read_file", path="private-marker"),
                        call("exec", command="private-marker ")]},
        {"tool_calls": [call("write_file", path="private-marker"), run],
         "observation": {"results": [{"content": "private-marker failed"}]}},
        {"tool_calls": [call("private-marker", query="private-marker"), run]},
        {"source": "agent", "message": "private-marker"},
    ]})
    before = path.read_bytes()
    expected = dict(exec_requests=4, repeated_exec_requests=2, truncated_exec_requests=0,
                    read_file_requests=1, write_file_requests=1, unknown_requests=1)
    assert audit.trajectory_counts(path) == expected
    assert audit.main([str(path)]) == 0
    result = capsys.readouterr()
    assert not result.err and "private-marker" not in result.out
    summary = json.loads(result.out)
    assert "Success is unknown" in summary.pop("scope")
    assert summary == expected
    assert path.read_bytes() == before


def test_truncation_and_empty_observations(tmp_path):
    data = {"steps": [{"tool_calls": []}, {"message": "private-marker"}]}
    assert not any(audit.trajectory_counts(store(tmp_path, data)).values())
    truncated = call("exec", command="A" * 2000 + "... [100 more characters]")
    data["steps"][0]["tool_calls"] = [truncated, truncated]
    counts = audit.trajectory_counts(store(tmp_path, data))
    assert counts["truncated_exec_requests"] == 2
    assert counts["repeated_exec_requests"] == 1


@pytest.mark.parametrize("data", [
    None, [], {}, {"steps": []}, {"steps": "private-marker"}, {"steps": [0]},
    {"steps": [{"tool_calls": None}]}, {"steps": [{"tool_calls": {}}]},
    *({"steps": [{"tool_calls": [call("exec", command="private-marker"), item]}]}
      for item in [None, [], {}, {"function_name": "exec"}, {"arguments": {}},
                   {"function_name": "read_file", "arguments": []},
                   call(" "), call(1), call("exec"), call("exec", command=0),
                   call("exec", command="  ")]),
])
def test_malformed_never_returns_partial_counts_or_task_content(tmp_path, data, capsys):
    path = store(tmp_path, data)
    with pytest.raises(ValueError) as caught:
        audit.trajectory_counts(path)
    assert str(caught.value) == audit.INVALID
    assert audit.main([str(path)]) == 2
    assert capsys.readouterr() == ("", audit.INVALID + "\n")


def test_invalid_bytes_duplicate_keys_limits_and_paths(tmp_path, capsys, monkeypatch):
    path = tmp_path / "private-marker"
    for args in ([], [str(path)], [str(tmp_path)], [str(path), str(path)]):
        assert audit.main(args) == 2
        assert capsys.readouterr() == ("", audit.INVALID + "\n")
    for body in (b"\xff", b"private-marker", b'{"steps":[],"steps":[{}]}',
                 b'{"steps":[{}],"a":NaN}', b'{"steps":[{}],"a":1e999}'):
        path.write_bytes(body)
        assert audit.main([str(path)]) == 2
        assert capsys.readouterr() == ("", audit.INVALID + "\n")
    monkeypatch.setattr(audit, "MAX_BYTES", 1)
    path.write_bytes(b'{"steps":[{}]}')
    assert audit.main([str(path)]) == 2
    assert capsys.readouterr() == ("", audit.INVALID + "\n")
