"""Create and check small Word documents without changing existing task files."""

from __future__ import annotations

from io import BytesIO
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import shlex
import stat
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape
import zipfile


MAX_TEXT_BYTES = 1_000_000
MAX_DOCX_BYTES = 4_000_000
MAX_DOCX_FILE_BYTES = 64_000_000
MAX_MEMBERS = 256
MAX_UNCOMPRESSED = 8_000_000
MAX_FILE_MEMBERS = 4096
MAX_FILE_UNCOMPRESSED = 256_000_000
CONTENT_NS = "{http://schemas.openxmlformats.org/package/2006/content-types}"
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCUMENT_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
OFFICE_RELATION = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
REQUIRED = {"[Content_Types].xml", "_rels/.rels", "word/document.xml"}


def _xml(name: str, value: bytes, expected: str) -> ET.Element:
    if len(value) > MAX_UNCOMPRESSED:
        raise ValueError("Word XML part is too large.")
    try:
        root = ET.fromstring(value)
    except ET.ParseError:
        raise ValueError(f"Invalid Word XML part: {name}.") from None
    if root.tag != expected:
        raise ValueError(f"Wrong Word XML root: {name}.")
    return root


def _validate_archive(archive: zipfile.ZipFile, member_cap: int, byte_cap: int) -> None:
    infos = archive.infolist()
    names = [item.filename for item in infos]
    if (len(infos) > member_cap or len(names) != len(set(names))
            or not REQUIRED <= set(names)):
        raise ValueError("Word output has missing or duplicate package parts.")
    if (sum(item.file_size for item in infos) > byte_cap
            or any(item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)
                   for item in infos)):
        raise ValueError("Word output has unsafe package parts.")
    if any(archive.getinfo(name).file_size > MAX_UNCOMPRESSED for name in REQUIRED):
        raise ValueError("Word XML part is too large.")
    for name in names:
        parts = name.rstrip("/").split("/")
        if (not name or name.startswith("/") or "\\" in name
                or any(part in ("", ".", "..") for part in parts)):
            raise ValueError("Word output has an unsafe package path.")
    content = _xml("[Content_Types].xml", archive.read("[Content_Types].xml"),
                   CONTENT_NS + "Types")
    relationships = _xml("_rels/.rels", archive.read("_rels/.rels"),
                         REL_NS + "Relationships")
    document = _xml("word/document.xml", archive.read("word/document.xml"),
                    WORD_NS + "document")
    if not any(item.get("PartName") == "/word/document.xml"
               and item.get("ContentType") == DOCUMENT_TYPE
               for item in content.findall(CONTENT_NS + "Override")):
        raise ValueError("Word document content type is missing.")
    if not any(item.get("Type") == OFFICE_RELATION
               and item.get("Target", "").lstrip("/") == "word/document.xml"
               and item.get("TargetMode") != "External"
               for item in relationships.findall(REL_NS + "Relationship")):
        raise ValueError("Word document relationship is missing.")
    if document.find(WORD_NS + "body") is None:
        raise ValueError("Word document body is missing.")
    if archive.testzip() is not None:
        raise ValueError("Word output has a corrupt ZIP member.")


def validate_docx_bytes(data: bytes) -> None:
    """Require a bounded, internally linked OOXML document."""
    if not isinstance(data, bytes) or len(data) > MAX_DOCX_BYTES or not zipfile.is_zipfile(BytesIO(data)):
        raise ValueError("Word output is not a bounded OOXML ZIP.")
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            _validate_archive(archive, MAX_MEMBERS, MAX_UNCOMPRESSED)
    except zipfile.BadZipFile:
        raise ValueError("Word output has an invalid ZIP structure.") from None


def validate_docx_file(path: Path) -> None:
    """Inspect a saved DOCX up to the task file-copy limit without full buffering.

    Package integrity does not establish Word rendering or engineering correctness.
    """
    try:
        if path.stat().st_size > MAX_DOCX_FILE_BYTES or not zipfile.is_zipfile(path):
            raise ValueError("Word output is not a bounded OOXML ZIP.")
        with zipfile.ZipFile(path) as archive:
            _validate_archive(archive, MAX_FILE_MEMBERS, MAX_FILE_UNCOMPRESSED)
    except (OSError, zipfile.BadZipFile):
        raise ValueError("Word output has an invalid ZIP structure.") from None


def render_docx(text: str) -> bytes:
    """Render plain paragraphs as a minimal DOCX; no styles, tables or images."""
    if not isinstance(text, str):
        raise ValueError("Word output needs UTF-8 text.")
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Word output has an invalid Unicode character.") from None
    if not raw or len(raw) > MAX_TEXT_BYTES:
        raise ValueError("Word output text is empty or too large.")
    if any(ord(char) < 32 and char not in "\t\r\n" for char in text):
        raise ValueError("Word output has an unsupported control character.")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) > 10000:
        raise ValueError("Word output has too many paragraphs.")
    paragraphs = "".join(
        '<w:p><w:r><w:t xml:space="preserve">' + escape(line) +
        "</w:t></w:r></w:p>" for line in lines
    )
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body>' + paragraphs + '<w:sectPr/></w:body></w:document>')
    content_types = ('<?xml version="1.0" encoding="UTF-8"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/word/document.xml" ContentType="' + DOCUMENT_TYPE + '"/>'
                     '</Types>')
    relationships = ('<?xml version="1.0" encoding="UTF-8"?>'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rId1" Type="' + OFFICE_RELATION +
                     '" Target="word/document.xml"/></Relationships>')
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, value in (("[Content_Types].xml", content_types),
                            ("_rels/.rels", relationships),
                            ("word/document.xml", document)):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            archive.writestr(info, value.encode("utf-8"))
    data = stream.getvalue()
    validate_docx_bytes(data)
    return data


def checked_target(path: str, workdir: str, instruction: str, outputs: list[str]) -> None:
    if (not isinstance(path, str) or path not in outputs
            or not isinstance(instruction, str) or not brief_names_path(path, instruction)
            or not isinstance(workdir, str)):
        raise ValueError("New Word output must be an exact path from the task brief.")
    target, root = PurePosixPath(path), PurePosixPath(workdir)
    if (not root.is_absolute() or not target.is_absolute() or ".." in target.parts
            or ".." in root.parts or target.suffix.lower() != ".docx"
            or not target.is_relative_to(root) or target == root):
        raise ValueError("New Word output must stay inside the task workspace.")


def brief_names_path(path: str, instruction: str) -> bool:
    """Find a complete literal path, allowing punctuation after a sentence."""
    path_chars = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./-")
    for match in re.finditer(re.escape(path), instruction):
        before = instruction[match.start() - 1] if match.start() else ""
        after = instruction[match.end():match.end() + 1]
        punctuation_period = (after == "." and
                              (match.end() + 1 == len(instruction) or
                               instruction[match.end() + 1].isspace()))
        if before not in path_chars and (after not in path_chars or punctuation_period):
            return True
    return False


# Runs only inside the task container. O_EXCL/O_NOFOLLOW prevents overwriting an
# existing customer file. Directory descriptors prevent a linked-parent race.
# The random scratch file is removed after the attempt.
INSTALL_NEW = """
import json, os, pathlib, shutil, stat, sys
root_arg, target_arg, scratch_arg = sys.argv[1:]
root = pathlib.Path(root_arg)
target = pathlib.Path(target_arg)
scratch = pathlib.Path(scratch_arg)
root_fd = parent_fd = None
try:
    if (not target.is_absolute() or not target.is_relative_to(root)
            or scratch.parent != root or not scratch.name.startswith('.atlas_docx_')):
        raise ValueError('Invalid Word output location')
    parts = target.relative_to(root).parts
    if not parts or any(part in ('', '.', '..') for part in parts):
        raise ValueError('Invalid Word output path')
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root_fd = os.open(root, directory_flags)
    parent_fd = root_fd
    for part in parts[:-1]:
        next_fd = os.open(part, directory_flags, dir_fd=parent_fd)
        if parent_fd != root_fd:
            os.close(parent_fd)
        parent_fd = next_fd
    source_fd = os.open(scratch.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root_fd)
    if not stat.S_ISREG(os.fstat(source_fd).st_mode):
        os.close(source_fd)
        raise ValueError('Word scratch file is not regular')
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with os.fdopen(source_fd, 'rb') as source:
        descriptor = os.open(parts[-1], flags, 0o600, dir_fd=parent_fd)
        try:
            with os.fdopen(descriptor, 'wb') as output:
                shutil.copyfileobj(source, output)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            os.unlink(parts[-1], dir_fd=parent_fd)
            raise
    print(json.dumps({'bytes': os.stat(parts[-1], dir_fd=parent_fd).st_size}))
finally:
    if root_fd is not None:
        try:
            os.unlink(scratch.name, dir_fd=root_fd)
        except FileNotFoundError:
            pass
    if parent_fd is not None and parent_fd != root_fd:
        os.close(parent_fd)
    if root_fd is not None:
        os.close(root_fd)
"""

CLEAN_SCRATCH = """
import os, re, sys
root, name = sys.argv[1:]
if not re.fullmatch(r'\.atlas_docx_[0-9a-f]{32}\.tmp', name):
    raise ValueError('Invalid Word scratch name')
fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
try:
    try:
        os.unlink(name, dir_fd=fd)
    except FileNotFoundError:
        pass
finally:
    os.close(fd)
"""


async def write_new_docx(session, path: str, text: str, outputs: list[str]) -> dict:
    checked_target(path, session.workdir, session.instruction, outputs)
    data = render_docx(text)
    scratch = str(PurePosixPath(session.workdir) / (".atlas_docx_" + secrets.token_hex(16) + ".tmp"))
    try:
        written = await session.write_file(scratch, data)
        if written != len(data):
            raise ValueError("Word scratch file was not fully written.")
        command = ("python3 -c " + shlex.quote(INSTALL_NEW) + " " +
                   " ".join(shlex.quote(arg) for arg in (session.workdir, path, scratch)))
        result = await session.exec(command)
        if result.get("exit_code") != 0 or result.get("timed_out"):
            raise ValueError("Word output was not installed as a new file: " +
                             str(result.get("output", ""))[:450])
        try:
            info = json.loads(result.get("output", ""))
        except (TypeError, ValueError):
            raise ValueError("Word output installation was not confirmed.") from None
        if info.get("bytes") != len(data):
            raise ValueError("Word output length changed during installation.")
        saved = await session.read_file(path)
        validate_docx_bytes(saved)
        if hashlib.sha256(saved).digest() != hashlib.sha256(data).digest():
            raise ValueError("Word output changed before readback.")
        return {"path": path, "bytes": len(data), "format": "docx_ooxml"}
    finally:
        command = ("python3 -c " + shlex.quote(CLEAN_SCRATCH) + " " +
                   " ".join(shlex.quote(arg) for arg in
                            (session.workdir, PurePosixPath(scratch).name)))
        try:
            await session.exec(command, 10)
        except Exception:
            # Session teardown also removes task scratch if the bridge is gone.
            pass
