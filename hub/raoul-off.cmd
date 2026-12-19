@echo off
rem Turns Raoul off: the microphone closes.
"%~dp0.venv\Scripts\python.exe" "%~dp0hubctl.py" quit
timeout /t 3 >nul
