"""Stand-in for a vLLM OpenAI server (stdlib only). Records every request it
receives so tests can assert what reached which model.

GET  /health            -> 200
POST /v1/chat/completions -> canned answer, request recorded
GET  /_received         -> recorded requests (JSON list)
DELETE /_received       -> clear the record

Every POST is recorded, whatever its path, so no model call can go unseen.

A user message "say: <text>" makes the model answer <text> without its "|" characters.
A user message "call: <tool> <json arguments>" makes the model call that tool with those arguments.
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
            return self._send(
                200, {"object": "list", "data": [{"id": NAME, "object": "model"}]}
            )
        self._send(404, {"error": "not found"})

    def do_DELETE(self):
        RECEIVED.clear()
        self._send(200, {"ok": True})

    def do_POST(self):
        body = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
        )
        record = {
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        }
        RECEIVED.append(record)
        said = str(body["messages"][-1].get("content") or "")
        answer = (
            said.removeprefix("say: ").replace("|", "")
            if said.startswith("say: ")
            else f"answer from {NAME}"
        )
        base = {
            "id": "chatcmpl-mock",
            "created": int(time.time()),
            "model": body.get("model", NAME),
        }
        if said.startswith("call: "):
            _, tool, arguments = said.split(" ", 2)
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_mock",
                        "type": "function",
                        "function": {"name": tool, "arguments": arguments},
                    }
                ],
            }
            return self._send(
                200,
                {
                    **base,
                    "object": "chat.completion",
                    "choices": [
                        {"index": 0, "finish_reason": "tool_calls", "message": message}
                    ],
                    "usage": {
                        "prompt_tokens": 5,
                        "completion_tokens": 4,
                        "total_tokens": 9,
                    },
                },
            )
        if body.get("stream"):
            return self._stream(base, answer)
        self._send(
            200,
            {
                **base,
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": answer},
                    }
                ],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 4,
                    "total_tokens": 9,
                },
            },
        )

    def _stream(self, base: dict, answer: str) -> None:
        """Three characters per chunk, so values are split across chunks."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        pieces = [answer[i : i + 3] for i in range(0, len(answer), 3)]
        for i, piece in enumerate([*pieces, None]):
            delta = (
                {}
                if piece is None
                else {"content": piece, **({"role": "assistant"} if i == 0 else {})}
            )
            chunk = {
                **base,
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": delta,
                        "finish_reason": "stop" if piece is None else None,
                    }
                ],
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(
        ("0.0.0.0", int(os.getenv("PORT", "8000"))), Handler
    ).serve_forever()
