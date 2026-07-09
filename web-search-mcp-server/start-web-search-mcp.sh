#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR"

export WEB_SEARCH_MCP_HOST="${WEB_SEARCH_MCP_HOST:-127.0.0.1}"
export WEB_SEARCH_MCP_PORT="${WEB_SEARCH_MCP_PORT:-8766}"

exec python3 "$SCRIPT_DIR/web_search_mcp_sse_server.py"
