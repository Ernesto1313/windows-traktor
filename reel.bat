@echo off
rem reel: the converted clips, in colour, full screen, joined by animated
rem transitions -- no audio, nothing follows the music. Pass --display N for
rem the screen (default: the second display, usually the projector).
rem Runs reel.exe if it sits next to this file (copy reel.bat into the built
rem dist\auxvj folder), else the source. Progress is kept in
rem %APPDATA%\auxvj\reel-state.json.
rem Keys: n next clip, space pause, f full screen, q / Esc quit.
setlocal
set "EXE=%~dp0reel.exe"
if exist "%EXE%" (
  "%EXE%" %*
) else (
  cd /d "%~dp0"
  if not exist .venv\Scripts\python.exe call setup.bat
  .venv\Scripts\python -m auxvj.reel %*
)
if errorlevel 1 pause
