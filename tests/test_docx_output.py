"""The Word output path creates a real document without replacing source files."""

import io
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import xml.etree.ElementTree as ET
import zipfile

import harness
import task_tools
from docx_output import checked_target, render_docx, validate_docx_bytes, validate_docx_file
from model_client import Metrics
from task_tools import LargeProjectFile, TaskTools


class WordPackageTests(unittest.TestCase):
    def test_rendered_text_is_a_linked_ooxml_document(self):
        package = render_docx("Length < 10 m & checked\nSecond paragraph")
        validate_docx_bytes(package)
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            document = ET.fromstring(archive.read("word/document.xml"))
        words = [node.text for node in document.iter()
                 if node.tag.endswith("}t")]
        self.assertEqual(words, ["Length < 10 m & checked", "Second paragraph"])

    def test_plain_text_with_docx_name_fails_format_gate(self):
        with self.assertRaisesRegex(ValueError, "OOXML ZIP"):
            validate_docx_bytes(b"Engineering memo, but not a Word package")

    def test_target_needs_exact_brief_path_and_workspace(self):
        target = "/filesystem/output/memo.docx"
        checked_target(target, "/filesystem", f"Write {target}", [target])
        checked_target(target, "/filesystem", f"Write {target}.", [target])
        for path, brief in [
            ("/filesystem/output/memo.docx", "Write a memo.docx"),
            (target, f"Write {target}.backup instead"),
            ("/filesystem/../other/memo.docx", "Write /filesystem/../other/memo.docx"),
            ("/elsewhere/memo.docx", "Write /elsewhere/memo.docx"),
        ]:
            with self.subTest(path=path, brief=brief), self.assertRaises(ValueError):
                checked_target(path, "/filesystem", brief, [path])

    def test_larger_saved_word_file_still_gets_structural_check(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "large.docx"
            path.write_bytes(render_docx("A sourced memo"))
            with zipfile.ZipFile(path, "a") as archive:
                archive.writestr("word/media/payload.bin", os.urandom(4_100_000),
                                 compress_type=zipfile.ZIP_STORED)
            self.assertGreater(path.stat().st_size, 4_000_000)
            validate_docx_file(path)

    def test_oversized_required_xml_is_rejected_before_decompression(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "compressed-large-xml.docx"
            with zipfile.ZipFile(io.BytesIO(render_docx("A memo"))) as source:
                content = source.read("[Content_Types].xml")
                relations = source.read("_rels/.rels")
            document = (b'<w:document xmlns:w="http://schemas.openxmlformats.org/'
                        b'wordprocessingml/2006/main"><w:body><w:p>' +
                        b"A" * 8_000_001 + b"</w:p></w:body></w:document>")
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("[Content_Types].xml", content)
                archive.writestr("_rels/.rels", relations)
                archive.writestr("word/document.xml", document)
            self.assertLess(path.stat().st_size, 100_000)
            original_read = zipfile.ZipFile.read

            def reject_large_read(archive, name, *args, **kwargs):
                if name == "word/document.xml":
                    raise AssertionError("Oversized XML was decompressed")
                return original_read(archive, name, *args, **kwargs)

            with patch.object(zipfile.ZipFile, "read", reject_large_read):
                with self.assertRaisesRegex(ValueError, "Word XML part is too large"):
                    validate_docx_file(path)


class OversizedWordPreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_over_64mb_word_output_is_held_for_review(self):
        tools = TaskTools(object())
        with patch.object(tools, "checked_file",
                          new=AsyncMock(side_effect=LargeProjectFile("too large"))):
            record = await tools.reopen("/filesystem/large.docx")
        self.assertFalse(record["ok"])
        self.assertIn("over the 64 MB", record["error"])


class LocalTaskSession:
    mcp_servers = []

    def __init__(self, root):
        self.workdir = str(root)
        self.output = str(root / "memo.docx")
        self.instruction = f"Write a short engineering memo to {self.output}."

    async def write_file(self, path, data):
        Path(path).write_bytes(data if isinstance(data, bytes) else data.encode())
        return Path(path).stat().st_size

    async def exec(self, command, timeout_sec=120):
        argv = shlex.split(command)
        if argv[0] == "python3" and argv[1] == "-c":
            command = [sys.executable, *argv[1:]]
        finished = subprocess.run(command, shell=isinstance(command, str),
                                  capture_output=True, text=True, timeout=min(timeout_sec, 10))
        return {"exit_code": finished.returncode, "output": finished.stdout + finished.stderr,
                "timed_out": False}

    async def read_file(self, path):
        return Path(path).read_bytes()


@unittest.skipIf(os.name == "nt", "POSIX task workspace is exercised in WSL")
class WordOutputIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.session = LocalTaskSession(self.root)
        self.metrics = Metrics(model="local-test", variant="verified")
        model = type("DummyModel", (), {"max_calls": 8})()
        self.project = harness.Project(self.session, model, self.metrics)
        self.project.outputs = [self.session.output]

    async def test_explicit_new_output_is_written_and_reopened_as_docx(self):
        result, image = await self.project.execute({
            "tool": "write", "path": self.session.output,
            "text": "Pipe length: 10 m\nSource: measured sections",
        })
        self.assertIsNone(image)
        self.assertEqual(result["format"], "docx_ooxml")
        saved = Path(self.session.output).read_bytes()
        validate_docx_bytes(saved)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(saved)))
        # The kit's local test venv lacks optional workbook parsers. Stub the
        # generic parser so this exercise isolates the new deterministic gate.
        with patch.object(task_tools, "parse", new=AsyncMock(
                return_value={"files": [{"ok": True, "checks": []}]})):
            record = await self.project.tools.reopen(self.session.output)
        self.assertTrue(record["ok"], record)
        self.assertIn("OOXML package structure and relationships verified",
                      record["checks"])
        self.assertEqual(list(self.root.glob(".atlas_docx_*.tmp")), [])

    async def test_preflight_rejects_plain_text_word_file(self):
        Path(self.session.output).write_text("Not a Word document")
        record = await self.project.tools.reopen(self.session.output)
        self.assertFalse(record["ok"])
        self.assertIn("OOXML ZIP", record["error"])

    async def test_existing_document_is_never_replaced(self):
        output = Path(self.session.output)
        output.write_bytes(b"existing customer file")
        result, _ = await self.project.execute({
            "tool": "write", "path": self.session.output, "text": "New text",
        })
        self.assertIn("error", result)
        self.assertEqual(output.read_bytes(), b"existing customer file")
        self.assertEqual(list(self.root.glob(".atlas_docx_*.tmp")), [])

    async def test_short_scratch_write_cleans_up_and_does_not_create_output(self):
        async def short_write(path, data):
            Path(path).write_bytes(data[:4])
            return 4
        self.session.write_file = short_write
        result, _ = await self.project.execute({
            "tool": "write", "path": self.session.output, "text": "New text",
        })
        self.assertIn("error", result)
        self.assertFalse(Path(self.session.output).exists())
        self.assertEqual(list(self.root.glob(".atlas_docx_*.tmp")), [])

    async def test_symlink_parent_cannot_escape_workspace(self):
        outside = self.root.parent / (self.root.name + "-outside")
        outside.mkdir()
        self.addCleanup(lambda: outside.rmdir())
        linked = self.root / "linked"
        linked.symlink_to(outside, target_is_directory=True)
        target = str(linked / "memo.docx")
        self.session.instruction += f" Also write {target}."
        self.project.outputs.append(target)
        result, _ = await self.project.execute({
            "tool": "write", "path": target, "text": "No escape",
        })
        self.assertIn("error", result)
        self.assertFalse((outside / "memo.docx").exists())
