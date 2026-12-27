"""Deliverable and evidence operations over the official task-container protocol."""

import asyncio
import contextlib
import hashlib
import json
import re
import secrets
import shlex
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from engineering_tools import EngineeringTools, check_deliverables, validate_deliverable
from reconciliation import reconcile
from taskbridge import MCPClient, TaskError


class LargeProjectFile(ValueError):
    """The deliverable exceeds the budget for mirroring a single file."""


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
    def __init__(self, session):
        self.session = session
        self.clients = {}
        self.schemas = {}
        self.checks = {}
        self.manifest = {}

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

    async def inspect(self, action):
        remote = action["path"]
        operation = action["operation"]
        if operation not in EngineeringTools.catalog() or operation in {"inventory", "verify"}:
            raise ValueError("Select a format-specific inspection operation.")
        with TemporaryDirectory() as temp:
            local = await self.copy_file(remote, temp)
            tools = EngineeringTools(temp, temp)
            args = {**action, "source": "input", "path": local.name}
            result = await asyncio.to_thread(tools.run, operation, args)
        result["path"] = remote
        return result

    async def reopen(self, remote):
        with TemporaryDirectory() as temp:
            try:
                local = await self.copy_file(remote, temp)
            except LargeProjectFile:
                if any(len(spec) > 1 for spec in self.manifest.get(remote, [])):
                    return {"path": remote, "ok": False, "error": "Over 64 MB. Declared schema cannot be verified."}
                command = "python3 -c " + shlex.quote(LARGE_FILE_CHECK) + " " + shlex.quote(remote)
                result = await self.session.exec(command)
                if result.get("exit_code") == 127:
                    return {"path": remote, "ok": True, "checks": ["size exceeds 64 MB"],
                            "warnings": ["Python unavailable for remote format check; inspect using task tools."]}
                if result.get("exit_code") != 0:
                    return {"path": remote, "ok": False, "error": clipped(result.get("output", ""), 650)}
                return {"path": remote, **json.loads(result["output"])}
            tools = EngineeringTools(temp, temp)
            result = await asyncio.to_thread(tools.run, "verify", {"required": [local.name]})
            record = result["files"][0]
            record["path"] = remote
            if record["ok"] and remote in self.manifest:
                try:
                    confirmed = await asyncio.to_thread(check_deliverables, local, self.manifest[remote])
                    record["checks"].extend(confirmed)
                except Exception as exc:
                    record.update(ok=False, error=clipped(str(exc), 650))
            # Give the reviewer a sample of what was actually saved.
            ext = local.suffix
            operation = {".pdf": "pdf_text", ".xlsx": "workbook", ".ifc": "ifc"}.get(ext)
            if ext in {".md", ".txt", ".rst", ".json", ".csv", ".docx", ".pptx", ".py"}:
                operation = "read_text"
            if operation and record["ok"]:
                preview = await asyncio.to_thread(tools.run, operation, {"path": local.name})
                preview.pop("path", None)
                record["preview"] = clipped(preview, 2400)
            return record

    async def compare(self, spec):
        refs = [spec["target"], *spec["inputs"].values()]
        if len(refs) > 13:
            raise ValueError("Use at most 12 input variables.")
        with TemporaryDirectory() as temp:
            files = {}
            for ref in refs:
                if "path" in ref and ref["path"] not in files:
                    files[ref["path"]] = await self.copy_file(ref["path"], temp)
            return await asyncio.to_thread(reconcile, spec, files)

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

    async def run(self, action, *, reviewing=False):
        tool = action["tool"]
        if reviewing and tool not in {"inspect", "reconcile", "app_read"}:
            raise ValueError("Review only allows inspect, reconcile or app_read.")
        if tool == "inspect":
            return await self.inspect(action)
        if tool == "reconcile":
            check_id = str(action["id"])[:100]
            if reviewing and check_id in self.checks and self.checks[check_id] != action:
                raise ValueError("Existing check ID. Use a new ID for a different review calculation.")
            if check_id not in self.checks and len(self.checks) >= 12:
                raise ValueError("Keep the 12 highest-impact reconciliation checks.")
            self.checks[check_id] = action
            return await self.compare(action)
        if tool == "exec":
            result = await self.session.exec(action["command"], action.get("timeout_sec", 120))
            return {"exit_code": result["exit_code"], "output": clipped(result.get("output", "")),
                    "truncated": result.get("truncated"), "timed_out": result.get("timed_out")}
        if tool == "write":
            data = action["text"]
            if not isinstance(data, str):
                raise ValueError("write takes UTF-8 text.")
            path = path_text(action["path"])
            return {"path": path, "bytes": await self.session.write_file(path, data)}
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
