@echo off
rem Publishes a new version that every installed copy will offer as an update.
rem   release.bat 1.1.0 "What changed"
rem Needs the GitHub CLI (gh) signed in, or GH_TOKEN set.
setlocal
cd /d "%~dp0"
if "%~1"=="" ( echo Usage: release.bat VERSION "notes" & exit /b 1 )
set VER=%~1
set NOTES=%~2
if "%NOTES%"=="" set NOTES=Bug fixes and improvements.
powershell -NoProfile -Command "(Get-Content version.py) -replace '__version__ = \".*\"', '__version__ = \"%VER%\"' | Set-Content version.py" || exit /b 1
call build.bat || exit /b 1
if not exist release mkdir release
if exist release\Downloader-win64.zip del release\Downloader-win64.zip
python -c "import shutil; shutil.make_archive('release/Downloader-win64', 'zip', 'dist', 'Downloader')" || exit /b 1
git add -A && git commit -m "Release v%VER%" && git tag v%VER% && git push && git push --tags || exit /b 1
gh release create v%VER% release\Downloader-win64.zip --title "Downloader %VER%" --notes "%NOTES%" || exit /b 1
echo Released v%VER%. Installed apps will show the update banner.
