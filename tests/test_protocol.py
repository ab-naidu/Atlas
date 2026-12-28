"""Exercise the real entry point over loopback with a scripted model and evaluator."""

import asyncio
import base64
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedOK


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "/app/result.txt"


class ScriptedChat(BaseHTTPRequestHandler):
    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, payload))
        if self.server.deny and len(self.server.requests) >= self.server.deny_at:
            if self.server.deny == "refusal":
                body = json.dumps({"choices": [{"finish_reason": "stop", "message": {
                    "refusal": "private diagnostic should be suppressed", "content": None}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(self.server.deny, "private diagnostic should be suppressed")
            return
        actions = [
            {"tool": "write", "path": OUTPUT, "text": "ready"},
            {"tool": "finish", "summary": "Wrote result.txt."},
        ]
        turn = len(self.server.requests) - 1
        if turn >= len(actions):
            self.send_error(400, "Unexpected additional model call")
            return
        action = {"outputs": [OUTPUT], "actions": [actions[turn]]}
        body = json.dumps({
            "model": "fixture",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": json.dumps(action),
            }}],
            "usage": {"prompt_tokens": 31, "completion_tokens": 12,
                      "total_tokens": 43, "prompt_tokens_details": {"cached_tokens": 3}},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_serve_writes_reopens_reports_usage_and_finishes(self):
        await self.exercise(deny=False)

    async def test_model_denial_sends_one_sanitized_error_frame(self):
        await self.exercise(deny=403)

    async def test_provider_http_400_stops_on_first_request_and_hides_details(self):
        await self.exercise(deny=400)

    async def test_http_402_before_work_finishes_for_review_without_usage(self):
        await self.exercise(deny=402)

    async def test_http_402_after_write_preserves_usage_and_reopens_saved_work(self):
        await self.exercise(deny=402, deny_at=2)

    async def test_structured_refusal_is_terminal_even_on_http_200(self):
        await self.exercise(deny="refusal")

    async def exercise(self, *, deny, deny_at=1):
        model = ThreadingHTTPServer(("127.0.0.1", 0), ScriptedChat)
        self.addCleanup(model.server_close)
        model.deny = deny
        model.deny_at = deny_at
        model.requests = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        self.addAsyncCleanup(asyncio.to_thread, model.shutdown)

        port = unused_port()
        endpoint = f"http://127.0.0.1:{model.server_port}/v1"
        env = dict(os.environ, MODEL_NAME="fixture", MODEL_API="openai-compatible/fixture",
                   MODEL_BASE_URL=endpoint, OPENAI_BASE_URL=endpoint, MODEL_API_KEY="fixture",
                   OPENAI_API_KEY="fixture", NO_PROXY="127.0.0.1,localhost", PORT=str(port),
                   PLE_VARIANT="verified", PLE_MAX_CALLS="4")
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-u", str(ROOT / "serve.py"), env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )

        async def stop():
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()

        self.addAsyncCleanup(stop)
        banner = await asyncio.wait_for(proc.stdout.readline(), 25)
        self.assertIn(f"listening on {port}", banner.decode())
        usage = []
        reads = []
        with tempfile.TemporaryDirectory() as tmp:
            artifact = Path(tmp) / "result.txt"
            async with connect(f"ws://127.0.0.1:{port}", proxy=None) as ws:
                await ws.send(json.dumps({
                    "type": "task", "protocol": 1, "session": "protocol-test",
                    "workdir": "/app", "mcp_servers": [],
                    "instruction": "Write the exact text ready to /app/result.txt.",
                    "limits": {"agent_timeout_sec": 90, "exec_timeout_sec": 60,
                               "max_output_bytes": 100000, "max_write_bytes": 10000000},
                }))
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), 30))
                    kind = msg["type"]
                    if deny == 402:
                        self.assertNotIn("private diagnostic", json.dumps(msg))
                    if kind == "log":
                        continue
                    if kind == "error":
                        if deny and deny != 402:
                            wanted = "Human review required" if deny == "refusal" else f"HTTP {deny}"
                            self.assertIn(wanted, msg["message"])
                            self.assertNotIn("private diagnostic", msg["message"])
                            self.assertEqual(len(model.requests), 1)
                            self.assertFalse(usage)
                            return
                        self.fail(msg["message"])
                    if kind == "done":
                        if deny == 402:
                            final = msg["final_message"]
                            self.assertIn("HTTP 402", final)
                            self.assertIn("Human review required", final)
                            self.assertNotIn("Wrote result.txt.", final)
                            self.assertNotRegex(final.lower(), r"\b(success|successful|successfully)\b")
                            with self.assertRaises(ConnectionClosedOK):
                                await asyncio.wait_for(ws.recv(), 5)
                            self.assertEqual(len(model.requests), deny_at)
                            self.assertEqual(usage, [("fixture", 31, 12, 3)] * (deny_at - 1))
                            if deny_at == 1:
                                self.assertFalse(artifact.exists())
                                self.assertFalse(reads)
                            else:
                                self.assertEqual(artifact.read_bytes(), b"ready")
                                self.assertIn((OUTPUT, deny_at), reads)
                            return
                        self.assertFalse(deny)
                        self.assertIn("result.txt", msg["final_message"])
                        break
                    if kind == "usage":
                        usage.append((msg["model"], msg["input_tokens"], msg["output_tokens"],
                                      msg["cache_read_tokens"]))
                        continue
                    reply = {"type": "result", "id": msg["id"], "ok": True}
                    if kind == "write_file":
                        self.assertEqual(msg["path"], OUTPUT)
                        artifact.write_bytes(base64.b64decode(msg["content_b64"], validate=True))
                        reply["size"] = artifact.stat().st_size
                    elif kind == "read_file":
                        self.assertEqual(msg["path"], OUTPUT)
                        reads.append((msg["path"], len(model.requests)))
                        data = artifact.read_bytes()
                        reply.update(size=len(data), content_b64=base64.b64encode(data).decode(),
                                     truncated=False)
                    else:
                        self.fail(f"Unexpected evaluator message {kind}")
                    await ws.send(json.dumps(reply))
            self.assertEqual(artifact.read_bytes(), b"ready")
        self.assertIn(OUTPUT, [path for path, _ in reads])
        self.assertEqual(usage, [("fixture", 31, 12, 3)] * 2)
        self.assertEqual([(route, body["model"]) for route, body in model.requests],
                         [("/v1/chat/completions", "fixture")] * 2)
