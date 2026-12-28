"""Offline, aggregate-only public-brief diagnostics. No evaluation or model requests.

Use python -B -m research.preflight_audit from the source root. Revisions are
caller-declared provenance. The manifest export revision and the selected cache
revision can differ. The helper has no download or task execution path.
"""

import argparse
import asyncio
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import yaml

from harness import Project
from model_client import Metrics


def _require(condition):
    if not condition:
        raise ValueError("Invalid audit input")


def _sha(value):
    _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value))
    return value


def _read(path):
    """Read a bounded plain file, rejecting links in every path component."""
    path = path.absolute()
    _require(".." not in path.parts)
    for part in [*reversed(path.parents), path]:
        meta = part.lstat()
        _require(not stat.S_ISLNK(meta.st_mode) and not (getattr(meta, "st_file_attributes", 0) &
                                                         stat.FILE_ATTRIBUTE_REPARSE_POINT))
        if part != path:
            _require(stat.S_ISDIR(meta.st_mode))
    _require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and 0 < meta.st_size <= 1_000_000)
    with path.open("rb") as source:
        _require(os.path.samestat(meta, os.fstat(source.fileno())))
        data = source.read(1_000_001)
    _require(len(data) == meta.st_size)
    return data


def _cohort(raw):
    manifest = yaml.safe_load(raw)
    _require(manifest["tasks_repo"] == "google/physical-engineerings-last-exam")
    rows = manifest["tasks"]
    _require(isinstance(rows, list) and len(rows) == 29)
    cohort = {}
    for row in rows:
        key, outputs = row["id"], row["deliverables"]
        _require(isinstance(key, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}", key))
        _require(key not in cohort and isinstance(outputs, list) and all(isinstance(p, str) for p in outputs))
        cohort[key] = {p for p in outputs if p.lower().endswith(".zip")}
    return _sha(manifest["tasks_revision"]), cohort


def _brief(caches, revision, key):
    found = None
    for root in caches:
        try:
            raw = _read(root / revision / "tasks" / key / "instruction.md")
        except FileNotFoundError:
            continue
        _require(found is None or found == raw)
        found = raw
    if found is None:
        return None
    text = found.decode("utf-8-sig")
    _require(text.strip() and "\x00" not in text)
    return text


def _project(text, payload=None):
    declared = re.match(r"\s*You are working in \x60(/[^\x60]+)\x60", text)

    async def read_file(path):
        if payload is None or not str(path).lower().endswith(".zip"):
            raise FileNotFoundError("Synthetic file absent")
        return payload

    session = SimpleNamespace(instruction=text, workdir=declared[1] if declared else "/app",
                              mcp_servers=[], read_file=read_file)
    return Project(session, SimpleNamespace(max_calls=32, remaining=lambda: 200), Metrics("fixture", "verified"))


def _guard(project):
    if project.unresolved_intake():
        return "unresolved"
    if project.metrics.archive_target_status == "conflict":
        return "conflict"
    if "outside_workdir" in (project.metrics.brief_package_status, project.metrics.archive_target_status,
                             project.metrics.brief_table_status):
        return "outside_workdir"
    if project.package_path:
        return "archive_layout"
    if project.archive_target:
        return "destination_only"
    return "quantity_table" if project.brief_table else "unrecognized"


def _fixtures():
    data = BytesIO()
    with ZipFile(data, "w"):
        pass
    return {
        "missing": (None, "Synthetic file absent"),
        "empty": (b"", "ValueError: Empty file"),
        "corrupt": (b"synthetic invalid ZIP", "BadZipFile:"),
        "valid_empty_zip": (data.getvalue(), "ValueError: ZIP contains no files"),
    }


def _outcome(records, output, payload, reason):
    matches = [r for r in records if r.get("path") == output and "reconciliation" not in r]
    if len(matches) != 1 or matches[0].get("ok") is not False:
        return "not_detected"
    record = matches[0]
    if (record.get("error", "").startswith(reason)
            and (payload is None or record.get("bytes") == len(payload))):
        return "held"
    # An unrelated hold or a reader failure does not demonstrate the intended guard.
    return "inconclusive"


async def _probe(text, payload, reason):
    # A new project per case prevents prior snapshots or failures affecting the result.
    project = _project(text, payload)
    records = await project.preflight()
    _require(project.metrics.calls == 0)
    return {p: _outcome(records, p, payload, reason) for p in project.outputs if p.lower().endswith(".zip")}


async def audit(kit, cache, dataset_revision, code_revision, kit_revision):
    provenance = dict(dataset=_sha(dataset_revision), code=_sha(code_revision), kit=_sha(kit_revision))
    _require(1 <= len(cache) <= 2)
    raw = _read(kit / "eval" / "dev_set.yaml")
    export, cohort = _cohort(raw)
    coverage = Counter(brief_missing=0, unsupported_non_zip=0, not_detected=0, matched=0, intake_error=0)
    paths = Counter(declared=sum(map(len, cohort.values())), registered=0, matched=0, undeclared=0,
                    multiple_declared_tasks=sum(len(zips) > 1 for zips in cohort.values()),
                    all_declared_matched_tasks=0, partial_match_tasks=0)
    guards = Counter()
    fixtures = _fixtures()
    probes = {name: Counter(held=0, not_detected=0, inconclusive=0) for name in fixtures}
    energy_rules = wrong_targets = 0
    for key, expected in cohort.items():
        text = _brief(cache, dataset_revision, key)
        if text is None:
            coverage["brief_missing"] += 1
            continue
        try:
            project = _project(text)
            guards[_guard(project)] += 1
            energy_rules += len(project.energy_ids)
            registered = {p for p in project.outputs if p.lower().endswith(".zip")}
        except Exception:
            coverage["intake_error"] += 1
            continue
        # Expectations are compared here only, never supplied to the harness.
        matched = registered & expected
        paths["registered"] += len(registered)
        paths["matched"] += len(matched)
        paths["undeclared"] += len(registered - expected)
        wrong_targets += int(bool(registered - expected))
        if not expected:
            coverage["unsupported_non_zip"] += 1
            continue
        if not matched:
            coverage["not_detected"] += 1
            continue
        coverage["matched"] += 1
        paths["all_declared_matched_tasks" if matched == expected else "partial_match_tasks"] += 1
        for name, (payload, reason) in fixtures.items():
            try:
                results = await _probe(text, payload, reason)
            except Exception:
                results = {}
            probes[name].update(results.get(path, "inconclusive") for path in matched)
    paths["unmatched_declared"] = paths["declared"] - paths["matched"]
    complete = (not wrong_targets and not coverage["brief_missing"] and not coverage["intake_error"]
                and not coverage["not_detected"] and coverage["matched"] > 0
                and all(row["held"] == paths["matched"] for row in probes.values()))
    return dict(type="offline synthetic ZIP guard audit", status="complete" if complete else "incomplete",
                declared_revisions=provenance, manifest_revision=export, manifest_sha256=sha256(raw).hexdigest(),
                tasks=len(cohort), declared_zip_tasks=sum(map(bool, cohort.values())), coverage=coverage,
                zip_paths=paths, probe_unit="each registered ZIP path also in that task's manifest",
                match_basis="One or more matching ZIPs per task. Capture lists do not establish grading requirements.",
                intake_guards=guards, wrong_target_tasks=wrong_targets, energy_rules=energy_rules,
                probes=probes, model_calls=0, graded_attempts=0, apps_supplied=False,
                workdir="leading explicit directory or default task root")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid options")


def main(argv=None):
    if sys.version_info < (3, 11):
        print(json.dumps({"status": "invalid", "reason": "Python 3.11+ is required for preflight file hashing."}))
        return 2
    parser = _Parser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--cache", type=Path, action="append", required=True,
                        help="Cache root above the revision folder. Repeat once for a second offline cache.")
    for name in ("dataset", "code", "kit"):
        parser.add_argument(f"--{name}-revision", required=True)
    try:
        report = asyncio.run(audit(**vars(parser.parse_args(argv))))
    except Exception:
        print(json.dumps({"status": "invalid", "reason": "Check the pinned revisions, manifest and cache layout."}))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
