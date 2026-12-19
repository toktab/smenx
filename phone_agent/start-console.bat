@echo off
rem Talk to the AI answerer with your PC microphone (stage A). Start SmenX first so it can read the business info.
rem Shows only what you and the AI say, plus problems. For every detail use: venv\Scripts\python.exe agent.py console
cd /d "%~dp0"
venv\Scripts\python.exe agent.py console --log-level WARN
pause
