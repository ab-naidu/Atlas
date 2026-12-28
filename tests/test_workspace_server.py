"""Exercise the real loopback workspace with bundled synthetic inputs only."""

from base64 import b64encode
from contextlib import contextmanager, ExitStack
import csv
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
import re
from threading import Event, Thread
from zipfile import ZipFile

import pytest

from deploy import workspace_agents, workspace_jobs, workspace_server


@contextmanager
def running(directory):
    with workspace_server.make_server(directory=directory, models={}) as server:
        thread = Thread(target=server.serve_forever, args=(.01,))
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(5)
            if server.workspace.worker:
                server.workspace.worker.join(30)
                assert not server.workspace.worker.is_alive()


@pytest.fixture
def server(tmp_path, monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("An offline review attempted a provider call")

    monkeypatch.setattr(workspace_agents, "_request", blocked)
    with running(tmp_path / "history") as http:
        yield http


def request(server, route, *, method="GET", body=None, headers=None, expected=200):
    connection = HTTPConnection(*server.server_address, timeout=15)
    path = route if route.startswith("/") else server.prefix + route
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        assert response.status == expected, (route, response.status, data[:150])
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert "frame-ancestors 'none'" in response.getheader("Content-Security-Policy")
        assert response.getheader("Access-Control-Allow-Origin") is None
        assert int(response.getheader("Content-Length")) == len(data)
        if expected >= 400:
            assert "error" in json.loads(data)
            assert server.prefix.encode() not in data
        return data, response.headers
    finally:
        connection.close()


def get(server, route):
    data, headers = request(server, route)
    assert headers.get_content_type() == "application/json"
    return json.loads(data)


def post(server, value, *, expected=202, route="jobs", **headers):
    fields = {"Content-Type": "application/json", "Origin": server.origin, **headers}
    payload = value if isinstance(value, bytes) else json.dumps(value).encode()
    data, _ = request(server, route, method="POST", body=payload, headers=fields, expected=expected)
    return json.loads(data)


def sample(server, name="pipe", *, save=False):
    source = get(server, "config")["samples"][name]
    return {"project": source["name"], "brief": source["brief"], "model": "local",
            "consent": False, "save": save, "files": [
                {"name": source["file"], "data": b64encode(source["csv"].encode()).decode()}]}


def finish(server, key):
    assert re.fullmatch("[a-f0-9]{24}", key)
    server.workspace.worker.join(30)
    report = get(server, "jobs/" + key)
    assert report["id"] == key and report["status"] in ("checked", "hold")
    assert report["usage"]["calls"] == 0 and report["human_review_required"] is True
    return report


def test_workspace_configuration_and_original_demo(server, tmp_path):
    assert server.url == f"http://127.0.0.1:{server.server_port}{server.prefix}"
    assert len(server.prefix) > 32
    config = get(server, "config")
    assert config == {"samples": workspace_jobs.SAMPLES, "models": []}
    assert get(server, "history") == [] and not (tmp_path / "history").exists()
    for route, mime in [("", "text/html"), ("bench.js", "text/javascript"), ("bench.css", "text/css"),
                        ("diagram.js", "text/javascript"), ("agents.css", "text/css"),
                        ("agents.js", "text/javascript"), ("workspace.js", "text/javascript"),
                        ("workspace.css", "text/css"),
                        ("sample", "text/html"), ("app.js", "text/javascript"), ("app.css", "text/css")]:
        data, headers = request(server, route)
        assert data and headers.get_content_type() == mime
        if route == "sample":
            assert b"./app.js" in data and b"./app.css" in data
    for saved, status in ((1000, "checked"), (10, "hold")):
        data = post(server, {"length": 2.5, "count": 4, "saved": saved}, route="check", expected=200)
        assert data["status"] == status and data["residual"] == saved - 1000
    assert get(server, "history") == []


def test_job_and_downloads_match_the_saved_review(server, tmp_path):
    job = sample(server)
    key = post(server, job)["id"]
    report = finish(server, key)
    assert report["status"] == "hold" and report["sample"] == "pipe"
    assert [e["role"] for e in report["events"]] == list(workspace_agents.ROLES)
    assert all(e["state"] == "complete" for e in report["events"])
    proposal, = report.pop("downloads")
    assert report["repairs"][0]["proposal"] == proposal
    downloads = {}
    for name, mime in [("review.json", "application/json"), ("review.html", "text/html"),
                       ("package.zip", "application/zip"), (proposal, "text/csv")]:
        data, headers = request(server, f"jobs/{key}/{name}")
        assert headers.get_content_type() == mime
        assert headers["Content-Disposition"] == f'attachment; filename="atlas-{key[:8]}-{name}"'
        downloads[name] = data
    assert json.loads(downloads["review.json"]) == report
    assert b"Review on hold" in downloads["review.html"]
    revised = list(csv.DictReader(StringIO(downloads[proposal].decode())))
    assert revised[1]["section"] == "P-02" and float(revised[1]["total_cm"]) == 540
    with ZipFile(BytesIO(downloads["package.zip"])) as archive:
        assert set(archive.namelist()) == {"checks.csv", "review.json", "review.html", proposal}
        for name in ("review.html", "review.json", proposal):
            assert archive.read(name) == downloads[name]
    summary, = get(server, "history")
    assert summary["id"] == key and summary["mismatches"] == 1 and "brief" not in summary
    assert not (tmp_path / "history").exists()
    request(server, f"jobs/{key}/proposal-5-5.csv", expected=404)
    request(server, f"jobs/{key}/checks.csv", expected=404)
    request(server, f"jobs/{key}/review.json?alt=1", expected=404)


def test_only_opted_in_summaries_survive_reopen(server, tmp_path):
    private = post(server, sample(server))["id"]
    finish(server, private)
    saved = post(server, sample(server, "mass", save=True))["id"]
    original = finish(server, saved)
    assert len(get(server, "history")) == 2
    with running(tmp_path / "history") as reopened:
        assert reopened.prefix != server.prefix
        request(reopened, server.prefix + "history", expected=404)
        summary, = get(reopened, "history")
        assert summary["id"] == saved and summary["save"] is True
        request(reopened, f"jobs/{private}", expected=404)
        stored = get(reopened, f"jobs/{saved}")
        assert stored["checks"] == original["checks"] and stored["downloads"] == []
        assert stored["documents"][0]["tables"][0]["sample"] == []
        assert "proposal" not in stored["repairs"][0]
        request(reopened, f"jobs/{saved}/{original['downloads'][0]}", expected=404)
        with ZipFile(BytesIO(request(reopened, f"jobs/{saved}/package.zip")[0])) as package:
            assert set(package.namelist()) == {"review.html", "review.json", "checks.csv"}


def test_pending_downloads_and_concurrent_start_are_rejected(server, monkeypatch):
    entered, release = Event(), Event()
    reader = workspace_jobs.inspect_file

    def wait_for_release(path):
        entered.set()
        assert release.wait(15)
        return reader(path)

    monkeypatch.setattr(workspace_jobs, "inspect_file", wait_for_release)
    job = sample(server, "power")
    key = post(server, job)["id"]
    try:
        assert entered.wait(10)
        assert get(server, "jobs/" + key)["status"] == "running"
        post(server, job, expected=409)
        for name in ("review.json", "review.html", "package.zip", "proposal-1-1.csv"):
            request(server, f"jobs/{key}/{name}", expected=409)
    finally:
        release.set()
    assert finish(server, key)["status"] == "hold"


def test_origin_host_and_route_boundaries(server, capsys):
    for path in ["/", "/config", "//" + server.prefix.lstrip("/") + "history", "config?x=1",
                 "index.html", "../workspace_server.py", "%2e%2e/workspace_jobs.py",
                 "jobs/" + "a" * 24, "jobs/" + "a" * 24 + "/../history", "jobs/invalid/review.json"]:
        request(server, path, expected=404)
    for headers in ({"Host": "localhost"}, {"Origin": "null"}, {"Origin": "https://example.invalid"}):
        request(server, "config", headers=headers, expected=404)
        post(server, {}, expected=403, **headers)
    request(server, "jobs", method="POST", headers={"Content-Type": "application/json"},
            body=b"{}", expected=403)
    request(server, "jobs", method="OPTIONS", expected=405)
    post(server, {}, expected=403, route="history")
    post(server, {}, expected=403, route="jobs?sample=pipe")
    assert server.prefix not in capsys.readouterr().err


def test_invalid_or_oversized_job_never_starts(server):
    valid = sample(server)
    for change in ({"model": "unconfigured", "consent": True}, {"consent": 1}, {"save": "yes"},
                   {"project": ""}, {"brief": " "}, {"files": []}, {"files": valid["files"] * 2},
                   {"files": [{"name": "../private.csv", "data": "YQ=="}]},
                   {"files": [{"name": "document.csv", "data": "***"}]},
                   {"api_key": "synthetic-secret"}):
        response = post(server, {**valid, **change}, expected=400)
        assert "synthetic-secret" not in response["error"]
    for raw in (b"\xff", b"null", b'{"files":[],"files":[]}', b'{"x":NaN}', b"["):
        post(server, raw, expected=400)
    for status, headers in [(415, {"Content-Type": "text/plain"}), (415, {"Content-Encoding": "gzip"}),
                            (413, {"Content-Length": str(workspace_server.MAX_POST + 1)}),
                            (400, {"Transfer-Encoding": "chunked"})]:
        post(server, {}, expected=status, **headers)
    assert server.workspace.worker is None and get(server, "history") == []


def test_dashboard_is_read_only_and_cannot_select_server_paths(server, monkeypatch):
    synthetic = {"pilots": [], "reports": [], "coverage": {"measured": 0}}
    monkeypatch.setattr(workspace_server, "dashboard", lambda: synthetic)
    assert get(server, "bench") == synthetic
    request(server, "bench?directory=example", expected=404)
    post(server, {"folder": "example"}, route="bench", expected=403)


def test_busy_and_backend_failures_do_not_publish_private_details(server, monkeypatch):
    job = sample(server)
    with ExitStack() as stack:
        # The config response can arrive before the request thread returns its
        # slot. Wait for all four slots before asserting the busy response.
        for _ in range(4):
            assert server.slots.acquire(timeout=5)
            stack.callback(server.slots.release)
        post(server, job, expected=429)
        request(server, "history", expected=429)
    assert server.workspace.worker is None and get(server, "history") == []

    def unavailable(*args):
        raise OSError("private synthetic detail")

    monkeypatch.setattr(server.workspace, "start", unavailable)
    monkeypatch.setattr(server.workspace, "history", unavailable)
    assert "private synthetic detail" not in post(server, job, expected=503)["error"]
    assert b"private synthetic detail" not in request(server, "history", expected=500)[0]
