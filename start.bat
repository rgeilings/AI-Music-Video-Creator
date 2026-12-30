@echo off
setlocal
cd /d "%~dp0"

rem First launch creates the isolated environment. Later launches validate it.
call setup.bat
if errorlevel 1 goto failed
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
exit /b 0

:failed
echo AI Music Video Creator could not start or exited with an error.
pause
exit /b 1
