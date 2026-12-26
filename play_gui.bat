@echo off
set "PYTHONPATH=%~dp0src"
start "" "http://127.0.0.1:8765"
"C:\Program Files\LibreOffice\program\python.exe" -u "%~dp0src\WebGui.py"
