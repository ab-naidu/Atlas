"""Offline paired-plot tests use only synthetic task rows."""
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from research import paired_figures as plots


def fixture():
    models = {}
    for name, missing in [(plots.GEMMA, 1), (plots.QWEN, 2)]:
        rows = []
        for i in range(29):
            scored = i != missing
            score = 1 if i in (0, 1, 2) else 0
            rows.append(dict(task=f"synthetic-{i}", measured=scored, score=score if scored else None,
                             calls=8 if scored else None, tokens=10000 + 1000 * i if scored else None,
                             category="Other missing grade" if not scored else
                             plots.INVALID if score else "Missing ZIP archive"))
        models[name] = dict(measured=28, unmeasured=1, full_cohort_mean=None, rows=rows)
    return {**plots.PINNED, "models": models}


class PairedFiguresTest(unittest.TestCase):
    def test_pair_by_id_excludes_unmatched_scores_and_keeps_missing_cost(self):
        data = fixture()
        rows = data["models"][plots.QWEN]["rows"]
        rows[0]["tokens"] = None
        rows.reverse()
        pairs, stats = plots.compare(data)
        self.assertEqual(stats["tasks_measured_for_both"], 27)
        for name in pairs:
            self.assertAlmostEqual(stats["means_on_those_tasks"][name], 1 / 27)
            self.assertEqual(pairs[name][0]["category"], plots.INVALID)
        self.assertIsNone(pairs[plots.QWEN][0]["tokens"])

    def test_reject_mismatched_cohort_partial_mean_and_duplicate_ids(self):
        for change in ({"measured": 29}, {"full_cohort_mean": .3},
                       {"task": "different"}, {"task": "synthetic-3"}):
            with self.subTest(change=change):
                data = fixture()
                gemma = data["models"][plots.GEMMA]
                (gemma["rows"][0] if "task" in change else gemma).update(change)
                with self.assertRaises(ValueError):
                    plots.compare(data)

    def test_reject_imputed_grades_invalid_costs_and_mislabelled_outcomes(self):
        for index, change in [(1, {"score": 0}), (1, {"tokens": 0}), (0, {"score": float("nan")}),
                              (0, {"score": True}), (0, {"calls": 9}), (0, {"tokens": -1}),
                              (3, {"category": plots.INVALID}), (3, {"source_run": "private"})]:
            with self.subTest(change=change):
                data = fixture()
                data["models"][plots.GEMMA]["rows"][index].update(change)
                with self.assertRaises(ValueError):
                    plots.compare(data)

    def test_render_both_public_figures_in_temporary_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            plots.render(fixture(), out)
            for filename in ("local-score-vs-tokens.png", "local-failure-breakdown.png"):
                with Image.open(out / filename) as image:
                    image.verify()
