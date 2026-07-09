#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR"

export FORGE_MCP_HOST="${FORGE_MCP_HOST:-127.0.0.1}"
export FORGE_MCP_PORT="${FORGE_MCP_PORT:-8765}"

exec python3 "$SCRIPT_DIR/forge_mcp_sse_server.py"
