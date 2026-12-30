"""Deliverable and evidence operations over the official task-container protocol."""

import asyncio
import contextlib
import hashlib
import json
import re
import secrets
import shlex
from collections import OrderedDict
from copy import deepcopy
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from engineering_tools import EngineeringTools, validate_deliverable, validate_discipline, check_sheet_samples
from docx_output import validate_docx_file
from brief_limits import ground_ranking
from energy_balance import validate_balance
from feasible_options import rank_options
from geometry_checks import validate_geometry
from parser_worker import parse
from resource_limits import bind_limits, validate_limits
from scenario_table import validate_scenarios
from schedule_link import validate_link
from taskbridge import MCPClient, TaskError


class LargeProjectFile(ValueError):
    """The deliverable exceeds the budget for mirroring a single file."""


def design_reader(kind):
    """Select only our fixed reader and validator pairs."""
    return {
        "ifc_clearance": ("geometry", validate_geometry),
        "dxf_setback": ("geometry", validate_geometry),
        "schedule_link": ("link", validate_link),
        "scenario_table": ("scenarios", validate_scenarios),
        "energy_balance": ("energy_balance", validate_balance),
        "resource_limits": ("resource_limits", validate_limits),
    }.get(kind, ("schedule", validate_discipline))


NUDGE = ("The bytes and inspection are unchanged. Do not read this again. "
         "Calculate the missing quantity, edit the deliverable or hand off a specific unresolved issue.")


def file_digest(path):
    with path.open("rb") as source:
        if hasattr(hashlib, "file_digest"):
            return hashlib.file_digest(source, "sha256").hexdigest()
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


LARGE_FILE_CHECK = """
import json, os, sys, zipfile
p = sys.argv[1]
size = os.path.getsize(p)
ext = os.path.splitext(p)[1].lower()
result = {"ok": size > 0, "bytes": size, "checks": ["nonempty file at the requested path"],
          "warnings": ["Large file inspected in place; detailed content review is partial."]}
if ext in (".zip", ".docx", ".xlsx", ".pptx"):
    with zipfile.ZipFile(p) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        result["ok"] = bool(files)
        result["members"] = [i.filename for i in files[:80]]
        result["checks"].append("read ZIP central directory with %d files" % len(files))
        part = {".docx":"word/document.xml", ".xlsx":"xl/workbook.xml",
                ".pptx":"ppt/presentation.xml"}.get(ext)
        if part and part not in z.namelist():
            result.update(ok=False, error="Missing package part " + part)
elif ext in (".pdf", ".ifc"):
    with open(p, "rb") as f:
        head = f.read(1024)
        f.seek(max(0, size - 8192))
        tail = f.read()
    start, end = (b"%PDF-", b"%%EOF") if ext == ".pdf" else (b"ISO-10303-21;", b"END-ISO-10303-21;")
    result["ok"] = start in head and end in tail
    result["checks"].append("checked format header and end marker")
print(json.dumps(result))
"""


def clipped(value, limit=12000):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[:limit * 3 // 4] + "\n[output shortened]\n" + text[-limit // 4:]


def path_text(value):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError("An exact task-container file path is required.")
    return value


class TaskTools:
    def __init__(self, session, *, verified=True):
        self.session = session
        self.clients = {}
        self.schemas = {}
        self.checks = {}
        self.locked_checks = set()
        self.source_holds = {}
        self.cited_checks = {}
        self._citation_replacements = {}
        self.manifest = {}
        self.verified = verified
        self.versions = OrderedDict()
        self.inspections = OrderedDict()
        self.saved_reports = OrderedDict()
        self.comparisons = OrderedDict()
        self.pass_files = None
        self.pass_versions = {}
        self.blocked = self.requested = 0

    @staticmethod
    def remember(collection, key, value, limit=48):
        collection[key] = value
        collection.move_to_end(key)
        while len(collection) > limit:
            collection.popitem(last=False)

    async def fingerprint(self, remote, local=None):
        """Read metadata in the task container. Never infer equality from timestamps alone."""
        if local is None and remote in self.pass_versions:
            return self.pass_versions[remote]
        digest = await asyncio.to_thread(file_digest, local) if local else None
        mtime = None
        if callable(getattr(self.session, "exec", None)):
            # Only fixed commands and an escaped literal path. On repeat avoid transferring the file.
            quoted = shlex.quote(remote)
            command = "stat -Lc '%y' -- " + quoted
            if local is None:
                command += " && sha256sum < " + quoted
            try:
                data = await self.session.exec(command, 15)
                lines = data.get("output", "").splitlines()
                if data.get("exit_code") == 0 and lines:
                    mtime = lines[0][:64]
                    if local is None and len(lines) == 2 and re.fullmatch(r"[0-9a-f]{64}  -", lines[1]):
                        digest = lines[1][:64]
            except TaskError:
                pass
        if digest:
            self.remember(self.versions, remote, {"path": remote, "sha256": digest, "mtime": mtime})
            if self.pass_files is not None:
                self.pass_versions[remote] = digest
        return digest

    @contextlib.contextmanager
    def snapshot(self):
        """Share a bounded copy only inside one read-only verification pass."""
        with TemporaryDirectory() as tmp:
            self.pass_files = (tmp, {})
            try:
                yield
            finally:
                self.pass_files = None
                self.pass_versions.clear()

    async def checked_file(self, remote, directory):
        remote = path_text(remote)
        if self.pass_files is None:
            return await self.copy_file(remote, directory)
        tmp, files = self.pass_files
        if remote not in files:
            if sum(p.stat().st_size for p in files.values()) >= 192_000_000:
                raise ValueError("Verification snapshot limit reached. Split large input packages.")
            files[remote] = await self.copy_file(remote, tmp)
        return files[remote]

    def redundant(self, remote):
        self.blocked += 1
        return {"path": remote, "blocked": True, "error": NUDGE,
                "version": self.versions[remote]}

    def set_manifest(self, deliverables):
        if not isinstance(deliverables, list) or len(deliverables) > 48:
            raise ValueError("Use at most 48 deliverable contracts")
        grouped = {}
        for spec in deliverables:
            validate_deliverable(spec)
            grouped.setdefault(spec["path"], []).append(spec)
        self.manifest = grouped
        return list(grouped)

    async def copy_file(self, remote, directory):
        """Mirror a file only for this operation. Use task-side parts for large drawings."""
        remote = path_text(remote)
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        # Use a digest to avoid collisions, traversals and Windows reserved filenames.
        ext = PurePosixPath(remote).suffix.lower()
        safe_ext = ext if re.fullmatch(r"\.[a-z0-9]{1,10}", ext) else ".bin"
        name = hashlib.sha256(remote.encode()).hexdigest()[:18] + safe_ext
        local = directory / name
        try:
            data = await self.session.read_file(remote)
        except TaskError as exc:
            if "over the 10 MB" not in str(exc):
                raise
        else:
            local.write_bytes(data)
            return local
        src = shlex.quote(remote)
        size_result = await self.session.exec("stat -Lc %s -- " + src)
        size = int(size_result["output"].strip())
        if size > 64_000_000:
            raise LargeProjectFile("Over 64 MB. Inspect a page, range, or subset inside the task container.")
        part = "/tmp/atlas-caliper-" + secrets.token_hex(12)
        try:
            with local.open("wb") as output:
                for offset in range(0, size, 4_000_000):
                    result = await self.session.exec(
                        f"dd if={src} of={part} bs=4000000 skip={offset // 4000000} count=1 status=none"
                    )
                    if result.get("exit_code") != 0:
                        raise ValueError("Unable to read part of this file.")
                    output.write(await self.session.read_file(part))
            if local.stat().st_size != size:
                raise ValueError("Source size changed during read. Retry inspection.")
        finally:
            with contextlib.suppress(TaskError):
                await self.session.exec("rm -f -- " + part)
        return local

    async def inspect(self, action, *, reviewing=False):
        remote = path_text(action["path"])
        operation = action["operation"]
        if operation not in EngineeringTools.catalog() or operation in {"inventory", "verify"}:
            raise ValueError("Select a format-specific inspection operation.")
        self.requested += 1
        key = (reviewing, hashlib.sha256(json.dumps(action, sort_keys=True).encode()).digest())
        previous = self.inspections.get(key) if self.verified else None
        if previous and await self.fingerprint(remote) == previous:
            return self.redundant(remote)
        with TemporaryDirectory() as temp:
            local = await self.copy_file(remote, temp)
            if self.verified:
                digest = await self.fingerprint(remote, local)
                if digest == previous:
                    return self.redundant(remote)
                self.remember(self.inspections, key, digest)
            args = {**action, "source": "input", "path": local.name}
            result = await parse("inspect", local, [operation, args])
        result["path"] = remote
        return result

    async def reopen(self, remote, *, brief_table=None):
        self.requested += 1
        contracts = self.manifest.get(remote, [])
        if brief_table is not None and brief_table["path"] != remote:
            raise ValueError("The intake table belongs to a different output.")
        criteria = (contracts, brief_table)
        prior = self.saved_reports.get(remote)
        if prior and prior[0] == criteria and await self.fingerprint(remote) == prior[1]:
            self.blocked += 1
            return {**prior[2], "version": self.versions[remote], "blocked": True, "reuse": NUDGE}
        with TemporaryDirectory() as temp:
            try:
                local = await self.checked_file(remote, temp)
            except LargeProjectFile:
                if PurePosixPath(remote).suffix.lower() == ".docx":
                    return {"path": remote, "ok": False,
                            "error": "Word output is over the 64 MB structural check limit."}
                if brief_table or any(len(spec) > 1 for spec in contracts):
                    return {"path": remote, "ok": False, "error": "Over 64 MB. Declared schema cannot be verified."}
                command = "python3 -c " + shlex.quote(LARGE_FILE_CHECK) + " " + shlex.quote(remote)
                result = await self.session.exec(command)
                if result.get("exit_code") == 127:
                    return {"path": remote, "ok": True, "checks": ["size exceeds 64 MB"],
                            "warnings": ["Python unavailable for remote format check; inspect using task tools."]}
                if result.get("exit_code") != 0:
                    return {"path": remote, "ok": False, "error": clipped(result.get("output", ""), 650)}
                return {"path": remote, **json.loads(result["output"])}
            digest = None
            if local.suffix != ".txt" or prior:
                digest = await self.fingerprint(remote, local)
                if prior and prior[0] == criteria and prior[1] == digest:
                    self.blocked += 1
                    return {**prior[2], "blocked": True, "reuse": NUDGE}
            checked_docx = False
            if local.suffix.lower() == ".docx":
                try:
                    validate_docx_file(local)
                    checked_docx = True
                except ValueError as exc:
                    return {"path": remote, "ok": False,
                            "error": "Word structure check failed: " + str(exc),
                            "version": self.versions.get(remote)}
            result = await parse("inspect", local, ["verify", {"required": [local.name]}])
            record = result["files"][0]
            record["path"] = remote
            if record["ok"]:
                if checked_docx:
                    record.setdefault("checks", []).append(
                        "OOXML package structure and relationships verified")
                try:
                    if brief_table is not None:
                        # Read the same bytes as structural verification. No model action can
                        # provide, replace or relax these criteria.
                        table = await parse("brief_table", local, brief_table)
                        record["brief_table"] = table
                        if table.get("status") != "pass":
                            raise ValueError("Intake totals failed. " + clipped(table, 550))
                        record["checks"].append("Verified identifiers and unit totals from the instruction")
                    if self.verified:
                        check_sheet_samples(record, contracts)
                    if contracts:
                        confirmed = await parse("contract", local, contracts)
                        record["checks"].extend(confirmed)
                except Exception as exc:
                    record.update(ok=False, error=clipped(str(exc), 650))
            # Give the reviewer a sample of what was actually saved.
            ext = local.suffix
            operation = {".pdf": "pdf_text", ".xlsx": "workbook", ".ifc": "ifc"}.get(ext)
            if ext in {".md", ".txt", ".rst", ".json", ".csv", ".docx", ".pptx", ".py"}:
                operation = "read_text"
            if operation and record["ok"]:
                preview = await parse("inspect", local, [operation, {"path": local.name}])
                preview.pop("path", None)
                record["preview"] = clipped(preview, 2400)
            if digest:
                record["version"] = self.versions[remote]
                if len(json.dumps(record, default=str)) <= 120000:
                    self.remember(self.saved_reports, remote, (deepcopy(criteria), digest, record), 16)
            return record

    async def compare(self, spec):
        design = spec.get("tool") == "verify_design"
        refs = [spec] if design else [spec["target"], *spec["inputs"].values()]
        if len(refs) > 13:
            raise ValueError("Use at most 12 input variables.")
        self.requested += 1
        names = list(dict.fromkeys(path_text(ref["path"]) for ref in refs if "path" in ref))
        key = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).digest()
        prior = self.comparisons.get(key) if self.verified and self.pass_files is not None else None
        if prior and names:
            current = [await self.fingerprint(name) for name in names]
            if current == prior[0]:
                self.blocked += 1
                return {**prior[1], "blocked": True, "reuse": NUDGE}
        with TemporaryDirectory() as temp:
            files = {}
            for name in names:
                files[name] = await self.checked_file(name, temp)
            if design:
                reader, _ = design_reader(spec["kind"])
                result = await parse(reader, files[spec["path"]], spec)
            else:
                result = await parse("reconcile", files, spec)
            if self.verified and self.pass_files is not None:
                digests = [await self.fingerprint(name, files[name]) for name in names]
                self.remember(self.comparisons, key, (digests, result), 12)
            return result

    async def app_tools(self, server):
        if server not in self.schemas:
            endpoint = next((item["url"] for item in self.session.mcp_servers
                             if item.get("name") == server), None)
            if not endpoint:
                raise ValueError("Select one of the task's listed MCP servers.")
            client = MCPClient(self.session, endpoint, client="atlas-caliper")
            await client.initialize()
            found = await client.list_tools()
            self.schemas[server] = {item["name"]: item for item in found}
            self.clients[server] = client
        return self.schemas[server]

    def register_check(self, action, *, reviewing=False):
        check_id = str(action["id"])
        if not check_id.strip() or len(check_id) > 100:
            raise ValueError("A check needs a stable nonempty ID of at most 100 characters.")
        tracked = self.checks.keys() | self.source_holds.keys()
        if check_id not in tracked and len(tracked) >= 12:
            raise ValueError("Keep the 12 highest-impact reconciliation checks.")
        if (reviewing or check_id in self.locked_checks) and check_id in self.checks:
            if self.checks[check_id] != action:
                raise ValueError("Existing check ID. Repair the data or use a new ID for a separate check.")
            return self.checks[check_id]
        # Keep a newly declared but malformed check on hold until its author
        # corrects it. A failed replacement cannot displace an earlier rule.
        if check_id not in self.checks:
            self.checks[check_id] = deepcopy(action)
        if action["tool"] == "verify_design":
            if not isinstance(action.get("source"), str) or not action["source"].strip():
                raise ValueError("Provide the project clause or document location for the criterion.")
            _, validate = design_reader(action.get("kind"))
            validate(action)
            # The bound is in force even while the deliverable is being written.
            if self.verified and action.get("kind") == "resource_limits":
                self.locked_checks.add(check_id)
        self.checks[check_id] = deepcopy(action)
        return self.checks[check_id]

    def _citation_collision(self, key, asset, tracked):
        """Keep the old check, reserving a separate ID for the missing citation."""
        conflict = key, asset.casefold()
        fresh = self._citation_replacements.get(conflict)
        if fresh is None:
            if len(tracked) >= 12:
                # No check can be displaced to make space. Fail closed.
                self.source_holds.setdefault(key, asset)
                raise ValueError("No room for a separate cited check. Human review required.")
            fresh = key[:94] + "-cited"
            index = 2
            while fresh in tracked:
                fresh = f"{key[:91]}-cited-{index}"
                index += 1
            self._citation_replacements[conflict] = fresh
            self.source_holds[fresh] = asset
        raise ValueError(f"Existing check ID. Keep the original check and use saved ID {fresh!r} "
                         "with brief_limits for the permit.")

    def screen(self, action):
        ranking = {k: v for k, v in action.items() if k not in {"saved", "brief_limits"}}
        saved = action.get("saved")
        evidence = None
        if "brief_limits" in action:
            binding = action["brief_limits"]
            key = saved.get("id") if isinstance(saved, dict) else None
            if (not isinstance(binding, dict) or set(binding) != {"asset"}
                    or not isinstance(key, str) or not 1 <= len(key) <= 100 or not key.strip()
                    or key != key.strip() or not key.isprintable()):
                raise ValueError("Use brief_limits with one asset and a stable saved check ID.")
            asset = binding["asset"]
            if not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", asset):
                raise ValueError("Supply a single explicit asset identifier.")
            tracked = self.source_holds.keys() | self.checks.keys()
            if key not in tracked and len(tracked) >= 12:
                raise ValueError("Keep the 12 highest-impact reconciliation checks.")
            if key in self.locked_checks and key not in self.cited_checks:
                self._citation_collision(key, asset, tracked)
            if self.cited_checks.get(key, {}).get("asset", asset) != asset:
                raise ValueError("Cannot change a registered asset.")
            # A failed citation remains visible during preflight until the same
            # check is submitted again with complete, matching original clauses.
            # A pending asset may have the wrong capitalization. Grounding
            # still requires the exact spelling in the original instruction.
            if self.source_holds.setdefault(key, asset).casefold() != asset.casefold():
                raise ValueError("Repair the cited asset under its original saved ID.")
            ranking, evidence = ground_ranking(self.session.instruction, ranking, asset)
        result = rank_options(ranking)
        if "saved" in action:
            spec = bind_limits(ranking, saved)
            if evidence:
                for rule, citation in zip(spec["limits"], evidence, strict=True):
                    if rule["bound_unit"] != citation["unit"]:
                        raise ValueError("The workbook bound unit must match the cited line exactly.")
            elif spec["id"] in self.source_holds or spec["id"] in self.cited_checks:
                raise ValueError("Resubmit the original brief_limits and cited constraints.")
            self.register_check(spec)
            result["pending_saved_check"] = spec["id"]
            if evidence:
                self.cited_checks[key] = {"asset": asset, "citations": evidence}
                self.source_holds.pop(key)
                result["brief_evidence"] = deepcopy(self.cited_checks[key])
        return result

    async def run(self, action, *, reviewing=False):
        tool = action["tool"]
        if reviewing and tool not in {"inspect", "reconcile", "app_read", "verify_design"}:
            raise ValueError("Review only allows inspect, reconcile, verify_design or app_read.")
        if tool == "inspect":
            return await self.inspect(action, reviewing=reviewing)
        if tool == "rank_options" and self.verified:
            return self.screen(action)
        if tool in {"reconcile", "verify_design"}:
            if str(action["id"]) in self.source_holds:
                raise ValueError("Resolve the pending original brief citations before checking the workbook.")
            action = self.register_check(action, reviewing=reviewing)
            result = await self.compare(action)
            if self.verified and result.get("status") in {"pass", "mismatch"}:
                self.locked_checks.add(str(action["id"]))
            return result
        if tool == "exec":
            result = await self.session.exec(action["command"], action.get("timeout_sec", 120))
            raw = result.get("output", "")
            limit = 28000 if self.verified else 12000
            return {"exit_code": result["exit_code"], "output": clipped(raw, limit),
                    "truncated": bool(result.get("truncated") or len(raw) > limit),
                    "timed_out": result.get("timed_out")}
        if tool == "write":
            data = action["text"]
            if not isinstance(data, str):
                raise ValueError("write takes UTF-8 text.")
            path = path_text(action["path"])
            if "append" in action and type(action["append"]) is not bool:
                raise ValueError("Use a boolean for append.")
            options = {"append": True} if action.get("append") else {}
            return {"path": path, "bytes": await self.session.write_file(path, data, **options)}
        if tool in {"app_find", "app_call", "app_read"}:
            server = action["server"]
            catalog = await self.app_tools(server)
            if tool == "app_find":
                query = str(action.get("query", "")).lower()
                if query in catalog:
                    return catalog[query]
                if action.get("name") in catalog:
                    return catalog[action["name"]]
                words = query.split()
                matches = [(sum(w in (name + " " + item["description"]).lower() for w in words), name)
                           for name, item in catalog.items()]
                names = [name for score, name in sorted(matches, key=lambda v: (-v[0], v[1]))
                         if score or not query]
                offset = max(0, int(action.get("offset", 0)))
                return {"matches": len(names), "names": names[offset:offset + 80],
                        "hint": "Use app_find with exact name to see inputSchema."}
            name = action["name"]
            if name not in catalog:
                raise ValueError("Unknown app tool. Use app_find to list tools.")
            if tool == "app_read" and (catalog[name].get("annotations") or {}).get("readOnlyHint") is not True:
                raise ValueError("The app has not marked this tool as read-only.")
            result = await self.clients[server].call_tool(name, action.get("arguments", {}))
            # Some MCP apps return image content directly.
            items = result.get("content") or []
            picture = next((x for x in items if x.get("type") == "image"), None)
            if picture:
                result = {**result, "content": [x for x in items if x.get("type") != "image"],
                          "image": {"mime_type": picture.get("mimeType"), "data": picture["data"]}}
            return result
        raise ValueError(f"Unknown tool: {tool}")
