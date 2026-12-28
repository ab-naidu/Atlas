"""Use real loopback HTTP and the bundled calculation plan, with no browser or model."""

from functools import partial
from hashlib import sha256
from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

import pytest

from deploy import demo_server as demo


VALID = {"length": 2.5, "count": 4, "saved": 1000}


@pytest.fixture
def server(tmp_path, monkeypatch):
    plan = "example/policy/checks.json"
    (tmp_path / plan).parent.mkdir(parents=True)
    (tmp_path / plan).write_bytes((demo._ROOT / plan).read_bytes())
    ui = tmp_path / "ui"
    ui.mkdir()
    for name in ("index.html", "app.js", "app.css", "unlisted.txt"):
        (ui / name).write_text(name, encoding="utf-8")
    monkeypatch.setattr(demo, "_ROOT", tmp_path)
    monkeypatch.setattr(demo, "TemporaryDirectory", partial(TemporaryDirectory, dir=tmp_path))
    with demo.make_server() as http:
        thread = Thread(target=http.serve_forever, args=(.01,))
        thread.start()
        try:
            yield http
        finally:
            http.shutdown()
            thread.join(timeout=5)


def request(server, path, *, method="GET", body=None, headers=None):
    conn = HTTPConnection(*server.server_address, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read()
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert response.getheader("Access-Control-Allow-Origin") is None
        assert "default-src 'none'" in response.getheader("Content-Security-Policy")
        return response.status, data
    finally:
        conn.close()


def post(server, data, **headers):
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    fields = {"Origin": server.origin, "Content-Type": "application/json", **headers}
    return request(server, server.prefix + "check", method="POST", body=body, headers=fields)


def test_private_routes_and_headers(server, capsys):
    assert server.url == f"http://127.0.0.1:{server.server_port}{server.prefix}"
    with demo.make_server() as another:
        assert len(server.prefix) > 32 and server.prefix != another.prefix
    for route in ("", "app.css", "app.js"):
        assert request(server, server.prefix + route) == (200, (route or "index.html").encode())
    for route in ("/", "/app.js", "/" + server.prefix, server.prefix + "unlisted.txt",
                  server.prefix + "../example/policy/checks.json", server.prefix + "check"):
        status, data = request(server, route)
        assert 400 <= status < 500 and server.prefix.encode() not in data
    assert request(server, server.prefix, headers={"Host": "localhost"})[0] == 404
    assert request(server, server.prefix, headers={"Origin": "https://other.invalid"})[0] == 404
    assert request(server, server.prefix, method="OPTIONS")[0] == 405
    assert server.prefix not in capsys.readouterr().err


@pytest.mark.parametrize("inputs,status,expected,residual", [
    (VALID, "checked", 1000, 0), ({**VALID, "saved": 10}, "hold", 1000, -990),
    ({"length": .01, "count": 1, "saved": 0}, "hold", 1, -1),
    ({"length": 10000, "count": 10000, "saved": 10**10}, "checked", 10**10, 0),
    ({"length": 7, "count": 3, "saved": 2100.01}, "checked", 2100, .01),
])
def test_real_check_and_ephemeral_files(server, tmp_path, inputs, status, expected, residual):
    with patch("deploy.advisor.advise") as advise:
        code, data = post(server, inputs)
        advise.assert_not_called()
    assert code == 200, data
    result = json.loads(data)
    assert set(result) == {"status", "expected", "observed", "residual", "tolerance", "units",
                           "human_review_required", "files", "plan_sha256"}
    assert result["status"] == status and result["human_review_required"] is True
    assert result["expected"] == expected and result["observed"] == inputs["saved"]
    assert result["residual"] == pytest.approx(residual)
    assert result["tolerance"] == pytest.approx(expected * .00001)
    assert result["units"] == "centimeter"
    assert set(result["files"]) == {"survey.csv", "issued.csv"}
    assert result["plan_sha256"] == sha256((tmp_path / "example/policy/checks.json").read_bytes()).hexdigest()
    assert not list(tmp_path.glob("atlas-demo-*"))


def test_reject_untrusted_requests_before_verification(server):
    with patch("deploy.__main__.create_report") as verify:
        for headers in ({"Origin": ""}, {"Origin": "null"}, {"Origin": "https://other.invalid"},
                        {"Origin": server.origin + "/"}, {"Host": "127.0.0.1:8"},
                        {"Content-Type": "text/plain"}, {"Content-Encoding": "gzip"},
                        {"Transfer-Encoding": "chunked"}, {"Content-Length": "200000"}):
            assert 400 <= post(server, VALID, **headers)[0] < 500
        code, _ = request(server, server.prefix + "check", method="POST",
                          body=json.dumps(VALID), headers={"Content-Type": "application/json"})
        assert code == 403
        verify.assert_not_called()


def test_strict_json_and_numeric_bounds(server):
    invalid = [[], None, {}, {"length": 1}, {**VALID, "file": "survey.csv"}, b"\xff",
               b'{"length":1,"count":1,"count":2,"saved":100}', b" " * 1025,
               b'{"length":1,"count":1,"saved":1e9999}', b"not json"]
    for key, values in [("length", [0, .009, 10001, True, "2", None, float("inf")]),
                        ("count", [0, 10001, False, 4.0, 1.5, "4"]),
                        ("saved", [-.01, 10**10+1, False, "1000", float("nan")])]:
        invalid.extend({**VALID, key: value} for value in values)
    with patch("deploy.__main__.create_report") as verify:
        for data in invalid:
            assert 400 <= post(server, data)[0] < 500
        verify.assert_not_called()


def test_verifier_exception_is_private_and_cleans_up(server, tmp_path):
    with patch("deploy.__main__.create_report", side_effect=ValueError("sensitive detail")):
        code, data = post(server, VALID)
    assert code == 500 and b"sensitive detail" not in data
    assert not list(tmp_path.glob("atlas-demo-*"))


def test_no_public_bind_and_clean_interrupt(capsys):
    with pytest.raises(ValueError):
        demo.serve(host="0.0.0.0")
    with patch.object(demo.ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt), \
            patch.object(demo, "_open") as opener:
        demo.serve(open_browser=False)
        opener.assert_not_called()
    assert capsys.readouterr().out.startswith("http://127.0.0.1:")


def test_unavailable_browser_still_leaves_a_usable_url(capsys):
    attempted = Event()

    def unavailable(url):
        attempted.set()
        raise demo.webbrowser.Error("No browser installed")

    def stop_after_attempt():
        assert attempted.wait(3)
        raise KeyboardInterrupt

    with patch.object(demo.webbrowser, "open", side_effect=unavailable) as opener, \
            patch.object(demo.ThreadingHTTPServer, "serve_forever", side_effect=stop_after_attempt):
        demo.serve()
    opener.assert_called_once_with(capsys.readouterr().out.strip())
