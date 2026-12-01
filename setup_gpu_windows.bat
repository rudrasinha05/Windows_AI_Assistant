@echo off
cd /d "%~dp0"
echo NVIDIA GPU libraries (~1.3 GB) - setup_windows.bat ye khud karta hai; ye sirf dobara karne ke liye hai.
".venv\Scripts\python.exe" -m pip uninstall -y onnxruntime onnxruntime-directml onnxruntime-gpu
".venv\Scripts\python.exe" -m pip install -r requirements-gpu.txt
".venv\Scripts\python.exe" -m pip install --force-reinstall --no-deps onnxruntime-gpu==1.26.0
".venv\Scripts\python.exe" -X utf8 -m baba5.selftest
pause
