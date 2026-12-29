@echo off
setlocal

rem run.bat FILM.py [options] [FRAME ...]
rem Windows equivalent of run.sh. Run it from any working directory.
cd /d "%~dp0"

if "%~1"=="" (
    echo Usage: run.bat FILM.py [options] [FRAME ...]
    echo Example: run.bat build.py --draft --out renders\work\draft 1 88 110 200
    exit /b 2
)

set "uv=uv"
if exist "%~dp0..\.local\uv-tool\bin\uv.exe" set "uv=%~dp0..\.local\uv-tool\bin\uv.exe"
rem Keep uv's cache and managed Python inside this checkout on Windows.
set "UV_CACHE_DIR=%~dp0..\.local\uv-cache"
set "UV_PYTHON_INSTALL_DIR=%~dp0..\.local\python"

"%uv%" run --no-project --python 3.13 --with bpy==5.2.6 --with scikit-image python %*
exit /b %errorlevel%
