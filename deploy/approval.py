"""Bind a batch review to a protected, independently approved SHA-256 digest."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory

from deploy.history import project_tag


MAX_FILES = 48
MAX_FILE = 16 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_PLAN = 65536
MAX_DEPTH = 8
MAX_ENTRIES = 128


@dataclass(frozen=True)
class Snapshot:
    project: Path
    plan: bytes
    digest: str
    file_count: int


def require_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Expected a lowercase SHA-256 digest")


def _metadata(path):
    item = path.lstat()
    if stat.S_ISLNK(item.st_mode) or getattr(item, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Linked inputs are unsupported")
    return item


def _check_ancestors(path):
    for parent in reversed(path.parents):
        if not stat.S_ISDIR(_metadata(parent).st_mode):
            raise ValueError("Invalid source directory")


def _file(item, limit):
    if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or not 0 < item.st_size <= limit:
        raise ValueError("Expected a bounded, unlinked regular file")


def _signature(item):
    return (item.st_dev, item.st_ino, item.st_mode, item.st_nlink,
            item.st_size, item.st_mtime_ns, item.st_ctime_ns)


def _read(path, expected):
    # O_NONBLOCK also avoids hanging on a FIFO swapped in after enumeration.
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        before = os.fstat(stream.fileno())
        if _signature(before) != expected:
            raise ValueError("Snapshot changed before reading")
        size = before.st_size
        content = stream.read(size + 1)
        if len(content) != size or _signature(os.fstat(stream.fileno())) != expected:
            raise ValueError("Snapshot changed during reading")
    return content


def _inventory(root):
    files = {}
    count = total = 0

    def visit(directory, depth):
        nonlocal count, total
        if depth > MAX_DEPTH or not stat.S_ISDIR(_metadata(directory).st_mode):
            raise ValueError("Invalid directory depth or type")
        with os.scandir(directory) as entries:
            for entry in entries:
                count += 1
                if count > MAX_ENTRIES or "\\" in entry.name or ":" in entry.name:
                    raise ValueError("Invalid project inventory")
                path = directory / entry.name
                info = _metadata(path)
                if stat.S_ISDIR(info.st_mode):
                    visit(path, depth + 1)
                    continue
                _file(info, MAX_FILE)
                total += info.st_size
                if len(files) >= MAX_FILES or total > MAX_TOTAL:
                    raise ValueError("Project exceeds review limits")
                files[path.relative_to(root).as_posix()] = _signature(info)

    _check_ancestors(root)
    visit(root, 0)
    if not files:
        raise ValueError("Empty project")
    return files


@contextmanager
def snapshot(project, plan_path, project_id):
    """Capture raw bytes only. The caller must compare the digest before any parsing."""
    project_tag(project_id)
    root, plan_path = Path(project).absolute(), Path(plan_path).absolute()
    _check_ancestors(plan_path)
    plan_info = _metadata(plan_path)
    _file(plan_info, MAX_PLAN)
    inventory = _inventory(root)
    if plan_path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Keep the approved plan outside the project")
    plan = _read(plan_path, _signature(plan_info))
    with TemporaryDirectory(prefix="atlas-approved-") as directory:
        private = Path(directory)
        if private.resolve().is_relative_to(root.resolve()):
            raise ValueError("Keep temporary storage outside the project")
        digests = {}
        for name, expected in inventory.items():
            target = private / name
            target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            data = _read(root / name, expected)
            with target.open("xb") as stream:
                if stream.write(data) != len(data):
                    raise OSError("Incomplete private copy")
            digests[name] = sha256(data).hexdigest()
        _check_ancestors(plan_path)
        if _signature(_metadata(plan_path)) != _signature(plan_info) or _inventory(root) != inventory:
            raise ValueError("Source changed while capturing the snapshot")
        manifest = {"project_id": project_id, "plan_sha256": sha256(plan).hexdigest(), "files": digests}
        canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        yield Snapshot(private, plan, sha256(canonical.encode("utf-8")).hexdigest(), len(inventory))
