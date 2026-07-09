@echo off
cd /d "%~dp0"
set WEB_SEARCH_MCP_HOST=127.0.0.1
set WEB_SEARCH_MCP_PORT=8766
python "%~dp0web_search_mcp_sse_server.py"
