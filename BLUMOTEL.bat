@echo off
rem ============================================================================
rem  BLUMOTEL for Windows - double-click this file.
rem  First time: installs Python + FFmpeg (if missing), downloads BLUMOTEL from
rem  GitHub into %LOCALAPPDATA%\Programs\BLUMOTEL, installs its packages and makes
rem  Desktop + Start-menu shortcuts. After that it simply opens BLUMOTEL, which
rem  updates itself from GitHub every time it starts. No administrator rights needed.
rem  Optional: put your credentials file next to this .bat, named  .env  (or _env).
rem ============================================================================
setlocal EnableExtensions EnableDelayedExpansion
set "REPO=igotswaggr/BLUMOTEL"
set "BRANCH=main"
set "DEST=%LOCALAPPDATA%\Programs\BLUMOTEL"
set "HERE=%~dp0"

rem ---- Already installed? Just open it (it checks GitHub for updates itself) ----
if exist "%HERE%launch.py" if exist "%HERE%.venv\Scripts\pythonw.exe" (
  start "" "%HERE%.venv\Scripts\pythonw.exe" "%HERE%launch.py"
  exit /b 0
)
if exist "%DEST%\launch.py" if exist "%DEST%\.venv\Scripts\pythonw.exe" (
  call :copyenv
  start "" "%DEST%\.venv\Scripts\pythonw.exe" "%DEST%\launch.py"
  exit /b 0
)

title BLUMOTEL setup
echo.
echo  Setting up BLUMOTEL in:  %DEST%
echo.
where winget >nul 2>nul
if errorlevel 1 (
  echo  [!] Windows Package Manager ^(winget^) was not found, so Python/FFmpeg cannot be installed automatically.
  echo      Install "App Installer" from the Microsoft Store, or install Python 3.10+ and FFmpeg yourself.
  set "NOWINGET=1"
)

rem ---- 1. Python --------------------------------------------------------------
call :findpy
if not defined PY if not defined NOWINGET (
  echo  [1/6] Installing Python...
  winget install --id Python.Python.3.12 -e --scope user --silent --accept-source-agreements --accept-package-agreements
  call :findpy
)
if not defined PY ( echo  [!] Python 3.10+ is required. Install it from python.org and run this again. & pause & exit /b 1 )
echo  [1/6] Python ready: !PY!

rem ---- 2. FFmpeg --------------------------------------------------------------
where ffmpeg >nul 2>nul
set "HAVEFF=!errorlevel!"
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe" set "HAVEFF=0"
if "!HAVEFF!"=="0" (
  echo  [2/6] FFmpeg ready.
) else if not defined NOWINGET (
  echo  [2/6] Installing FFmpeg ^(ffmpeg, ffprobe, ffplay^)...
  winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements
) else (
  echo  [2/6] FFmpeg is not installed - install it later with:  winget install Gyan.FFmpeg
)

rem ---- 3. BLUMOTEL files: from this folder, or downloaded from GitHub ----------
if not exist "%DEST%" mkdir "%DEST%"
rem An open BLUMOTEL keeps its font files locked, so close any copy running from the install folder first.
call :closeold
if exist "%HERE%blumotel_app.py" (
  echo  [3/6] Copying BLUMOTEL...
  rem /R:2 /W:1 = retry a locked file twice, 1 s apart - the default is a million retries 30 s apart, which looks frozen
  robocopy "%HERE%." "%DEST%" /E /R:2 /W:1 /XD __pycache__ build dist tests tools installer .git .venv /XF *.zip /NFL /NDL /NJH /NJS /NP
  if errorlevel 8 (
    echo  [!] Some files could not be copied. Close BLUMOTEL ^(also check Task Manager for pythonw.exe^) and run this again.
    pause
    exit /b 1
  )
) else (
  if not "!REPO:YOUR-GITHUB-USERNAME=!"=="!REPO!" (
    echo  [!] This BLUMOTEL.bat does not know which GitHub repository to download from.
    echo      Open it in Notepad and set the REPO line, e.g.  set "REPO=yourname/BLUMOTEL"
    pause
    exit /b 1
  )
  echo  [3/6] Downloading BLUMOTEL from github.com/%REPO% ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $z=Join-Path $env:TEMP 'blumotel_dl.zip'; $x=Join-Path $env:TEMP 'blumotel_dl'; Invoke-WebRequest -UseBasicParsing ('https://codeload.github.com/' + $env:REPO + '/zip/refs/heads/' + $env:BRANCH) -OutFile $z; if (Test-Path $x) { Remove-Item -Recurse -Force $x }; Expand-Archive -Force $z $x; $top = Get-ChildItem $x | Select-Object -First 1; Copy-Item -Recurse -Force (Join-Path $top.FullName '*') $env:DEST"
  if not exist "%DEST%\blumotel_app.py" ( echo  [!] Download failed. Check your internet connection and the REPO line. & pause & exit /b 1 )
)

rem ---- 4. Credentials (.env) ---------------------------------------------------
call :copyenv
if exist "%DEST%\.env" ( echo  [4/6] Credentials: %DEST%\.env ) else ( echo  [4/6] No .env yet - BLUMOTEL's "Spotify setup" button explains how to add one. )

rem ---- 5. Python environment + packages -----------------------------------------
echo  [5/6] Installing Python packages (about a minute)...
"!PY!" -m venv "%DEST%\.venv"
if errorlevel 1 ( echo  [!] Could not create the Python environment. & pause & exit /b 1 )
"%DEST%\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip
"%DEST%\.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%DEST%\requirements.txt"
if errorlevel 1 ( echo  [!] Package installation failed. Check your internet connection. & pause & exit /b 1 )

rem ---- 6. Shortcuts (no console window) ---------------------------------------------
echo  [6/6] Creating Desktop and Start-menu shortcuts...
set "BL_TARGET=%DEST%\.venv\Scripts\pythonw.exe"
set "BL_ARGS="%DEST%\launch.py""
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){ $s=$w.CreateShortcut((Join-Path $d 'BLUMOTEL.lnk')); $s.TargetPath=$env:BL_TARGET; $s.Arguments=$env:BL_ARGS; $s.WorkingDirectory=$env:DEST; $s.IconLocation=(Join-Path $env:DEST 'assets\icon.ico'); $s.Save() }"

echo.
echo  Done! Opening BLUMOTEL... (next time use the Desktop / Start-menu shortcut)
start "" "%DEST%\.venv\Scripts\pythonw.exe" "%DEST%\launch.py"
timeout /t 3 >nul
exit /b 0

:closeold
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=$env:DEST; $p=@(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?(\.exe)?$' -and $_.CommandLine -and $_.CommandLine.IndexOf($d, [StringComparison]::OrdinalIgnoreCase) -ge 0 }); if ($p.Count) { Write-Host '  Closing the BLUMOTEL that is already open...'; $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 1 }"
exit /b 0

:copyenv
if exist "%HERE%.env" if /I not "%HERE%"=="%DEST%\" copy /Y "%HERE%.env" "%DEST%\.env" >nul
if not exist "%DEST%\.env" if exist "%HERE%_env" copy /Y "%HERE%_env" "%DEST%\.env" >nul
exit /b 0

:findpy
set "PY="
where py >nul 2>nul && ( for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P" )
if not defined PY ( for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%D\python.exe" set "PY=%%D\python.exe" )
if not defined PY ( where python >nul 2>nul && ( for /f "delims=" %%P in ('where python') do if not defined PY set "PY=%%P" ) )
if defined PY ( "!PY!" -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul || set "PY=" )
exit /b 0
