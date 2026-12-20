@echo off
rem Like Start SmenX.bat, but on https and open to your Wi-Fi, so the Test call page works on your phone.
rem Also start phone_agent\start-agent.bat so the agent picks up the test calls.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -Phone
pause
