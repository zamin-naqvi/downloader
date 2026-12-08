@echo off
rem Builds dist\Downloader\Downloader.exe  (run "build.bat update" to update the engines first)
rem Needs bin\ffmpeg.exe, ffprobe.exe, aria2c.exe, lux.exe, qjs.exe  ->  run tools\get-bins.ps1 once.
cd /d "%~dp0"
taskkill /im Downloader.exe /f >nul 2>&1
if not exist bin\ffmpeg.exe powershell -ExecutionPolicy Bypass -File tools\get-bins.ps1 || goto :fail
if /i "%1"=="update" (
  python -m pip install -U -r requirements.txt pyinstaller || goto :fail
)
python make_icon.py || goto :fail
python -m PyInstaller --noconfirm --clean --windowed --name Downloader --icon assets\icon.ico ^
  --add-data "ui;ui" --add-data "assets;assets" ^
  --add-binary "bin\ffmpeg.exe;bin" --add-binary "bin\ffprobe.exe;bin" --add-binary "bin\aria2c.exe;bin" ^
  --add-binary "bin\lux.exe;bin" --add-binary "bin\qjs.exe;bin" --add-data "bin\tor;bin\tor" ^
  --hidden-import browser --hidden-import engines --hidden-import streamproxy --hidden-import music ^
  --hidden-import updater --hidden-import version --hidden-import tor ^
  --collect-all yt_dlp_ejs --collect-all curl_cffi --collect-all streamlink --collect-all ytmusicapi ^
  --collect-submodules gallery_dl --collect-submodules you_get --copy-metadata streamlink ^
  app.py || goto :fail
echo.
echo Built: %~dp0dist\Downloader\Downloader.exe
exit /b 0
:fail
echo Build failed.
exit /b 1
