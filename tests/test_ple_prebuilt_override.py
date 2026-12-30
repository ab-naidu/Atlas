"""Offline guards for the private PLE image-reuse condition."""

from __future__ import annotations

import json
import pathlib
import shutil
import tempfile
import unittest
from unittest import mock

from scripts import ple_prebuilt_override as override


class PrebuiltOverrideTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = pathlib.Path(self.temporary.name)
        self.task_id = "sample-task"
        self.source = root / "source" / self.task_id
        self.source.mkdir(parents=True)
        (self.source / "environment").mkdir()
        (self.source / "environment" / "Dockerfile").write_bytes(
            b"FROM python:3.12-slim\n"
        )
        (self.source / "evidence.txt").write_bytes(b"original\n")
        original_toml = (
            '[metadata]\nverifier_image = "task"\n\n'
            '[environment]\nnetwork_mode = "public"\n'
        )
        (self.source / "task.toml").write_bytes(original_toml.encode())
        env_sha = override.tree_sha256(self.source / "environment")
        self.tag = f"plebench-task-{self.task_id}:{env_sha[:20]}"
        self.ref = f"plebench-task-{self.task_id}@sha256:{'a' * 64}"
        self.image_info = {
            "tag": self.tag, "reference": self.ref,
            "image_id": f"sha256:{'a' * 64}",
        }
        self.run = root / "run"
        verifier = self.run / "tasks" / self.task_id / "tests" / "Dockerfile"
        verifier.parent.mkdir(parents=True)
        verifier.write_bytes(f"FROM {self.tag}\nCOPY . /tests\n".encode())
        (self.run / "results.json").write_bytes(b'{"tasks": []}\n')
        self.output = root / "override"
        target = self.output / "tasks" / self.task_id
        target.parent.mkdir(parents=True)
        shutil.copytree(self.source, target)
        task_toml = target / "task.toml"
        task_toml.write_bytes(override.insert_image(task_toml.read_bytes(), self.ref))
        self.manifest = self.output / "manifest.json"
        self.manifest.write_text(json.dumps({
            "version": 1,
            "run": str(self.run),
            "results_sha256": override.file_digest(self.run / "results.json"),
            "source_tasks": str(self.source.parent),
            "tasks": [{
                "id": self.task_id,
                "source_sha256": override.tree_sha256(self.source),
                "environment_sha256": env_sha,
                "image": self.image_info,
            }],
        }), encoding="utf-8")

    def check(self) -> None:
        with mock.patch.object(override, "image", return_value=self.image_info):
            override.verify(self.manifest)

    def test_detects_changed_file_and_image_identity(self) -> None:
        self.check()
        copied = self.output / "tasks" / self.task_id
        (copied / "evidence.txt").write_bytes(b"changed\n")
        with self.assertRaisesRegex(ValueError, "file changed"):
            self.check()
        (copied / "evidence.txt").write_bytes(b"original\n")
        wrong = dict(self.image_info, image_id=f"sha256:{'b' * 64}")
        with mock.patch.object(override, "image", return_value=wrong):
            with self.assertRaisesRegex(ValueError, "pinned image changed"):
                override.verify(self.manifest)

    def test_toml_insertion_is_one_line_and_rejects_extra_change(self) -> None:
        copied = self.output / "tasks" / self.task_id / "task.toml"
        source = (self.source / "task.toml").read_bytes()
        self.assertEqual(
            copied.read_bytes().replace(
                f'docker_image = "{self.ref}"\n'.encode(), b"", 1
            ),
            source,
        )
        copied.write_bytes(copied.read_bytes() + b"extra = 1\n")
        with self.assertRaisesRegex(ValueError, "beyond one line"):
            self.check()


if __name__ == "__main__":
    unittest.main()
