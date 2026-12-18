@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set OPENCV_LOG_LEVEL=ERROR
where ffmpeg >nul 2>&1 || (echo Can cai FFmpeg va them vao PATH. & pause & exit /b 1)
where ffprobe >nul 2>&1 || (echo Can cai ffprobe trong goi FFmpeg. & pause & exit /b 1)
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import av, cv2, numpy, requests, PIL, fontTools, tkinter; assert hasattr(cv2,'FaceDetectorYN')" >nul 2>&1
if errorlevel 1 (
 echo Can Python 3.12. Dang chuan bi thu vien...
 if not exist ".venv\Scripts\python.exe" python -m venv .venv
 if errorlevel 1 (pause & exit /b 1)
 ".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-studio.txt
 if errorlevel 1 (pause & exit /b 1)
 set "PY=.venv\Scripts\python.exe"
)
"%PY%" peggy_doc.py
if errorlevel 1 (pause & exit /b 1)
