"""Only suppress shell evidence that remains recoverable in the current prompt."""

import json

from model_client import Metrics
from work_session import WorkSession


def session(limit=152000):
    return WorkSession(Metrics("fixture", "verified"), limit)


def result(lines, *, index=1, label="Exec", **changes):
    return f"{label} {index}: " + json.dumps({
        "exit_code": 0, "output": "".join(lines), "timed_out": False,
        "truncated": False, "keep_output": False, **changes}, ensure_ascii=False)


def rows(start=0, n=40):
    return [f"Operating case {i:04d}, exact measurement {i} kW\n" for i in range(start, start+n)]


def last(work):
    return list(work.dialogue())[-1]["content"]


def test_mixed_batch_retains_middle_action_and_skips_unseen_lines():
    work = session()
    middle = result(rows(), index=2)
    work.remember("tools", ["first:" + "a" * 29000, middle, "last:" + "é" * 29000])
    view = last(work)
    assert "first:" in view and "last:" in view and middle in view
    assert work.size <= 56000 + len("tools")
    work.remember("large", [result(rows(1000, 550), index=i) for i in range(1, 5)])
    view = last(work)
    assert all(f"Exec {i}:" in view for i in range(1, 5))
    assert "Operating case 1275" not in view
    work.remember("read range", [result(rows(1255, 40))])
    assert "Operating case 1275" in last(work)


def test_drop_oldest_restores_first_surviving_copy_without_double_counting():
    work = session()
    entry = result(rows())
    work.remember("original", [entry])
    work.remember("repeat", [entry])
    assert "Repeated output lines" in last(work)
    count = work.metrics.repeated_output_chars
    assert count > 0
    assert "Repeated output lines" in last(work)
    assert work.metrics.repeated_output_chars == count
    assert work.drop_oldest()
    assert entry in last(work)
    assert work.metrics.repeated_output_chars == count
    assert work.drop_oldest() and not work.drop_oldest()
    assert work.size == 0 and work.metrics.archived_turns_dropped == 2


def test_automatic_eviction_never_suppresses_only_surviving_copy():
    work = session(limit=5120)
    entry = result(rows())
    work.remember("x" * 2000, [entry])
    work.remember("y" * 2000, [entry])
    assert work.metrics.archived_turns_dropped == 1
    assert entry in last(work)
    assert work.metrics.repeated_output_chars == 0


def test_reordered_and_recombined_shell_rows_are_not_equivalent():
    work = session()
    original = rows()
    work.remember("first", [result(original)])
    for lines in (original[::-1], original[20:] + original[:20]):
        work.remember("changed", [result(lines)])
        assert result(lines) in last(work)
    work = session()
    alternate = rows(1000)
    work.remember("first", [result(original), result(alternate, index=2)])
    mixed = [a if i % 2 else b for i, (a, b) in enumerate(zip(original, alternate))]
    work.remember("combined", [result(mixed)])
    assert result(mixed) in last(work)


def test_non_exec_results_and_timeouts_never_suppress_evidence():
    work = session()
    work.remember("first", [result(rows(), label="Action"), result(rows(), timed_out=True)])
    work.remember("second", [result(rows())])
    assert result(rows()) in last(work)
    work.remember("third", [result(rows(), label="Action")])
    assert result(rows(), label="Action") in last(work)
