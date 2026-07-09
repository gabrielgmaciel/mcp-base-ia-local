$env:ALL_TOOLS_MCP_HOST = "0.0.0.0"
$env:ALL_TOOLS_MCP_PORT = "8767"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir
& python (Join-Path $scriptDir "all_tools_mcp_sse_server.py")
