@echo off
rem Starts the Base service without a window. Used by the "Companion Base" logon task.
rem Output goes to companion.log next to companion.yaml.
cd /d "%~dp0.."
start "" ".venv\Scripts\pythonw.exe" -m companion companion.yaml --log companion.log
