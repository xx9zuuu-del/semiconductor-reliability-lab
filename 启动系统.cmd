@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
if exist "D:\Anaconda\python.exe" (
  rem Explorer does not activate Conda. Use the DLLs shipped with this Python.
  set "PATH=D:\Anaconda\Library\bin;%PATH%"
  "D:\Anaconda\python.exe" app.py --open
) else (
  python app.py --open
)
if errorlevel 1 (
  pause
  exit /b 1
)
