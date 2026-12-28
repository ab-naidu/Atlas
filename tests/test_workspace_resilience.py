"""Integration checks for local job lifetime, crash recovery and history boundaries."""

from base64 import b64encode
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
from types import SimpleNamespace
from zipfile import ZipFile

from deploy import workspace_jobs as jobs
from deploy.workspace_report import package


ROOT = Path(__file__).resolve().parents[1]


def request(project, *, save=True, issued=10):
    data = f"item,length_m,count,total_cm,notes\nValve,2.5,4,{issued},PREVIEW_ONLY_{project}\n"
    return dict(project=project, brief="Check the pipe schedule for unit errors.", model="local",
                save=save, consent=False, files=[dict(name="schedule.csv", data=b64encode(data.encode()).decode())])


def run(workspace, data):
    key = workspace.start(data)
    assert key
    workspace.worker.join(45)
    assert not workspace.worker.is_alive() and workspace.active is None
    report, copies = workspace.read(key)
    assert report["id"] == key and report["human_review_required"]
    assert report["usage"]["calls"] == 0
    return report, copies


def restart(directory, *ids):
    # Use a new isolated interpreter with no inherited model or workspace settings.
    script = """
import json, os, sys
sys.path.insert(0, os.getcwd())
from deploy.workspace_jobs import Workspace
ws = Workspace(sys.argv[1], {})
print(json.dumps([ws.history(), [ws.read(key) for key in sys.argv[2:]]]))
"""
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH") if k in os.environ}
    result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", script, str(directory), *ids],
                            env=env, cwd=ROOT, capture_output=True, timeout=30, check=True)
    return json.loads(result.stdout)


def test_two_directories_can_recover_different_reviews_under_the_same_id(tmp_path, monkeypatch):
    first = jobs.Workspace(tmp_path / "first", {})
    second = jobs.Workspace(tmp_path / "second", {})
    private, _ = run(first, request("UNSAVED", save=False))
    assert not first.archive.path.exists()
    key = "a" * 24
    monkeypatch.setattr(jobs, "secrets", SimpleNamespace(token_hex=lambda size: key))
    original, proposals = run(first, request("North"))
    other, _ = run(second, request("South", issued=1000))
    assert original["id"] == other["id"] == key
    assert original["status"] == "hold" and other["status"] == "checked"
    assert proposals and b"PREVIEW_ONLY_North" in next(iter(proposals.values()))
    assert original["documents"][0]["sha256"] != other["documents"][0]["sha256"]

    for workspace, expected, foreign in ((first, original, "South"), (second, other, "North")):
        history, ((recovered, copies), missing) = restart(workspace.archive.directory, key, private["id"])
        assert missing == [None, {}] and copies == {}
        assert [row["project"] for row in history] == [expected["project"]]
        assert recovered["checks"] == expected["checks"] and recovered["events"] == expected["events"]
        assert recovered["documents"][0]["sha256"] == expected["documents"][0]["sha256"]
        assert recovered["documents"][0]["tables"][0]["sample"] == []
        assert all("proposal" not in repair for repair in recovered["repairs"])
        with ZipFile(BytesIO(package(recovered, copies))) as bundle:
            assert sorted(bundle.namelist()) == ["checks.csv", "review.html", "review.json"]
            evidence = b"".join(bundle.read(name) for name in bundle.namelist())
        for marker in (b"UNSAVED", b"PREVIEW_ONLY_", foreign.encode()):
            assert marker not in evidence and marker not in workspace.archive.path.read_bytes()


def test_next_access_after_restart_expires_only_old_records(tmp_path):
    ws = jobs.Workspace(tmp_path, {})
    expired, _ = run(ws, request("Older"))
    recent, _ = run(ws, request("Latest"))
    with closing(sqlite3.connect(ws.archive.path)) as db, db:
        db.execute("UPDATE reviews SET stamp = stamp - ? WHERE id = ?", (8 * jobs.DAY, expired["id"]))
    history, (missing, saved) = restart(tmp_path, expired["id"], recent["id"])
    assert [row["id"] for row in history] == [recent["id"]]
    assert missing == [None, {}] and saved[0]["project"] == "Latest"
    with closing(sqlite3.connect(ws.archive.path)) as db:
        assert db.execute("SELECT id FROM reviews").fetchall() == [(recent["id"],)]


def test_aborted_sqlite_insert_keeps_prior_history_and_session_download(tmp_path):
    ws = jobs.Workspace(tmp_path, {})
    prior, _ = run(ws, request("Committed", issued=1000))
    # Exercise SQLite's rollback path after the insert has started.
    with closing(sqlite3.connect(ws.archive.path)) as db, db:
        db.execute("""CREATE TRIGGER stop_write AFTER INSERT ON reviews
                      BEGIN SELECT RAISE(ABORT, 'SYNTHETIC_STORAGE_FAILURE'); END""")
    failed, copies = run(ws, request("Interrupted"))
    assert failed["status"] == "hold" and failed["save"] is False and failed["history_warning"]
    assert "SYNTHETIC_STORAGE_FAILURE" not in json.dumps(failed)
    name, = copies
    with ZipFile(BytesIO(package(failed, copies))) as bundle:
        assert bundle.read(name) == copies[name]
    with closing(sqlite3.connect(ws.archive.path)) as db, db:
        db.execute("DROP TRIGGER stop_write")
    retried, _ = run(ws, request("Retried", issued=1000))
    assert retried["save"] and "history_warning" not in retried
    history, (missing,) = restart(tmp_path, failed["id"])
    assert {row["id"] for row in history} == {prior["id"], retried["id"]}
    assert missing == [None, {}]


def test_late_worker_failure_drops_pending_copy_and_releases_slot(tmp_path, monkeypatch):
    ws = jobs.Workspace(tmp_path, {})
    entered, release = Event(), Event()
    publish = ws._publish

    def fail_during_review(report):
        publish(report)
        event = report["events"][-1]
        if event["role"] == "reviewer" and event["state"] == "running":
            entered.set()
            release.wait(20)
            raise RuntimeError("SYNTHETIC_REVIEWER_FAILURE")

    with monkeypatch.context() as patch:
        patch.setattr(ws, "_publish", fail_during_review)
        key = ws.start(request("Incomplete"))
        try:
            assert entered.wait(45)
            pending, copies = ws.read(key)
            assert pending["status"] == "running" and not copies and pending["repairs"][0]["verified"]
            assert ws.start(request("Overlap")) is None
            assert jobs.Workspace(tmp_path, {}).read(key) == (None, {})
        finally:
            release.set()
            ws.worker.join(30)
    assert not ws.worker.is_alive() and ws.active is None
    report, copies = ws.read(key)
    assert report["status"] == "error" and report["events"][-1]["state"] == "error"
    assert not copies and "proposal" not in report["repairs"][0]
    assert "SYNTHETIC_REVIEWER_FAILURE" not in json.dumps(report)
    next_report, next_copies = run(ws, request("Recovery", issued=1000))
    assert next_report["status"] == "checked" and not next_copies
    history, ((saved, recovered_copies),) = restart(tmp_path, key)
    assert {row["project"] for row in history} == {"Incomplete", "Recovery"}
    assert saved["status"] == "error" and saved["human_review_required"] and not recovered_copies
    assert "proposal" not in saved["repairs"][0]
