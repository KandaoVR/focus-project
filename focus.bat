@echo off
setlocal
cd /d "%~dp0"

rem Keep Focus Studio visible but out of the way. Do not minimize it: preview
rem capture may stop when the Studio window is minimized on Windows.
if exist "%~dp0FocusStudio\FocusStudio.exe" (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0focus_window.ps1"
)

rem Studio snapshots are the default and require Studio preview.
rem Set FOCUS_CAPTURE=direct to opt into DirectShow video.

set "UV=%~dp0.local\uv-tool\bin\uv.exe"
set "PYTHON=%~dp0.venv\Scripts\python.exe"

if exist "%UV%" (
    "%UV%" run --all-extras python -m focus %*
    exit /b %errorlevel%
)

where uv.exe >nul 2>&1 && (
    uv.exe run --all-extras python -m focus %*
    exit /b
)

if exist "%PYTHON%" (
    "%PYTHON%" -m focus %*
    exit /b %errorlevel%
)

echo Could not find the project's uv.exe or .venv Python.
echo Install uv from https://docs.astral.sh/uv and open me again.
exit /b 1
