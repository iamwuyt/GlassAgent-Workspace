@echo off
chcp 65001 >nul
echo ===================================================
echo   GlassAgent Workspace v1.3.7 beta - Cai dat moi truong Windows
echo ===================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [LOI] Khong tim thay Python. Hay cai Python 3.10+ va tich "Add Python to PATH".
    pause
    exit /b 1
)

where npm >nul 2>nul
if %errorlevel% neq 0 (
    echo [LOI] Khong tim thay Node.js/npm. Hay cai Node.js 18 LTS tro len.
    pause
    exit /b 1
)

echo [1/3] Tao moi truong ao Python trong backend\.venv ...
cd /d "%~dp0backend"
if not exist ".venv" (
    python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [LOI] Cai dat thu vien Python that bai.
    pause
    exit /b 1
)

echo.
echo [2/3] Cai dat thu vien Electron + React trong desktop\ ...
cd /d "%~dp0desktop"
call npm install
if %errorlevel% neq 0 (
    echo [LOI] npm install that bai.
    pause
    exit /b 1
)

echo.
echo [3/3] Hoan tat cai dat! Hay chay start-dev.bat de mo GlassAgent.
pause
