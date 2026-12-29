@echo off
rem Start the Streamable-HTTP MCP bridge for Doubao / HTTP MCP clients at http://127.0.0.1:8766/mcp
cd /d "%~dp0.."
set PYTHONPATH=%~dp0..\src
where python >nul 2>nul
if %errorlevel%==0 (
  start "lceda-sim-agent MCP HTTP" cmd /k python scripts\mcp_http.py --port 8766
) else (
  start "lceda-sim-agent MCP HTTP" cmd /k "E:\python\python.exe" scripts\mcp_http.py --port 8766
)
