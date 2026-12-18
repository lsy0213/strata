@echo off
setlocal
cd /d "%~dp0"
if not exist "web\dist\index.html" (
  pushd web
  call npm ci || exit /b 1
  call npm run build || exit /b 1
  popd
)
echo Strata: http://127.0.0.1:8771/
python -X utf8 -m uvicorn strata.app:app --host 127.0.0.1 --port 8771
pause
