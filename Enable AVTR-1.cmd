@echo off
cd /d "%~dp0"
if not defined LOCALVOICE_AVTR_PYTHON set "LOCALVOICE_AVTR_PYTHON=%USERPROFILE%\Documents\LocalVoiceAgent\.venv\Scripts\python.exe"
echo AVTR-1 optional local motion setup
echo Only proceed with the official files downloaded from https://huggingface.co/avaturn-live/avtr-1
echo Setup checks speech\studio\avtr1 first, then Downloads. Only use trusted TorchScript files.
if not exist "%LOCALVOICE_AVTR_PYTHON%" (
  echo Set LOCALVOICE_AVTR_PYTHON to your local Python with torch, numpy and onnxruntime.
  pause
  exit /b 1
)
choice /m "Load the two official files and benchmark local motion"
if errorlevel 2 exit /b 1
"%LOCALVOICE_AVTR_PYTHON%" -X utf8 avtr_worker.py --enable
if errorlevel 1 echo Setup did not complete. LocalVoice can still use native animation.
pause
