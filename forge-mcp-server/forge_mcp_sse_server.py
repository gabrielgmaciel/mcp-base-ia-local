#!/usr/bin/env python3
"""HTTP/SSE MCP bridge for llama-ui style clients."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from queue import Empty, Queue
import secrets
import socket
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from forge_mcp_server import SERVER_NAME, SERVER_VERSION, handle_request


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

sessions: dict[str, Queue[dict[str, Any]]] = {}
sessions_lock = threading.Lock()


def sse_event(event: str, data: str) -> bytes:
    lines = [f"event: {event}"]
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def queue_for(session_id: str) -> Queue[dict[str, Any]] | None:
    with sessions_lock:
        return sessions.get(session_id)


class McpSseHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"{SERVER_NAME}/{SERVER_VERSION}"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format % args}")

    def send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, Authorization, MCP-Protocol-Version, Mcp-Session-Id, Last-Event-ID",
        )
        self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.write_json({"status": "ok", "server": SERVER_NAME, "version": SERVER_VERSION})
            return

        if parsed.path != "/sse":
            self.send_error(HTTPStatus.NOT_FOUND, "Use /sse for MCP SSE transport.")
            return

        session_id = secrets.token_urlsafe(24)
        events: Queue[dict[str, Any]] = Queue()
        with sessions_lock:
            sessions[session_id] = events

        self.send_response(HTTPStatus.OK)
        self.send_cors_headers()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        endpoint = f"/messages?sessionId={session_id}"
        try:
            self.wfile.write(sse_event("endpoint", endpoint))
            self.wfile.flush()
            while True:
                try:
                    message = events.get(timeout=15)
                    self.wfile.write(sse_event("message", json.dumps(message, ensure_ascii=False)))
                except Empty:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, socket.error):
            pass
        finally:
            with sessions_lock:
                sessions.pop(session_id, None)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/sse":
            self.handle_streamable_http_post()
            return

        if parsed.path != "/messages":
            self.send_error(HTTPStatus.NOT_FOUND, "Use /messages?sessionId=... for MCP messages.")
            return

        session_id = parse_qs(parsed.query).get("sessionId", [""])[0]
        events = queue_for(session_id)
        if events is None:
            self.send_error(HTTPStatus.NOT_FOUND, "Unknown or expired MCP SSE session.")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            request_message = json.loads(body.decode("utf-8"))
            self.log_mcp_message(request_message)
            response_message = handle_request(request_message)
            if response_message is not None:
                events.put(response_message)
            self.send_response(HTTPStatus.ACCEPTED)
            self.send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
        except Exception as exc:
            self.write_json(
                {"jsonrpc": "2.0", "error": {"code": -32603, "message": str(exc)}, "id": None},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def handle_streamable_http_post(self) -> None:
        """Handle clients that use Streamable HTTP and POST JSON-RPC directly to /sse."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            request_message = json.loads(body.decode("utf-8"))
            self.log_mcp_message(request_message)

            if isinstance(request_message, list):
                responses = [
                    response
                    for item in request_message
                    if (response := handle_request(item)) is not None
                ]
                if not responses:
                    self.accepted_empty()
                    return
                self.write_json(responses)
                return

            response_message = handle_request(request_message)
            if response_message is None:
                self.accepted_empty()
                return

            self.write_json(response_message)
        except Exception as exc:
            self.write_json(
                {"jsonrpc": "2.0", "error": {"code": -32603, "message": str(exc)}, "id": None},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def log_mcp_message(self, message: Any) -> None:
        if isinstance(message, list):
            for item in message:
                self.log_mcp_message(item)
            return
        if not isinstance(message, dict):
            print(f"MCP <- {type(message).__name__}")
            return
        method = message.get("method")
        params = message.get("params") or {}
        if method == "tools/call":
            print(f"MCP <- tools/call {params.get('name')}")
        elif method:
            print(f"MCP <- {method}")

    def accepted_empty(self) -> None:
        self.send_response(HTTPStatus.ACCEPTED)
        self.send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def write_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    host = os.environ.get("FORGE_MCP_HOST", DEFAULT_HOST)
    port = int(os.environ.get("FORGE_MCP_PORT", str(DEFAULT_PORT)))
    server = ThreadingHTTPServer((host, port), McpSseHandler)
    print(f"{SERVER_NAME} SSE listening on http://{host}:{port}/sse")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
