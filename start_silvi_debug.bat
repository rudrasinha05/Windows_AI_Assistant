@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYEXE%" set "PYEXE=%~dp0BABA_V5\.venv\Scripts\python.exe"
if not exist "%PYEXE%" set "PYEXE=C:\Users\rudra\BABA-JARVIS-Assistant\BABA_V5\.venv\Scripts\python.exe"
if not exist "%PYEXE%" set "PYEXE=python"
"%PYEXE%" -m silvi %*
if errorlevel 1 pause
