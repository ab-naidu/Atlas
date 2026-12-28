"""Exercise isolated local reviews, retained history and portable evidence."""

from base64 import b64encode
from copy import deepcopy
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
from threading import Event
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from deploy import workspace_agents, workspace_files, workspace_jobs, workspace_report
from deploy.workspace_jobs import Archive, DAY, ROLES, SAMPLES, Workspace, validate


@pytest.fixture(autouse=True)
def no_provider(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Local workspace tests must not contact a model")

    monkeypatch.setattr(workspace_agents, "_request", blocked)


def upload(name, text):
    return {"name": name, "data": b64encode(text.encode()).decode()}


def request_data(sample="pipe", **changes):
    data = SAMPLES[sample]
    return {"project": data["name"], "brief": data["brief"], "model": "local",
            "consent": False, "save": False, "files": [upload(data["file"], data["csv"])], **changes}


def review(workspace, data):
    key = workspace.start(data)
    assert key
    workspace.worker.join(30)
    assert not workspace.worker.is_alive() and workspace.active is None
    report, copies = workspace.read(key)
    assert report["id"] == key and report["human_review_required"] is True
    return report, copies


@pytest.mark.parametrize("sample,checks,total", [
    ("pipe", 5, 540), ("mass", 3, 7500), ("power", 3, .6),
])
def test_real_local_run_package_and_corrected_resubmission(tmp_path, sample, checks, total):
    session = Workspace(tmp_path / "history", {})
    data = request_data(sample)
    report, copies = review(session, data)
    assert report["status"] == "hold" and report["sample"] == sample
    assert report["usage"]["calls"] == 0 and report["usage"]["usd"] == 0
    assert [e["role"] for e in report["events"]] == list(ROLES)
    assert all(e["state"] == "complete" for e in report["events"])
    assert report["documents"][0]["sha256"] == sha256(SAMPLES[sample]["csv"].encode()).hexdigest()
    repair, = report["repairs"]
    assert repair["verified"] and repair["after"] == total
    assert list(copies) == [repair["proposal"]]
    with ZipFile(BytesIO(workspace_report.package(report, copies))) as archive:
        assert sorted(archive.namelist()) == ["checks.csv", "proposal-1-1.csv", "review.html", "review.json"]
        assert json.loads(archive.read("review.json")) == report
        assert b"Review on hold" in archive.read("review.html")
        assert b"For human review" in archive.read("review.html")
        evidence = list(csv.DictReader(StringIO(archive.read("checks.csv").decode())))
        assert len(evidence) == checks and sum(r["status"] == "mismatch" for r in evidence) == 1
        proposal = archive.read(repair["proposal"]).decode()
    assert proposal != SAMPLES[sample]["csv"]
    fixed, updated = review(session, request_data(sample, files=[upload("corrected.csv", proposal)],
                                                 recheck_of=report["id"]))
    assert fixed["parent"] == {"id": report["id"], "proposal": repair["proposal"],
                               "source_sha256": report["documents"][0]["sha256"]}
    assert report["id"].encode() in workspace_report.html(fixed)
    assert fixed["status"] == "checked" and updated == {} and not fixed["repairs"]
    assert fixed["id"] != report["id"] and fixed["sample"] is None
    assert all(c["status"] == "pass" for c in fixed["checks"])
    assert len(session.history()) == 2 and session.read(report["id"]) == (report, copies)
    assert not session.archive.path.exists() and Workspace(tmp_path / "history", {}).history() == []


def test_recheck_requires_exact_proposal_bytes_and_original_brief(tmp_path):
    session = Workspace(tmp_path, {})
    original, copies = review(session, request_data())
    proposal, = copies.values()
    data = request_data(files=[upload("corrected.csv", proposal.decode())], recheck_of=original["id"])
    for change in ({"files": [upload("corrected.csv", "other")]}, {"brief": "Check the schedule."},
                   {"recheck_of": "0"*24}, {"recheck_of": []}):
        with pytest.raises(ValueError, match="unchanged brief"):
            session.start({**data, **change})
    assert len(session.history()) == 1


def test_bounded_model_view_preserves_whole_entries_and_marks_omissions():
    items = [{"label": str(i), "detail": "a" * 600} for i in range(8)]
    view = workspace_jobs._model_view({"checks": items, "mismatches": 3})
    assert view["partial"] and view["checks_count"] == 8 and view["mismatches"] == 3
    assert 0 < len(view["checks"]) < len(items) and view["checks"] == items[:len(view["checks"])]
    assert len(json.dumps(view)) <= 2800
    assert workspace_jobs._model_view(["ok"]) == ["ok"]


def test_stopped_model_keeps_local_calculations_and_separates_skips(tmp_path, monkeypatch):
    model = workspace_agents.Profile("fixture", "http://127.0.0.1:1234/v1", "local", 0, 0, 0, structured=True)
    monkeypatch.setattr(workspace_agents, "_request", lambda *args: {})
    run, copies = review(Workspace(tmp_path, {"fixture": model}), request_data(model="fixture", consent=True))
    assert run["usage"]["calls"] == 1 and run["status"] == "hold" and copies
    assert [event["advisory"] for event in run["events"]] == ["stopped"] + 5 * ["skipped"]
    assert not any("tokens" in e or "note" in e for e in run["events"])


def test_local_comparison_checks_both_arms_with_synthetic_replies(tmp_path, monkeypatch):
    from scripts.check_local_model import compare

    def gateway(url, key, payload):
        schema = payload["response_format"]["json_schema"]["schema"]["properties"]
        result = ({"focus": schema["focus"]["enum"][0]} if "focus" in schema
                  else {"note": "Synthetic reply", "flag": False})
        return {"usage": {"prompt_tokens": 10, "completion_tokens": 3},
                "choices": [{"finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps(result)}}]}

    profile = workspace_agents.Profile("fixture", "http://127.0.0.1:1234/v1", "local", 0, 0, 0, structured=True)
    monkeypatch.setattr(workspace_agents, "_request", gateway)
    results = compare(profile, tmp_path)
    assert [r["assisted"] for r in results] == ["hold", "checked", "hold"]
    assert results[0]["focus"]["app"] == "repair_0" and results[2]["focus"]["app"] == "summary"
    assert results[0]["focus"]["general"] == "check_1" and results[2]["focus"]["general"] == "check_4"
    assert not list(tmp_path.iterdir())


def test_reviewer_receives_fresh_evidence_but_prior_model_flags_still_hold(tmp_path, monkeypatch):
    messages = []

    def gateway(url, key, payload):
        messages.append(json.loads(payload["messages"][1]["content"]))
        answer = json.dumps({"note": "Check supplier revision", "flag": len(messages) == 1})
        return {"usage": {"prompt_tokens": 200, "completion_tokens": 10},
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": answer}}]}

    monkeypatch.setattr(workspace_agents, "_request", gateway)
    profile = workspace_agents.Profile("example", "http://127.0.0.1/v1", "local", 1, 1, 1)
    session = Workspace(tmp_path, {"example": profile})
    report, _ = review(session, request_data(model="example", consent=True, files=[
        upload("good.csv", "length_m,count,total_cm\n1,2,200\n")]))
    assert len(messages) == report["usage"]["calls"] == 6
    assert messages[1]["prior_notes"]["intake"] == "Check supplier revision"
    assert "prior_notes" not in messages[-1] and "supplier" not in messages[-1]["evidence"]
    assert report["status"] == "hold" and "supplier" in report["issues"][0]
    assert "on hold" in report["events"][-1]["detail"]


def test_retention_separates_previews_and_private_reviews_from_saved_findings(tmp_path, monkeypatch):
    source = "item,length_m,count,total_cm,notes\nP,2.5,4,10,PRIVATE_CELL\n"
    parsed = workspace_files._csv(source.encode())
    parsed["excerpts"] = ["PRIVATE_EXCERPT"]
    monkeypatch.setattr(workspace_jobs, "inspect_file", lambda path: deepcopy(parsed))
    session = Workspace(tmp_path, {})
    private, _ = review(session, request_data(project="PRIVATE_REVIEW"))
    retained, copies = review(session, request_data(save=True, files=[upload("test.csv", source)]))
    assert retained["save"] is True and copies
    key = retained["id"]
    doc, = retained["documents"]
    assert doc["excerpts"] == ["PRIVATE_EXCERPT"] and "PRIVATE_CELL" in str(doc["tables"])
    assert session.read(key) == (retained, copies)
    reopened = Workspace(tmp_path, {})
    summary, = reopened.history()
    assert summary["id"] == key and summary["files"] == 1 and summary["mismatches"] == 1
    assert "brief" not in summary and "documents" not in summary
    saved, old_copies = reopened.read(key)
    assert old_copies == {} and "proposal" not in saved["repairs"][0]
    assert saved["brief"] == retained["brief"] and saved["checks"] == retained["checks"]
    assert saved["documents"][0]["tables"][0]["columns"] == parsed["tables"][0]["columns"]
    assert saved["documents"][0]["tables"][0]["sample"] == [] and saved["documents"][0]["excerpts"] == []
    raw = reopened.archive.path.read_bytes()
    assert all(token not in raw for token in (b"PRIVATE_CELL", b"PRIVATE_EXCERPT", b"PRIVATE_REVIEW"))
    for missing in (None, "", [], private["id"], "not-a-report"):
        assert reopened.read(missing) == (None, {})
    with ZipFile(BytesIO(workspace_report.package(saved, old_copies))) as bundle:
        assert sorted(bundle.namelist()) == ["checks.csv", "review.html", "review.json"]
    with pytest.raises(ValueError):
        session.archive.put(private)


def test_retention_cap_and_expiry_with_same_timestamp(tmp_path, monkeypatch):
    clock = SimpleNamespace(time=lambda: 1000)
    monkeypatch.setattr(workspace_jobs, "time", clock)
    archive = Archive(tmp_path)
    for i in range(101):
        archive.put({"id": str(i), "save": True, "documents": [], "repairs": []})
    saved = archive.read()
    assert len(saved) == 100 and saved[0]["id"] == "100" and not archive.read("0")
    clock.time = lambda: 1000 + 7 * DAY
    assert archive.read() == [] and archive.read("100") == []


def test_one_active_job_and_immutable_snapshots(tmp_path, monkeypatch):
    entered, release = Event(), Event()
    paths = []

    def wait_for_test(path):
        paths.append(path)
        entered.set()
        if not release.wait(10):
            raise RuntimeError("Timed out")
        return workspace_files._csv(path.read_bytes())

    monkeypatch.setattr(workspace_jobs, "inspect_file", wait_for_test)
    session = Workspace(tmp_path, {})
    key = session.start(request_data())
    try:
        assert entered.wait(5)
        snapshot, pending = session.read(key)
        assert snapshot["status"] == "running" and pending == {}
        assert snapshot["events"][-1]["state"] == "running"
        snapshot["events"].clear()
        session.history()[0]["usage"]["calls"] = 900
        fresh, _ = session.read(key)
        assert fresh["events"] and fresh["usage"]["calls"] == 0
        assert session.start(request_data("power")) is None
        assert session.active == key and len(session.history()) == 1
    finally:
        release.set()
        session.worker.join(30)
    assert not paths[0].parent.exists()
    assert session.active is None and session.read(key)[0]["status"] == "hold"
    assert review(session, request_data("power"))[0]["status"] == "hold"


def test_memory_eviction_removes_the_matching_downloads(tmp_path, monkeypatch):
    def simulate(report, agent, files, folder, copies):
        copies["proposal-1-1.csv"] = report["id"].encode("ascii")

    session = Workspace(tmp_path, {})
    monkeypatch.setattr(session, "_steps", simulate)
    keys = [review(session, request_data())[0]["id"] for _ in range(13)]
    assert len(session.history()) == 12 and not session.archive.path.exists()
    assert session.read(keys[0]) == (None, {}) and keys[0] not in session.copies
    for key in keys[1:]:
        assert session.read(key)[1] == {"proposal-1-1.csv": key.encode("ascii")}


def test_local_stays_offline_and_a_stopped_advisor_holds_an_otherwise_valid_result(tmp_path, monkeypatch):
    session = Workspace(tmp_path, {"local": object(), "configured": object()})
    source = upload("measure.csv", "length_m,count,total_cm\n2.5,4,1000\n")
    local, _ = review(session, request_data(files=[source]))
    assert local["status"] == "checked"

    def stop(self, role, brief, evidence):
        self.stop = "Simulated exhausted review budget."

    monkeypatch.setattr(workspace_jobs.Assistant, "advise", stop)
    held, _ = review(session, request_data(files=[source], model="configured", consent=True))
    assert held["status"] == "hold" and held["checks"] == local["checks"]
    assert "Simulated exhausted review budget." in held["issues"]


def test_broken_worker_or_history_never_leaves_a_running_job(tmp_path, monkeypatch):
    session = Workspace(tmp_path, {})

    def fail(*args, **kwargs):
        raise RuntimeError("PRIVATE_DIAGNOSTIC")

    with monkeypatch.context() as patch:
        patch.setattr(workspace_jobs, "Thread", fail)
        with pytest.raises(RuntimeError):
            session.start(request_data())
        assert session.active is None and session.history() == []
    with monkeypatch.context() as patch:
        patch.setattr(workspace_jobs, "inspect_file", fail)
        report, copies = review(session, request_data())
        assert report["status"] == "error" and not copies
        assert report["events"][-1]["state"] == "error" and "PRIVATE_DIAGNOSTIC" not in str(report)

    def no_space(report):
        raise OSError("PRIVATE_DIAGNOSTIC")

    monkeypatch.setattr(session.archive, "put", no_space)
    report, copies = review(session, request_data(save=True))
    assert copies and report["history_warning"] and report["save"] is False
    assert "PRIVATE_DIAGNOSTIC" not in str(report) and not session.archive.path.exists()


def test_partial_export_does_not_publish_invalid_links(tmp_path, monkeypatch):
    docs = [dict(workspace_files._csv(SAMPLES[name]["csv"].encode()), name=name + ".csv")
            for name in ("pipe", "mass")]
    repairs = workspace_jobs.evaluate("Check totals.", docs)["repairs"]
    assert len(repairs) == 2

    def damaged(path):
        parsed = workspace_files._csv(path.read_bytes())
        if path.name == "proposal-2-1.csv":
            parsed["tables"][0]["rows"][0][0] = "wrong"
        return parsed

    monkeypatch.setattr(workspace_files, "inspect_file", damaged)
    with pytest.raises(ValueError, match="did not match"):
        workspace_report.proposed(docs, repairs, tmp_path)
    assert not any("proposal" in r for r in repairs)


def test_untrusted_labels_are_data_and_unsafe_csv_copies_are_withheld(tmp_path):
    source = "item,length_m,count,total_cm\n=SUM(1),2.5,4,10\n"
    report, copies = review(Workspace(tmp_path, {}), request_data(
        project="<script>bad()</script>", files=[upload("measure.csv", source)]))
    assert report["status"] == "hold" and not copies and report["repairs"]
    with ZipFile(BytesIO(workspace_report.package(report, copies))) as archive:
        markup = archive.read("review.html")
        assert b"<script>" not in markup and b"&lt;script&gt;" in markup
        row = next(csv.DictReader(StringIO(archive.read("checks.csv").decode())))
        assert row["label"] == "'=SUM(1)" and row["residual"] == "-990.0"


@pytest.mark.parametrize("change", [
    {"consent": 1}, {"save": "false"}, {"model": "unavailable", "consent": True},
    {"model": "configured", "consent": False}, {"project": " "}, {"brief": ""},
    {"files": []}, {"files": [upload("../other.csv", "data")]},
    {"files": [upload("a.csv", "ok"), upload("A.csv", "ok")]},
    {"files": [{"name": "x.csv", "data": "!"}]}, {"files": [upload("a.csv", "")]},
])
def test_reject_invalid_or_unconsented_start(change):
    with pytest.raises(ValueError):
        validate(request_data(**change), {"configured": object()})
