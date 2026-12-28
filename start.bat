@echo off
title Dhana - Malayalam assistant
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment not found. Follow the Setup steps in README.md first.
  pause
  exit /b 1
)
chcp 65001 >nul
".venv\Scripts\python.exe" -m dhana
pause
