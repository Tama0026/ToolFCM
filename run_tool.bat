@echo off
cd /d "%~dp0"
title FC Mobile Auto-Sub Pro - LDPlayer 9 Assistant
echo Starting FC Mobile Auto-Sub Pro...
python main.py
if errorlevel 1 (
    echo.
    echo [ERROR] Ung dung gap loi khi khoi dong.
    pause
)
