"""Local, single-operator engineering workspace. No browser-driven shell or provider configuration."""
import os
from pathlib import Path
import re
import sqlite3
from threading import Thread

from deploy import demo_server, workspace_report
from deploy.history import decode
from deploy.workspace_agents import profiles
from deploy.workspace_bench import dashboard
from deploy.workspace_jobs import Workspace, SAMPLES, LIMIT


ROOT = Path(__file__).resolve().parent
ASSETS = {"": ("index.html", "text/html"), "workspace.css": ("workspace.css", "text/css"),
          "agents.js": ("agents.js", "text/javascript"), "agents.css": ("agents.css", "text/css"),
          "workspace.js": ("workspace.js", "text/javascript"), "diagram.js": ("diagram.js", "text/javascript"),
          "bench.js": ("bench.js", "text/javascript"), "bench.css": ("bench.css", "text/css")}
ROUTE = re.compile(r"jobs/([0-9a-f]{24})(?:/(review\.json|review\.html|package\.zip|proposal-\d+-\d+\.csv))?")
MAX_POST = LIMIT * 4 // 3 + 32768


class _Handler(demo_server._Handler):
    timeout = 15

    def _json(self, value, status=200):
        self._reply(status, workspace_report.encode(value))

    def do_GET(self):
        route = self._route()
        if route is None:
            return self.send_error(404)
        if route in ("app.css", "app.js"):
            return super().do_GET()
        if route in ASSETS or route == "sample":
            try:
                return self._get(route)
            except OSError:
                return self.send_error(404)
        if not self.server.slots.acquire(blocking=False):
            return self.send_error(429)
        try:
            self._get(route)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
            self.send_error(500)
        finally:
            self.server.slots.release()

    def _get(self, route):
        ws = self.server.workspace
        if route == "sample":
            return self._reply(200, (ROOT / "ui/index.html").read_bytes(), "text/html")
        if route in ASSETS:
            filename, mime = ASSETS[route]
            return self._reply(200, (ROOT / "workspace" / filename).read_bytes(), mime)
        if route == "config":
            return self._json({"samples": SAMPLES, "models": [p.public() for p in ws.profiles.values()]})
        if route == "history":
            return self._json(ws.history())
        if route == "bench":
            return self._json(dashboard())
        match = ROUTE.fullmatch(route)
        if not match:
            return self.send_error(404)
        key, name = match.groups()
        report, copies = ws.read(key)
        if not report:
            return self.send_error(404)
        if not name:
            return self._json({**report, "downloads": list(copies)})
        if report["status"] == "running":
            return self.send_error(409)
        if name == "package.zip":
            body, mime = workspace_report.package(report, copies), "application/zip"
        elif name == "review.json":
            body, mime = workspace_report.encode(report), "application/json"
        elif name == "review.html":
            body, mime = workspace_report.html(report), "text/html"
        elif name in copies:
            body, mime = copies[name], "text/csv"
        else:
            return self.send_error(404)
        self._reply(200, body, mime, filename=f"atlas-{key[:8]}-{name}")

    def do_POST(self):
        route = self._route()
        if route == "check":
            return super().do_POST()
        if route != "jobs":
            return self.send_error(403)
        if not self.server.slots.acquire(blocking=False):
            return self.send_error(429)
        try:
            raw = self._read_json(MAX_POST)
            if raw is None:
                return
            try:
                data = decode(raw.decode("utf-8"))
            except (ValueError, RecursionError):
                return self.send_error(400)
            try:
                key = self.server.workspace.start(data)
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            except (OSError, RuntimeError):
                return self.send_error(503)
            if key is None:
                return self._json({"error": "A review is running. Wait for it to finish and try again."}, 409)
            self._json({"id": key}, 202)
        finally:
            self.server.slots.release()


def make_server(port=0, *, directory=None, models=None):
    directory = directory or os.getenv("ATLAS_WORKSPACE_DIR") or ROOT.parent / "local-runs" / "workspace"
    ws = Workspace(directory, profiles() if models is None else models)
    server = demo_server.make_server(port, handler=_Handler)
    server.workspace = ws
    return server


def serve(port=0, open_browser=True, *, models=None):
    with make_server(port, models=models) as server:
        print(server.url, flush=True)
        if open_browser:
            Thread(target=demo_server._open, args=(server.url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    if server.workspace.worker:
        server.workspace.worker.join()
