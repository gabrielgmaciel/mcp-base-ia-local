#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR"

export ALL_TOOLS_MCP_HOST="${ALL_TOOLS_MCP_HOST:-0.0.0.0}"
export ALL_TOOLS_MCP_PORT="${ALL_TOOLS_MCP_PORT:-8767}"

exec python3 "$SCRIPT_DIR/all_tools_mcp_sse_server.py"
