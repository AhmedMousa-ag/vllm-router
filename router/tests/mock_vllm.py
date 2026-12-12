"""Stand-in for a vLLM OpenAI server (stdlib only). Records every request it
receives so tests can assert what reached which model.

GET  /health            -> 200
POST /v1/chat/completions -> canned answer, request recorded
GET  /_received         -> recorded requests (JSON list)
DELETE /_received       -> clear the record
"""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = os.getenv("MOCK_MODEL_NAME", "mock")
RECEIVED: list[dict] = []


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True})
        if self.path == "/_received":
            return self._send(200, RECEIVED)
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [{"id": NAME, "object": "model"}]})
        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        RECEIVED.clear()
        self._send(200, {"ok": True})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        RECEIVED.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        self._send(200, {
            "id": "chatcmpl-mock", "object": "chat.completion", "created": int(time.time()),
            "model": body.get("model", NAME),
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": f"answer from {NAME}"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9},
        })

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8000"))), Handler).serve_forever()
