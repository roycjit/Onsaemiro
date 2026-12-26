@echo off
rem Starts the Base service without a window. Used by the "Onsaemiro Base" logon task.
rem Output goes to onsaemiro.log next to onsaemiro.yaml.
cd /d "%~dp0.."
start "" ".venv\Scripts\pythonw.exe" -m onsaemiro onsaemiro.yaml --log onsaemiro.log
