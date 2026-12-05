@echo off
cd /d "%~dp0"
title FC Mobile Auto-Sub Pro - LDPlayer 9 Assistant

echo Checking Python environment...
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Khong tim thay Python trong PATH! Vui long cai dat Python 3.10+ va tich chon "Add Python to PATH".
    pause
    exit /b 1
)

echo Checking required libraries ^(customtkinter, opencv, rapidocr, winocr^)...
python -c "import customtkinter, cv2, numpy, PIL, rapidocr_onnxruntime, winocr" >nul 2>&1
if errorlevel 1 goto install_deps
goto start_app

:install_deps
echo(
echo [SETUP] Phat hien thieu thu vien can thiet ^(bao gom winocr^). Dang tu dong cai dat...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo(
    echo [WARNING] Mot so thu vien chua cai dat duoc qua pip. Tool se thu khoi dong voi che do du phong...
) else (
    echo [SETUP] Da cai dat xong tat ca thu vien!
)

:start_app
echo Starting FC Mobile Auto-Sub Pro...
python main.py
if errorlevel 1 (
    echo(
    echo [ERROR] Ung dung gap loi khi khoi dong.
    pause
)
