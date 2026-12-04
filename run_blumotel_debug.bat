@echo off
rem Troubleshooting launcher: keeps a console window open so errors are visible.
title BLUMOTEL (debug console)
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\python.exe" ( "%~dp0.venv\Scripts\python.exe" "%~dp0launch.py" ) else ( py -3 "%~dp0launch.py" )
echo.
echo BLUMOTEL exited. Error details (if any) are also saved in %%APPDATA%%\BLUMOTEL\error.log
pause
