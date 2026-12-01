@echo off
cd /d "%~dp0"
set LOG=lab_install.txt
echo BABA V5 lab: GPU libraries (~1.3 GB) + voice model variants. Log: %LOG%
echo lab start %date% %time% > %LOG%
".venv\Scripts\python.exe" -m pip install nvidia-cublas-cu12==12.9.1.4 nvidia-cudnn-cu12==9.10.2.21 >> %LOG% 2>&1
echo cuda libs exit %errorlevel% >> %LOG%
".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime >> %LOG% 2>&1
".venv\Scripts\python.exe" -m pip install onnxruntime-directml==1.24.4 >> %LOG% 2>&1
echo directml exit %errorlevel% >> %LOG%
".venv\Scripts\python.exe" -c "from baba5.models import fetch, KOKORO; from baba5.config import MODELS; [fetch(KOKORO + n, MODELS / n, m) for n, m in (('kokoro-v1.0.fp16.onnx', 150000000), ('kokoro-v1.0.onnx', 290000000))]" >> %LOG% 2>&1
echo models exit %errorlevel% >> %LOG%
echo install done >> %LOG%
".venv\Scripts\python.exe" -X utf8 -m baba5.diag nvsmi kokoro_lab whisper_gpu ollama_lab nvsmi
echo.
echo Lab poora. Ye window band kar sakte ho.
pause
