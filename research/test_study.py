"""Regression tests with fabricated records kept inside temporary directories."""

import csv
from pathlib import Path
import json
import shlex
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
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
                    cohort=["x", "y"], source_commit="a"*40, kit_commit="b"*40,
                    condition_commit="c"*40, submission="fixture", dev_set="d"*64, tasks_repo="example/fixture",
                    harness_tree="f"*64)
        (folder / "study.json").write_text(json.dumps(meta), encoding="utf-8")
        rows = []
        for key, score in zip(("x", "y"), scores):
            agent = run / key / "agent"
            agent.mkdir(parents=True)
            metrics = dict(variant=variant, model="model", max_calls=12, calls=4,
                           usage_calls=3 if key == "x" else 4, prompt_tokens=100, completion_tokens=5,
                           checks=2, repairs=1, stop_reason="finished")
            (agent / "serve.log").write_text("PLE_METRICS " + json.dumps(metrics), encoding="utf-8")
            rows.append(dict(id=key, score=score, measured=True, seconds=10, trial=key,
                             tokens={"input": 100, "output": 5}, status="graded"))
        official = dict(model=meta["model"], complete=True, unmeasured=[], judge_model="test-judge",
                        tasks_revision="e"*40, tasks_repo=meta["tasks_repo"], submission="fixture", tasks=rows)
        (run / "results.json").write_text(json.dumps(official), encoding="utf-8")
        export = dict(harness=dict(name="fixture", model_api=meta["model"], tree="f"*64,
                                   dirty=False, commit=meta["condition_commit"]), dev_set=meta["dev_set"],
                      rows=[dict(task=r["id"], trial=r["trial"], measured=True,
                                 reward=r["score"], ended=r["status"]) for r in rows])
        (run / "export.json").write_text(json.dumps(export), encoding="utf-8")
        return folder

    def test_matched_changes_and_missing_usage(self):
        base = study.read_condition(self.fake_run("b", "baseline", [.5, .7]), False)
        full = study.read_condition(self.fake_run("v", "verified", [1, .5]), False)
        pair, = study.paired([base, full])
        self.assertAlmostEqual(pair["mean_delta"], .15)
        self.assertEqual((pair["improved"], pair["tied"], pair["regressed"]), (1, 0, 1))
        self.assertEqual((pair["from_score"], pair["to_score"]), (.6, .75))
        self.assertIsNone(pair["delta_tokens"])
        self.assertEqual(pair["delta_calls"], 0)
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
        (kit/"eval/dev_set.yaml").write_text("tasks_repo: example/fixture\ntasks:\n- id: x\n- id: y\n",
                                            encoding="utf-8")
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
        args.out, args.model = self.root / "local", "openai-compatible/atlas-local"
        args.model_base_url = "http://localhost:8090/v1"
        with redirect_stdout(StringIO()) as transcript:
            self.assertEqual(study.launch(args), 0)
        command = shlex.split(transcript.getvalue().splitlines()[-1])
        self.assertEqual(command[command.index("--model-base-url") + 1], args.model_base_url)
        spec = study.yaml.safe_load((args.out/"entry/submission.yaml").read_text(encoding="utf-8"))
        self.assertEqual(spec["model_base_url"], "https://llm.example.org/v1")
        self.assertNotIn("localhost", str(spec))
        args.out = self.root / "matrix"
        args.model_a, args.model_b = "google-cloud/gemini-4-neon", "openai-compatible/gpt-oss-120b"
        with self.assertRaisesRegex(ValueError, "runtime model base URL"):
            study.prepare_matrix(args)
        self.assertFalse(args.out.exists())
        args.model_b_base_url = "http://10.0.0.12:8091/v1"
        args.model_a_env_file, args.model_b_env_file = self.root/"a.env", self.root/"b.env"
        with redirect_stdout(StringIO()) as transcript:
            self.assertEqual(study.prepare_matrix(args), 0)
        self.assertEqual(transcript.getvalue().count("--attempts 1"), 6)
        self.assertEqual(transcript.getvalue().count("--model-base-url " + args.model_b_base_url), 2)
        self.assertEqual(transcript.getvalue().count("a.env"), 4)
        self.assertEqual(transcript.getvalue().count("b.env"), 2)
        for name, family, variant, cap in study.STUDY_PLAN:
            metadata = study.load(args.out/name/"study.json")
            self.assertEqual(metadata["model"], getattr(args, "model_" + family))
            manifest = study.yaml.safe_load((args.out/name/"entry/submission.yaml").read_text(encoding="utf-8"))
            self.assertEqual(manifest.get("model_base_url"), study.LOCAL_PLACEHOLDER if family == "b" else None)
            self.assertEqual((metadata["variant"], metadata["cap"]), (variant, cap))
            self.assertEqual(metadata["selected"], ["x", "y"])
            self.assertFalse((args.out/name/"run").exists())
        (source/"submission.yaml").write_text(original + "# dirty\n", encoding="utf-8")
        args.out = self.root / "dirty"
        with self.assertRaisesRegex(ValueError, "tracked source changes"):
            study.launch(args)

    def test_runtime_url_rejects_embedded_secrets_and_mismatched_models(self):
        for bad in ("https://user:secret@example.org/v1", "http://@localhost/v1",
                    "http://localhost:0/v1", "https://model.example/v1?key=secret",
                    "http://localhost:1234/v1/chat/completions", "http://localhost:8000/v1\n",
                    study.LOCAL_PLACEHOLDER, "http://localhost:notaport", "ftp://example.org"):
            with self.subTest(url=bad), self.assertRaisesRegex(ValueError, "credential-free"):
                study.check_endpoint("openai-compatible/local", bad)
        with self.assertRaisesRegex(ValueError, "requires openai-compatible"):
            study.check_endpoint("google-cloud/gemini-4-neon", "http://127.0.0.1:8090/v1")

    def test_export_must_prove_the_prepared_clean_commit_and_same_scores(self):
        folder = self.fake_run("a", "verified", [.5, 0])
        path = folder / "run/export.json"
        original = path.read_text(encoding="utf-8")
        for field, value, message in [
            ("dirty", True, "clean harness"), ("commit", "b"*40, "commit"),
            ("tree", "a"*64, "tree"), ("model_api", "different/model", "exported model")
        ]:
            with self.subTest(field=field):
                record = json.loads(original)
                record["harness"][field] = value
                path.write_text(json.dumps(record), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    study.read_condition(folder, True)

    def test_reject_incomplete_telemetry_and_changed_trial(self):
        folder = self.fake_run("a", "verified", [.5, 0])
        path = folder/"run/x/agent/serve.log"
        original = path.read_text()
        for content, error in [("", "one PLE_METRICS"), (original+"\n"+original, "one PLE_METRICS"),
                               (original.replace('"model": "model"', '"model": "other"'), "runtime model"),
                               (original.replace('"prompt_tokens": 100', '"prompt_tokens": 99'), "input token"),
                               (original.replace('"calls": 4', '"calls": -1'), "counter")]:
            with self.subTest(error=error):
                path.write_text(content)
                with self.assertRaisesRegex(ValueError, error):
                    study.read_condition(folder, True)
        path.write_text(original)
        export = folder/"run/export.json"
        record = study.load(export)
        record["rows"][0]["reward"] = .7
        export.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "export and result"):
            study.read_condition(folder, True)
        record["dev_set"] = "f"*64
        export.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dev set mismatch"):
            study.read_condition(folder, True)

    def test_scaling_requires_increasing_cost_and_a_narrow_paired_interval(self):
        conditions = []
        for cap, score in [(16, .3), (32, .45), (64, .452)]:
            tasks = {f"t{i}": dict(score=score, calls=cap, seconds=100, tokens=cap*30)
                     for i in range(29)}
            conditions.append(dict(model="example/a", variant="verified", cap=cap, tasks=tasks))
        early, last = study.scaling(conditions, "calls")
        self.assertFalse(early["plateau_supported"])
        self.assertAlmostEqual(last["mean_delta"], .002)
        self.assertTrue(last["plateau_supported"])
        self.assertFalse(study.scaling(conditions, "seconds")[-1]["plateau_supported"])
        conditions[-1]["tasks"]["t1"]["score"] = .99
        self.assertFalse(study.scaling(conditions, "calls")[-1]["plateau_supported"])

    def test_wrong_runtime_budget_and_stale_annotations_are_rejected(self):
        folder = self.fake_run("v", "verified", [1, .5])
        full = study.read_condition(folder, True)
        notes = self.root / "notes.csv"
        notes.write_text("condition,task,score,primary_cause,evidence\nb,y,0.5,unit error,row1\n",
                         encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "different condition"):
            study.loss_labels(full, notes)
        log = folder / "run/y/agent/serve.log"
        log.write_text('PLE_METRICS {"max_calls": 24, "calls": 5}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "runtime budget"):
            study.read_condition(folder, True)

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
        with (opts.out/"tasks.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(float(rows[-1]["delta_vs_baseline"]), .25)
        with (opts.out/"scaling.csv").open() as f:
            self.assertEqual(list(csv.DictReader(f)), [])
