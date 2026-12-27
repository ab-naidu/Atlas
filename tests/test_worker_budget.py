"""Replay trimming must preserve the brief, action/result pairs and current ledger."""
import json
from types import SimpleNamespace

from harness import Project, WORKER_TEXT_BYTES
from model_client import Metrics


def test_trim_serialized_dialogue_in_whole_pairs():
    brief = "Engineering brief " + "設計" * 3800
    session = SimpleNamespace(instruction=brief, mcp_servers=[], workdir="/project")
    project = Project(session, SimpleNamespace(max_calls=36), Metrics("test", "verified"))
    project.role = "general"
    project.outputs = ["dispatch.zip"]
    project.checkpoint = "plan revision 7"
    for i in range(6):
        project.work.remember(f"turn {i}", [f"result {i}" + "\\\"" * 12000])
    assert project.metrics.archived_turns_dropped == 0
    messages = project.messages()
    assert len(json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode()) <= WORKER_TEXT_BYTES
    assert project.metrics.archived_turns_dropped > 0
    first = project.metrics.archived_turns_dropped
    assert json.loads(messages[1]["content"])["instruction"] == brief
    assert len(messages) == 2 + 2 * (6 - first)
    assert messages[-2]["content"] == "turn 5"
    for pos in range(2, len(messages), 2):
        n = first + (pos - 2) // 2
        assert messages[pos] == {"role": "assistant", "content": f"turn {n}"}
        assert messages[pos+1]["role"] == "user"
        assert f"result {n}" in messages[pos+1]["content"]
    assert "plan revision 7" in messages[-1]["content"]
    assert "dispatch.zip" in messages[-1]["content"]
    assert project.messages() == messages
    assert project.metrics.archived_turns_dropped == first
