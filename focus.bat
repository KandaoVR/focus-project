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
    "%UV%" run python -m focus alive --off %*
    exit /b %errorlevel%
)

if exist "%PYTHON%" (
    "%PYTHON%" -m focus alive --off %*
    exit /b %errorlevel%
)

echo Could not find the project's uv.exe or .venv Python.
echo Install uv, then run: uv sync --locked --python 3.13
exit /b 1
