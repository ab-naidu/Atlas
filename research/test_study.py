"""Regression tests with fabricated records kept inside temporary directories."""

import csv
from pathlib import Path
import json
import tempfile
import unittest
from types import SimpleNamespace

from research import study


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def fake_run(self, name, variant, scores):
        folder = self.root / name
        run = folder / "run"
        run.mkdir(parents=True)
        meta = dict(model="example/model", variant=variant, cap=12, selected=["x", "y"],
                    cohort=["x", "y"], source_commit="source", kit_commit="kit")
        (folder / "study.json").write_text(json.dumps(meta), encoding="utf-8")
        rows = []
        for key, score in zip(("x", "y"), scores):
            agent = run / key / "agent"
            agent.mkdir(parents=True)
            metrics = dict(variant=variant, calls=4, usage_calls=3 if key == "x" else 4)
            (agent / "serve.log").write_text("PLE_METRICS " + json.dumps(metrics), encoding="utf-8")
            rows.append(dict(id=key, score=score, measured=True, seconds=10, trial=key,
                             tokens={"input": 100, "output": 5}, status="graded"))
        official = dict(model=meta["model"], complete=True, unmeasured=[], judge_model="test-judge",
                        tasks_revision="test-revision", tasks=rows)
        (run / "results.json").write_text(json.dumps(official), encoding="utf-8")
        return folder

    def test_matched_changes_and_missing_usage(self):
        base = study.read_condition(self.fake_run("b", "baseline", [.5, .7]), False)
        full = study.read_condition(self.fake_run("v", "verified", [1, .5]), False)
        pair, = study.paired([base, full])
        self.assertAlmostEqual(pair["mean_delta"], .15)
        self.assertEqual((pair["improved"], pair["tied"], pair["regressed"]), (1, 0, 1))
        self.assertIsNone(study.mean_metric(full["tasks"].values(), "tokens"))
        self.assertEqual(full["tasks"]["y"]["tokens"], 105)

    def test_prepare_uses_committed_code_and_isolates_the_manifest(self):
        source, kit = self.root / "source", self.root / "kit"
        for folder in (source, kit):
            folder.mkdir()
            study.git(folder, "init", "--quiet")
            study.git(folder, "config", "user.name", "Fixture")
            study.git(folder, "config", "user.email", "fixture@localhost")
        original = "name: example\nmodel_api: example/original\nserve: python serve.py\n"
        (source / "submission.yaml").write_text(original, encoding="utf-8")
        (kit/"eval").mkdir()
        (kit/"eval/run.py").write_text("raise AssertionError('unexpected launch')\n", encoding="utf-8")
        (kit/"eval/dev_set.yaml").write_text("tasks:\n- id: x\n- id: y\n", encoding="utf-8")
        for folder in (source, kit):
            study.git(folder, "add", ".")
            study.git(folder, "commit", "--quiet", "-m", "Fixture")
        (source/"local.env").write_text("untracked fixture\n", encoding="utf-8")
        args = SimpleNamespace(entry=source, kit=kit, out=self.root/"prepared", model="google-cloud/example",
                               model_base_url=None, variant="verified", cap=12, tasks="x", env_file=None,
                               trials=1, prepare_only=True)
        self.assertEqual(study.launch(args), 0)
        spec = study.yaml.safe_load((args.out/"entry/submission.yaml").read_text(encoding="utf-8"))
        self.assertEqual(spec["env"], {"PLE_VARIANT": "verified", "PLE_MAX_CALLS": "12"})
        self.assertEqual((source/"submission.yaml").read_text(encoding="utf-8"), original)
        self.assertFalse((args.out/"entry/local.env").exists())
        self.assertFalse((args.out/"run").exists())
        self.assertEqual(study.load(args.out/"study.json")["selected"], ["x"])

    def test_report_requires_complete_cohort(self):
        folder = self.fake_run("b", "baseline", [1, 0])
        file = folder / "study.json"
        meta = study.load(file)
        meta["cohort"].append("third")
        file.write_text(json.dumps(meta), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "cohort"):
            study.read_condition(folder, False)
        self.assertEqual(len(study.read_condition(folder, True)["tasks"]), 2)
        file = folder / "run/results.json"
        official = study.load(file)
        official["complete"] = False
        file.write_text(json.dumps(official), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unmeasured"):
            study.read_condition(folder, True)

    def test_review_needs_evidence_for_a_lost_point(self):
        full = study.read_condition(self.fake_run("v", "verified", [1, .5]), False)
        self.assertEqual(study.loss_labels(full, None), {"x": "Full credit", "y": "Unreviewed lost credit"})
        infile = self.root / "notes.csv"
        infile.write_text("task,primary_cause,evidence\ny,unit error,\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "evidence"):
            study.loss_labels(full, infile)

    def test_rendering_uses_reviewed_labels(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("report rendering uses the optional matplotlib dependency")
        base = self.fake_run("base", "baseline", [1, .5])
        full = self.fake_run("full", "verified", [1, .75])
        opts = SimpleNamespace(conditions=[base, full], pilot=True, focus="full", annotations=None,
                               out=self.root/"report", cost="seconds")
        self.assertEqual(study.analyze(opts), 0)
        self.assertTrue((opts.out/"score-vs-cost.png").stat().st_size > 1000)
        self.assertTrue((opts.out/"failure-breakdown.png").stat().st_size > 1000)
        with (opts.out/"conditions.csv").open() as f:
            summaries = list(csv.DictReader(f))
        self.assertEqual(float(summaries[1]["score"]), .875)
        self.assertEqual(summaries[1]["tokens"], "")
