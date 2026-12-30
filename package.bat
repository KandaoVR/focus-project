@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1

set "UV_EXE=%CD%\.local\uv-tool\bin\uv.exe"
if not exist "%UV_EXE%" (
    where.exe uv.exe >nul 2>&1 || (
        echo Install uv and add it to PATH, then run package.bat again. 1>&2
        goto :failed
    )
    set "UV_EXE=uv.exe"
)

set "FOCUS_DATA_DIR=%CD%\.local"
set "UV_PROJECT_ENVIRONMENT=%FOCUS_DATA_DIR%\package-venv"
set "BUILD_PYTHON=%UV_PROJECT_ENVIRONMENT%\Scripts\python.exe"

echo [1/3] Installing the locked build dependencies...
"%UV_EXE%" sync --locked --python 3.13 --extra things --extra voice --extra window --group desktop-build || goto :failed

echo [2/3] Preparing and verifying the bundled models...
"%BUILD_PYTHON%" -m focus models || goto :failed
"%BUILD_PYTHON%" -c "from focus.things import prepare_model; prepare_model()" || goto :failed

echo [3/3] Building the desktop executable...
"%BUILD_PYTHON%" -m PyInstaller --noconfirm --distpath . --workpath ".local\pack" "Project Focus.spec" || goto :failed
echo Built "%CD%\Project Focus.exe"
popd
exit /b 0

:failed
popd
exit /b 1
