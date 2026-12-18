@echo off
setlocal
cd /d "%~dp0"
set "STRATA_OUTPUT_DIR=%~dp0..\agent-lab-local\s4-process-dev-v2"
set "STRATA_DB_PATH=%STRATA_OUTPUT_DIR%\mine.sqlite"
set "STRATA_EXTRA_MANIFEST=%STRATA_OUTPUT_DIR%\intake.json"
if not exist "%STRATA_DB_PATH%" (
  echo S4 database is missing. See README.md.
  pause
  exit /b 1
)
call start.bat
