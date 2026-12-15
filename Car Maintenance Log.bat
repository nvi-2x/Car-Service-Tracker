@echo off
rem Double-click to open the Car Maintenance Log (no console window).
rem %~dp0 is the folder this file is in, so it works wherever the project lives.
cd /d "%~dp0"
start "" pythonw -m carlog
