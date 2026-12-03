@echo off
rem Opens and emails due-date tickets. Run this from Windows Task Scheduler.
cd /d "%~dp0"
".venv\Scripts\python.exe" manage.py send_alerts >> alerts.log 2>&1
