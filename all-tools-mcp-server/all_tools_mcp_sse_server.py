#!/usr/bin/env python3
"""Unified MCP server: Forge image tools plus date/time and web search tools."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Empty, Queue
import secrets
import socket
import sys
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
WORKSPACE_ROOT = ROOT.parent


def env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name, str(default))).expanduser().resolve()


FORGE_MCP_DIR = env_path("FORGE_MCP_DIR", WORKSPACE_ROOT / "forge-mcp-server")
WEB_SEARCH_MCP_DIR = env_path("WEB_SEARCH_MCP_DIR", WORKSPACE_ROOT / "web-search-mcp-server")

sys.path.insert(0, str(FORGE_MCP_DIR))
sys.path.insert(0, str(WEB_SEARCH_MCP_DIR))

import forge_mcp_server
import web_search_mcp_server


SERVER_NAME = "all-tools-mcp-server"
SERVER_VERSION = "0.1.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8767
FORGE_OUTPUT_DIR = Path(os.environ.get("FORGE_OUTPUT_DIR", str(FORGE_MCP_DIR / "outputs"))).expanduser().resolve()

sessions: dict[str, Queue[dict[str, Any]]] = {}
sessions_lock = threading.Lock()


def text_content(text: str) -> dict[str, str]:
    return {"type": "text", "text": text}


def json_response(message_id: Any, result: Any = None, error_obj: Any = None) -> dict[str, Any]:
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": message_id}
    if error_obj is not None:
        response["error"] = error_obj
    else:
        response["result"] = result
    return response


def sse_event(event: str, data: str) -> bytes:
    lines = [f"event: {event}"]
    for line in data.splitlines() or [""]:
        lines.append(f"data: {line}")
    lines.append("")
    return ("\n".join(lines) + "\n").encode("utf-8")


def combined_tools() -> list[dict[str, Any]]:
    tools = []
    tools.extend(web_search_mcp_server.TOOLS)
    tools.extend(forge_mcp_server.TOOLS)
    return tools


def call_combined_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    web_names = {tool["name"] for tool in web_search_mcp_server.TOOLS}
    forge_names = {tool["name"] for tool in forge_mcp_server.TOOLS}
    if name in web_names:
        return web_search_mcp_server.call_tool(name, args)
    if name in forge_names:
        return forge_mcp_server.call_tool(name, args)
    raise ValueError(f"Unknown tool: {name}")


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    message_id = message.get("id")
    method = message.get("method")

    if method == "initialize":
        return json_response(
            message_id,
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return json_response(message_id, {})

    if method == "tools/list":
        return json_response(message_id, {"tools": combined_tools()})

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            return json_response(message_id, call_combined_tool(name, args))
        except Exception as exc:
            return json_response(
                message_id,
                {"content": [text_content(f"Tool {name} failed: {exc}")], "isError": True},
            )

    if message_id is None:
        return None

    return json_response(message_id, error_obj={"code": -32601, "message": f"Method not found: {method}"})


def queue_for(session_id: str) -> Queue[dict[str, Any]] | None:
    with sessions_lock:
        return sessions.get(session_id)


class AllToolsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"{SERVER_NAME}/{SERVER_VERSION}"

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, socket.error):
            pass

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

        if parsed.path.startswith("/outputs/"):
            self.serve_output_file(parsed.path.removeprefix("/outputs/"), write_body=True)
            return

        if parsed.path != "/sse":
            self.send_error(HTTPStatus.NOT_FOUND, "Use /sse for MCP transport.")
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
        self.end_headers()

        try:
            self.wfile.write(sse_event("endpoint", f"/messages?sessionId={session_id}"))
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

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/outputs/"):
            self.serve_output_file(parsed.path.removeprefix("/outputs/"), write_body=False)
            return

        if parsed.path == "/health":
            self.send_response(HTTPStatus.OK)
            self.send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Use /outputs/<file> for images.")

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
            request_message = self.read_json_body()
            self.log_mcp_message(request_message)
            response_message = handle_request(request_message)
            if response_message is not None:
                events.put(response_message)
            self.accepted_empty()
        except Exception as exc:
            self.write_json(
                {"jsonrpc": "2.0", "error": {"code": -32603, "message": str(exc)}, "id": None},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )

    def handle_streamable_http_post(self) -> None:
        try:
            request_message = self.read_json_body()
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

    def read_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        return json.loads(body.decode("utf-8"))

    def accepted_empty(self) -> None:
        self.send_response(HTTPStatus.ACCEPTED)
        self.send_cors_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def write_json(self, payload: dict[str, Any] | list[Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_output_file(self, relative_path: str, write_body: bool) -> None:
        try:
            target = (FORGE_OUTPUT_DIR / relative_path).resolve()
            if not str(target).startswith(str(FORGE_OUTPUT_DIR)) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Output image not found.")
                return

            suffix = target.suffix.lower()
            content_type = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
            }.get(suffix, "application/octet-stream")
            body = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_cors_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Disposition", f'inline; filename="{target.name}"')
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if write_body:
                self.wfile.write(body)
        except Exception as exc:
            self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc))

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


def main() -> int:
    host = os.environ.get("ALL_TOOLS_MCP_HOST", DEFAULT_HOST)
    port = int(os.environ.get("ALL_TOOLS_MCP_PORT", str(DEFAULT_PORT)))
    server = ThreadingHTTPServer((host, port), AllToolsHandler)
    print(f"{SERVER_NAME} listening on http://{host}:{port}/sse")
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
