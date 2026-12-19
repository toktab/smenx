@echo off
rem Wait for real phone calls from LiveKit (stages B and C). Start SmenX first. Close this window to stop.
cd /d "%~dp0"
title SmenX - phone agent
venv\Scripts\python.exe agent.py dev
pause
