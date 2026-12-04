@echo off
title Build BLUMOTEL.exe
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Run BLUMOTEL.bat first.
  pause
  exit /b 1
)
py -3 -m pip install --upgrade pip
py -3 -m pip install --upgrade -r requirements.txt -r requirements-build.txt
if errorlevel 1 ( echo Package installation failed. & pause & exit /b 1 )
py -3 -m PyInstaller --noconfirm --clean BLUMOTEL.spec
if errorlevel 1 ( echo Build failed. Review the errors above. & pause & exit /b 1 )
rem Put the credentials file and fonts next to the EXE so it works straight from dist\
if exist "%~dp0.env" copy /Y "%~dp0.env" "%~dp0dist\.env" >nul
if exist "%~dp0_env" copy /Y "%~dp0_env" "%~dp0dist\.env" >nul
echo.
echo Build finished: dist\BLUMOTEL.exe  (windowed, icon from the white logo)
echo FFmpeg is not inside the EXE: BLUMOTEL.bat installs it, or put ffmpeg.exe/ffprobe.exe/ffplay.exe in dist\ffmpeg
pause
