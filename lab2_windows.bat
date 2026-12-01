@echo off
cd /d "%~dp0"
set LOG=lab2_install.txt
echo BABA V5 lab 2: voice on NVIDIA GPU (~580 MB). Log: %LOG%
echo lab2 start %date% %time% > %LOG%
".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime-directml >> %LOG% 2>&1
".venv\Scripts\python.exe" -m pip install onnxruntime-gpu==1.26.0 "nvidia-cuda-runtime-cu12==12.9.79" "nvidia-cufft-cu12==11.4.1.4" "nvidia-curand-cu12==10.3.10.19" "nvidia-cuda-nvrtc-cu12==12.9.86" >> %LOG% 2>&1
echo gpu ort exit %errorlevel% >> %LOG%
echo install done >> %LOG%
".venv\Scripts\python.exe" -X utf8 -m baba5.diag kokoro_lab nvsmi
echo.
echo Lab 2 poora. Ye window band kar sakte ho.
pause
