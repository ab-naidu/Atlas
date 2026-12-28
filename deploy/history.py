"""Explicit, offline comparison of two completed customer reviews.

Treat the report directories as protected project evidence. The project label and
fingerprints are consistency checks. Only the operator can establish provenance.
"""
import json
import math
from datetime import datetime
from pathlib import Path
import re
import sys


SCHEMA = "atlas-caliper.review.v1"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", re.ASCII)
_DIGEST = re.compile(r"[0-9a-f]{64}", re.ASCII)


def project_tag(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Use a short project identifier")
    return value


def unique_keys(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError("Duplicate JSON key")
    return obj


def _reject_constant(_):
    raise ValueError("Invalid number")


def _finite_decimal(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite number")
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique_keys, parse_constant=_reject_constant,
                      parse_float=_finite_decimal)


def _digest(value):
    return isinstance(value, str) and bool(_DIGEST.fullmatch(value))


def _validate_result(item):
    if item["status"] == "inconclusive":
        if set(item) != {"status"}:
            raise ValueError("Unexpected inconclusive evidence")
        return
    for name in ("observed", "expected", "residual", "tolerance"):
        value = item.get(name)
        if type(value) not in (int, float) or abs(value) > sys.float_info.max:
            raise ValueError("Expected a finite calculation")
    if (not isinstance(item.get("units"), str) or not item["units"].strip() or item["tolerance"] < 0
            or item["observed"] - item["expected"] != item["residual"]
            or (abs(item["residual"]) <= item["tolerance"]) != (item["status"] == "pass")):
        raise ValueError("Inconsistent numerical evidence")


def _record(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a report file")
    with path.open("rb") as stream:
        data = stream.read(1048577)
    if len(data) > 1048576:
        raise ValueError("Report too large")
    try:
        report = decode(data)
    except RecursionError as exc:
        raise ValueError("Invalid report") from exc
    if not isinstance(report, dict) or report.get("schema") != SCHEMA or "error_type" in report:
        raise ValueError("Expected completed reviews of a known version")
    project_tag(report.get("project_id"))
    if (not isinstance(report.get("utc"), str) or type(report.get("tables")) is not int
            or not 1 <= report["tables"] <= 24 * 48):
        raise ValueError("Missing report metadata")
    datetime.strptime(report["utc"], "%Y-%m-%d %H:%M:%S UTC")
    files = report.get("files")
    if (not _digest(report.get("plan_sha256")) or not isinstance(files, dict)
            or not 1 <= len(files) <= 48 or not all(name and _digest(v) for name, v in files.items())):
        raise ValueError("Invalid fingerprints")
    outcomes = report.get("calculations")
    results = report.get("results")
    if (not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 12
            or not isinstance(results, list) or len(results) != len(outcomes)
            or any(v not in ("pass", "mismatch", "inconclusive")
                   or not isinstance(r, dict) or r.get("status") != v for v, r in zip(outcomes, results))):
        raise ValueError("Invalid checks")
    for item in results:
        _validate_result(item)
    checked = all(v == "pass" for v in outcomes) and report.get("advisor") != "unavailable"
    if (report.get("status") != ("checked" if checked else "hold")
            or report.get("advisor") not in ("off", "enabled", "unavailable")
            or report.get("human_review_required") is not True):
        raise ValueError("Inconsistent decision")
    return report


def compare(before, after):
    """Compare by calculation position only for identical plans and file sets."""
    a, b = _record(before), _record(after)
    if (a["project_id"] != b["project_id"] or a["plan_sha256"] != b["plan_sha256"]
            or a["files"].keys() != b["files"].keys() or a["tables"] != b["tables"]
            or len(a["calculations"]) != len(b["calculations"])):
        raise ValueError("Use two completed reviews of the same project and plan")
    return {
        "before": a["status"], "after": b["status"],
        "changed_files": sum(v != b["files"][k] for k, v in a["files"].items()),
        "changed_checks": [
            {"number": i, "before": x, "after": y}
            for i, (x, y) in enumerate(zip(a["calculations"], b["calculations"]), 1) if x != y
        ],
        "human_review_required": True,
    }
