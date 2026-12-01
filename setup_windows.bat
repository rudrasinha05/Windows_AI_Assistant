@echo off
setlocal
cd /d "%~dp0"
echo BABA V5 - setup (pehli baar internet chahiye: ~1 GB, NVIDIA GPU ho to ~2.3 GB)
where py >nul 2>&1
if not errorlevel 1 (set "PY=py -3") else (set "PY=python")
if not exist ".venv\Scripts\python.exe" (
  %PY% -m venv .venv
  if errorlevel 1 (echo Python venv nahi bana. Python 3.11+ install karo. & pause & exit /b 1)
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 (echo Libraries install nahi hui. Upar ka error dekho. & pause & exit /b 1)
where nvidia-smi >nul 2>&1
if errorlevel 1 goto nogpu
echo.
echo NVIDIA GPU mila - tez wala setup (GPU libraries)...
"%VPY%" -m pip uninstall -y onnxruntime onnxruntime-directml onnxruntime-gpu >nul 2>&1
"%VPY%" -m pip install -r requirements-gpu.txt
if errorlevel 1 goto gpufail
"%VPY%" -m pip install --force-reinstall --no-deps onnxruntime-gpu==1.26.0
if errorlevel 1 goto gpufail
goto models
:gpufail
echo GPU libraries install nahi hui - BABA CPU pe chalegi (slow).
"%VPY%" -m pip install --force-reinstall --no-deps onnxruntime
goto models
:nogpu
echo NVIDIA GPU nahi mila - BABA CPU pe chalegi.
:models
"%VPY%" -m baba5.models
if errorlevel 1 (echo Model download fail. Internet check karke dobara chalao. & pause & exit /b 1)
"%VPY%" -m unittest discover -s tests
if errorlevel 1 (echo Tests fail hue. & pause & exit /b 1)
echo.
echo Ab self-test chal raha hai (BABA khud bolke khud sunegi)...
"%VPY%" -X utf8 -m baba5.selftest --speak
echo.
echo Setup poora. BABA chalane ke liye: launch_windows.bat  (ya test ke liye run_console.bat)
pause
