@echo off
chcp 65001 >nul
echo ===================================================
echo   GlassAgent Workspace v1.3.7 beta - Khoi chay Backend + Desktop App
echo ===================================================
echo.

set ROOT_DIR=%~dp0

if not exist "%ROOT_DIR%backend\.venv\Scripts\python.exe" (
    echo [THONG BAO] Chua cai dat moi truong. Hay chay setup-windows.bat truoc!
    pause
    exit /b 1
)

if not exist "%ROOT_DIR%desktop\node_modules" (
    echo [THONG BAO] Chua cai thu vien Electron. Hay chay setup-windows.bat truoc!
    pause
    exit /b 1
)

echo [1/2] Khoi dong Python Backend (http://127.0.0.1:8765) ...
start "GlassAgent Python Backend" cmd /k "cd /d "%ROOT_DIR%backend" && call .venv\Scripts\activate.bat && python -m uvicorn main:app --host 127.0.0.1 --port 8765"

timeout /t 2 /nobreak >nul

echo [2/2] Khoi dong Electron + React Desktop App ...
cd /d "%ROOT_DIR%desktop"
call npm run dev
