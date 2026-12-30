@echo off
setlocal
cd /d "%~dp0"

call setup.bat
if errorlevel 1 goto failed
echo Installing optional Whisper dependencies in the local Python 3.14 environment...
".venv\Scripts\python.exe" -m pip install --prefer-binary -r requirements-whisper.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from faster_whisper import WhisperModel; import numpy; print('Whisper dependencies are importable.')"
if errorlevel 1 goto failed
echo Whisper installation complete. The selected model will download on first use if not cached.
exit /b 0

:failed
echo ERROR: Whisper setup failed. The core app can still run without Whisper if its environment setup succeeded.
echo Check the Python 3.14 package compatibility and error output. You can import word timings instead.
pause
exit /b 1
