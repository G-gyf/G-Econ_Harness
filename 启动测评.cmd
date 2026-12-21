@echo off
setlocal
cd /d "%~dp0"
python -B -X utf8 03_Experiments\runner\launcher.py
pause
