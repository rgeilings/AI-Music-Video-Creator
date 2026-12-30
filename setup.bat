@echo off
setlocal
cd /d "%~dp0"
set "VENV_PY=%~dp0.venv\Scripts\python.exe"

echo AI Music Video Creator v2.2 - Windows 11 setup
if exist "%VENV_PY%" goto verify
if exist ".venv\" goto incomplete

rem The application is standalone. Use only its own Python 3.14 environment.
py -3.14 -c "import sys,struct,tkinter; sys.exit(0 if sys.version_info[:2]==(3,14) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if not errorlevel 1 goto create_launcher

rem Support a Python 3.14 installation on PATH even without the py launcher.
python -c "import sys,struct,tkinter; sys.exit(0 if sys.version_info[:2]==(3,14) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if not errorlevel 1 goto create_path
echo ERROR: Python 3.14 64-bit with Tkinter is required.
echo Install Python 3.14 and enable the Python launcher or add Python to PATH.
exit /b 1

:create_launcher
echo Creating local Python 3.14 virtual environment...
py -3.14 -m venv ".venv"
if errorlevel 1 goto failed
goto verify

:create_path
echo Creating local Python 3.14 virtual environment using python on PATH...
python -m venv ".venv"
if errorlevel 1 goto failed
goto verify

:verify
if not exist "%VENV_PY%" goto failed
"%VENV_PY%" -c "import sys,struct,tkinter; sys.exit(0 if sys.version_info[:2]==(3,14) and struct.calcsize('P')==8 and sys.prefix!=sys.base_prefix else 1)"
if errorlevel 1 goto incompatible
"%VENV_PY%" -m pip --version
if errorlevel 1 goto incompatible
"%VENV_PY%" --version
echo Local environment ready: .venv
where ffmpeg >nul 2>nul
if errorlevel 1 echo WARNING: FFmpeg is not on PATH. Install it before rendering.
where ffprobe >nul 2>nul
if errorlevel 1 echo WARNING: ffprobe is not on PATH. Install it before rendering.
echo Setup complete. Run start.bat to launch.
echo For optional local transcription, run install_whisper.bat.
exit /b 0

:incomplete
echo ERROR: A .venv directory exists but its Python executable is missing.
echo Close the app and rename .venv to a backup name, then run setup.bat again.
exit /b 1

:incompatible
echo ERROR: The existing .venv must use 64-bit Python 3.14 with Tkinter and pip.
echo Close the app and rename .venv to a backup name, then run setup.bat again.
exit /b 1

:failed
echo ERROR: Virtual environment creation failed. Check the Python installation and folder permissions.
echo If an incomplete .venv was created, rename it before trying again.
exit /b 1
