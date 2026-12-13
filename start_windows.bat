@echo off
cd /d "%~dp0"
echo Starting Smart Campus at http://127.0.0.1:8000/  (close this window to stop)
start "" "http://127.0.0.1:8000/"
where py >nul 2>nul && (py -3 server.py) || (python server.py)
pause
