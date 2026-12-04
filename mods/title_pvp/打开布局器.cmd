@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match 'planner_server\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw "%~dp0planner_server.py" --matches "%~dp0matches"
  exit /b
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0planner_server.py" --matches "%~dp0matches"
  exit /b
)
start "" py "%~dp0planner_server.py" --matches "%~dp0matches"
