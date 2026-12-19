@echo off
rem Put Raoul on your Wi-Fi (board plugged in by USB). The password is not kept on this PC.
cd /d "%~dp0"
set PYTHONUTF8=1
.venv\Scripts\python.exe wifi_setup.py %*
pause
