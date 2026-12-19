@echo off
rem Put the Core2 on your Wi-Fi (plugged in by USB). The password is not kept on this PC.
cd /d "%~dp0"
set PYTHONUTF8=1
set RAOUL_BOARD=core2
.venv\Scripts\python.exe wifi_setup.py %*
pause
