@echo off
rem Make small, fast-seeking copies of a folder of videos for the video scene:
rem   prep-clips.bat SOURCE_DIR DEST_DIR [--width 640] [--gop 25]
setlocal
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0tools\prep_clips.py" %*
