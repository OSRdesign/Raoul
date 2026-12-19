@echo off
rem Raoul on (microphone on) plus a Claude Code session you can talk to.
rem Started by double-click, it works in the RAOUL folder; started from a project, it works there.
if /I "%CD%\"=="%~dp0" cd /d "%~dp0.."
"%~dp0.venv\Scripts\python.exe" "%~dp0hubctl.py" start
claude --dangerously-load-development-channels plugin:raoul@raoul %*
