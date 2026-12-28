"""Synthetic report fixtures only. Images are rendered in memory or in pytest's tmp_path."""
import csv
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
from statistics import mean

from PIL import Image
import pytest

pytest.importorskip("matplotlib")
from matplotlib.text import Text

from research import local_figures as charts


@pytest.fixture
def report(tmp_path, monkeypatch):
    tasks = [f"synthetic-{n:02d}" for n in range(29)]
    monkeypatch.setattr(charts.gate, "COHORT", sha256("\n".join(tasks).encode()).hexdigest())
    conditions, rows, reviews = [], [], []
    for i, (name, (alias, mode, cap, _)) in enumerate(charts.PLAN.items()):
        scores = [0.0] * 27 + [.25, 1.0]
        calls = [cap - 1] * 28 + [cap]
        common = dict(token_budget=1000, tokens="", seconds=20, condition=name)
        conditions.append(dict(**common, model=f"openai-compatible/{alias}", variant=mode, cap=cap, n=29,
                               score=mean(scores), calls=mean(calls), source_commit="a" * 40,
                               condition_commit=str(i + 1) * 40, dev_set=charts.gate.DEV_SET,
                               harness_tree=str(i + 1) * 64, judge="atlas-ple-gemma",
                               dataset_revision="b" * 40, kit_commit="c" * 40))
        for task, score, used in zip(tasks, scores, calls):
            rows.append(dict(**common, task=task, score=score, calls=used, trial=f"jobs/{task}",
                             status="ok", stop="budget"))
            if name == charts.FOCUS:
                reviews.append(dict(condition=name, task=task, score=score, primary_cause="", evidence=""))
    for r in reviews[:20]:
        r.update(primary_cause="No submission found by grader", evidence="PRIVATE_EVIDENCE:2")
    reviews[27].update(primary_cause="Unit mismatch", evidence="PRIVATE_EVIDENCE:8")
    steps = [dict(model=conditions[0]["model"], variant="verified", low_cap=4, high_cap=8,
                  cost_axis="calls", tasks=29, from_score=mean(scores), to_score=mean(scores), mean_delta=0,
                  from_calls=conditions[1]["calls"], to_calls=conditions[0]["calls"],
                  from_seconds=20, to_seconds=20, from_tokens="", to_tokens="")]
    return {"conditions": conditions, "tasks": rows, "scaling": steps, "failure-review": reviews}


def save(folder, report):
    for name, rows in report.items():
        with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as dest:
            writer = csv.DictWriter(dest, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)


def check_layout(fig):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    boxes = []
    for obj in fig.findobj(Text):
        if obj.get_visible() and obj.get_text():
            assert "PRIVATE_EVIDENCE" not in obj.get_text()
            box = (obj.get_bbox_patch() or obj).get_window_extent(renderer)
            assert fig.bbox.contains(box.x0, box.y0) and fig.bbox.contains(box.x1, box.y1)
            boxes.append(box)
    assert not any(a.overlaps(b) for a, b in combinations(boxes, 2))


def test_measured_means_and_review_accounting(tmp_path, report):
    save(tmp_path, report)
    points, counts, source = charts.read_report(tmp_path)
    assert [p.cap for p in points] == [8, 4, 8, 8]
    assert [p.calls for p in points] == pytest.approx([7 + 1 / 29, 3 + 1 / 29, 7 + 1 / 29, 7 + 1 / 29])
    assert all(p.score == 1.25 / 29 for p in points)
    assert counts == {"No submission found by grader": 20, "Unit mismatch": 1,
                      "Unresolved loss": 7, "Full credit": 1}
    fig = charts.failure_figure(counts, source)
    check_layout(fig)
    assert sum(p.get_width() for p in fig.axes[0].patches) == pytest.approx(915 - 458)


def test_pngs_are_distinct_and_only_written_to_selected_directory(tmp_path, report):
    save(tmp_path, report)
    out = tmp_path / "synthetic"
    assert charts.main(["--study", str(tmp_path), "--out", str(out)]) == 0
    assert not list(tmp_path.glob("*.png"))
    assert {p.name for p in out.iterdir()} == {"score-vs-cost.png", "failure-breakdown.png"}
    assert len({charts.gate._figure(p) for p in out.iterdir()}) == 2
    for p in out.iterdir():
        with Image.open(p) as image:
            assert image.width >= 1920 and image.height >= 1080
        assert b"PRIVATE_EVIDENCE" not in p.read_bytes()


@pytest.mark.parametrize("table,column,value", [
    ("conditions", "model", "openai-compatible/another"),
    ("conditions", "variant", "baseline"),
    ("conditions", "judge", "different"),
    ("conditions", "source_commit", "e" * 40),
    ("conditions", "dataset_revision", "e" * 40),
    ("conditions", "score", 0),
    ("tasks", "score", "nan"),
    ("tasks", "calls", 9),
    ("tasks", "status", "unmeasured"),
    ("scaling", "from_calls", 4),
    ("failure-review", "evidence", " "),
    ("failure-review", "task", "synthetic-01"),
    ("failure-review", "primary_cause", "Full credit"),
    ("failure-review", "primary_cause", "C:/private/path"),
])
def test_invalid_evidence_preserves_existing_chart(tmp_path, report, table, column, value, capsys):
    report[table][0][column] = value
    save(tmp_path, report)
    existing = tmp_path / "score-vs-cost.png"
    existing.write_bytes(b"synthetic")
    assert charts.main(["--study", str(tmp_path)]) == 2
    assert "PRIVATE_EVIDENCE" not in capsys.readouterr().err
    assert existing.read_bytes() == b"synthetic" and not (tmp_path / "failure-breakdown.png").exists()


@pytest.mark.parametrize("table", ["conditions", "tasks", "failure-review"])
def test_incomplete_study_fails_closed(tmp_path, report, table):
    report[table].pop()
    save(tmp_path, report)
    with pytest.raises(charts.gate.INVALID):
        charts.read_report(tmp_path)


@pytest.mark.parametrize("field,value", [("condition", "gemma-b8"), ("primary_cause", ""),
                                        ("primary_cause", "W" * 57)])
def test_wrong_focus_or_unreviewed_study_rejected(tmp_path, report, field, value):
    for row in report["failure-review"]:
        if row[field]:
            row[field] = value
    save(tmp_path, report)
    with pytest.raises(ValueError):
        charts.read_report(tmp_path)


@pytest.mark.parametrize("calls,scores", [
    ([4] * 4, [0.] * 4),
    ([0.] * 4, [1.] * 4),
    ([4, 4, 4, 4 + 1 / 29], [0, .000001 / 29, .000002 / 29, .000003 / 29]),
    ([7.98, 3.98, 8, 8], [.016, .2, .2, .2]),
])
def test_tied_and_near_tied_markers_keep_true_coordinates(tmp_path, report, calls, scores):
    save(tmp_path, report)
    points, _, source = charts.read_report(tmp_path)
    sample = [replace(p, calls=c, score=s) for p, c, s in zip(points, calls, scores)]
    fig = charts.score_figure(sample, source)
    check_layout(fig)
    measured = [tuple(line.get_xydata()[0]) for line in fig.axes[1].lines if line.get_marker() == "o"]
    assert measured == list(zip(calls, scores))
    assert len(set(charts._score_strings(sample))) == len(set(scores))


def test_many_reviewed_categories_keep_complete_labels_and_zero_rows(tmp_path, report):
    for i, row in enumerate(report["failure-review"][:-1]):
        row.update(primary_cause=f"An example synthetic label with several extra words {i}",
                   evidence="PRIVATE_EVIDENCE:4")
    save(tmp_path, report)
    _, counts, source = charts.read_report(tmp_path)
    fig = charts.failure_figure(counts, source)
    check_layout(fig)
    assert {obj.get_text() for obj in fig.axes[0].texts} >= {"Unresolved loss", "0", "0.0%", "Full credit"}
