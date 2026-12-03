@echo off
rem Build the Windows executable: dist\auxvj\auxvj.exe (a folder, not one file).
rem Copy the whole dist\auxvj folder to use it elsewhere. ffmpeg is not bundled;
rem install it (winget install ffmpeg) if you want to record.
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  call setup.bat || exit /b 1
)
.venv\Scripts\python -m pip install --upgrade "pyinstaller>=6.10" || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean auxvj.spec || exit /b 1
echo.
echo Built dist\auxvj\auxvj.exe
