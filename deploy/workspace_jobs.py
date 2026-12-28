"""One local operator, isolated jobs, explicit report retention and no agent shell."""
from base64 import b64decode
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
from threading import Lock, Thread
import time

from deploy.workspace_agents import Assistant, ROLES, NUMERIC_ROLES, observation_choices
from deploy.workspace_checks import evaluate
from deploy.workspace_files import inspect_file
from deploy.workspace_report import proposed


MIB = 1024 * 1024
SAMPLES = {
    "pipe": {
        "name": "West loop · Pipe schedule",
        "brief": "Check the pipe schedule for unit errors. The total length must not exceed 25 m. "
                 "Propose corrections and verify them.",
        "file": "pipe-schedule.csv",
        "csv": "section,length_m,count,total_cm\nP-01,2.5,4,1000\nP-02,1.8,3,54\nP-03,1.2,4,480\nP-04,1.4,2,280\n",
    },
    "power": {
        "name": "Plant room · Electrical loads",
        "brief": "Check the power schedule for unit errors. The total power must not exceed 3 kW. "
                 "Propose corrections and verify them.",
        "file": "power-schedule.csv",
        "csv": "id,power_W,quantity,total_kW\nMotor,750,3,2.25\nFan,120,5,0.06\n",
    },
    "mass": {
        "name": "Bay 4 · Hardware takeoff",
        "brief": "Check the mass schedule for unit errors. The total mass must be at most 12 kg. "
                 "Propose corrections and verify them.",
        "file": "hardware.csv",
        "csv": "item,mass_kg,qty,total_g\nClamp,0.35,8,2800\nBracket,1.25,6,750\n",
    },
}
SUFFIXES = {".csv", ".xlsx", ".ifc", ".pdf", ".dxf"}
LIMIT = 12 * MIB
DAY = 86400


def _model_view(evidence):
    """Keep whole observations. A shortened view must never look like a complete record."""
    def length(value):
        return len(json.dumps(value, ensure_ascii=False))

    if length(evidence) <= 2800:
        return evidence
    fields = evidence if isinstance(evidence, dict) else {"items": evidence}
    view = {"partial": True}
    for key, values in fields.items():
        if isinstance(values, list):
            view[key + "_count"] = len(values)
        else:
            view[key] = values
    # Every input here is a bounded list or count. Preserve early, high-priority entries.
    for key, values in fields.items():
        if isinstance(values, list):
            for item in values:
                candidate = {**view, key: [*view.get(key, []), item]}
                if length(candidate) > 2800:
                    break
                view = candidate
    return view


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def validate(data, profiles):
    if (not isinstance(data, dict) or set(data) - {"recheck_of"} != {"project", "brief", "files", "model", "consent", "save"}
            or type(data["save"]) is not bool or type(data["consent"]) is not bool):
        raise ValueError("Include a project, brief, file list and review settings.")
    for key, limit in (("project", 90), ("brief", 1800)):
        text = data[key]
        if (not isinstance(text, str) or not 1 <= len(text.strip()) <= len(text) <= limit
                or any(not c.isprintable() and (key != "brief" or c not in "\r\n\t") for c in text)):
            raise ValueError("Provide a project name and a brief up to 1,800 characters.")
    if not isinstance(data["model"], str) or (data["model"] != "local" and
                                            (data["model"] not in profiles or not data["consent"])):
        raise ValueError("Select an available model and authorize its use for this review.")
    if not isinstance(data["files"], list) or not 1 <= len(data["files"]) <= 6:
        raise ValueError("Choose one to six engineering files.")
    files = {}
    names = set()
    for item in data["files"]:
        if not isinstance(item, dict) or set(item) != {"name", "data"}:
            raise ValueError("Invalid file record.")
        name = item["name"]
        if (not isinstance(name, str) or not re.fullmatch(r"[\w][\w ()+.,-]{0,104}", name)
                or Path(name).suffix.lower() not in SUFFIXES or name.casefold() in names):
            raise ValueError("Use unique, simple filenames ending in .csv, .xlsx, .pdf, .dxf or .ifc.")
        names.add(name.casefold())
        try:
            raw = b64decode(item["data"], validate=True)
        except (ValueError, TypeError):
            raise ValueError("A file was not encoded correctly.") from None
        if not 0 < len(raw) <= 8 * MIB or sum(map(len, files.values())) + len(raw) > LIMIT:
            raise ValueError("Use nonempty files up to 8 MiB each and 12 MiB combined.")
        files[name] = raw
    return files


class Archive:
    """Only explicitly retained reports go to disk. Store neither uploads nor corrected files."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "history.sqlite3"

    def _run(self, sql, params=()):
        self.directory.mkdir(exist_ok=True, parents=True, mode=0o700)
        if self.path.is_symlink() or self.directory.is_symlink():
            raise OSError
        db = sqlite3.connect(self.path)
        try:
            if os.name != "nt":
                os.chmod(self.path, 0o600)
            with db:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, stamp REAL, data TEXT)")
                db.execute("DELETE FROM reviews WHERE stamp <= ?", (time.time() - 7 * DAY,))
                result = list(db.execute(sql, params))
                db.execute("DELETE FROM reviews WHERE id NOT IN "
                           "(SELECT id FROM reviews ORDER BY stamp DESC, rowid DESC LIMIT 100)")
                return result
        finally:
            db.close()

    def put(self, report):
        if report.get("save") is not True:
            raise ValueError("Retention must be explicitly enabled for this report.")
        # Preserve findings and source fingerprints. Preview data and proposal
        # files belong only to the running session, even for retained reviews.
        saved = deepcopy(report)
        for document in saved["documents"]:
            document["excerpts"] = []
            for table in document.get("tables", []):
                table["sample"] = []
        for repair in saved["repairs"]:
            repair.pop("proposal", None)
        self._run("INSERT INTO reviews VALUES(?,?,?)",
                  (saved["id"], time.time(), json.dumps(saved, allow_nan=False)))

    def read(self, key=None):
        if not self.path.exists():
            return []
        sql = "SELECT data FROM reviews"
        if key is None:
            rows = self._run(sql + " ORDER BY stamp DESC, rowid DESC LIMIT 100")
        else:
            rows = self._run(sql + " WHERE id=?", (key,))
        return [json.loads(row[0]) for row in rows]


def summary(report):
    fields = ("id", "project", "model", "status", "created", "save", "usage", "sample")
    return {**{k: deepcopy(report[k]) for k in fields}, "checks": len(report["checks"]),
            "mismatches": sum(c["status"] == "mismatch" for c in report["checks"]),
            "issues": len(report["issues"]), "files": len(report["documents"])}


class Workspace:
    def __init__(self, directory, profiles):
        self.lock = Lock()
        self.jobs = {}
        self.copies = {}
        self.profiles = profiles
        self.archive = Archive(directory)
        self.active = None
        self.worker = None

    def history(self):
        with self.lock:
            records = {r["id"]: summary(r) for r in self.archive.read()}
            records.update({key: summary(r) for key, r in self.jobs.items()})
        return sorted(records.values(), key=lambda x: x["created"], reverse=True)

    def read(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{24}", key):
            return None, {}
        with self.lock:
            if key in self.jobs:
                return deepcopy(self.jobs[key]), dict(self.copies.get(key, {}))
            old = self.archive.read(key)
            return (old[0], {}) if old else (None, {})

    def _parent(self, data, files):
        """Only attribute an unchanged, single-table proposal to a known session job."""
        key = data["recheck_of"]
        old = self.jobs.get(key) if isinstance(key, str) else None
        copies = self.copies.get(key, {}) if old else {}
        if (not old or old["status"] != "hold" or len(old["documents"]) != 1
                or len(old["documents"][0].get("tables", [])) != 1 or old["documents"][0]["warnings"]
                or len(copies) != 1 or list(copies.values()) != list(files.values())
                or list(files) != ["corrected.csv"] or data["model"] != "local"
                or old["brief"] != data["brief"].strip()):
            raise ValueError("Recheck the original proposal in this session with its unchanged brief.")
        return {"id": key, "source_sha256": old["documents"][0]["sha256"], "proposal": next(iter(copies))}

    def start(self, data):
        files = validate(data, self.profiles)
        sample = next((k for k, s in SAMPLES.items() if files == {s["file"]: s["csv"].encode()}), None)
        key = secrets.token_hex(12)
        agent = Assistant(None if data["model"] == "local" else self.profiles[data["model"]])
        report = {
            "schema": "atlas.workspace.v1", "id": key, "project": data["project"].strip(),
            "brief": data["brief"].strip(), "sample": sample, "model": data["model"],
            "created": now(), "status": "running", "events": [], "save": data["save"],
            "checks": [], "issues": [], "repairs": [], "requirements": [], "documents": [], "totals": [],
            "usage": dict(agent.usage), "human_review_required": True,
        }
        with self.lock:
            if self.active:
                return None
            if "recheck_of" in data:
                report["parent"] = self._parent(data, files)
            self.active = key
            self.jobs[key] = deepcopy(report)
            try:
                self.worker = Thread(target=self._execute, args=(report, agent, files), daemon=False)
                self.worker.start()
            except RuntimeError:
                self.active = self.worker = None
                del self.jobs[key]
                raise
            while len(self.jobs) > 12:
                oldest = next(iter(self.jobs))
                del self.jobs[oldest]
                self.copies.pop(oldest, None)
        return key

    def _publish(self, report):
        with self.lock:
            self.jobs[report["id"]] = deepcopy(report)

    def _execute(self, report, agent, files):
        key = report["id"]
        copies = {}
        start = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="atlas-review-") as folder:
                self._steps(report, agent, files, Path(folder), copies)
            report["status"] = ("checked" if report["checks"] and not report["issues"]
                                and all(c["status"] == "pass" for c in report["checks"]) else "hold")
        except Exception:
            copies.clear()
            for repair in report["repairs"]:
                repair.pop("proposal", None)
            report["status"] = "error"
            report["issues"].append("The review stopped before completion. No approval was issued.")
            if report["events"] and report["events"][-1]["state"] == "running":
                report["events"][-1].update(state="error", detail="Step incomplete.")
        report["usage"] = dict(agent.usage)
        report["finished"] = now()
        report["duration_ms"] = round(1000 * (time.monotonic() - start))
        with self.lock:
            try:
                if report["save"]:
                    self.archive.put(report)
            except (sqlite3.Error, OSError, ValueError):
                report["save"] = False
                report["history_warning"] = "Saving failed. Download a copy before closing the workspace."
            finally:
                self.copies[key] = copies
                self.jobs[key] = report
                self.active = None

    def _steps(self, r, agent, files, folder, copies):
        docs = []
        model_flags = []
        for role in ROLES:
            event = {"role": role, "started": now(), "state": "running", "detail": "In progress"}
            r["events"].append(event)
            self._publish(r)
            if role == "intake":
                for i, (name, content) in enumerate(files.items()):
                    # User labels never participate in filesystem resolution.
                    path = folder / (str(i) + Path(name).suffix.lower())
                    path.write_bytes(content)
                    r["documents"].append({"name": name, "sha256": sha256(content).hexdigest(),
                                           "bytes": len(content), "summary": "Awaiting inspection",
                                           "excerpts": [], "warnings": []})
                detail = f"Registered {len(files)} source file{'s' if len(files) != 1 else ''} and the brief. Calculated source fingerprints."
                if "parent" in r:
                    detail += f" Matched the proposed CSV and brief from review {r['parent']['id']}."
                evidence = [d["name"] for d in r["documents"]]
            elif role in ("drawing", "spreadsheet"):
                evidence = []
                for i, d in enumerate(r["documents"]):
                    suffix = Path(d["name"]).suffix.lower()
                    if (suffix in {".xlsx", ".csv"}) != (role == "spreadsheet"):
                        continue
                    try:
                        parsed = inspect_file(folder / (str(i) + suffix))
                    except ValueError as exc:
                        d.update(summary="Unable to inspect", warnings=[str(exc)[:240]])
                    else:
                        docs.append(dict(parsed, name=d["name"]))
                        d.update(summary=parsed["summary"], excerpts=parsed["excerpts"][:4],
                                 warnings=parsed["warnings"][:8], kind=parsed["kind"])
                        d["tables"] = [{"sheet": t["sheet"], "rows": len(t["rows"]), "columns": t["columns"][:16],
                                        "sample": [[v[:72] for v in row[:8]] for row in t["rows"][:4]]}
                                       for t in parsed["tables"]]
                    r["issues"].extend(f"{d['name']} · {w}" for w in d["warnings"])
                    evidence.append({k: d.get(k) for k in ("name", "summary", "excerpts", "tables", "warnings")})
                detail = (f"Inspected {len(evidence)} file{'s' if len(evidence) != 1 else ''}. " + " ".join(e["summary"] for e in evidence)) if evidence else (
                    "No drawings or specifications supplied." if role == "drawing" else "No quantity tables supplied.")
            elif role == "general":
                results = evaluate(r["brief"], docs)
                r["issues"].extend(results.pop("issues"))
                r.update(results)
                failed = sum(c["status"] == "mismatch" for c in r["checks"])
                detail = f"Checks run · {len(r['checks'])}. Differences found · {failed}."
                priority = sorted(r["checks"], key=lambda c: (c["status"] == "pass", bool(c["row"])))
                evidence = {"mismatches": failed, "checks": priority, "issues": r["issues"],
                            "totals": r["totals"], "requirements": r["requirements"]}
            elif role == "app":
                try:
                    copies.update(proposed(docs, r["repairs"], folder))
                except ValueError:
                    r["issues"].append("Could not validate the exported proposal. Review the individual changes.")
                detail = (f"Proposed changes · {len(r['repairs'])}. Revised CSV files · {len(copies)}. "
                          "No source files changed.")
                evidence = r["repairs"]
            else:
                # Reviewer checks the evidence independently of the model's proposed narrative.
                failed = [c for c in r["checks"] if c["status"] != "pass"]
                verified = sum(bool(p["verified"]) for p in r["repairs"])
                if not r["checks"] and not r["issues"]:
                    r["issues"].append("No checks were completed.")
                detail = (f"Changes confirmed by recalculation · {verified}. " if r["repairs"] else "")
                evidence = {"failures": failed, "issues": r["issues"], "checks": len(r["checks"]),
                            "totals": r["totals"], "requirements": r["requirements"]}
            # Bound the model view separately from the local evidence archive.
            previous_stop = agent.stop
            before = dict(agent.usage)
            note = None
            if getattr(agent.profile, "structured", False) and role in NUMERIC_ROLES:
                note = agent.advise(role, r["brief"], None, choices=observation_choices(role, r))
            elif agent.profile:
                note = agent.advise(role, r["brief"], _model_view(evidence))
            if agent.profile:
                event["advisory"] = "accepted" if note else ("skipped" if previous_stop else "stopped")
                if agent.usage["calls"] > before["calls"] and not agent.usage["incomplete"]:
                    event["tokens"] = {k: agent.usage[k] - before[k] for k in ("input", "output")}
            if note:
                event.update(note=note["note"], flag=note["flag"])
                if "focus" in note:
                    event["focus"] = note["focus"]
                if note["flag"]:
                    model_flags.append(f"Model flag · {role} · {note['note']}")
            if role == "reviewer":
                r["issues"].extend(model_flags)
                detail += ("Review remains on hold." if failed or r["issues"] or agent.stop else
                           "Declared checks passed. An engineer still needs to review the results.")
            event.update(state="complete", detail=detail[:650], finished=now())
            r["usage"] = dict(agent.usage)
            self._publish(r)
        if agent.stop:
            r["issues"].append(agent.stop)
