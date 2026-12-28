@echo off
rem Start the lceda-sim-agent web UI (dark tech theme) at http://127.0.0.1:8765
cd /d "%~dp0.."
set PYTHONPATH=%~dp0..\src
start "" "E:\python\python.exe" "%~dp0server.py" --open
