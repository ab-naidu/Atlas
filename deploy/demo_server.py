"""Loopback-only Atlas demo. The browser supplies three numbers and no files."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import socket
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Thread
import webbrowser

from deploy.history import decode


_ROOT = Path(__file__).resolve().parent
_ASSETS = {"": ("index.html", "text/html"), "app.css": ("app.css", "text/css"),
           "app.js": ("app.js", "text/javascript")}
_HOST = "127.0.0.1"
_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def _numbers(raw):
    data = decode(raw.decode("utf-8"))
    if not isinstance(data, dict) or set(data) != {"length", "count", "saved"}:
        raise ValueError
    length, count, saved = data["length"], data["count"], data["saved"]
    if (type(length) not in (int, float) or not .01 <= length <= 10000
            or type(count) is not int or not 1 <= count <= 10000
            or type(saved) not in (int, float) or not 0 <= saved <= 10_000_000_000):
        raise ValueError
    return length, count, saved


def _check(length, count, saved):
    from deploy.__main__ import create_report

    with TemporaryDirectory(prefix="atlas-demo-") as folder:
        root = Path(folder)
        project = root / "project"
        project.mkdir()
        (project / "survey.csv").write_text(f"length_m,count\n{length},{count}\n", encoding="utf-8")
        (project / "issued.csv").write_text(f"total_cm\n{saved}\n", encoding="utf-8")
        report = create_report(project, _ROOT / "example/policy/checks.json", root / "report")
        row, = report["results"]
        if "error_type" in report or row["status"] not in ("pass", "mismatch"):
            raise ValueError("Incomplete calculation")
        return {**{k: report[k] for k in ("status", "human_review_required", "files", "plan_sha256")},
                **{k: row[k] for k in ("expected", "observed", "residual", "tolerance", "units")}}


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        # The request path contains the private session token.
        pass

    def _reply(self, status, body, mime="application/json", *, filename=None):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", mime if mime == "application/zip" else mime + "; charset=utf-8")
        if filename is not None:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", _CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        if status >= 400 and self.command == "POST":
            # A rejected POST can arrive in two packets. On Windows closing
            # with unread data can reset the connection before the 4xx arrives.
            try:
                self.connection.shutdown(socket.SHUT_WR)
                self.connection.settimeout(.2)
                self.rfile.read1(1024)
            except OSError:
                pass

    def send_error(self, code, message=None, explain=None):
        self._reply(405 if code == 501 else code, b'{"error":"Request unavailable"}')

    def _route(self):
        if self.headers.get_all("Host") != [self.server.host_header]:
            return None
        origins = self.headers.get_all("Origin")
        if (self.command == "POST" or origins is not None) and origins != [self.server.origin]:
            return None
        if not self.path.startswith(self.server.prefix) or self.requestline.split()[1] != self.path:
            return None
        return self.path[len(self.server.prefix):]

    def do_GET(self):
        asset = _ASSETS.get(self._route())
        if not asset:
            return self.send_error(404)
        name, mime = asset
        try:
            content = (_ROOT / "ui" / name).read_bytes()
        except OSError:
            return self.send_error(404)
        self._reply(200, content, mime)

    def do_POST(self):
        if self._route() != "check":
            return self.send_error(403)
        raw = self._read_json(1024)
        if raw is None:
            return
        try:
            numbers = _numbers(raw)
        except (ValueError, RecursionError):
            return self.send_error(400)
        if not self.server.slots.acquire(blocking=False):
            return self.send_error(429)
        try:
            body = json.dumps(_check(*numbers), allow_nan=False).encode("utf-8")
        except Exception:
            return self.send_error(500)
        finally:
            self.server.slots.release()
        self._reply(200, body)

    def _read_json(self, limit):
        types = self.headers.get_all("Content-Type", [])
        sizes = self.headers.get_all("Content-Length", [])
        if (len(types) != 1 or not re.fullmatch(r'application/json(?:\s*;\s*charset=(?:utf-8|"utf-8"))?',
                                               types[0], re.I) or "Content-Encoding" in self.headers):
            return self.send_error(415)
        if ("Transfer-Encoding" in self.headers or len(sizes) != 1
                or not re.fullmatch(r"[0-9]{1,8}", sizes[0])):
            return self.send_error(400)
        size = int(sizes[0])
        if not 1 <= size <= limit:
            return self.send_error(413)
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError
            return raw
        except (ValueError, RecursionError, OSError):
            return self.send_error(400)


def make_server(port=0, *, handler=_Handler):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Choose a port from 0 through 65535")
    server = ThreadingHTTPServer((_HOST, port), handler)
    server.daemon_threads = False  # Allow active temporary projects to clean up on shutdown.
    server.slots = BoundedSemaphore(4)
    server.host_header = f"{_HOST}:{server.server_port}"
    server.origin = "http://" + server.host_header
    server.prefix = "/" + secrets.token_urlsafe(32) + "/"
    server.url = server.origin + server.prefix
    return server


def _open(url):
    try:
        webbrowser.open(url)
    except Exception:
        pass  # The console also gives the operator the local URL.


def serve(host="127.0.0.1", port=0, open_browser=True):
    if host != _HOST:
        raise ValueError("The demo can only bind to 127.0.0.1")
    with make_server(port) as server:
        print(server.url, flush=True)
        if open_browser:
            Thread(target=_open, args=(server.url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m deploy.demo_server", description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="local port (default chooses an available port)")
    parser.add_argument("--no-browser", action="store_true", help="print the URL without opening a browser")
    args = parser.parse_args()
    try:
        serve(port=args.port, open_browser=not args.no_browser)
    except (OSError, ValueError):
        parser.exit(2, "Could not start the local demo. Try an available port.\n")
