@echo off
cd /d "%~dp0"
set FORGE_MCP_HOST=127.0.0.1
set FORGE_MCP_PORT=8765
python "%~dp0forge_mcp_sse_server.py"
