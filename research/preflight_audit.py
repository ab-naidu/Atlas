"""Offline, aggregate-only public-brief diagnostics. No evaluation or model requests.

Use python -B -m research.preflight_audit from the source root. Revisions are
caller-declared provenance. The manifest export revision and the selected cache
revision can differ. The helper has no download or task execution path.
"""

import argparse
import asyncio
from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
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
        if isinstance(payload, dict):
            return payload[str(path)]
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


def _workbook(sheets):
    """Populate declared shapes with inert labels and arbitrary numbers."""
    from openpyxl import Workbook

    data = BytesIO()
    book = Workbook()
    try:
        book.remove(book.active)
        for spec in sheets:
            sheet = book.create_sheet(spec["name"])
            if "required_keys" in spec:
                choices = spec.get("token_choices", {})
                rows = [["Key", "Value"], *[[key, choices.get(key, [1])[0]] for key in spec["required_keys"]]]
            else:
                rows = [spec["columns"]]
            for row in rows:
                sheet.append(row)
                # Even formula-like labels from a brief are literal strings.
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            if "columns" in spec:
                for _ in range(max(1, spec.get("min_data_rows", 1))):
                    sheet.append([1] * len(spec["columns"]))
        book.save(data)
    finally:
        book.close()
    return data.getvalue()


def _member(spec):
    ext = Path(spec["member"]).suffix.lower()
    if ext == ".xlsx":
        return _workbook(spec["sheets"])
    if ext == ".csv":
        columns = spec.get("columns", ["sample"])
        text = StringIO(newline="")
        csv.writer(text).writerows([columns, [1] * len(columns)])
        return text.getvalue().encode()
    if ext == ".dxf":
        return b"0\nSECTION\n2\nENTITIES\n0\nPOINT\n8\n0\n10\n0\n20\n0\n30\n0\n0\nENDSEC\n0\nEOF\n"
    if ext == ".json":
        return b'{"sample": 1}'
    _require(ext in {".md", ".txt"})
    return b"Synthetic structural control only.\n"


def _positive_zip(contracts):
    # Bound generation independently of the verifier's limits on input files.
    cells = sum((1 + max(1, s.get("min_data_rows", 1))) * len(s.get("columns", []))
                + 2 * (1 + len(s.get("required_keys", [])))
                for item in contracts for s in item.get("sheets", []))
    _require(cells <= 200_000)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for spec in contracts or [{"member": "sample.json"}]:
            archive.writestr(spec["member"], _member(spec))
            _require(data.tell() <= 8_000_000)
    return data.getvalue()


def _positive_outcome(records, path, payload, contracts):
    matches = [r for r in records if r.get("path") == path and "reconciliation" not in r]
    if len(matches) != 1:
        return "inconclusive"
    record = matches[0]
    if (record.get("bytes") != len(payload)
            or record.get("version", {}).get("sha256") != sha256(payload).hexdigest()):
        return "inconclusive"
    if record.get("ok") is False:
        return "held"
    if (record.get("ok") is not True or record.get("member_count") != (len(contracts) or 1)
            or any(c["member"] + ": present" not in record.get("checks", []) for c in contracts)
            or (not contracts and record.get("inspected_members") != ["sample.json"])):
        return "inconclusive"
    return "accepted"


async def _positive(text):
    """Build from intake contracts alone. Reconciliations can still hold the project."""
    payloads = {}
    project = _project(text, payloads)
    for path in project.outputs:
        if path.lower().endswith(".zip"):
            try:
                payloads[path] = _positive_zip(project.tools.manifest.get(path, []))
            except (ValueError, KeyError, ImportError):
                continue  # Unsupported fixture. Missing outcomes count as inconclusive.
    records = await project.preflight()
    _require(project.metrics.calls == 0)
    results = {p: _positive_outcome(records, p, data, project.tools.manifest.get(p, []))
               for p, data in payloads.items()}
    return results, any(r.get("ok") is False for r in records)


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
    positive = Counter(accepted=0, held=0, inconclusive=0, accepted_with_other_holds=0)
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
        try:
            results, other_holds = await _positive(text)
        except Exception:
            results, other_holds = {}, False
        for path in matched:
            outcome = results.get(path, "inconclusive")
            positive[outcome] += 1
            if outcome == "accepted" and other_holds:
                positive["accepted_with_other_holds"] += 1
    paths["unmatched_declared"] = paths["declared"] - paths["matched"]
    complete = (not wrong_targets and not coverage["brief_missing"] and not coverage["intake_error"]
                and not coverage["not_detected"] and coverage["matched"] > 0
                and all(row["held"] == paths["matched"] for row in probes.values())
                and positive["accepted"] == paths["matched"])
    return dict(type="offline synthetic ZIP guard audit", status="complete" if complete else "incomplete",
                declared_revisions=provenance, manifest_revision=export, manifest_sha256=sha256(raw).hexdigest(),
                tasks=len(cohort), declared_zip_tasks=sum(map(bool, cohort.values())), coverage=coverage,
                zip_paths=paths, probe_unit="each registered ZIP path also in that task's manifest",
                match_basis="One or more matching ZIPs per task. Capture lists do not establish grading requirements.",
                intake_guards=guards, wrong_target_tasks=wrong_targets, energy_rules=energy_rules,
                probes=probes, positive_control=positive,
                positive_scope="Synthetic structure only. Accepted ZIPs can still have other holds.",
                model_calls=0, graded_attempts=0, apps_supplied=False,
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
