@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
rem Explorer does not activate Conda. The project venv also uses its SQLite DLL.
if exist "D:\Anaconda\Library\bin\sqlite3.dll" set "PATH=D:\Anaconda\Library\bin;%PATH%"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" app.py --open
) else if exist "D:\Anaconda\python.exe" (
  "D:\Anaconda\python.exe" app.py --open
) else (
  python app.py --open
)
if errorlevel 1 (
  pause
  exit /b 1
)
