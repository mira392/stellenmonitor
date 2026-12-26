@echo off
chcp 65001 >nul
cd /d "%~dp0"
git pull --ff-only
if errorlevel 1 echo Hinweis: Stand von GitHub nicht geholt, es wird der lokale Stand verwendet.
python -m jobtracker report
if errorlevel 1 (pause & exit /b 1)
start "" "Stellenangebote\00_Karte.html"
