@echo off
setlocal
pushd "%~dp0..\.."
set "PYTHONUTF8=1"
set "storePython=python"
if exist ".conda-env\python.exe" set "storePython=.conda-env\python.exe"
if exist ".venv\Scripts\python.exe" set "storePython=.venv\Scripts\python.exe"
if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" set "storePython=%CONDA_PREFIX%\python.exe"
if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "storePython=%VIRTUAL_ENV%\Scripts\python.exe"
"%storePython%" "%~dp0run_store_demo.py"
set "storeResult=%errorlevel%"
if not "%storeResult%"=="0" pause
popd
exit /b %storeResult%
