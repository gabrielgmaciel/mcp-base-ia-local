@echo off
cd /d "%~dp0"
set ALL_TOOLS_MCP_HOST=0.0.0.0
set ALL_TOOLS_MCP_PORT=8767
python "%~dp0all_tools_mcp_sse_server.py"
