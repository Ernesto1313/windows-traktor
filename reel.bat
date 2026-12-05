@echo off
rem reel: the converted clips, in colour, full screen, joined by animated
rem transitions -- no audio, nothing follows the music. Pass --display N for
rem the screen (the "VIDEO REEL" shortcut passes --display 1, the projector).
rem Runs the built reel.exe (next to auxvj.exe) if there is one, else the
rem source. Progress is kept in %APPDATA%\auxvj\reel-state.json.
rem Keys: n next clip, space pause, f full screen, q / Esc quit.
setlocal
set "EXE=%USERPROFILE%\Music\Traktor Visuals\auxvj\reel.exe"
if exist "%EXE%" (
  "%EXE%" %*
) else (
  cd /d "%~dp0"
  if not exist .venv\Scripts\python.exe call setup.bat
  .venv\Scripts\python -m auxvj.reel %*
)
if errorlevel 1 pause
