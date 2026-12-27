"""Exercise the review gate against an in-memory task filesystem, without model calls."""

from hashlib import sha256
from io import BytesIO
import json
import shlex
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from harness import Project
from model_client import Metrics
from task_tools import NUDGE, TaskTools


ZIP = "/work/O'Brien project/issued.zip"
PATH = "/work/loads.csv"
READ = {"tool": "inspect", "path": PATH, "operation": "read_text", "start": 1, "limit": 1}
LOADS = {"tool": "verify_design", "id": "roof", "path": PATH, "kind": "load_table",
         "source": "Roof drawing S01, table 1", "columns": ["Beam", "V [kN]"], "rows": 2,
         "units": {"V [kN]": "kN"}}


def archive(contents):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as package:
        package.writestr("loads.csv", contents)
    return buffer.getvalue()


class Files:
    instruction = "Complete the issued schedule using both source rows."
    workdir = "/work"
    mcp_servers = []
    mtime = "2026-12-27 12:00:00.123456789 +0000"

    def __init__(self):
        self.data = {PATH: b"Beam,V [kN]\nA,0\n", ZIP: archive("Beam,V [kN]\n")}
        self.reads = []
        self.hashes = []

    async def read_file(self, path):
        self.reads.append(path)
        return self.data[path]

    async def exec(self, command, timeout_sec):
        # Parse the quoted literal rather than invoking a shell on any platform.
        tokens = shlex.split(command)
        if tokens[:4] != ["stat", "-Lc", "%y", "--"]:
            raise AssertionError(command)
        path = tokens[4]
        output = self.mtime + "\n"
        if len(tokens) > 5:
            if tokens[5:] != ["&&", "sha256sum", "<", path]:
                raise AssertionError(command)
            self.hashes.append(path)
            output += sha256(self.data[path]).hexdigest() + "  -\n"
        return {"output": output, "exit_code": 0}


class LoopTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.files = Files()
        model = SimpleNamespace(max_calls=12, remaining=lambda: 300)
        self.project = Project(self.files, model, Metrics("fixture", "verified"))
        self.project.review = AsyncMock(return_value=[])
        self.tools = self.project.tools

    async def test_repeat_read_is_blocked_but_another_range_or_reviewer_is_allowed(self):
        first = await self.tools.run(READ)
        self.assertEqual(first["lines"][0]["at"], "L1")
        again = await self.tools.run(dict(reversed(list(READ.items()))))
        self.assertTrue(again["blocked"])
        self.assertEqual(self.files.reads, [PATH])
        self.assertIn(NUDGE, str(again))
        ledger = self.project.messages()[-1]["content"]
        for value in (PATH, self.files.mtime, sha256(self.files.data[PATH]).hexdigest()):
            self.assertIn(value, ledger)
        second = await self.tools.run({**READ, "start": 2})
        self.assertEqual(second["lines"][0]["at"], "L2")
        review = await self.tools.run(READ, reviewing=True)
        self.assertEqual(review["lines"], first["lines"])

    async def test_content_replacement_with_same_mtime_and_size_is_inspected(self):
        await self.tools.run(READ)
        self.files.data[PATH] = self.files.data[PATH].replace(b"Beam", b"Item")
        changed = await self.tools.run(READ)
        self.assertIn("Item", changed["lines"][0]["text"])
        self.assertEqual(self.files.reads, [PATH, PATH])
        # A timestamp change alone never establishes that a repair took place.
        self.files.mtime = "2026-12-27 12:02:00.123456789 +0000"
        self.assertTrue((await self.tools.run(READ))["blocked"])

    async def test_broken_remote_metadata_falls_back_to_rehashing_the_real_file(self):
        await self.tools.run(READ)
        self.files.exec = AsyncMock(return_value={"exit_code": 127, "output": "stat unavailable"})
        self.assertTrue((await self.tools.run(READ))["blocked"])
        self.files.data[PATH] = self.files.data[PATH].replace(b"Beam", b"Item")
        changed = await self.tools.run(READ)
        self.assertIn("Item", changed["lines"][0]["text"])
        self.assertIsNone(self.tools.versions[PATH]["mtime"])

    async def test_four_failed_zip_finishes_transfer_once_and_preserve_failure_until_repair(self):
        self.project.outputs = self.tools.set_manifest([{
            "path": ZIP, "member": "loads.csv", "columns": ["Beam", "V [kN]"],
            "numeric_columns": ["V [kN]"], "min_data_rows": 2
        }])
        for _ in range(4):
            self.assertIsNone(await self.project.finish("The package is ready."))
        self.assertEqual(self.files.reads, [ZIP])
        self.assertEqual(self.files.hashes, [ZIP] * 3)
        self.assertEqual(self.tools.blocked, 3)
        self.assertIn(NUDGE, str(self.project.last_findings))
        self.assertIn("complete data rows", str(self.project.last_findings))
        self.assertFalse(self.project.metrics.first_pass)
        self.project.review.assert_not_awaited()
        self.files.data[ZIP] = archive("Beam,V [kN]\nA,0\nB,1.25\n")
        self.assertEqual(await self.project.finish("Corrected."), "Corrected.")
        self.assertEqual(self.files.reads, [ZIP, ZIP])
        self.assertTrue(self.project.metrics.post_repair_pass)
        self.project.review.assert_awaited_once()

    async def test_unchanged_review_rejection_cannot_be_retried_to_fish_for_acceptance(self):
        self.project.outputs = [ZIP]
        self.project.review.side_effect = [["The CSV has no data rows."], []]
        self.assertIsNone(await self.project.finish("Ready."))
        self.assertIsNone(await self.project.finish("Really ready."))
        self.assertIn(NUDGE, str(self.project.last_findings))
        self.project.review.assert_awaited_once()
        self.assertEqual(self.files.reads, [ZIP])

    async def test_stricter_contract_is_checked_even_for_an_unchanged_archive(self):
        self.assertTrue((await self.tools.reopen(ZIP))["ok"])
        self.tools.set_manifest([{"path": ZIP, "member": "loads.csv", "min_data_rows": 1}])
        self.assertFalse((await self.tools.reopen(ZIP))["ok"])

    async def test_registered_design_check_holds_and_rechecks_before_review(self):
        self.project.outputs = [PATH]
        result, _ = await self.project.execute(LOADS)
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(self.tools.checks[LOADS["id"]], LOADS)
        self.assertIsNone(await self.project.finish("Ready."))
        self.project.review.assert_not_awaited()
        self.files.data[PATH] += b"B,1.25\n"
        self.assertEqual(await self.project.finish("Fixed."), "Fixed.")
        self.project.review.assert_awaited_once()
        records = self.project.review.await_args.args[1]
        self.assertTrue(any(r.get("status") == "pass" and r["ok"] for r in records))

    async def test_plain_output_survives_replacement_and_reset_alongside_a_manifest(self):
        missing = "/work/report.json"
        self.project.update({"outputs": [missing], "actions": [READ]})
        self.project.update({"outputs": [PATH], "deliverables": [{"path": ZIP}], "actions": [READ]})
        self.project.update({"outputs": [], "actions": [READ]})
        self.assertEqual(self.project.outputs, [missing, PATH, ZIP])
        self.assertIsNone(await self.project.finish("Everything is saved."))
        self.project.review.assert_not_awaited()
        self.assertIn(missing, str(self.project.last_findings))
        self.files.data[missing] = b'{"complete": true}'
        self.assertEqual(await self.project.finish("Fixed."), "Fixed.")

    async def test_initially_empty_output_lists_remain_valid_for_app_and_text_tasks(self):
        for apps in ([], [{"name": "register"}]):
            self.files.mcp_servers = apps
            self.files.instruction = "Read loads.csv and explain the units in the reply. " * 10
            project = Project(self.files, self.project.model, Metrics("fixture", "verified"))
            project.update({"outputs": [], "requirements": ["Explain units"], "actions": [READ]})
            self.assertEqual(project.outputs, [])
            self.assertEqual(await project.preflight(), [])

    async def test_worker_cannot_relax_a_mismatch_or_mutate_the_original_specification(self):
        action = {**LOADS, "columns": list(LOADS["columns"])}
        result = await self.tools.run(action)
        self.assertEqual(result["status"], "mismatch")
        action["columns"][1] = "Other"
        self.assertEqual(self.tools.checks["roof"], LOADS)
        with self.assertRaisesRegex(ValueError, "Existing check"):
            await self.tools.run({**LOADS, "rows": 1})
        self.assertIsNone(await self.project.finish("Dropped one row."))
        self.project.review.assert_not_awaited()
        self.files.data[PATH] += b"B,2\n"
        self.assertEqual(await self.project.finish("Included both rows."), "Included both rows.")

    async def test_passing_reconciliation_stays_locked_even_after_a_missing_value(self):
        check = {"tool": "reconcile", "id": "reaction", "formula": "v",
                 "inputs": {"v": {"value": 0, "unit": "kN", "source": "Schedule S1"}},
                 "target": {"path": PATH, "row": 1, "column": "V [kN]", "unit": "kN"}}
        self.assertEqual((await self.tools.run(check))["status"], "pass")
        self.files.data[PATH] = b"Beam,V [kN]\nA,\n"
        self.assertEqual((await self.tools.run(check))["status"], "inconclusive")
        with self.assertRaisesRegex(ValueError, "Existing check"):
            await self.tools.run({**check, "atol": 50})

    async def test_long_ids_cannot_alias_a_registered_check(self):
        valid = {**LOADS, "id": "a" * 100}
        await self.tools.run(valid)
        with self.assertRaisesRegex(ValueError, "100 characters"):
            await self.tools.run({**valid, "id": valid["id"] + "b"})
        self.assertEqual(self.tools.checks, {valid["id"]: valid})

    async def test_baseline_keeps_the_original_output_replacement_semantics(self):
        project = Project(self.files, self.project.model, Metrics("fixture", "baseline"))
        project.update({"outputs": [PATH], "actions": [READ]})
        project.update({"outputs": [ZIP], "actions": [READ]})
        self.assertEqual(project.outputs, [ZIP])

    async def test_invalid_source_stays_on_hold_until_corrected(self):
        self.files.data[PATH] += b"B,1.25\n"
        self.project.outputs = [PATH]
        result, _ = await self.project.execute({**LOADS, "source": ""})
        self.assertIn("error", result)
        self.assertIsNone(await self.project.finish("Ready."))
        self.project.review.assert_not_awaited()
        corrected, _ = await self.project.execute(LOADS)
        self.assertEqual(corrected["status"], "pass")
        self.assertEqual(await self.project.finish("Sources added."), "Sources added.")

    async def test_reviewer_cannot_accept_after_observing_a_failed_discipline_gate(self):
        self.project.outputs = [PATH]
        self.project.model.ask = AsyncMock(side_effect=[
            json.dumps({"actions": [LOADS]}), json.dumps({"accept": True})
        ])
        findings = await Project.review(self.project, "Ready.", await self.project.preflight())
        self.assertIn("mismatch", str(findings))
        self.assertIsNone(await self.project.finish("Ready again."))
        self.project.review.assert_not_awaited()

    async def test_output_and_design_gate_share_one_archive_copy_per_version(self):
        self.files.data[ZIP] = archive(self.files.data[PATH])
        self.project.outputs = [ZIP]
        spec = {**LOADS, "path": ZIP, "member": "loads.csv"}
        await self.project.execute(spec)
        self.files.reads.clear()
        self.assertIsNone(await self.project.finish("Ready."))
        self.assertIsNone(await self.project.finish("Ready."))
        self.assertEqual(self.files.reads, [ZIP])
        self.files.data[ZIP] = archive(self.files.data[PATH] + b"B,1.25\n")
        self.assertEqual(await self.project.finish("Fixed."), "Fixed.")
        self.assertEqual(self.files.reads, [ZIP, ZIP])

    async def test_reconciliation_retries_when_only_its_source_has_changed(self):
        source = "/work/design.csv"
        self.files.data[source] = b"Beam,V [kN]\nA,2\n"
        self.project.outputs = [PATH]
        ref = {"row": 1, "column": "V [kN]", "unit": "kN"}
        check = {"tool": "reconcile", "id": "reaction", "formula": "v",
                 "inputs": {"v": {**ref, "path": source}}, "target": {**ref, "path": PATH}}
        result, _ = await self.project.execute(check)
        self.assertEqual(result["status"], "mismatch")
        self.assertIsNone(await self.project.finish("Ready."))
        self.files.data[source] = b"Beam,V [kN]\nA,0\n"
        self.assertEqual(await self.project.finish("Source revision updated."), "Source revision updated.")
        self.project.review.assert_awaited_once()

    async def test_baseline_can_still_issue_duplicate_reads_for_paired_comparison(self):
        baseline = TaskTools(self.files, verified=False)
        self.assertEqual(await baseline.run(READ), await baseline.run(READ))
        self.assertEqual(self.files.reads, [PATH, PATH])
        self.assertFalse(self.files.hashes)

    async def test_archive_work_survives_eviction_and_repeated_stdout_is_flagged(self):
        project = self.project
        project.update({"outputs": [ZIP], "checkpoint": "Next fill computed loads",
                        "actions": [{"tool": "exec", "command": "ls"}]})
        project.track_shell({"tool": "write", "path": "/tmp/build.py", "purpose": "Loads"},
                            {"path": "/tmp/build.py", "bytes": 95})
        for cmd in ("ls", "ls ."):
            result = {"exit_code": 0, "output": "same_file.csv"}
            project.track_shell({"tool": "exec", "command": cmd}, result)
        self.assertIn("repeat", result)
        self.assertEqual(project.metrics.repeated_shell_results, 1)
        project.history = ["x" * 12000] * 5
        project.shell_turns = 3
        prompt = project.messages()[-1]["content"]
        for s in ("Next fill computed loads", "/tmp/build.py", "Loads", "WRITE and run"):
            self.assertIn(s, prompt)

    async def test_exec_failure_is_not_mistaken_for_a_tracked_write(self):
        project = self.project
        project.shell_turns = 3
        project.track_shell({"tool": "exec", "command": "ls"}, {"exit_code": 1, "output": "error"})
        project.track_shell({"tool": "write", "path": PATH}, {"error": "access denied"})
        self.assertFalse(project.scripts)
        self.assertFalse(project.shell_observations)
        self.assertEqual(project.shell_turns, 3)
