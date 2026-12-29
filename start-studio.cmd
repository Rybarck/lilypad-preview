@echo off
setlocal
cd /d "%~dp0"
if not defined OPENBLAS_NUM_THREADS set "OPENBLAS_NUM_THREADS=1"
if not defined OMP_NUM_THREADS set "OMP_NUM_THREADS=1"
set "PYTHONPATH=%~dp0src"
if exist "%~dp0.dev-deps-langgraph\langgraph" set "PYTHONPATH=%PYTHONPATH%;%~dp0.dev-deps-langgraph"
if exist "%~dp0.dev-deps-checkpoint\langgraph" set "PYTHONPATH=%PYTHONPATH%;%~dp0.dev-deps-checkpoint"
if exist "%~dp0.dev-deps-lightrag\lightrag" set "PYTHONPATH=%PYTHONPATH%;%~dp0.dev-deps-lightrag"
if exist "%~dp0.dev-deps-fastembed\fastembed" set "PYTHONPATH=%PYTHONPATH%;%~dp0.dev-deps-fastembed"
if not defined NEXUS_PYTHON if exist "%~dp0.venv\Scripts\python.exe" set "NEXUS_PYTHON=%~dp0.venv\Scripts\python.exe"
if not defined NEXUS_PYTHON set "NEXUS_PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%NEXUS_PYTHON%" (
    "%NEXUS_PYTHON%" -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
    if not errorlevel 1 goto run_bundled
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if errorlevel 1 goto missing_python
python -m nexus.studio %*
exit /b %errorlevel%

:run_bundled
"%NEXUS_PYTHON%" -m nexus.studio %*
exit /b %errorlevel%

:missing_python
echo Python 3.12 ou superior nao foi encontrado. Instale Python ou disponibilize o runtime do Codex.
exit /b 1
