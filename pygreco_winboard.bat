@echo off
set "PYTHONPATH=%~dp0src"
"C:\Program Files\LibreOffice\program\python.exe" -u "%~dp0src\WinBoard.py" %*
